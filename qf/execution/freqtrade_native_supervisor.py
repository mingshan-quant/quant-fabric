"""Private single-bot systemd/bwrap actuator for TEST and Owner-armed LIVE.

Quiet LIVE cold starts reuse original UID-policy restoration in native_recovery_v1.
Protected same-run TEST boot recovery remains separate from the LIVE start path.

Reuses the reviewed collect_native/risk_control and trusted bootstrap. The small
observer below adds bounded receipt reads and verifies the actual live process.
Main independently proves effective isolation on the actual host BEFORE start.
systemd property acceptance, this plan and proof hashes alone are not a canary.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import ctypes
import fcntl
from http.client import HTTPException
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import select
import shlex
import signal
import ssl
import stat
import struct
import subprocess
import sqlite3
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager, closing

from producer.contract_v1 import ContractError, canonical, sha256, utc
from executor.freqtrade_consumer import Consumer, _json, _write
from executor.freqtrade_supervisor import collect_native, risk_control, public_quotes, _atomic, _decimal, _host_memory
from executor.freqtrade_bootstrap import (LIVE_GENERATION_SCHEMAS, LIVE_MAINTENANCE_SCHEMA,
                                          LIVE_NET_WORKER_OVERLAY_FILES, LIVE_RETIREMENT_RUNTIME_SCHEMA,
                                          NATIVE_BOOTSTRAP_BYTES)

ROOT = Path("/opt/quant-fabric")
EXECUTION_ENVIRONMENT=os.environ.get('QF_EXECUTION_ENVIRONMENT','TEST')
if EXECUTION_ENVIRONMENT not in ('TEST','LIVE'):raise ValueError('native_execution_environment')
CONFIG = ROOT / ('09_configs/research_executor_v1/native_live_runtime.json' if EXECUTION_ENVIRONMENT=='LIVE' else '09_configs/research_executor_v1/native_runtime.json')
HEX = re.compile(r"[0-9a-f]{64}\Z")
RUN = re.compile(r"(?:dry|live)-[0-9a-f]{32}\Z")
PROOFS = frozenset({"network_effective", "namespace_filesystem", "quota_mount",
                    "runtime_physical_paths", "uid_permissions", "cgroup_limits"})
NEGATIVES = frozenset({"loopback", "hub_private", "hub_public", "metadata",
                       "unlisted_public", "ipv6"})
ENVIRONMENT = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/nonexistent",
               "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONUNBUFFERED": "1", "SSL_CERT_FILE": "/etc/qf-public-ca.pem"}
UNBOUNDED_COLLECTOR_V2 = "8aca66ae403a1d891f750a3e66f1731871f5d93b63b17beda26edbdd8d3506e3"
COST_OBSERVATION_MAX_QUOTES = 3
# Heartbeat age limits (#1167). The worker writes its heartbeat once, when a process()
# round ends. The first round after an hourly close refreshes and analyses every pair
# and takes 35-60 s on the Hub, so a per-cycle check during that round sees a heartbeat
# older than 30 s. The run still goes UNVERIFIED exactly as before (entries closed,
# targets and entry authority withdrawn), but while the same worker's identity holds,
# the heartbeat is no older than the round limit and _slow_round_rule_pin holds, the
# rule revision pin and its exit-only scope stay in the gate, so the worker can still
# read that hour's rule inputs.
HEARTBEAT_MAX_AGE_SECONDS = 30
HEARTBEAT_ROUND_MAX_AGE_SECONDS = 90
_ENTRY_REQUEST = "account_request.json"
_IN_MOVED_TO = 0x80
_IN_ONLYDIR = 0x01000000
_IN_DONT_FOLLOW = 0x02000000
_INOTIFY_EVENT = struct.Struct("=iIII")


def _committed_live_entry_slot(state, record, owner, previous_slot, answered_intent, now):
    """Use the mailbox only as a wake hint for the original durable queue head."""
    from executor.account_native_client import read_fixed
    from executor.account_native_root import connect_ro

    try:
        request = read_fixed(state / _ENTRY_REQUEST, owner)
        if set(request) != {"schema_version", "intent"} or type(request["schema_version"]) is not int or request["schema_version"] != 1:
            return None
        intent = request["intent"]
        scope = record["account_gate_scope"]
        if (intent["run_id"] != record["run_id"] or intent["package_sha256"] != record["package_sha256"]
                or intent["execution_version"] != scope["source_commit"] or intent["intent_id"] == answered_intent):
            return None
        slot = utc(intent["signal_at"])
        if (previous_slot is not None and slot <= previous_slot
                or not slot <= now < slot + timedelta(seconds=scope["signal_ttl_seconds"])):
            return None
        with closing(connect_ro(state / "entry_attempts.sqlite3", owner)) as db:
            db.execute("PRAGMA busy_timeout=0")
            row = db.execute(
                """SELECT client_id, body FROM account_native_requests WHERE phase='REQUESTED'
                   AND NOT EXISTS (SELECT 1 FROM account_native_requests
                                   WHERE phase IN ('ARMED','CREATE_ATTEMPTED','UNKNOWN'))
                   ORDER BY rowid LIMIT 1"""
            ).fetchone()
        if row is not None and row[0] == intent["client_order_id"] and json.loads(row[1]) == intent:
            return slot
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, sqlite3.Error):
        pass  # A missing, corrupt or locked hint never alters the base cadence.
    return None


def _request_replaced(events):
    offset = 0
    while offset + _INOTIFY_EVENT.size <= len(events):
        _, mask, _, size = _INOTIFY_EVENT.unpack_from(events, offset)
        offset += _INOTIFY_EVENT.size
        name = events[offset:offset + size].split(b"\0", 1)[0]
        if mask & _IN_MOVED_TO and name == _ENTRY_REQUEST.encode():
            return True
        offset += size
    return False


def _wait_for_live_entry(stop_event, state, record, owner, previous_slot, answered_intent):
    """End one existing five-second wait early, without creating any authorization."""
    deadline = time.monotonic() + 5
    fd = -1
    try:
        libc = ctypes.CDLL(None)
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd >= 0 and libc.inotify_add_watch(fd, os.fsencode(state),
                _IN_MOVED_TO | _IN_ONLYDIR | _IN_DONT_FOLLOW) >= 0:
            # Register first, then check once so arrivals across the boundary
            # are observed either here or in the watch queue.
            inspect = True
            commit_delays = ()
            # A noisy directory can consume the optional watch budget, but
            # cannot turn the original wait into repeated database work.
            for _ in range(8):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or stop_event.is_set():
                    break
                if inspect:
                    slot = _committed_live_entry_slot(state, record, owner, previous_slot,
                                                      answered_intent, datetime.now(timezone.utc))
                    if slot is not None and time.monotonic() < deadline and not stop_event.is_set():
                        return slot
                    if commit_delays:
                        # The rename can precede the SQLite commit by more than
                        # one poll. Both retries share the original watch budget.
                        delay, commit_delays = commit_delays[0], commit_delays[1:]
                        stop_event.wait(min(delay, max(0, deadline - time.monotonic())))
                        continue
                timeout = min(max(0, deadline - time.monotonic()), 1)
                ready, _, _ = select.select([fd], [], [], timeout)
                inspect = bool(ready and _request_replaced(os.read(fd, 16384)))
                commit_delays = (0.1, 0.2) if inspect else ()
    except Exception:
        pass  # This optimization cannot end the original supervisor loop.
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
    stop_event.wait(max(0, deadline - time.monotonic()))
    return None


def _need(ok, reason):
    if not ok:
        raise ContractError(reason)


def _live_market_batch(pairs, *, observation_sink=None):
    """Read a single bounded USD-M public snapshot for the selected LIVE pairs."""
    selected = {}
    for pair in pairs:
        _need(re.fullmatch(r"[A-Z0-9]{1,32}/USDT:USDT", pair), "quote_pair")
        selected[pair.split("/")[0] + "USDT"] = pair
    _need(len(selected) == len(pairs), "quote_pair")

    from executor.freqtrade_supervisor import _USD_M_BATCH_BOOK, _USD_M_BATCH_BOOK_BYTES

    url = _USD_M_BATCH_BOOK
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    maximum = _USD_M_BATCH_BOOK_BYTES
    requested = datetime.now(timezone.utc)
    with opener.open(url, timeout=10) as response:
        raw = response.read(maximum + 1)
        source_matches = observation_sink is not None and response.status == 200 and response.geturl() == url
    _need(len(raw) <= maximum, "quote_size")
    rows = json.loads(raw)
    _need(isinstance(rows, list), "quote_market")
    raw_sha256 = sha256(raw)
    collected = datetime.now(timezone.utc)
    collected_at = collected.isoformat().replace("+00:00", "Z")
    result = {}
    for row in rows:
        _need(isinstance(row, dict) and isinstance(row.get("symbol"), str), "quote_market")
        pair = selected.get(row["symbol"])
        if pair is None:
            continue
        _need(pair not in result, "quote_market")
        bid, ask = _decimal(row["bidPrice"]), _decimal(row["askPrice"])
        _need(0 < bid <= ask, "quote_market")
        _need(type(row.get("time")) is int, "quote_exchange_time_required")
        exchange_at = datetime.fromtimestamp(row["time"] / 1000, timezone.utc)
        _need(0 <= (collected - exchange_at).total_seconds() <= 20, "quote_exchange_stale_or_future")
        result[pair] = {"mark": (bid + ask) / 2, "source": url, "raw_sha256": raw_sha256,
                        "observed_at": exchange_at.isoformat().replace("+00:00", "Z"),
                        "collected_at": collected_at}
    _need(len(result) == len(selected), "quote_market")
    if source_matches and requested <= collected:
        observation_sink({'source': url, 'raw': raw, 'raw_sha256': raw_sha256,
                          'requested_at': requested.isoformat().replace('+00:00', 'Z'), 'received_at': collected_at})
    return result


def _path(value):
    _need(type(value) is str and re.fullmatch(r"/[A-Za-z0-9_.+/-]+", value)
          and ".." not in Path(value).parts and str(Path(value)) == value, "native_path_boundary")
    return Path(value)


def _physical(path, *, directory=None):
    p = Path(path)
    _need(p.resolve(strict=True) == p, "native_physical_path_required")
    s = p.lstat()
    _need(s.st_uid == 0 and not s.st_mode & 0o022 and
          (stat.S_ISDIR(s.st_mode) if directory is True else
           stat.S_ISREG(s.st_mode) if directory is False else
           stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)), "native_protected_path_required")
    return p


def _read(path, maximum=50000, *, owner=0):
    p = Path(path)
    _need(p.resolve(strict=True) == p, "native_read_physical_required")
    before = p.stat()
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(maximum + 1)
        after = os.fstat(fd)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        _need(stat.S_ISREG(after.st_mode) and after.st_uid == owner and not after.st_mode & 0o022
              and len(raw) <= maximum and len(raw) == before.st_size and
              identity(before) == identity(after) == identity(p.stat()), "native_read_changed_or_large")
        return raw
    finally:
        os.close(fd)


def _public_ip(value):
    address = ipaddress.ip_address(value)
    _need(str(address) == value and address.is_global and not address.is_multicast,
          "native_public_exact_ip_required")
    return address


def _same_birth(loaded, heartbeat, host_stat):
    """A reused inner PID cannot adopt a prior process's fresh receipt."""
    tick = loaded.get("process_start_ticks")
    try:
        return (type(tick) is int and tick > 0
                and type(heartbeat.get("process_start_ticks")) is int
                and tick == heartbeat["process_start_ticks"]
                and tick == int(host_stat.rsplit(")", 1)[1].split()[19]))
    except (ValueError, IndexError, TypeError):
        return False


def _single_uid_writer(uid, expected, proc_root=Path('/proc')):
    """The dedicated strategy UID may exist only in the selected bot cgroup."""
    processes = [p for p in proc_root.iterdir() if p.name.isdigit()]
    _need(len(processes) <= 8192, 'native_process_inventory_bound')
    members = set()
    for p in processes:
        try:
            with (p/'status').open() as f: status = f.read(65537)
            _need(len(status) <= 65536, 'native_process_status_bound')
            ids = next((r.split()[1:] for r in status.splitlines() if r.startswith('Uid:')), None)
            _need(ids is not None and len(ids) == 4 and all(x.isdigit() for x in ids),
                  'native_process_uid_unknown')
            if str(uid) not in ids: continue
            _need(ids == [str(uid)]*4, 'native_extra_uid_writer')
            with (p/'cgroup').open() as f: raw = f.read(65537)
            _need(len(raw) <= 65536, 'native_process_cgroup_bound')
            groups = [r.split(':', 2) for r in raw.splitlines()]
            selected = [path for _, ctrls, path in groups
                        if not ctrls or {'memory', 'cpu', 'pids'} & set(ctrls.split(','))]
            _need(selected and set(selected) == {expected}, 'native_extra_uid_writer')
            members.add(int(p.name))
        except FileNotFoundError:
            continue  # A process that exited during this read cannot write orders.
    _need(members, 'native_current_uid_writer_missing')
    return members


def _official_readonly(path, root, *, directory=None):
    """Only the bound official rootfs may retain image UID1000 metadata."""
    p = _path(str(path))
    _need((p.is_relative_to(root) or p==root.parent/'official-site') and p.resolve(strict=True)==p,'native_official_physical_source')
    s=p.stat()
    if p==root.parent/'official-site':
        _need(s.st_dev==root.stat().st_dev,'native_official_site_not_same_filesystem')
    _need(s.st_uid in (0,1000) and not s.st_mode&0o022
          and bool(os.statvfs(p).f_flag & os.ST_RDONLY)
          and (stat.S_ISDIR(s.st_mode) if directory is True else
               stat.S_ISREG(s.st_mode) if directory is False else stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)),
          'native_official_readonly_source_required')
    return p

def _check_official_files(profile):
    engine=profile['engine'];root=Path(engine['rootfs'])
    _official_readonly(root, root, directory=True)
    targets=[(root/engine['python_entry'].lstrip('/'),None,engine['python_entry_sha256'])]
    targets += [(root/'freqtrade/freqtrade'/name,engine['sdk_bytes'][name],pin) for name,pin in engine['sdk_sha256'].items()]
    for path,size,pin in targets:
        _official_readonly(path, root, directory=False)
        with path.open('rb') as f:raw=f.read(16_000_001 if size is None else size+1)
        _need(len(raw)<=16_000_000 and (size is None or len(raw)==size) and sha256(raw)==pin,'native_official_engine_file_changed')

def _check_process_engine(pid,profile):
    """Read the actual live process namespace, never a directory label."""
    engine=profile['engine'];base=Path('/proc')/str(pid)
    before=(base/'stat').read_text()
    targets=[(base/'exe',None,engine['python_entry_sha256'])]
    targets += [(base/'root/freqtrade/freqtrade'/name,engine['sdk_bytes'][name],pin) for name,pin in engine['sdk_sha256'].items()]
    for path,size,pin in targets:
        with path.open('rb') as f:raw=f.read(16_000_001 if size is None else size+1)
        _need(len(raw)<=16_000_000 and (size is None or len(raw)==size) and sha256(raw)==pin,'native_actual_engine_file_changed')
    _need(before.rsplit(')',1)[1].split()[19]==(base/'stat').read_text().rsplit(')',1)[1].split()[19],
          'native_actual_engine_birth_changed')


def _start_identity(limits, proof):
    """A failed older release cannot consume a repaired deployment's attempts."""
    return sha256(_json({'limits':asdict(limits),'preflight':proof}))


@dataclass(frozen=True)
class NativeLimits:
    memory_bytes: int
    cpu_millis: int
    pids: int
    state_bytes: int
    uid: int
    python_entry: str
    host_python_entry: str
    release_root: str
    readonly_runtime_mounts: tuple[tuple[str, str], ...]
    hosts_path: str
    hosts_sha256: str
    resolv_path: str
    resolv_sha256: str
    ca_path: str
    allowed_binance_ips: tuple[str, ...]
    ipv4_chain: str
    ipv6_chain: str
    local_preflight_sha256: str
    collector_source_sha256: str
    execution_profile: dict | None = None

    def validate(self):
        _need(type(self.memory_bytes) is int and 256*1024**2 <= self.memory_bytes <= 1280*1024**2
              and type(self.cpu_millis) is int and 100 <= self.cpu_millis <= 1000
              and type(self.pids) is int and 16 <= self.pids <= 128
              and type(self.state_bytes) is int and 32*1024**2 <= self.state_bytes <= 256*1024**2
              and type(self.uid) is int and 10000 <= self.uid < 65535,
              "native_finite_limits_and_dedicated_uid_required")
        for pin in (self.hosts_sha256, self.resolv_sha256, self.local_preflight_sha256,
                    self.collector_source_sha256):
            _need(type(pin) is str and HEX.fullmatch(pin), "native_source_pin_required")
        entry = _path(self.python_entry)
        _need(_path(self.host_python_entry).is_relative_to(ROOT/"06_services/python")
              and _path(self.release_root).is_relative_to(ROOT/"06_services"), "native_fixed_launcher_source_required")
        _physical(self.host_python_entry, directory=False)
        _physical(self.release_root, directory=True)
        if self.execution_profile is not None:
            from executor.native_prepare_profile import validate_execution_profile
            profile=validate_execution_profile(self.execution_profile)
            _need(str(entry)==profile['engine']['python_entry']
                  and [list(x) for x in self.readonly_runtime_mounts]==profile['readonly_runtime_mounts'],
                  'native_official_runtime_profile_mismatch')
            _check_official_files(profile)
            root = Path(profile['engine']['rootfs'])
            for source, _ in self.readonly_runtime_mounts:
                _official_readonly(source, root)
        else:
            _need(str(entry).startswith(str(ROOT / "06_services/freqtrade/venv") + "/")
                  or str(entry).startswith(str(ROOT / "06_services/freqtrade/venv-")),
                  "native_venv_entry_required")
            forbidden = {"/", "/opt", str(ROOT), str(ROOT / "06_services"), "/usr", "/etc", "/var"}
            targets = set()
            _need(1 <= len(self.readonly_runtime_mounts) <= 32, "native_runtime_mount_limit")
            for source, target in self.readonly_runtime_mounts:
                src, dst = _path(source), _path(target)
                _need(source not in forbidden and target not in forbidden
                      and target not in targets and not any(x in src.parts for x in (
                          "root", "home", "09_configs", "14_ledgers", ".env"))
                      and (source.startswith(str(ROOT / "06_services") + "/")
                           or source in ("/lib64", "/usr/lib64")
                           or source.startswith(("/lib64/", "/usr/lib64/", "/usr/lib/", "/lib/")))
                      and (target.startswith(str(ROOT / "06_services") + "/")
                           or target in ("/lib64", "/usr/lib64")
                           or target.startswith(("/lib64/", "/usr/lib64/", "/usr/lib/", "/lib/"))),
                      "native_runtime_mount_boundary")
                _physical(src)
                targets.add(target)
        for path in (self.hosts_path, self.resolv_path):
            _need(_path(path).is_relative_to(ROOT / "09_configs/research_executor_v1"),
                  "native_main_network_file_required")
        _physical(_path(self.ca_path), directory=False)
        _need(1 <= len(self.allowed_binance_ips) <= 32
              and len(set(self.allowed_binance_ips)) == len(self.allowed_binance_ips),
              "native_frozen_ip_set_required")
        for address in self.allowed_binance_ips:
            _need(_public_ip(address).version == 4, "native_ipv6_not_enabled")
        for chain in (self.ipv4_chain, self.ipv6_chain):
            _need(type(chain) is str and re.fullmatch(r"QF_[A-Z0-9_]{1,20}", chain),
                  "native_dedicated_firewall_chain_required")


class NativeSupervisor:
    """Only start transport differs. Native observation/risk/bootstrap are reused."""

    def __init__(self, consumer: Consumer, limits: NativeLimits, *, runner=subprocess.run,
                 maintenance=None, maintenance_schema=LIVE_MAINTENANCE_SCHEMA, net_worker=None):
        self.consumer, self.limits, self.runner = consumer, limits, runner
        self.maintenance = maintenance
        self.maintenance_schema = maintenance_schema
        self.net_worker = net_worker

    def _net_worker_directory(self, record):
        return (self.consumer.directory/record['package_sha256']/'control'/
                ('live-net-worker-'+self.net_worker))

    def _net_worker_artifacts(self, record, *, require_cpu_binding=False):
        """Bind a reviewed worker generation to the existing prepared run."""
        _need(self.maintenance is None and record.get('mode')=='LIVE'
              and record.get('freqtrade_version_required')=='2026.11'
              and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
              and type(self.net_worker) is str and HEX.fullmatch(self.net_worker),
              'native_live_net_worker_scope')
        base = self.consumer.directory/record['package_sha256']
        identity = _physical(self._net_worker_directory(record),directory=True)/'runtime.json'
        raw = _read(identity,maximum=4000)
        release = Path(self.limits.release_root)
        manifest = json.loads(_read(release/'SOURCE_MANIFEST.json'))
        pins = manifest.get('files',manifest.get('file_sha256'))
        bootstrap = release/'executor/freqtrade_bootstrap.py'
        artifacts = {name: _read(release/name,maximum=200_000 if name == 'executor/account_native_ordinary.py' else 100_000)
                     for name in LIVE_NET_WORKER_OVERLAY_FILES}
        artifacts['executor/freqtrade_bootstrap.py'] = _read(bootstrap,maximum=NATIVE_BOOTSTRAP_BYTES)
        hashes = {name:sha256(value) for name,value in artifacts.items()}
        _need(type(pins) is dict and all(pins.get(name) in (value,{'sha256':value,'bytes':len(artifacts[name])})
              for name,value in hashes.items())
              and all((release/name).stat().st_mode&0o004 for name in artifacts)
              and identity.stat().st_mode&0o004 and sha256(raw)==self.net_worker,
              'native_live_net_worker_release_pin')
        bootstrap_pin = hashes.pop('executor/freqtrade_bootstrap.py')
        generation = json.loads(raw)
        expected = {'schema':'native_live_net_worker_v1','run_id':record['run_id'],
                    'package_sha256':record['package_sha256'],'binding_sha256':sha256(_read(base/'input/binding.json')),
                    'bootstrap_sha256':bootstrap_pin,'support_sha256':hashes}
        cpu_bound = isinstance(generation, dict) and generation.get('schema') == 'native_live_net_worker_v2'
        if cpu_bound:
            _need(type(generation.get('cpu_millis')) is int, 'native_live_net_worker_cpu_binding')
            expected.update(schema='native_live_net_worker_v2', cpu_millis=self.limits.cpu_millis)
        _need(not require_cpu_binding or cpu_bound, 'native_live_net_worker_cpu_binding')
        _need(set(hashes) <= record.get('daily_support_sha256',{}).keys() and generation==expected,
              'native_live_net_worker_prepared_binding')
        return identity, bootstrap

    def _maintenance_artifacts(self, record):
        """Original account/strategy binding plus a fixed, exit-only SDK overlay."""
        from executor.native_prepare_profile import validate_execution_profile
        pin = self.maintenance
        schema = self.maintenance_schema
        retirement = schema == LIVE_RETIREMENT_RUNTIME_SCHEMA
        _need(type(pin) is str and HEX.fullmatch(pin) and schema in LIVE_GENERATION_SCHEMAS
              and record.get('mode') == 'LIVE'
              and record.get('freqtrade_version_required') == ('2026.11' if retirement else '2026.10')
              and record.get('account_execution_role') == 'ORIGINAL_STRATEGY'
              and 'daily_config_sha256' not in record
              and (retirement or not record.get('account_gate_scope', {}).get('terminal_model_delete_v2')),
              'native_live_maintenance_original_binding')
        profile = validate_execution_profile(self.limits.execution_profile, version='2026.11')
        base = self.consumer.directory / record['package_sha256']
        generation = _physical(base / 'control' / ('live-maintenance-' + pin), directory=True)
        identity_path = generation / 'runtime.json'
        switch_path = generation / 'owner_live_switch.json'
        bootstrap_path = Path(self.limits.release_root) / 'executor/freqtrade_bootstrap.py'
        identity_raw = _read(identity_path)
        bootstrap = _read(bootstrap_path, maximum=NATIVE_BOOTSTRAP_BYTES)
        digest = sha256(bootstrap)
        identity = json.loads(identity_raw)
        binding_raw = _read(base / 'input/binding.json')
        if retirement:
            path = 'executor/live_orders_v1.py'
            original_wire = _read(base/'input/qf_daily_support'/path, maximum=50000)
            _need(profile == record.get('execution_profile')
                  and sha256(original_wire) == record.get('daily_support_sha256', {}).get(path),
                  'native_live_retirement_original_wire')
            worker_path = Path(self.limits.release_root)/path
            change = _read(worker_path, maximum=50000)
            overlay = {'wire_sha256': sha256(change)}
        else:
            worker_path = switch_path
            switch_raw = _read(switch_path)
            overlay = {'entry_switch_sha256': sha256(switch_raw)}
        _need(sha256(identity_raw) == pin and json.loads(binding_raw) == record
              and identity == {'schema': schema, 'profile': profile,
                          'profile_sha256': sha256(canonical(profile)),
                          'original_binding_sha256': sha256(binding_raw),
                          'bootstrap_sha256':digest, **overlay},
              'native_live_maintenance_artifact_pin')
        if not retirement:
            switch = {'schema_version':1, 'enabled':False, 'manage_existing':True,
                      'source_commit':record['account_gate_scope']['source_commit'],
                      'run_id':record['run_id'], 'package_sha256':record['package_sha256']}
            _need(json.loads(switch_raw) == switch, 'native_live_maintenance_entries_closed')
        for artifact in (identity_path, worker_path, bootstrap_path):
            _need(artifact.stat().st_mode & 0o004, 'native_live_maintenance_worker_read_required')
        manifest = json.loads(_read(bootstrap_path.parent.parent / 'SOURCE_MANIFEST.json'))
        files = manifest.get('files', manifest.get('file_sha256'))
        _need(type(files) is dict and files.get('executor/freqtrade_bootstrap.py') in
                (digest, {'sha256': digest, 'bytes':len(bootstrap)}), 'native_live_maintenance_bootstrap_pin')
        if retirement:
            wire_pin = overlay['wire_sha256']
            _need(files.get(path) in (wire_pin, {'sha256': wire_pin, 'bytes': len(change)}),
                  'native_live_retirement_wire_release_pin')
        return identity_path, worker_path, bootstrap_path

    def _command(self, argv):
        result = self.runner(argv, check=False, capture_output=True, timeout=30,
                             env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, close_fds=True)
        _need(len(result.stdout) <= 250000 and len(result.stderr) <= 50000, "native_command_output_limit")
        return result

    def _network_files(self):
        l = self.limits
        hosts, resolv = _read(l.hosts_path), _read(l.resolv_path)
        _need(sha256(hosts) == l.hosts_sha256 and sha256(resolv) == l.resolv_sha256,
              "native_network_file_changed")
        seen = set()
        for line in hosts.decode("ascii").splitlines():
            parts = line.partition("#")[0].split()
            if not parts:
                continue
            _need(len(parts) >= 2 and parts[0] in l.allowed_binance_ips and all(
                  re.fullmatch(r"[a-z0-9-]+\.binance\.com", name) for name in parts[1:]),
                  "native_only_frozen_binance_hosts")
            seen.update(parts[1:])
        _need({"api.binance.com", "fapi.binance.com"} <= seen and not any(
              line.partition("#")[0].strip().startswith(("nameserver", "search", "domain"))
              for line in resolv.decode("ascii").splitlines()), "native_no_dynamic_dns_required")

    def plan(self, record):
        from executor.native_prepare_profile import require_runtime_adapter
        from executor.account_native_client import hub_engine_for
        require_runtime_adapter(record)
        l = self.limits
        l.validate()
        record = self.consumer._authoritative(record)
        version=record.get('freqtrade_version_required','2026.9')
        if self.maintenance is not None:
            identity, overlay, bootstrap = self._maintenance_artifacts(record)
        else:
            _need((version=='2026.9' and l.execution_profile is None) or
                  (hub_engine_for(version) is not None and l.execution_profile is not None
                   and l.execution_profile == record.get('execution_profile')),
                  'native_run_engine_profile_mismatch')
        from executor.execution_environment import environment
        execution=environment(record)
        _need(RUN.fullmatch(record["run_id"]) and record['mode']in('DRYRUN','LIVE'), 'native_prepared_execution_mode')
        self._network_files()
        base = self.consumer.directory / record["package_sha256"]
        inp, state, control = (base / x for x in ("input", "state", "control"))
        _physical(inp, directory=True); _physical(control, directory=True)
        _need(state.resolve(strict=True) == state and state.is_dir() and state.stat().st_uid == l.uid,
              "native_state_uid_or_physical_boundary")
        environment_values=dict(ENVIRONMENT)
        ca_target='/etc/qf-public-ca.pem'
        if l.execution_profile is not None:
            # Official package and dependencies are not on /state's sys.path.
            environment_values.update(PYTHONPATH='/freqtrade:/qf-official-site')
        environment = [x for k, v in environment_values.items() for x in ("--setenv", k, v)]
        # 0.4.0 lacks --clearenv/--share-net: env -i clears BEFORE bwrap, and
        # explicit required namespaces avoid the silent *-try fallback.
        bw = ["/usr/bin/bwrap", "--unshare-user", "--unshare-ipc", "--unshare-pid",
              "--unshare-uts", "--unshare-cgroup", "--new-session", "--cap-drop", "ALL"]
        bw += environment
        for source, target in l.readonly_runtime_mounts:
            bw += ["--ro-bind", source, target]
        bw += ["--ro-bind", str(inp), "/input", "--ro-bind", str(control), "/control"]
        if self.net_worker is not None:
            identity, bootstrap = self._net_worker_artifacts(record)
            bw += ['--ro-bind',str(identity),'/qf-live-net-worker.json',
                   '--ro-bind',str(bootstrap),'/input/qf_runtime_bootstrap.py']
            release = Path(l.release_root)
            for name in LIVE_NET_WORKER_OVERLAY_FILES:
                bw += ['--ro-bind',str(release/name),'/input/qf_daily_support/'+name]
        if self.maintenance is not None:
            target = ('/input/qf_daily_support/executor/live_orders_v1.py'
                      if self.maintenance_schema == LIVE_RETIREMENT_RUNTIME_SCHEMA else '/control/owner_live_switch.json')
            bw += ["--ro-bind", str(identity), "/qf-live-maintenance.json",
                   "--ro-bind", str(overlay), target,
                   "--ro-bind", str(bootstrap), "/input/qf_runtime_bootstrap.py"]
        bw += ["--bind", str(state), "/state", "--ro-bind", l.hosts_path, "/etc/hosts",
               "--ro-bind", l.resolv_path, "/etc/resolv.conf", "--ro-bind", l.ca_path, ca_target,
               "--proc", "/proc", "--remount-ro", "/proc", "--dev", "/dev", "--remount-ro", "/dev",
               "--symlink", "/state/tmp", "/tmp", "--chdir", "/state", "--remount-ro", "/",
               l.python_entry, "-B", "/input/qf_runtime_bootstrap.py"]
        unit = "qf-native-" + record["run_id"] + ".service"
        # Type=exec does not exist in systemd239. Legacy additionally needs the
        # concrete MemoryLimit; effective kernel files below remain mandatory.
        properties = {"User": "0", "Group": "0", "Type": "simple", "Restart": "no",
            "MemoryAccounting": "yes", "MemoryMax": str(l.memory_bytes), "MemoryLimit": str(l.memory_bytes), "MemorySwapMax": "0",
            "CPUAccounting": "yes", "CPUQuota": f"{l.cpu_millis/10:g}%", "TasksAccounting": "yes",
            "TasksMax": str(l.pids), "NoNewPrivileges": "yes", "CapabilityBoundingSet": "CAP_SETUID CAP_SETGID CAP_NET_ADMIN",
            # The deployed systemd D-Bus API rejects RestrictSUIDSGID. The
            # permanent UID/capability drop, NNP and read-only mounts are
            # mandatory independent checks below, not an optional property.
            "ProtectHome": "yes",
            # nft-backed iptables needs Netlink for the trusted Root read.
            # All capabilities are permanently dropped before strategy exec.
            "RestrictAddressFamilies": "AF_INET AF_INET6 AF_UNIX AF_NETLINK",
            "UMask": "0077", "LimitCORE": "0", "LimitNOFILE": "1024", "StandardInput": "null",
            # Host canaries proved systemd IP filters ineffective here. The
            # exact owner-UID firewall and six live denials are mandatory.
            "StandardOutput": "null", "StandardError": "journal"}
        argv = ["/usr/bin/systemd-run", "--quiet", "--unit="+unit]
        argv += ["--property="+k+"="+v for k, v in properties.items()]
        argv += ["--", "/usr/bin/env", "-i"] + [k+"="+v for k, v in ENVIRONMENT.items()]
        argv += ['QF_EXECUTION_ENVIRONMENT='+execution]
        argv += ["PYTHONPATH="+l.release_root, l.host_python_entry, "-B", "-m",
                 "executor.freqtrade_native_supervisor", "--launch-fixed"]
        payload = {"unit": unit, "argv": argv, "bwrap_argv": bw,
                   "package_sha256": record["package_sha256"], "run_id": record["run_id"],
                   "hosts_sha256": l.hosts_sha256, "resolv_sha256": l.resolv_sha256,
                   "collector_sha256": l.collector_source_sha256,
                   "state_bytes": l.state_bytes, "network_mode": "IPTABLES_OWNER_UID_FROZEN_HOSTS"}
        payload['mode']=record['mode']
        if self.maintenance is not None:
            payload['live_maintenance_sha256'] = self.maintenance
        if self.net_worker is not None:
            payload['live_net_worker_sha256'] = self.net_worker
        return dict(payload, plan_sha256=sha256(_json(payload)))

    def _preflight(self, record, plan, proof):
        if self.maintenance is not None:
            previous = proof.get('previous_config_sha256')
            previous_attempt = proof.get('previous_start_attempt_sha256')
            _need(type(previous) is str and HEX.fullmatch(previous)
                  and type(previous_attempt) is str and HEX.fullmatch(previous_attempt)
                  and proof == {'schema':self.maintenance_schema, 'live':True,
                            'run_id':record['run_id'], 'package_sha256':record['package_sha256'],
                            'plan_sha256':plan['plan_sha256'], 'uid':self.limits.uid,
                            'generation_sha256':self.maintenance, 'previous_config_sha256':previous,
                            'previous_start_attempt_sha256':previous_attempt}
                  and sha256(_json(proof)) == self.limits.local_preflight_sha256,
                  'native_live_maintenance_preflight')
            return
        if proof.get('schema') in ('native_current_TEST_runtime_v1','native_current_LIVE_runtime_v1'):
            from executor.native_test_rotation import runtime_configuration
            live=record.get('mode')=='LIVE'
            _need(record.get('mode') in ('DRYRUN','LIVE')
                  and record.get('account_gate_scope', {}).get('live_enabled') is live
                  and record.get('account_execution_role') == 'ORIGINAL_STRATEGY'
                  and proof == runtime_configuration(record, plan, self.limits)
                  and sha256(_json(proof)) == self.limits.local_preflight_sha256,
                  'native_current_TEST_configuration_binding')
            return
        now = datetime.now(timezone.utc)
        _need(sha256(_json(proof)) == self.limits.local_preflight_sha256,
              "native_preflight_hash_mismatch")
        _need(proof.get("schema") == "native_freqtrade_preflight_v1"
              and proof.get("run_id") == record["run_id"]
              and proof.get("plan_sha256") == plan["plan_sha256"]
              and proof.get("uid") == self.limits.uid
              and proof.get("network_mode") == plan["network_mode"]
              and 0 <= (now-utc(proof["observed_at"])).total_seconds() <= 1800
              and now < utc(proof["valid_until"]) <= utc(proof["observed_at"]) + timedelta(minutes=30)
              and set(proof.get("proofs", {})) == PROOFS
              and all(type(v) is str and HEX.fullmatch(v) for v in proof["proofs"].values())
              and set(proof.get("network_negatives", {})) == NEGATIVES
              and set(proof["network_negatives"].values()) == {"DENIED"}
              and proof.get("binance_public_https") == "TLS_VERIFIED_PUBLIC_DATA",
              "native_independent_effective_preflight_required")

    def _firewall(self):
        """Read only. First OUTPUT jump must scope the independently tested UID."""
        l = self.limits
        for binary, chain, v6 in (("/usr/sbin/iptables", l.ipv4_chain, False),
                                 ("/usr/sbin/ip6tables", l.ipv6_chain, True)):
            out = self._command([binary, "-w", "3", "-S", "OUTPUT"])
            rules = self._command([binary, "-w", "3", "-S", chain])
            _need(out.returncode == rules.returncode == 0, "native_firewall_read_failed")
            self._firewall_family(chain, v6, out.stdout, rules.stdout)

    def _firewall_family(self, chain, v6, output, rules):
        l = self.limits
        rows = [shlex.split(x) for x in output.decode("ascii").splitlines() if x.strip()]
        expected = ["-A", "OUTPUT", "-m", "owner", "--uid-owner", str(l.uid), "-j", chain]
        _need(len(rows) >= 2 and rows[0][:2] == ["-P", "OUTPUT"] and rows[1] == expected,
              "native_firewall_uid_first_jump_required")
        rows = [shlex.split(x) for x in rules.decode("ascii").splitlines() if x.strip()]
        _need(rows and rows.pop(0) == ["-N", chain], "native_firewall_chain_shape")
        _need(rows and rows[-1] in (["-A", chain, "-j", "REJECT"],
              ["-A", chain, "-j", "REJECT", "--reject-with", "icmp6-port-unreachable"] if v6 else
              ["-A", chain, "-j", "REJECT", "--reject-with", "icmp-port-unreachable"]),
              "native_firewall_final_reject_required")
        allowed = set()
        for row in rows[:-1]:
            _need(not v6 and len(row) == 12 and row[:3] == ["-A", chain, "-d"]
                  and row[4:] == ["-p", "tcp", "-m", "tcp", "--dport", "443", "-j", "ACCEPT"],
                  "native_firewall_narrow_https_rule_required")
            ip = ipaddress.ip_network(row[3], strict=True)
            _need(ip.prefixlen == 32 and str(ip.network_address) in l.allowed_binance_ips,
                  "native_firewall_unlisted_ip")
            allowed.add(str(ip.network_address))
        _need(allowed == (set() if v6 else set(l.allowed_binance_ips)), "native_firewall_ip_set_mismatch")

    def _quota(self, state):
        fs = os.statvfs(state)
        _need(os.path.ismount(state) and fs.f_blocks*fs.f_frsize <= self.limits.state_bytes,
              "native_persistent_state_hard_bound_required")
        rows = Path("/proc/self/mountinfo").read_text().splitlines()
        kinds = [r.split(" - ", 1)[1].split()[0] for r in rows
                 if r.split(" - ", 1)[0].split()[4] == str(state)]
        _need(kinds == ["ext4"] or kinds == ["xfs"], "native_persistent_ext4_xfs_required")

    def _inspect(self, unit):
        names = ("LoadState", "ActiveState", "SubState", "MainPID", "ControlPID", "ControlGroup", "User", "Group",
                 "MemoryMax", "MemoryLimit", "MemorySwapMax", "TasksMax", "CPUQuotaPerSecUSec", "Restart", "NoNewPrivileges")
        result = self._command(["/usr/bin/systemctl", "show", unit,
                               "--property="+",".join(names), "--no-pager"])
        if result.returncode:
            raise ContractError("native_unit_inspect_failed")
        row = dict(line.split("=", 1) for line in result.stdout.decode("ascii").splitlines() if "=" in line)
        return None if row.get("LoadState") == "not-found" else row

    def _cgroup(self, pid, expected):
        """Actual kernel files, never systemd's accepted property values alone."""
        l = self.limits
        groups = {}
        for row in Path(f"/proc/{pid}/cgroup").read_text().splitlines():
            _, controllers, path = row.split(":", 2)
            if controllers != "" and not {"memory", "cpu", "pids"} & set(controllers.split(",")):
                continue
            _need(path == expected and ".." not in Path(path).parts, "native_cgroup_membership")
            for controller in controllers.split(","):
                groups[controller] = path
        def number(p): return int(Path(p).read_text().strip())
        if "" in groups:
            p = Path("/sys/fs/cgroup") / groups[""].lstrip("/")
            quota, period = (p/"cpu.max").read_text().split()
            _need(number(p/"memory.max") <= l.memory_bytes and number(p/"memory.swap.max") == 0
                  and number(p/"pids.max") <= l.pids and int(quota)*1000 <= int(period)*l.cpu_millis,
                  "native_kernel_cgroup_limits_not_effective")
        else:
            _need({"memory", "cpu", "pids"} <= groups.keys(), "native_kernel_controllers_missing")
            mem = Path("/sys/fs/cgroup/memory") / groups["memory"].lstrip("/")
            cpu = Path("/sys/fs/cgroup/cpu") / groups["cpu"].lstrip("/")
            pids = Path("/sys/fs/cgroup/pids") / groups["pids"].lstrip("/")
            cap = number(mem/"memory.limit_in_bytes")
            swap_total = next(int(r.split()[1])*1024 for r in Path("/proc/meminfo").read_text().splitlines()
                              if r.startswith("SwapTotal:"))
            no_swap = swap_total == 0 or ((mem/"memory.memsw.limit_in_bytes").is_file()
                       and number(mem/"memory.memsw.limit_in_bytes") <= cap)
            quota, period = number(cpu/"cpu.cfs_quota_us"), number(cpu/"cpu.cfs_period_us")
            _need(0 < cap <= l.memory_bytes and no_swap and number(pids/"pids.max") <= l.pids
                  and quota > 0 and quota*1000 <= period*l.cpu_millis,
                  "native_legacy_limits_or_no_swap_not_effective")

    def _verify_unit(self, row, plan):
        l = self.limits
        declared_memory = [int(row[k]) for k in ("MemoryMax", "MemoryLimit")
                           if row and str(row.get(k, "")).isdigit()]
        _need(row and declared_memory and min(declared_memory) <= l.memory_bytes
              and row.get("User") == "0" and row.get("Group") == "0"
              and row.get("Restart") == "no" and row.get("NoNewPrivileges") == "yes"
              and row.get("MemorySwapMax") == "0"
              and int(row["TasksMax"]) <= l.pids, "native_unit_controls_mismatch")
        _need(row.get("ActiveState") == "active" and row.get("SubState") == "running"
              and int(row.get("MainPID", "0")) > 0, "native_unit_not_running")
        pid = int(row["MainPID"])
        host_status = Path(f"/proc/{pid}/status").read_text()
        status_fields = dict(line.split(":", 1) for line in host_status.splitlines() if ":" in line)
        _need([int(x) for x in status_fields["Uid"].split()] == [l.uid]*4
              and int(status_fields["CapEff"].strip(), 16) == 0
              and int(status_fields["CapPrm"].strip(), 16) == 0
              and status_fields["NoNewPrivs"].strip() == "1",
              "native_host_uid_drop_not_proved")
        command = Path(f"/proc/{pid}/cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        _need(command == [x.encode() for x in plan["bwrap_argv"]], "native_running_command_mismatch")
        expected = "/system.slice/"+plan["unit"]
        _need(row.get("ControlGroup") == expected, "native_unit_cgroup_mismatch")
        self._cgroup(pid, expected)
        _single_uid_writer(l.uid, expected)
        self._firewall()
        return {"unit": plan["unit"], "main_pid": pid, "state": "STARTED_NOT_DRYRUN_ACCEPTED",
                "plan_sha256": plan["plan_sha256"], "live": plan.get('mode','DRYRUN')=='LIVE'}

    def start_or_resume(self, record, *, local_preflight):
        from executor.account_native_root import ordinary_test_record
        record = self.consumer._authoritative(record)
        plan = self.plan(record)
        self._preflight(record, plan, local_preflight)
        # Current LIVE restores a missing boot policy only after the quiet
        # check and slot reservation in _start_current_test, before launch.
        if record['mode']!='LIVE' or not ordinary_test_record(record):
            self._firewall()
        base = self.consumer.directory / record["package_sha256"]
        if record['mode'] == 'LIVE' and 'daily_config_sha256' in record:
            from executor.daily_native_ctl import publish
            config = json.loads(_read(base/'input/daily_config.json'))
            _need(sha256(canonical(config)) == record['daily_config_sha256'], 'native_daily_config_changed')
            command = base/'control/daily_enable.json'
            if not os.path.lexists(command):
                publish(config, command, enabled=True,
                        owner_confirm=True, now=datetime.now(timezone.utc))
        self._quota(base/"state")
        total, available = _host_memory()
        _need(available-self.limits.memory_bytes >= total//4, "native_host_memory_reserve_below_25_percent")
        from executor import freqtrade_supervisor as reviewed
        collector = Path(reviewed.__file__)
        _need(self.limits.collector_source_sha256 != UNBOUNDED_COLLECTOR_V2
              and sha256(_read(collector)) == self.limits.collector_source_sha256,
              "native_reviewed_collector_pin_mismatch")
        if self.maintenance is not None:
            return self._start_live_maintenance(record, plan, local_preflight)
        if self.net_worker is not None:
            self._net_worker_artifacts(record)
            return self._start_current_test(record,plan,local_preflight)
        bootstrap_path = collector.with_name("freqtrade_bootstrap.py")
        release = Path(self.limits.release_root)
        selected_bootstrap = release/"executor/freqtrade_bootstrap.py"
        split_release = (local_preflight.get('schema') in ('native_current_TEST_runtime_v1', 'native_current_LIVE_runtime_v1')
                         and selected_bootstrap != bootstrap_path)
        # The existing start plan pins the child release independently of the parent.
        bootstrap = _read(selected_bootstrap if split_release else bootstrap_path, maximum=NATIVE_BOOTSTRAP_BYTES)
        if split_release:
            manifest = json.loads(_read(release/"SOURCE_MANIFEST.json"))
            files = manifest.get('files', manifest.get('file_sha256'))
            _need(type(files) is dict, "native_selected_bootstrap_manifest_mismatch")
            digest = sha256(bootstrap)
            pin = files.get('executor/freqtrade_bootstrap.py')
            _need(pin in (digest, {'sha256': digest, 'bytes': len(bootstrap)}),
                  "native_selected_bootstrap_manifest_mismatch")
            _need(sha256(_read(selected_bootstrap.with_name(collector.name))) == self.limits.collector_source_sha256,
                  "native_reviewed_collector_pin_mismatch")
        target = base/"input/qf_runtime_bootstrap.py"
        if split_release or target.exists():
            _need(target.exists() and not target.is_symlink(), "native_trusted_bootstrap_changed")
            prepared = _read(target, maximum=NATIVE_BOOTSTRAP_BYTES) if split_release else target.read_bytes()
            legacy = (not split_release and record.get('freqtrade_version_required', '2026.9') == '2026.9'
                      and sha256(prepared) == '726c608661f6eb4e46cb8b71bc1dc171649f73d710c8404e3c84efed6fd0b51a')
            _need(prepared == bootstrap or legacy, "native_trusted_bootstrap_changed")
            if stat.S_IMODE(target.stat().st_mode) != 0o444: target.chmod(0o444)
        else:
            _write(target, bootstrap)
        (base/"state/tmp").mkdir(mode=0o700, exist_ok=True)
        _need((base/"state/tmp").resolve() == base/"state/tmp", "native_state_tmp_symlink")
        fd = os.open(base/"state/tmp", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchown(fd, self.limits.uid, self.limits.uid)
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
        from executor.account_native_client import hub_engine_for
        if hub_engine_for(record.get('freqtrade_version_required')) is not None:
            if ordinary_test_record(record):
                return self._start_current_test(record, plan, local_preflight)
            return self._start_upgrade_fixed(record,plan,local_preflight)
        with open(self.consumer.directory/"single_bot.lock", "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with self.consumer.connect() as c:
                from executor.keyless_test_incident_v1 import load_optional
                incident = load_optional(self.consumer, record)
                if incident is None:
                    from executor.account_native_root import _isolated_reference, _isolated_history_guard
                    history = _isolated_reference(self.consumer, record)
                    if history is not None:
                        # The original lock spans proof, launch, and status CAS.
                        # This read-only history reference never reconciles money.
                        c.execute('BEGIN IMMEDIATE')
                        _isolated_history_guard(self.consumer, record, c, history,
                                                stage='native_slot', uid=self.limits.uid)
                        self._preflight(record, plan, local_preflight)
                        attempt = base/'control/native_isolated_start_attempt.json'
                        attempt_raw = _json({'schema_version':1,'kind':'ISOLATED_NATIVE_START_ATTEMPT',
                            'run_id':record['run_id'],'package_sha256':record['package_sha256'],
                            'plan_sha256':plan['plan_sha256'],
                            'preflight_sha256':sha256(_json(local_preflight))})
                        row = self._inspect(plan['unit'])
                        if row is None:
                            _need(not os.path.lexists(attempt), 'isolated_start_attempt_status_only')
                            # Durable fact, not new authority: unknown sends are
                            # queried across restart and never sent a second time.
                            _write(attempt, attempt_raw, mode=0o600)
                            directory_fd=os.open(base/'control',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                            try:os.fsync(directory_fd)
                            finally:os.close(directory_fd)
                            _isolated_history_guard(self.consumer, record, c, history,
                                                    stage='native_slot', uid=self.limits.uid)
                            self._preflight(record, plan, local_preflight)
                            started = self._command(plan['argv'])
                            _need(started.returncode == 0, 'native_start_failed')
                            row = self._inspect(plan['unit'])
                        elif row.get('ActiveState') != 'active':
                            raise ContractError('native_inactive_unit_requires_local_reconcile')
                        else:
                            _need(_read(attempt)==attempt_raw, 'isolated_same_start_attempt_required')
                        result = self._verify_unit(row, plan)
                        _isolated_history_guard(self.consumer, record, c, history,
                                                stage='after_start', uid=self.limits.uid)
                        changed = c.execute("UPDATE runs SET status='STARTING' WHERE digest=? AND status IN ('PREPARED','STARTING','RUNNING')",
                                            (record['package_sha256'],)).rowcount
                        _need(changed == 1, 'isolated_exact_starting_CAS')
                        _isolated_history_guard(self.consumer, record, c, history,
                                                stage='after_start', uid=self.limits.uid)
                        return result
                    other = c.execute("SELECT run_id FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>?",
                                      (record["run_id"],)).fetchone()
                    _need(other is None, "single_bot_slot_occupied")
                else:
                    others = c.execute("SELECT run_id FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>? LIMIT 3",
                                       (record["run_id"],)).fetchall()
                    incident.native_slot(c, record, others)
            row = self._inspect(plan["unit"])
            if row is None:
                result = self._command(plan["argv"])
                _need(result.returncode == 0, "native_start_failed")
                row = self._inspect(plan["unit"])
            elif row.get("ActiveState") != "active":
                # Never restart an unknown old transient command. Main must
                # reconcile failed units explicitly instead of blindly adopting.
                raise ContractError("native_inactive_unit_requires_local_reconcile")
            result = self._verify_unit(row, plan)
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='STARTING' WHERE digest=?", (record["package_sha256"],))
            return result

    def _existing_live_management(self, record, row, local_preflight):
        """A failed, quiet original writer may resume its proven remaining duty.

        Clean inactive/missing units have no stop provenance: keep them paused.
        A missing/unbound ledger is UNKNOWN, never evidence of an empty account.
        No venue operation, new permission or order identity is produced here.
        """
        from executor.account_native_client import HUB_LIVE_ENGINE_VERSIONS
        version = record.get('freqtrade_version_required')
        if (record.get('mode') != 'LIVE' or record.get('account_execution_role') != 'ORIGINAL_STRATEGY'
                or version not in HUB_LIVE_ENGINE_VERSIONS
                or local_preflight.get('schema') != 'native_current_LIVE_runtime_v1'
                or row is None or row.get('LoadState') != 'loaded' or row.get('ActiveState') != 'failed'):
            return False
        from executor.account_native_root import ordinary_slot, connect_ro
        from executor.account_native_client import read_fixed
        from executor.native_recovery_v1 import _quiet
        record = self.consumer._authoritative(record)
        base = self.consumer.directory/record['package_sha256']
        if not os.path.lexists(base/'state/loaded_runtime.json'):
            return False  # Preserve the separate never-loaded candidate path.
        cfg = _configuration()
        _need(cfg['selected_package_sha256'] == record['package_sha256']
              and cfg['preflight'] == local_preflight and NativeLimits(**cfg['limits']) == self.limits,
              'native_management_current_selection_changed')
        scope = record['account_gate_scope']
        switch = read_fixed(scope['live_switch_file'], 0)
        _need(switch.get('manage_existing') is True and switch.get('source_commit') == scope['source_commit']
              and all(switch.get(k) == record[k] for k in ('run_id', 'package_sha256')),
              'native_management_not_armed')
        _quiet(self, record)
        with self.consumer.connect() as c:
            c.execute('BEGIN')
            ordinary_slot(self.consumer, record, c)
        loaded = json.loads(_read(base/'state/loaded_runtime.json', owner=self.limits.uid))
        _need(all(loaded.get(k) == record[k] for k in ('run_id', 'package_sha256', 'strategy_class',
                  'strategy_sha256', 'params_sha256', 'account_gate_config_sha256', 'daily_support_sha256',
                  'account_execution_role', 'execution_profile_sha256'))
              and loaded.get('account_gate_source_commit') == scope['source_commit']
              and loaded.get('freqtrade_version') == version and loaded.get('dry_run') is False
              and loaded.get('exchange_credentials_present') is True, 'native_management_loaded_identity')
        with closing(connect_ro(base/'state/trades.live.sqlite', self.limits.uid)):
            snapshot = collect_native(base/'state', record)
        duties = {t['id'] for t in snapshot['trades'] if t['is_open'] and
                  (any(o['ft_trade_id'] == t['id'] and o['ft_is_open'] for o in snapshot['orders'])
                   or Decimal(snapshot['filled_positions'][str(t['id'])]['amount']) > 0)}
        if not duties:
            return False
        _need(all(e['kind'] in ('ENTRY', 'EXIT') and e['signal_at'] != 'UNKNOWN'
                  for e in snapshot['events'] if e['trade_id'] in duties), 'native_management_order_identity')
        return True

    def _start_current_test(self, record, plan, local_preflight):
        """One current TEST/LIVE package; preserve the account and old runs."""
        from executor.account_native_root import ordinary_slot
        from executor.native_recovery_v1 import _quiet
        import time
        base = self.consumer.directory / record['package_sha256']
        with open(self.consumer.directory / 'single_bot.lock', 'a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            if record['mode'] == 'LIVE' and CONFIG.exists():
                _need(_configuration()['preflight'].get('schema') not in LIVE_GENERATION_SCHEMAS,
                      'native_live_maintenance_predecessor_fenced')
            self._preflight(record, plan, local_preflight)
            attempt = (base/'control/native_current_start_attempt.json' if self.net_worker is None
                       else self._net_worker_directory(record)/'start.json')
            raw = _json({'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE',
                         'run_id': record['run_id'], 'package_sha256': record['package_sha256'],
                         'plan_sha256': plan['plan_sha256'],
                         'preflight_sha256': sha256(_json(local_preflight))})
            row = self._inspect(plan['unit'])
            if row is None:
                _need(record['mode']=='LIVE' or not os.path.lexists(attempt), 'native_current_start_unknown_inspect_only')
                _need(not os.path.lexists(base/'control/native_engine_upgrade_start_attempt.json'),
                      'native_current_old_start_requires_same_run_recovery')
                _quiet(self, record)
                with self.consumer.connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    ordinary_slot(self.consumer, record, c)
                    if attempt.exists():
                        _need(record['mode']=='LIVE' and _read(attempt)==raw,'native_live_same_start_binding')
                    else:
                        _write(attempt, raw, mode=0o600)
                    fd = os.open(attempt.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try: os.fsync(fd)
                    finally: os.close(fd)
                    statuses="('PREPARED','STARTING','RUNNING','UNVERIFIED')"if record['mode']=='LIVE'else"('PREPARED')"
                    changed = c.execute("UPDATE runs SET status='STARTING' WHERE digest=? AND status IN "+statuses,
                                        (record['package_sha256'],)).rowcount
                    _need(changed == 1, 'native_current_start_reservation_CAS')
                if record['mode']=='LIVE':
                    self._live_firewall_for_quiet_start(base)
                started = self._command(plan['argv'])
                _need(started.returncode == 0, 'native_current_start_unknown_inspect_only')
            elif record['mode']=='LIVE' and row.get('ActiveState')!='active':
                fault = base/'control/native_supervisor_fault.json'
                if fault.exists() and json.loads(_read(fault)).get('existing_management_restart') is True:
                    # Recheck the exception under the original single-writer
                    # flock, immediately before the original start operation.
                    _need(self._existing_live_management(record, row, local_preflight),
                          'native_management_duty_changed')
                _need(_read(attempt)==raw,'native_live_same_start_binding')
                _quiet(self,record)
                self._firewall()
                # Existing Owner-armed unit and persistent order journal only.
                # Starting the same process never authorizes a second order.
                self._command(['/usr/bin/systemctl','reset-failed',plan['unit']])
                started=self._command(['/usr/bin/systemctl','start',plan['unit']])
                _need(started.returncode==0,'native_live_restart_unknown_inspect')
            else:
                _need(row.get('ActiveState') == 'active' and _read(attempt) == raw,
                      'native_current_existing_unit_or_attempt_changed')
            result = self._wait_for_verified_unit(plan)
            with self.consumer.connect() as c:
                c.execute('BEGIN')
                ordinary_slot(self.consumer, record, c)
            return result

    def _live_firewall_for_quiet_start(self, base):
        try:
            self._firewall()
        except ContractError:
            from executor.native_recovery_v1 import UUID, market_firewall, restore_firewall, restore_market_firewall
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
            _need(UUID.fullmatch(boot), 'native_live_firewall_boot_identity')
            history = base/'control/native_boot_recovery'
            history.mkdir(mode=0o700, exist_ok=True)
            _physical(history, directory=True)
            work = history/('live-firewall-'+boot)
            if market_firewall(self.limits):
                work.mkdir(mode=0o700, exist_ok=True)
                _physical(work, directory=True)
                restore_market_firewall(self, work)
            else:
                _need(not os.path.lexists(work), 'native_live_firewall_recovery_unknown_inspect')
                work.mkdir(mode=0o700)
                restore_firewall(self, work)

    def _wait_for_verified_unit(self, plan):
        deadline = time.monotonic() + 10
        while True:
            try:
                return self._verify_unit(self._inspect(plan['unit']), plan)
            except (ContractError, ProcessLookupError, FileNotFoundError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.25)

    def _maintenance_start_identity(self, record, plan):
        return {'schema':self.maintenance_schema, 'run_id':record['run_id'],
                'package_sha256':record['package_sha256'], 'plan_sha256':plan['plan_sha256'],
                'generation_sha256':self.maintenance}

    def _maintenance_reservation(self, record, plan):
        base = self.consumer.directory / record['package_sha256']
        path = base / 'control' / ('live-maintenance-' + self.maintenance) / 'start.json'
        value = json.loads(_read(path))
        started = value.pop('reserved_at')
        _need(value == self._maintenance_start_identity(record, plan)
              and utc(started) <= datetime.now(timezone.utc),
              'native_live_maintenance_reservation_identity')
        return started

    def _maintenance_owner(self, record, switch):
        """The original switch authorizes existing management; the mounted switch controls entries."""
        phase = switch.get('phase')
        enabled = switch.get('enabled')
        _need(switch.get('schema_version') == 1 and switch.get('manage_existing') is True
              and ((phase == 'ON' and enabled is True) or (phase == 'OFF_MANAGING' and enabled is False))
              and switch.get('source_commit') == record['account_gate_scope']['source_commit']
              and all(switch.get(key) == record[key] for key in ('run_id', 'package_sha256')),
              'native_live_maintenance_owner_switch')

    def _retain_retirement_observation(self, record, plan, loaded):
        from executor.native_recovery_v1 import save

        path = self.consumer.directory / record['package_sha256'] / 'control'
        path = path / ('live-maintenance-' + self.maintenance) / 'verified_loaded.json'
        if not os.path.lexists(path):
            save(path, {'identity':self._maintenance_start_identity(record, plan),
                        'reserved_at':self._maintenance_reservation(record, plan),
                        'process_start_ticks':loaded['process_start_ticks']})

    def _resume_live_retirement(self, record, plan, base, attempt):
        from executor.account_native_root import ordinary_slot
        from executor.native_recovery_v1 import UUID, _quiet, _retire_dead_definition, save

        verified = json.loads(_read(attempt.with_name('verified_loaded.json')))
        identity = self._maintenance_start_identity(record, plan)
        _need(verified.keys() == {'identity', 'reserved_at', 'process_start_ticks'}
              and verified['identity'] == identity
              and verified['reserved_at'] == self._maintenance_reservation(record, plan)
              and type(verified['process_start_ticks']) is int and verified['process_start_ticks'] > 0,
              'native_live_retirement_previous_load_required')
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        _need(UUID.fullmatch(boot), 'native_live_retirement_boot_identity')
        work = attempt.with_name('resume-'+boot)
        _need(not os.path.lexists(work), 'native_live_retirement_resume_inspect_only')
        _quiet(self, record)
        with self.consumer.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            ordinary_slot(self.consumer, record, c)
        work.mkdir(mode=0o700)
        save(work/'intent.json', dict(identity, boot_id=boot))
        _retire_dead_definition(self, record, work)
        self._live_firewall_for_quiet_start(base)
        _quiet(self, record)
        started = self._command(plan['argv'])
        _need(started.returncode == 0, 'native_live_retirement_resume_unknown')
        result = self._wait_for_verified_unit(plan)
        save(work/'result.json', {'runtime_verified':True})
        return result

    def _start_live_maintenance(self, record, plan, proof):
        from executor.account_native_client import read_fixed
        from executor.account_native_root import ordinary_slot
        from executor.native_recovery_v1 import _quiet
        base = self.consumer.directory / record['package_sha256']
        attempt = base / 'control' / ('live-maintenance-' + self.maintenance) / 'start.json'
        with open(self.consumer.directory / 'single_bot.lock', 'a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            configured = _configuration()
            _need(configured['selected_package_sha256'] == record['package_sha256']
                  and configured['preflight'] == proof and NativeLimits(**configured['limits']) == self.limits,
                  'native_live_maintenance_selection_changed')
            _need(plan == self.plan(record), 'native_live_maintenance_plan_changed')
            self._preflight(record, plan, proof)
            _maintenance_previous_runtime(self.consumer, configured, self.maintenance)
            switch = read_fixed(record['account_gate_scope']['live_switch_file'], 0)
            self._maintenance_owner(record, switch)
            row = self._inspect(plan['unit'])
            if ((row is None or row.get('ActiveState') in ('failed', 'inactive'))
                    and self.maintenance_schema == LIVE_RETIREMENT_RUNTIME_SCHEMA
                    and os.path.lexists(attempt.with_name('verified_loaded.json'))):
                return self._resume_live_retirement(record, plan, base, attempt)
            if row is None:
                _need(not os.path.lexists(attempt), 'native_live_maintenance_start_unknown')
                _quiet(self, record)
                with self.consumer.connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    ordinary_slot(self.consumer, record, c)
                self._firewall()
                _atomic(attempt, dict(self._maintenance_start_identity(record, plan),
                                     reserved_at=datetime.now(timezone.utc).isoformat().replace('+00:00','Z')))
                started = self._command(plan['argv'])
                _need(started.returncode == 0, 'native_live_maintenance_start_unknown')
            else:
                _need(row.get('ActiveState') == 'active', 'native_live_maintenance_previous_unit_inspect')
                self._maintenance_reservation(record, plan)
            return self._wait_for_verified_unit(plan)

    def _start_upgrade_fixed(self,record,plan,local_preflight):
        """New engine only: flock spans the send; no SQL tx spans systemd."""
        from executor.account_native_root import _isolated_reference,_isolated_history_guard,_isolated_stream_root
        base=self.consumer.directory/record['package_sha256']
        with open(self.consumer.directory/'single_bot.lock','a')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            history=_isolated_reference(self.consumer,record)
            _need(history is not None and history['schema_version']==3,'engine_upgrade_reference3_required')
            with self.consumer.connect()as c:
                c.execute('BEGIN')
                _isolated_history_guard(self.consumer,record,c,history,stage='native_slot',uid=self.limits.uid)
            self._preflight(record,plan,local_preflight)
            attempt=base/'control/native_engine_upgrade_start_attempt.json'
            raw=_json({'schema_version':1,'reason':'ENGINE_UPGRADE','run_id':record['run_id'],
              'package_sha256':record['package_sha256'],'plan_sha256':plan['plan_sha256'],
              'preflight_sha256':sha256(_json(local_preflight))})
            row=self._inspect(plan['unit'])
            if row is None:
                _need(not os.path.lexists(attempt),'engine_upgrade_start_unknown_inspect_only')
                _write(attempt,raw,mode=0o600)
                fd=os.open(attempt.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(fd)
                finally:os.close(fd)
                result=self._command(plan['argv'])
                _need(result.returncode==0,'engine_upgrade_start_unknown_inspect_only')
                row=self._inspect(plan['unit'])
            else:
                _need(row.get('ActiveState')=='active'and _read(attempt)==raw,
                      'engine_upgrade_existing_unit_or_attempt_changed')
            result=self._verify_unit(row,plan)
            with self.consumer.connect()as c:
                c.execute('BEGIN')
                _isolated_history_guard(self.consumer,record,c,history,stage='after_start',uid=self.limits.uid)
            with self.consumer.connect()as c:
                c.execute('BEGIN IMMEDIATE')
                _isolated_stream_root(c,record,history)
                changed=c.execute("UPDATE runs SET status='STARTING' WHERE digest=? AND status IN ('PREPARED','STARTING','RUNNING')",
                                  (record['package_sha256'],)).rowcount
                _need(changed==1,'engine_upgrade_starting_CAS_changed')
            return result

    def _slow_round_rule_pin(self, record, prior, now):
        """Whether a slow-round UNVERIFIED gate may keep the prior rule pin and exit scope (#1167).

        Only the same generation's pin from a gate written in the last 20 s, whose scope the
        Root computed (live_rule_scope_observed_at, else a PASS gate's own time) no more than
        105 s ago, whose revision file matches it byte for byte, and only while no rule of that
        revision expires from 120 s before to 60 s after now. Then the
        exit-only scope cannot gain a package while the worker reads it; it can only shrink
        (a carried exit lapses or targets change), and the Root re-publishes the scope and
        filters decision members by it when it consumes the decision. The kept scope must
        pass the worker's own test: sorted, unique, and every package already expired.
        Returns the scope time to carry, or None so the pin is withdrawn as before.
        """
        try:
            pin = prior.get('live_rule_revision_sha256') if type(prior) is dict else None
            if (type(pin) is not str or not HEX.fullmatch(pin)
                    or prior.get('run_id') != record['run_id']
                    or prior.get('package_sha256') != record['package_sha256']
                    or not now-timedelta(seconds=20) <= utc(prior['observed_at']) <= now):
                return None
            # When the Root last computed this scope: a PASS gate's own time, else carried. The
            # worker may use it only within 120 s of that computation and this gate lives 15 s,
            # so a scope older than 105 s is withdrawn here rather than shortening the gate.
            scope_at = prior['observed_at'] if prior.get('reconciliation') == 'PASS' else prior['live_rule_scope_observed_at']
            if not now-timedelta(seconds=105) <= utc(scope_at) <= now:
                return None
            raw = _read(self.consumer.directory/record['package_sha256']/'control'/'rule-revisions'/(pin+'.json'),
                        maximum=4_000_000)
            if sha256(raw) != pin:
                return None
            body = json.loads(raw)
            rules = body.get('rules')
            if (body.get('writer_run_id') != record['run_id']
                    or body.get('writer_package_sha256') != record['package_sha256'] or not isinstance(rules, list)):
                return None
            if any(now-timedelta(seconds=120) <= utc(rule['expires_at']) <= now+timedelta(seconds=60) for rule in rules):
                return None
            expired = {rule['package_sha256'] for rule in rules
                       if utc(rule['source_at']) < utc(rule['expires_at']) <= now}
            scope = prior.get('live_rule_exit_only_packages', [])
            if (type(scope) is list and all(type(package) is str for package in scope)
                    and scope == sorted(set(scope)) and set(scope) <= expired):
                return scope_at
            return None
        except (ContractError, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None

    def check_loaded_process(self, record, loaded, *, max_age_seconds=HEARTBEAT_MAX_AGE_SECONDS, measured=None):
        """Check the worker heartbeat, image and live process without publishing a gate.

        The heartbeat age is taken once, after reading the heartbeat file; `measured`, when
        given, receives that same age so a caller can classify it without a second clock read.
        """
        base = self.consumer.directory/record["package_sha256"]
        heartbeat = json.loads(_read(base/"state/guardian_heartbeat.json", owner=self.limits.uid))

        def heartbeat_age():
            age = (datetime.now(timezone.utc)-utc(heartbeat["at"])).total_seconds()
            if measured is not None:
                measured['age'] = age
            return age
        profile = (self.limits.execution_profile if self.maintenance is not None
                   else record.get('execution_profile'))
        runtime_version = profile['engine']['freqtrade_version'] if self.maintenance is not None else record.get(
            'freqtrade_version_required','2026.9')
        _need(all(loaded.get(k) == record[k] for k in ("run_id", "package_sha256", "strategy_class",
              "strategy_sha256", "params_sha256")) and loaded.get("freqtrade_version") == runtime_version
              and loaded.get("live_maintenance_sha256") == self.maintenance
              and loaded.get('live_net_worker_sha256') == self.net_worker
              and loaded.get("dry_run") is (record['mode']=='DRYRUN') and loaded.get("exchange_credentials_present") is (record['mode']=='LIVE')
              and heartbeat.get("run_id") == record["run_id"]
              and type(heartbeat.get("pid")) is int and heartbeat["pid"] == loaded.get("pid")
              and 0 <= heartbeat_age() <= max_age_seconds,
              "native_loaded_or_heartbeat_not_fresh_bound")
        # The untrusted inner PID must map to a currently live host process
        # in this exact unit, with the prepared venv/bootstrap command.
        expected = "/system.slice/qf-native-"+record["run_id"]+".service"
        pids = Path("/sys/fs/cgroup/pids"+expected+"/cgroup.procs").read_text().split()
        _need(0 < len(pids) <= self.limits.pids, "native_live_pid_set_bound")
        alive = False
        for pid in pids:
            _need(pid.isdigit(), "native_kernel_pid_shape")
            try:
                status = dict(line.split(":", 1) for line in Path("/proc/"+pid+"/status").read_text().splitlines() if ":" in line)
                cmd = Path("/proc/"+pid+"/cmdline").read_bytes().rstrip(b"\0").split(b"\0")
                matches = (cmd == [self.limits.python_entry.encode(), b"-B", b"/input/qf_runtime_bootstrap.py"]
                          and int(status["NSpid"].split()[-1]) == heartbeat["pid"]
                          and _same_birth(loaded, heartbeat, Path("/proc/"+pid+"/stat").read_text())
                          and [int(x) for x in status["Uid"].split()] == [self.limits.uid]*4
                          and int(status["CapEff"].strip(), 16) == 0
                          and status["NoNewPrivs"].strip() == "1"
                          and os.readlink("/proc/"+pid+"/ns/pid") != os.readlink("/proc/1/ns/pid"))
                if matches and profile is not None:
                    _check_process_engine(pid,profile)
                    engine=profile['engine']
                    profile_pin = (sha256(canonical(profile)) if self.maintenance is not None
                                   else record['execution_profile_sha256'])
                    _need(loaded.get('execution_profile_sha256')==profile_pin
                          and loaded.get('engine_image')==engine['image'] and loaded.get('engine_platform')==engine['platform']
                          and loaded.get('python_entry_sha256')==engine['python_entry_sha256']
                          and loaded.get('sdk_sha256')==engine['sdk_sha256'],'native_actual_loaded_engine_not_bound')
                alive |= matches
            except (OSError, KeyError, ValueError):
                continue
        _need(alive, "native_actual_bootstrap_process_not_alive")
        return heartbeat

    def observe_once(self, record, *, quote_source=public_quotes, collector=collect_native,
                     controller=risk_control):
        """No unbounded JSON read; a fresh file alone cannot sign RUNNING."""
        from executor.account_native_client import net_activation_enabled

        self._warm_health_pending=None
        record = self.consumer._authoritative(record)
        base = self.consumer.directory/record["package_sha256"]
        gate, snapshot = base/"control/entry_gate.json", None
        account_read_error = None
        batch_books = []
        cost_optional, cost_samples, snapshot_at, cost_buffer_bad = None, [], None, False
        def remember_cost_response(*row):
            nonlocal cost_buffer_bad
            if (len(row) != 4 or type(row[1]) is not bytes or not 0 < len(row[1]) <= 50000
                    or len(cost_samples) >= COST_OBSERVATION_MAX_QUOTES):
                cost_buffer_bad = True  # Entire optional batch waits; never truncate an ACKed source.
                return
            cost_samples.append(row)
        prior = json.loads(_read(gate)) if gate.exists() else None
        stage = "runtime_inspect"
        slow_round = False
        try:
            row = self._inspect("qf-native-"+record["run_id"]+".service")
            runtime_plan = self.plan(record)
            self._verify_unit(row, runtime_plan)
            stage = "loaded_receipt_read"
            loaded = json.loads(_read(base/"state/loaded_runtime.json", owner=self.limits.uid))
            if 'account_gate_scope' in record:
                _need(loaded.get('account_gate_config_sha256')==record['account_gate_config_sha256']
                      and loaded.get('account_gate_source_commit')==record['account_gate_scope']['source_commit']
                      and loaded.get('daily_support_sha256')==record['daily_support_sha256'],
                      'native_loaded_account_support_not_bound')
                if 'account_execution_role' in record:
                    _need(loaded.get('account_execution_role')==record['account_execution_role'],
                          'native_loaded_account_entry_role_not_bound')
                if record.get('execution_commission_read') is not None:
                    _need(loaded.get('runtime_current_commission_v1') is True,
                          'native_loaded_current_commission_reader_missing')
            stage = "heartbeat_receipt_read"
            # The identity check measures the age once, after reading the file, exactly as
            # before; that one age decides: 0-30 s passes, (30, 90] s is a slow round.
            measured = {}
            self.check_loaded_process(record, loaded, max_age_seconds=HEARTBEAT_ROUND_MAX_AGE_SECONDS,
                                      measured=measured)
            if 'age' in measured:
                age = measured['age']
                slow_round = HEARTBEAT_MAX_AGE_SECONDS < age <= HEARTBEAT_ROUND_MAX_AGE_SECONDS
                _need(0 <= age <= HEARTBEAT_MAX_AGE_SECONDS, "native_loaded_or_heartbeat_not_fresh_bound")
            stage = "native_sqlite_read"
            snapshot = collector(base/"state", record)
            snapshot_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            stage = "risk_control"
            # This sink only buffers the very same bounded raw HTTP response.
            # Cost filesystem I/O is deferred until AFTER the old gate is saved.
            if quote_source is not public_quotes:
                quotes = quote_source(record["pairs"])
            elif record["mode"] == "LIVE" and len(record["pairs"]) > COST_OBSERVATION_MAX_QUOTES:
                quotes = _live_market_batch(record["pairs"], observation_sink=batch_books.append)
                # The optional observer accepts at most three individual
                # response bodies and never retained these larger scopes.
                cost_buffer_bad = True
            else:
                quotes = public_quotes(record["pairs"], observation_sink=remember_cost_response)
            account_adapter=None
            if (record.get('mode')=='DRYRUN' and record.get('params_mode')=='OFFICIAL_SIDECAR'
                    and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
                    and not record.get('daily_execution_role') and 'account_gate_scope' in record
                    and utc(record['expires_at'])<=datetime.now(timezone.utc)):
                from executor.account_native_root import NativeAccountRoot
                account_adapter=NativeAccountRoot(self.consumer,record,worker_uid=self.limits.uid)
                value=account_adapter.expired_writer_control(controller,snapshot,quotes,prior)
            else:
                value=controller(snapshot,quotes,record,prior)
            for event in snapshot["events"]:
                at = datetime.fromisoformat(event["order_at"])
                at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)
                self.consumer.bind_order(record, pair=event["pair"], order_id=event["order_id"],
                    trade_id=event["trade_id"], status=event["status"], signal_at=event["signal_at"],
                    order_at=at.isoformat().replace("+00:00", "Z"), snapshot_sha256=event["snapshot_sha256"])
            fs = os.statvfs(base/"state")
            total, available = _host_memory()
            if fs.f_bavail*fs.f_frsize < max(8000000, self.limits.state_bytes//4) or available < total//4:
                value["new_entries_allowed"] = False
                value["capacity_blocker"] = "native_state_or_host_memory_reserve"
            if 'account_gate_scope' in record:
                stage = "original_account_scope"
                from executor.account_native_root import NativeAccountRoot
                if record['mode']=='LIVE':
                    from executor.live_account_v1 import LiveAccountRoot
                    kwargs = {'manage_only': True} if (self.maintenance is not None
                              and self.maintenance_schema != LIVE_RETIREMENT_RUNTIME_SCHEMA) else {}
                    account_adapter=LiveAccountRoot(self.consumer,record,worker_uid=self.limits.uid,**kwargs)
                    net_activated = (self.maintenance is None and net_activation_enabled(gate,os.geteuid(),record))
                    if net_activated:
                        value['live_rule_execution'] = 'SIGNED_NET_TARGET_V1'
                        value['live_candidate_entry_eligible'] = False
                        if (loaded.get('live_target_native_permit_v1') is True
                                and loaded.get('live_rule_native_validation_v1') is True):
                            try:
                                value = account_adapter.published_rule_control(value)
                                if value.get('live_rule_entry_until'):
                                    value['live_candidate_entry_eligible'] = True
                                    value['valid_until'] = (utc(value['observed_at'])+
                                        timedelta(seconds=15)).isoformat().replace('+00:00','Z')
                            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                                value['live_rule_publication_error'] = 'live_rule_publication_unavailable'
                elif account_adapter is None:account_adapter = NativeAccountRoot(self.consumer,record,worker_uid=self.limits.uid)
                account = account_adapter.update(
                    snapshot,value,quote_source,collector=collector,quotes=quotes)
                if account_adapter.incident is not None:
                    capacity=value.get('capacity_blocker')
                    value=account_adapter.final_incident_control()
                    if capacity:
                        value['capacity_blocker']=capacity;value['new_entries_allowed']=False
                if account_adapter.incident is not None and getattr(account_adapter.incident,'recovering',False):
                    self._warm_health_pending=account_adapter.incident
                value['account_gate'] = account
                from executor.keyless_test_incident_v1 import native_incident_entry_allowed
                value['new_entries_allowed'] = (value['new_entries_allowed']
                    and not account['day_halt'] and not account['drawdown_halt']
                    and (record['mode']=='LIVE' or native_incident_entry_allowed(account_adapter, account)))
            if 'account_gate_scope' in record and account_adapter.incident is not None:
                account_adapter.incident.final_sample_fresh()
            value.pop('live_target_order', None)
            value.pop('live_target_entry', None)
            net_enabled = record['mode']=='LIVE' and net_activation_enabled(gate,os.geteuid(),record)
            if record['mode']=='LIVE' and (net_enabled or (prior or {}).get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'):
                value['live_rule_execution'] = 'SIGNED_NET_TARGET_V1'
                if (loaded.get('live_target_native_permit_v1') is not True
                        or (net_enabled and not value.get('live_rule_entry_until'))):
                    value['new_entries_allowed'] = False
            if (record['mode'] == 'LIVE' and value['reconciliation'] == 'PASS'
                    and (self.maintenance is None or self.maintenance_schema == LIVE_RETIREMENT_RUNTIME_SCHEMA)):
                from executor.live_retirement_v1 import retirement_control

                value = retirement_control(self.consumer, record, value, now=datetime.now(timezone.utc))
            if self.maintenance is not None:
                value.update(new_entries_allowed=False, live_maintenance_sha256=self.maintenance,
                             live_maintenance_process_start_ticks=loaded['process_start_ticks'],
                             live_maintenance_reserved_at=self._maintenance_reservation(record, runtime_plan))
                if (self.maintenance_schema == LIVE_RETIREMENT_RUNTIME_SCHEMA
                        and value['reconciliation'] == 'PASS'):
                    self._retain_retirement_observation(record, runtime_plan, loaded)
            elif (record['mode'] == 'LIVE' and 'account_gate_scope' in record
                  and record.get('account_execution_role') == 'ORIGINAL_STRATEGY'
                  and value['reconciliation'] == 'PASS'
                  and loaded.get('live_rule_input_reader_v1') is True
                  and not any(value.get(key) for key in ('live_retirement', 'live_retirement_hold',
                                                         'live_retirement_error'))):
                try:
                    accounted_revision = value.get('live_rule_revision_sha256')
                    value = account_adapter.published_rule_control(value)
                    if accounted_revision is not None and accounted_revision != value.get('live_rule_revision_sha256'):
                        value['new_entries_allowed'] = False
                    if (value.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                            and loaded.get('live_target_native_permit_v1') is True):
                        value = account_adapter.project_rule_net_order(snapshot, value, prior)
                except Exception:
                    value['live_rule_publication_error'] = 'live_rule_publication_unavailable'
                    if value.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1':
                        value['new_entries_allowed'] = False
        except Exception as exc:
            if stage == "original_account_scope" and record["mode"] == "LIVE":
                account_read_error = exc
            now = datetime.now(timezone.utc)
            reason = str(exc) if isinstance(exc, ContractError) and re.fullmatch(r"[a-z0-9_]{1,90}", str(exc)) else (
                "native_"+stage+"_"+type(exc).__name__.lower())
            value = dict(prior or {}, schema_version=1, package_sha256=record["package_sha256"],
                run_id=record["run_id"], observed_at=now.isoformat().replace("+00:00", "Z"),
                valid_until=(now+timedelta(seconds=15)).isoformat().replace("+00:00", "Z"),
                reconciliation="UNKNOWN_OR_FAILED", new_entries_allowed=False, reason=reason)
            value.pop('live_maintenance_sha256', None)
            value.pop('live_maintenance_process_start_ticks', None)
            value.pop('live_maintenance_reserved_at', None)
            scope_at = self._slow_round_rule_pin(record, prior, now) if (
                slow_round and self.maintenance is None and record['mode'] == 'LIVE') else None
            if scope_at is None:
                value.pop('live_rule_revision_sha256', None)
                value.pop('live_rule_exit_only_packages', None)
                value.pop('live_rule_scope_observed_at', None)
            else:
                value['live_rule_scope_observed_at'] = scope_at
            value.pop('live_rule_entry_until', None)
            value.pop('live_rule_publication_error', None)
            value.pop('live_target_order', None)
            value.pop('live_target_entry', None)
            snapshot = None
            from executor.keyless_test_incident_v1 import FinalSampleExpired
            if not isinstance(exc,FinalSampleExpired):
                with self.consumer.connect() as c:
                    c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?", (record["package_sha256"],))
        _atomic(gate, value)
        if (snapshot is not None and value.get('reconciliation') == 'PASS' and self.maintenance is None
                and value.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                and not any(value.get(key) for key in ('live_retirement','live_retirement_hold','live_retirement_error'))
                and loaded.get('live_rule_native_validation_v1') is True):
            try:
                pricing = account_adapter.stage_rule_net_pricing(snapshot, value, loaded,
                                                                 batch_book=next(iter(batch_books), None))
                if pricing is not None:
                    self.check_loaded_process(record, loaded)
                    if json.loads(_read(gate)) == value:
                        result = account_adapter.verify_rule_net_pricing(value, loaded, pricing)
                        account_adapter.require_decision_endorsed(loaded, pricing)
                        def still_current():
                            _need(datetime.now(timezone.utc) < utc(pricing['valid_until']), 'live_net_pricing_expired')
                            account_adapter.require_decision_endorsed(loaded, pricing)

                        _atomic(base/'control'/'live_rule_pricing.json', {'request':pricing,'result':result},
                                before_replace=still_current)
                        proposal = account_adapter.offer_priced_rule_net_order(snapshot,value,loaded,pricing,result)
                        if proposal and proposal['state'] == 'READY':
                            from executor.live_ctl import Controller

                            with Controller(ROOT).lock(blocking=False):
                                if (json.loads(_read(gate)) == value
                                        and (proposal['order']['reduce_only'] or account_adapter.enabled())):
                                    projected = account_adapter.project_rule_net_order(snapshot,value,
                                        {'live_target_order':proposal['order'],'live_target_entry':proposal['entry']})
                                    self.check_loaded_process(record,loaded)

                                    if projected.get('live_target_order') == proposal['order']:
                                        # #1331: attempt row, last endorsement of decision and current lot,
                                        # and a refusal row if it fails before the replace.
                                        first_publication = account_adapter.first_net_order_publication(
                                            loaded, pricing, proposal['order'],
                                            result.get('endorsed_quantity_sha256', result['quantity_sha256']))
                                    else:
                                        def first_publication():
                                            account_adapter.require_decision_endorsed(
                                                loaded, pricing, deadline=utc(proposal['order']['valid_until']))

                                    _atomic(gate,projected,before_replace=first_publication)
                                    value = projected
            except (OSError, ValueError, TypeError, KeyError, ArithmeticError, sqlite3.Error, HTTPException) as exc:
                logging.getLogger(__name__).debug('live_rule_pricing_not_current type=%s', type(exc).__name__)
        # Diagnose a closed gate after the original risk decision is durable.
        previous_read_failure, self._account_read_failure = getattr(self, "_account_read_failure", None), None
        failure = None
        if account_read_error is not None:
            try:
                from executor.live_venue_v1 import ReadError

                if type(account_read_error) is ReadError:
                    failure = account_read_error.diagnostic()
                    self._account_read_failure = (record["run_id"], failure)
                    if self._account_read_failure != previous_read_failure:
                        logging.getLogger(__name__).warning(
                            "native_live_account_read_failed code=%s endpoint=%s venue_code=%s", *failure)
            except Exception:
                pass  # Diagnostics cannot affect the already-saved gate.
        if snapshot is not None and value.get("reconciliation") == "PASS":
            try:
                from executor.feedback_v1 import retain_result_snapshot
                retain_result_snapshot(base, record, snapshot, value)
            except ImportError:
                pass  # The projection does not control the execution lifecycle.
        if (snapshot is not None and record['mode']=='LIVE' and 'account_gate_scope' in record
                and value.get('reconciliation')=='PASS'):
            account_adapter.retain_entry_evidence(value['account_gate'],eligible=value['new_entries_allowed'])
        feedback = None
        if (os.environ.get('QF_RESEARCH_FEEDBACK_V1') == '1' and snapshot is not None
                and value.get('reconciliation') == 'PASS'):
            try:
                from executor.read_delivery_v1 import persist_feedback_snapshot
                feedback = persist_feedback_snapshot(self.consumer, record, snapshot, value)
            except Exception as exc:
                logging.getLogger(__name__).error('research_feedback_hook_unavailable error_type=%s original_native_databases_must_be_retained',type(exc).__name__)
                feedback = {'state':'PENDING_RETRY','original_snapshot_retained':False,
                            'original_native_databases_must_be_retained':True}
        if snapshot is not None and value.get("reconciliation") == "PASS" and not cost_buffer_bad:
            try:
                from executor.cost_quote_runtime_v2 import open_observer
                cost_optional = open_observer(base, record)
            except Exception:
                pass  # ALL optional import/config/stat/open I/O follows the original saved gate.
        if cost_optional is not None and snapshot is not None and value.get("reconciliation") == "PASS":
            for row in cost_samples:
                try:
                    cost_optional.capture(*row)
                except Exception:
                    pass
            try:
                cost_optional.observe(snapshot, snapshot_at)
            except Exception:
                pass  # Cost cap/corruption cannot change the already saved risk gate.
        result = {"control": value, "native_snapshot": snapshot, "live": record['mode']=='LIVE',
                  "stage_promotion": "NOT_PERFORMED"}
        if failure == ("live_read_http_400", "/fapi/v1/symbolConfig", -1021):
            result["retry_account_timestamp"] = True
        if feedback is not None:
            result['feedback'] = feedback
        return result

    def serve(self, record, stop_event, *, local_preflight, commission_source=None,
              paper_incumbent_commission=None):
        """Two starts per unchanged proof, except proven failed LIVE management.

        LIVE counts the durable intent before start, not equal-cause failures.

        Ordinary TEST turnover stops only a reconciled flat run at its frozen
        boundary. Supervisor exit still lets the gate expire while native exits
        and reconciliation continue in the existing child.
        """
        from executor.keyless_test_incident_v1 import load_optional
        from executor.native_development_custody import poll_development
        original_record=self.consumer._authoritative(record)
        warm_contract=load_optional(self.consumer,original_record)
        warm_mode=warm_contract is not None and getattr(warm_contract,'warm',False)
        if warm_mode:record=original_record
        warm_health_attempted=False
        base = self.consumer.directory/record["package_sha256"]
        fault = base/"control/native_supervisor_fault.json"
        proof_hash = sha256(_json(local_preflight))
        old = json.loads(_read(fault)) if fault.exists() else {}
        start_identity = _start_identity(self.limits,local_preflight)
        same_start = old.get('run_id') == record['run_id'] and old.get('start_identity_sha256') == start_identity
        failures = int(old.get("start_failures", 0)) if same_start else 0
        retry_at = float(old.get('retry_not_before', 0)) if same_start else 0
        budget_paused = same_start and old.get('start_branch_paused') is True
        exhausted_fault = old.get('exhausted_start_fault') if same_start else None
        def write_fault(value):
            if exhausted_fault is not None:
                value['exhausted_start_fault'] = exhausted_fault
            _atomic(fault, value)
        fee_providers={}
        fee_errors={}
        if commission_source is not None:
            try:
                from executor.live_account_v1 import CommissionProvider
                fee_providers['optional_commission_source']=CommissionProvider(self.consumer.directory,commission_source,
                    current_policy=lambda:_configuration().get('commission_source'))
            except Exception as error:
                logging.getLogger(__name__).error('optional_commission_source_policy_unavailable error_type=%s',type(error).__name__)
        if paper_incumbent_commission is not None and commission_source is not None:
            def current_paper_descriptor():
                current=_configuration()
                if (current.get('commission_source')==commission_source
                        and current['selected_package_sha256']==record['package_sha256']):
                    return _paper_incumbent_configuration(current)

            try:
                from executor.live_account_v1 import paper_incumbent_commission_provider
                # The protected adapter accompanies the observer's release. The
                # running worker keeps its separately pinned launch release.
                parent_release=Path(__file__).resolve().parents[1]
                fee_providers['paper_incumbent_commission']=paper_incumbent_commission_provider(
                    self.consumer.directory,parent_release,paper_incumbent_commission,
                    primary_policy=commission_source,current_descriptor=current_paper_descriptor)
            except Exception as error:
                logging.getLogger(__name__).error('paper_incumbent_commission_policy_unavailable error_type=%s',type(error).__name__)
        last_entry_wake_slot = None
        next_entry_wake = 0.0
        retried_account_timestamp = False
        next_account_timestamp_retry = 0.0
        while not stop_event.is_set():
            if getattr(self, '_development_prepare', None) is not None or getattr(self, '_development_prepare_retry_after', None):
                poll_development(self)
            result = None
            observed_active_child = False
            for role,provider in fee_providers.items():
                try:
                    provider.tick(record,stop_event)
                    fee_errors.pop(role,None)
                except Exception as error:
                    # A quote read cannot mark the run UNVERIFIED, close its
                    # gate, delay child exits or enter the start/retry branch.
                    if fee_errors.get(role)!=type(error).__name__:
                        logging.getLogger(__name__).error('%s_unavailable error_type=%s',role,type(error).__name__)
                    fee_errors[role]=type(error).__name__
            try:
                row = self._inspect("qf-native-"+record["run_id"]+".service")
                if row is None or row.get("ActiveState") != "active":
                    if row is not None and row.get("LoadState") == "masked":
                        # Respect the existing operator mask without disabling
                        # the parent observer or its commission provider.
                        self.observe_once(record)
                        stop_event.wait(5)
                        continue
                    _need(not warm_mode,"native_warm_same_child_missing_no_start")
                    if failures >= 2 and exhausted_fault is None and fault.exists():
                        # Preserve the original failure even when the new duty
                        # probe itself fails on missing/corrupt identities.
                        exhausted_fault = json.loads(_read(fault))
                    management_restart = failures >= 2 and self._existing_live_management(record, row, local_preflight)
                    if failures >= 2 and not management_restart:
                        if not budget_paused:
                            write_fault({'reason': 'native_start_attempt_budget_exhausted', 'run_id': record['run_id'],
                                'preflight_sha256': proof_hash, 'start_identity_sha256': start_identity,
                                'start_failures': failures, 'start_branch_paused': True,
                                'retry_not_before': retry_at, 'new_entries_allowed': False})
                            budget_paused = True
                        self.observe_once(record)  # Closes the gate; inactive unit cannot reconcile.
                        if record['mode'] == 'LIVE' and self.maintenance is None:
                            from executor.native_test_rotation import consider_uninitialized_failure, finish_committed_selection
                            try:
                                selected = consider_uninitialized_failure(self, record, local_preflight)
                            except Exception:
                                # Use the existing SQL/config boundary recovery,
                                # never erase the old attempt or reset its budget.
                                finish_committed_selection(self.consumer)
                                actual = _configuration()
                                if actual['selected_package_sha256'] == record['package_sha256']:
                                    raise
                                selected = (self.consumer._authoritative(self.consumer.prepare(
                                    actual['selected_package_sha256'], execution_mode='LIVE')), actual)
                            if selected is not None:
                                record, nextcfg = selected
                                self.limits = NativeLimits(**nextcfg['limits'])
                                local_preflight = nextcfg['preflight']
                                base = self.consumer.directory/record['package_sha256']
                                fault = base/'control/native_supervisor_fault.json'
                                proof_hash = sha256(_json(local_preflight))
                                start_identity = _start_identity(self.limits, local_preflight)
                                failures = 0; retry_at = 0; budget_paused = False; exhausted_fault = None
                        stop_event.wait(5)
                        continue
                    if record['mode']=='LIVE'and time.time()<retry_at:
                        self.observe_once(record);stop_event.wait(5);continue
                    try:
                        if record['mode']=='LIVE':
                            if management_restart:
                                self.observe_once(record)  # Preserve the original fail-closed entry gate.
                            failures+=1;retry_at=time.time()+min(300,5*2**min(failures,6))
                            write_fault({'reason':'live_same_run_restart_intent','run_id':record['run_id'],
                                'start_identity_sha256':start_identity,'start_failures':failures,
                                'start_branch_paused':failures >= 2,
                                'existing_management_restart': bool(management_restart),
                                'retry_not_before':retry_at,'new_entries_allowed':False})
                            budget_paused = failures >= 2
                        policy=CONFIG.with_name('native_boot_recovery_v1.json')
                        fresh_ordinary = (local_preflight.get('schema') == 'native_current_TEST_runtime_v1'
                            and not (base/'control/native_current_start_attempt.json').exists())
                        if record['mode']=='DRYRUN' and (os.path.lexists(policy) or local_preflight.get('schema') == 'native_current_TEST_runtime_v1') and not fresh_ordinary:
                            # Protected deployment only. One attempt per real boot
                            # and previously loaded child generation; retain
                            # original intent and all financial history.
                            from executor.native_recovery_v1 import recover_same_run
                            recover_same_run(self,record)
                            local_preflight=_configuration()['preflight']
                            proof_hash=sha256(_json(local_preflight));failures=0;retry_at=0;budget_paused=False
                            start_identity=_start_identity(self.limits,local_preflight)
                        else:
                            self.start_or_resume(record, local_preflight=local_preflight)
                    except Exception:
                        if record['mode']=='DRYRUN':failures += 1
                        raise
                else:
                    self._verify_unit(row, self.plan(record))
                    observed_active_child = True
                result = self.observe_once(record)
                if (result["native_snapshot"] is not None
                        and result["control"]["reconciliation"] == "PASS"):
                    if record['mode']=='LIVE':
                        loaded=json.loads(_read(base/'state/loaded_runtime.json',owner=self.limits.uid))
                        if (failures or retry_at) and (datetime.now(timezone.utc)-utc(loaded['started_at'])).total_seconds()>=300:
                            failures=0;retry_at=0;budget_paused=False
                            write_fault({'reason': 'native_start_health_reset', 'run_id': record['run_id'],
                                'preflight_sha256': proof_hash, 'start_identity_sha256': start_identity,
                                'start_failures': 0, 'start_branch_paused': False,
                                'retry_not_before': 0, 'new_entries_allowed': False})
                    pending=getattr(self,'_warm_health_pending',None)
                    if warm_mode and pending is not None:
                        _need(not warm_health_attempted,'native_warm_health_attempt_already_used')
                        warm_health_attempted=True
                        # The existing serve writer is the sole status transition.
                        # No start, proof refresh, journal write or money mutation.
                        lock_path=self.consumer.directory/"single_bot.lock"
                        _need(lock_path.resolve(strict=True)==lock_path,'native_warm_original_lock')
                        with os.fdopen(os.open(lock_path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC),'rb')as lock:
                            lock_stat=os.fstat(lock.fileno())
                            _need(stat.S_ISREG(lock_stat.st_mode) and lock_stat.st_uid==os.geteuid()
                              and lock_stat.st_nlink==1 and not lock_stat.st_mode&0o022,'native_warm_original_lock')
                            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
                            with self.consumer.connect()as c:
                                c.execute("BEGIN IMMEDIATE")
                                with pending.health_promotion(c,record):
                                    changed=c.execute("UPDATE runs SET status='RUNNING' WHERE digest=? AND status='UNVERIFIED'",
                                      (record['package_sha256'],)).rowcount
                                    _need(changed==1,'native_warm_exact_status_CAS')
                    elif not warm_mode:
                        with self.consumer.connect() as c:
                            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (record["package_sha256"],))
                        # A clean rotation stop cannot use failed-unit recovery. Keep the
                        # live writer until the health check restores its restart budget.
                        can_resume_current = record['mode'] != 'LIVE' or failures < 2
                        selector = local_preflight.get('schema')
                        rotation_ready = selector in ('native_current_TEST_runtime_v1', 'native_current_LIVE_runtime_v1')
                        if selector == LIVE_RETIREMENT_RUNTIME_SCHEMA:
                            rotation_ready = bool(result['control'].get('live_retirement'))
                        if can_resume_current and rotation_ready:
                            # Candidate preparation errors are local to rotation;
                            # the already reconciled current run stays healthy.
                            try:
                                from executor.native_test_rotation import consider
                                selected = consider(self, record, result)
                                if selected is not None:
                                    self._rotation_failures = 0
                                    record, nextcfg = selected
                                    self.limits = NativeLimits(**nextcfg['limits'])
                                    local_preflight = nextcfg['preflight']
                                    self.maintenance = None
                                    self.maintenance_schema = LIVE_MAINTENANCE_SCHEMA
                                    base = self.consumer.directory/record['package_sha256']
                                    fault = base/'control/native_supervisor_fault.json'
                                    proof_hash = sha256(_json(local_preflight))
                                    start_identity = _start_identity(self.limits, local_preflight)
                                    failures = 0; retry_at = 0; budget_paused = False; exhausted_fault = None
                            except Exception as rotation_error:
                                rotation_failures = min(getattr(self, '_rotation_failures', 0)+1, 6)
                                self._rotation_failures = rotation_failures
                                self._rotation_retry_at = time.time()+min(300,5*2**rotation_failures)
                                error_name = type(rotation_error).__name__
                                if getattr(self, '_rotation_error', None) != error_name:
                                    logging.getLogger(__name__).error('native_TEST_rotation_pending error_type=%s', error_name)
                                self._rotation_error = error_name
                                # Read the durable transition before any further
                                # stop/start. Complete only a known SQL/rename
                                # boundary, or resume the original run.
                                from executor.native_test_rotation import finish_committed_selection
                                retiring = (record['package_sha256']
                                            if selector == LIVE_RETIREMENT_RUNTIME_SCHEMA else None)
                                finish_committed_selection(self.consumer, retiring_digest=retiring)
                                actual = _configuration()
                                if actual['selected_package_sha256'] != record['package_sha256']:
                                    record = self.consumer._authoritative(self.consumer.prepare(actual['selected_package_sha256'],execution_mode=record['mode']))
                                    self.limits = NativeLimits(**actual['limits'])
                                    local_preflight = actual['preflight']
                                    self.maintenance = None
                                    self.maintenance_schema = LIVE_MAINTENANCE_SCHEMA
                                    base = self.consumer.directory/record['package_sha256']
                                    fault = base/'control/native_supervisor_fault.json'
                                    proof_hash = sha256(_json(local_preflight))
                                    start_identity = _start_identity(self.limits, local_preflight)
                                    failures = 0; retry_at = 0; budget_paused = False; exhausted_fault = None
            except Exception as exc:
                result = None
                # An unknown selection commit must not resurrect its retired
                # predecessor. Startup reconciles the existing durable intent.
                with self.consumer.connect() as c:
                    retired = c.execute('SELECT status FROM runs WHERE digest=?',
                                        (record['package_sha256'],)).fetchone() == ('STOPPED',)
                if retired:
                    raise
                # Sanitized fixed fault, no command output or credentials.
                reason = str(exc) if isinstance(exc, ContractError) and re.fullmatch(r"[a-z0-9_]{1,90}", str(exc)) else "native_supervisor_exception"
                write_fault({"reason": reason, "run_id": record["run_id"],
                    "preflight_sha256": proof_hash, "start_identity_sha256":start_identity, "start_failures": failures,
                    "start_branch_paused": failures >= 2,
                    "retry_not_before":retry_at,"new_entries_allowed": False})
                budget_paused = failures >= 2
                with self.consumer.connect() as c:
                    c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?", (record["package_sha256"],))
                # Original observer writes fail-closed control on missing native
                # sources. If control could otherwise pass, expire it explicitly.
                now = datetime.now(timezone.utc)
                gate = base/"control/entry_gate.json"
                try:
                    previous = json.loads(_read(gate)) if gate.exists() else {}
                except Exception:
                    previous = {"day_halt": True, "drawdown_halt": True}
                preserve = {k: previous[k] for k in ("equity", "day_start_equity", "peak_equity",
                            "risk_date", "day_halt", "drawdown_halt") if k in previous}
                _atomic(gate, dict(preserve, **{"schema_version": 1,
                    "package_sha256": record["package_sha256"], "run_id": record["run_id"],
                    "observed_at": now.isoformat().replace("+00:00", "Z"),
                    "valid_until": (now+timedelta(seconds=15)).isoformat().replace("+00:00", "Z"),
                    "reconciliation": "UNKNOWN_OR_FAILED", "new_entries_allowed": False}))
            control = result.get("control", {}) if result is not None else {}
            account = control.get("account_gate")
            if control.get("reconciliation") == "PASS":
                retried_account_timestamp = False
            if (result is not None and result.get("retry_account_timestamp") is True
                    and observed_active_child and self.maintenance is None
                    and record["mode"] == "LIVE" and record.get("account_execution_role") == "ORIGINAL_STRATEGY"
                    and not retried_account_timestamp and time.monotonic() >= next_account_timestamp_retry):
                # The rejected observation is already closed. Re-run all original
                # checks once with fresh inputs instead of reusing a snapshot.
                retried_account_timestamp = True
                next_account_timestamp_retry = time.monotonic() + 15
                continue
            if (record["mode"] == "LIVE" and self.maintenance is None
                    and record.get("account_execution_role") == "ORIGINAL_STRATEGY"
                    and control.get("run_id") == record["run_id"]
                    and control.get("package_sha256") == record["package_sha256"]
                    and control.get("reconciliation") == "PASS" and control.get("new_entries_allowed") is True
                    and isinstance(account, dict) and time.monotonic() >= next_entry_wake):
                wake_slot = _wait_for_live_entry(stop_event, base / "state", record, self.limits.uid,
                                                 last_entry_wake_slot, account.get("last_intent_id"))
                if wake_slot is not None:
                    # One early observation per candle, plus spacing between
                    # wakeups even if different candle timestamps overlap.
                    last_entry_wake_slot = wake_slot
                    next_entry_wake = time.monotonic() + 8
            else:
                stop_event.wait(5)




def _configuration():
    _need(os.geteuid() == 0 and CONFIG.stat().st_mode & 0o077 == 0,
          "native_protected_main_config_required")
    cfg = json.loads(_read(CONFIG))
    required = {"selected_package_sha256", "limits", "preflight"}
    _need(required<=set(cfg)<=required|{'recovery_policy','commission_source'}, "native_config_fields")
    _need(type(cfg["selected_package_sha256"]) is str and HEX.fullmatch(cfg["selected_package_sha256"]),
          "native_selected_package_identity")
    if EXECUTION_ENVIRONMENT=='TEST' and ('recovery_policy' in cfg or os.path.lexists(CONFIG.with_name('native_boot_recovery_v1.json'))):
        from executor.native_recovery_v1 import configuration_policy
        configuration_policy(cfg)
    return cfg


def _paper_incumbent_configuration(config):
    """Read optional fee policy outside the committed selection byte stream."""
    if EXECUTION_ENVIRONMENT!='LIVE' or config.get('commission_source') is None:
        return None
    path=CONFIG.with_name('native_paper_incumbent_commission.json')
    try:
        _need(path.stat().st_mode & 0o077 == 0, 'native_protected_paper_incumbent_commission_required')
        packet=json.loads(_read(path))
    except FileNotFoundError:
        return None
    _need(type(packet)is dict and set(packet)=={'package_sha256','primary_policy_sha256','descriptor'},
          'native_paper_incumbent_commission_config_fields')
    if (packet['package_sha256']==config['selected_package_sha256']
            and packet['primary_policy_sha256']==sha256(_json(config['commission_source']))):
        return packet['descriptor']
    return None


def _configured_supervisor(consumer, cfg):
    limits = NativeLimits(**cfg["limits"])
    proof = cfg['preflight']
    schema = proof.get('schema')
    if schema not in LIVE_GENERATION_SCHEMAS:
        net_worker = proof.get('live_net_worker_sha256')
        if net_worker is not None:
            _need(EXECUTION_ENVIRONMENT=='LIVE' and schema=='native_current_LIVE_runtime_v1',
                  'native_live_net_worker_configuration_scope')
        return NativeSupervisor(consumer,limits,net_worker=net_worker)
    pin = proof.get('generation_sha256')
    _need(EXECUTION_ENVIRONMENT == 'LIVE' and type(pin) is str and HEX.fullmatch(pin),
          'native_live_maintenance_start_scope')
    return NativeSupervisor(consumer, limits, maintenance=pin, maintenance_schema=schema)


def _maintenance_previous_runtime(consumer, cfg, maintenance):
    digest = cfg['selected_package_sha256']
    control = consumer.directory / digest / 'control'
    original_path = control / ('live-maintenance-' + maintenance) / 'previous_runtime.json'
    original_raw = _read(original_path)
    original = json.loads(original_raw)
    proof = cfg['preflight']
    prior = original.get('preflight', {})
    _need(sha256(original_raw) == proof.get('previous_config_sha256')
          and original.get('selected_package_sha256') == digest
          and prior.get('schema') == 'native_current_LIVE_runtime_v1'
          and prior.get('run_id') == proof.get('run_id'),
          'native_live_maintenance_previous_selection')
    original_attempt = _read(control / 'native_current_start_attempt.json')
    _need(sha256(original_attempt) == proof.get('previous_start_attempt_sha256')
          and json.loads(original_attempt) == {
              'schema_version':1, 'reason':'CURRENT_TEST_PACKAGE', 'run_id':proof['run_id'],
              'package_sha256':digest, 'plan_sha256':prior['plan_sha256'],
              'preflight_sha256':sha256(_json(prior)),
          }, 'native_live_maintenance_previous_start_identity')
    return original_raw


def _load_maintenance_record(consumer, cfg):
    """Keep the existing SQL row and any fully committed selection event intact."""
    import base64
    from executor.live_selection_v1 import selection_lock
    from executor.native_test_rotation import transition_path

    supervisor = _configured_supervisor(consumer, cfg)
    digest = cfg['selected_package_sha256']
    original_raw = _maintenance_previous_runtime(consumer, cfg, supervisor.maintenance)
    path = transition_path(consumer.directory)
    with selection_lock(ROOT), consumer.connect() as c:
        c.execute('BEGIN')
        row = c.execute('SELECT record,status FROM runs WHERE digest=? AND length(record)<=50000', (digest,)).fetchone()
        _need(row is not None and row[1] in ('RUNNING','STARTING','UNVERIFIED'),
              'native_live_maintenance_existing_run_required')
        if path.exists():
            event = json.loads(_read(path))
            if event.get('phase') == 'SELECTED':
                _need(event.get('next') == digest and base64.b64decode(event['after'],validate=True) == original_raw
                      and c.execute('SELECT status FROM runs WHERE digest=?', (event['old'],)).fetchone() == ('STOPPED',),
                      'native_live_maintenance_rotation_not_settled')
            elif (supervisor.maintenance_schema == LIVE_RETIREMENT_RUNTIME_SCHEMA
                  and event.get('reason') == 'SIGNED_RETIREMENT_FLAT'):
                _need(event.get('old') == digest
                      and event.get('phase') in ('WAIT_PACKAGE', 'CANDIDATE_REJECTED')
                      and ('before' not in event
                           or base64.b64decode(event['before'], validate=True) == _read(CONFIG)),
                      'native_live_maintenance_rotation_not_settled')
            else:
                # A flat expiry can be waiting for a package with no pending publication.
                _need(set(event) == {'old','phase','reason','rejected'}
                      and event['phase'] == 'WAIT_PACKAGE' and event['old'] == digest
                      and event['reason'] == 'EXPIRED_PACKAGE_FLAT',
                      'native_live_maintenance_rotation_not_settled')
    return consumer._authoritative(json.loads(row[0]))


def _sandbox_paths(base):
    """Permit path traversal to sandbox mounts; private files stay private."""
    for path in(base.parent,base,base/'control'):
        _physical(path,directory=True)
        path.chmod(stat.S_IMODE(path.stat().st_mode)|0o011)

def _sandbox_stderr(state, uid):
    """After UID drop, keep untrusted stderr inside the existing quota mount."""
    directory = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        _need(os.fstat(directory).st_uid == uid, "native_stderr_state_owner")
        fd = os.open("native_stderr.log", os.O_WRONLY | os.O_APPEND | os.O_CREAT |
                     os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600, dir_fd=directory)
        try:
            value = os.fstat(fd)
            _need(stat.S_ISREG(value.st_mode) and value.st_uid == uid and value.st_nlink == 1
                  and not value.st_mode & 0o022, "native_stderr_file_boundary")
            os.dup2(fd, 2)
        finally:
            os.close(fd)
    finally:
        os.close(directory)


class _PreparedReadOnly:
    """Reuse Consumer's prepared-file checks without constructing intake/DBs."""
    directory = ROOT/('14_ledgers/research_live_consumer_v1'if EXECUTION_ENVIRONMENT=='LIVE'else'14_ledgers/research_consumer_v1')

    @property
    def db(self):
        return self.directory / "consumer.sqlite3"

    _authoritative = Consumer._authoritative
    _check_prepared = Consumer._check_prepared

    @contextmanager
    def connect(self):
        path = _physical(self.directory/"consumer.sqlite3", directory=False)
        conn = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)
        try:
            conn.execute("PRAGMA query_only=ON"); conn.execute("PRAGMA trusted_schema=OFF")
            conn.set_progress_handler(lambda: 1, 100000)
            yield conn
        finally:
            conn.close()


def launch_fixed():
    """Root launch phase: exactly one own-cgroup write, then permanent UID drop.

    No caller path/argv is accepted. Main's config selects an existing prepared
    digest. This path never reads exchange keys, creates a DB, or changes rules.
    """
    cfg = _configuration()
    consumer = _PreparedReadOnly()
    with consumer.connect() as conn:
        row = conn.execute("SELECT record FROM runs WHERE digest=? AND length(record)<=50000",
                           (cfg["selected_package_sha256"],)).fetchone()
    _need(row is not None, "native_prepared_record_missing")
    record = json.loads(row[0])
    supervisor = _configured_supervisor(consumer, cfg)
    from executor import freqtrade_supervisor as reviewed
    _need(supervisor.limits.collector_source_sha256 != UNBOUNDED_COLLECTOR_V2
          and sha256(_read(Path(reviewed.__file__))) == supervisor.limits.collector_source_sha256,
          "native_reviewed_collector_pin_mismatch")
    plan = supervisor.plan(record)
    supervisor._preflight(record, plan, cfg["preflight"])
    supervisor._firewall()
    supervisor._quota(consumer.directory/record["package_sha256"]/"state")
    expected = "/system.slice/"+plan["unit"]
    own = [r.split(":", 2) for r in Path("/proc/self/cgroup").read_text().splitlines()]
    memory = [path for _, controllers, path in own if "memory" in controllers.split(",")]
    if memory:
        _need(memory == [expected], "native_launcher_own_memory_cgroup_required")
        base = Path("/sys/fs/cgroup/memory")/expected.lstrip("/")
        cap = int((base/"memory.limit_in_bytes").read_text().strip())
        _need(0 < cap <= supervisor.limits.memory_bytes, "native_launcher_memory_cap_missing")
        target = base/"memory.memsw.limit_in_bytes"
        _need(target.resolve(strict=True) == target, "native_launcher_cgroup_physical_required")
        fd = os.open(target, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            _need(stat.S_ISREG(os.fstat(fd).st_mode), "native_launcher_cgroup_file_type")
            os.write(fd, str(cap).encode())
        finally:
            os.close(fd)
        _need(int(target.read_text().strip()) <= cap, "native_launcher_swap_cap_not_applied")
    # Unified mode has no legacy write and must already have MemorySwapMax=0.
    supervisor._cgroup(os.getpid(), expected)
    if record['mode']=='LIVE':
        # Only the Owner-enabled launch path enters here. The child gets a
        # filtered in-memory JSON stream, never a credential path or env value.
        from executor.account_native_client import read_fixed
        from executor.live_credentials_v1 import load_protected
        scope=record['account_gate_scope'];switch=read_fixed(scope['live_switch_file'],0)
        _need(switch.get('manage_existing')is True and switch.get('source_commit')==scope['source_commit'], 'live_owner_runtime_not_armed')
        if supervisor.maintenance is not None:
            _maintenance_previous_runtime(consumer, cfg, supervisor.maintenance)
            supervisor._maintenance_owner(record, switch)
        payload=json.dumps({'exchange':load_protected(scope['credentials_file'],scope['credentials_identity'])},separators=(',',':')).encode()
        reader,writer=os.pipe()
        try:
            size=fcntl.fcntl(writer,fcntl.F_GETPIPE_SZ)
            _need(len(payload)<size,'live_credential_pipe_bound')
            _need(os.write(writer,payload)==len(payload),'live_credential_pipe_write')
            os.close(writer);writer=-1
            os.dup2(reader,0,inheritable=True)
        finally:
            os.close(reader)
            if writer>=0:os.close(writer)
    _sandbox_paths(consumer.directory/record['package_sha256'])
    os.setgroups([])
    uid = supervisor.limits.uid
    os.setresgid(uid, uid, uid)
    os.setresuid(uid, uid, uid)
    _need(os.getresuid() == (uid, uid, uid) and os.getresgid() == (uid, uid, uid),
          "native_launcher_uid_drop_failed")
    dropped = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    _need(int(dropped["CapEff"].strip(), 16) == int(dropped["CapPrm"].strip(), 16) == 0
          and dropped["NoNewPrivs"].strip() == "1", "native_launcher_capability_drop_failed")
    os.umask(0o077)
    os.chdir("/")
    _sandbox_stderr(consumer.directory/record["package_sha256"]/"state", uid)
    os.execve(plan["bwrap_argv"][0], plan["bwrap_argv"], ENVIRONMENT)


def main():
    from executor.intake_v1 import Intake
    consumer = Consumer(Intake(ROOT/"14_ledgers/research_intake_v1"),
        ROOT/('14_ledgers/research_live_consumer_v1'if EXECUTION_ENVIRONMENT=='LIVE'else'14_ledgers/research_consumer_v1'))
    cfg = _configuration()
    if cfg['preflight'].get('schema') == LIVE_RETIREMENT_RUNTIME_SCHEMA:
        from executor.native_test_rotation import finish_committed_selection
        finish_committed_selection(consumer, retiring_digest=cfg['selected_package_sha256'])
        cfg = _configuration()
    if cfg['preflight'].get('schema') in LIVE_GENERATION_SCHEMAS:
        record = _load_maintenance_record(consumer, cfg)
    else:
        from executor.native_test_rotation import finish_committed_selection
        finish_committed_selection(consumer)
        cfg = _configuration()
        record = consumer.prepare(cfg["selected_package_sha256"],execution_mode='LIVE'if EXECUTION_ENVIRONMENT=='LIVE'else'DRYRUN')
    supervisor = _configured_supervisor(consumer, cfg)
    from dataclasses import replace
    parent = NativeSupervisor(consumer, replace(supervisor.limits, memory_bytes=256*1024**2,
                                               cpu_millis=250, pids=32))
    parent._cgroup(os.getpid(), "/system.slice/qf-native-supervisor.service")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    paper_incumbent_commission=None
    try:
        paper_incumbent_commission=_paper_incumbent_configuration(cfg)
    except (OSError,ValueError) as error:
        logging.getLogger(__name__).error('paper_incumbent_commission_config_unavailable error_type=%s',type(error).__name__)
    supervisor.serve(record, stop, local_preflight=cfg["preflight"],commission_source=cfg.get('commission_source'),
                     paper_incumbent_commission=paper_incumbent_commission)


def supervise_fixed():
    """Bound the existing observer's own legacy swap before any package read."""
    _configuration()
    expected = "/system.slice/qf-native-supervisor.service"
    rows = [r.split(":", 2) for r in Path("/proc/self/cgroup").read_text().splitlines()]
    memory = [path for _, controllers, path in rows if "memory" in controllers.split(",")]
    if memory:
        _need(memory == [expected], "native_parent_own_cgroup_required")
        base = Path("/sys/fs/cgroup/memory") / expected.lstrip("/")
        cap = int((base / "memory.limit_in_bytes").read_text())
        _need(0 < cap <= 256 * 1024**2, "native_parent_memory_cap_required")
        target = base / "memory.memsw.limit_in_bytes"
        _need(target.resolve(strict=True) == target, "native_parent_cgroup_physical_required")
        fd = os.open(target, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            os.write(fd, str(cap).encode())
        finally:
            os.close(fd)
        _need(int(target.read_text()) <= cap, "native_parent_swap_cap_required")
    main()


if __name__ == "__main__":
    _need(sys.argv[1:] in ([], ["--launch-fixed"], ["--supervise-fixed"]), "native_no_arbitrary_cli")
    if sys.argv[1:] == ["--launch-fixed"]:
        launch_fixed()
    elif sys.argv[1:] == ["--supervise-fixed"]:
        supervise_fixed()
    else:
        main()
