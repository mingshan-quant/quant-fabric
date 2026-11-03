"""Private single-bot systemd/bwrap actuator; NO LIVE.

Default actuation does not mutate firewall rules. An optional protected same-run
boot policy delegates only original UID-policy restoration to native_recovery_v1.

Reuses the reviewed collect_native/risk_control and trusted bootstrap. The small
observer below adds bounded receipt reads and verifies the actual live process.
Main independently proves effective isolation on the actual host BEFORE start.
systemd property acceptance, this plan and proof hashes alone are not a canary.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
import fcntl
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sqlite3
import sys
import threading
from contextlib import contextmanager

from producer.contract_v1 import ContractError, sha256, utc
from executor.freqtrade_consumer import Consumer, _json, _write
from executor.freqtrade_supervisor import collect_native, risk_control, public_quotes, _atomic, _host_memory

ROOT = Path("/opt/quant-fabric")
CONFIG = ROOT / "09_configs/research_executor_v1/native_runtime.json"
HEX = re.compile(r"[0-9a-f]{64}\Z")
RUN = re.compile(r"dry-[0-9a-f]{32}\Z")
PROOFS = frozenset({"network_effective", "namespace_filesystem", "quota_mount",
                    "runtime_physical_paths", "uid_permissions", "cgroup_limits"})
NEGATIVES = frozenset({"loopback", "hub_private", "hub_public", "metadata",
                       "unlisted_public", "ipv6"})
ENVIRONMENT = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/nonexistent",
               "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONUNBUFFERED": "1", "SSL_CERT_FILE": "/etc/qf-public-ca.pem"}
UNBOUNDED_COLLECTOR_V2 = "8aca66ae403a1d891f750a3e66f1731871f5d93b63b17beda26edbdd8d3506e3"


def _need(ok, reason):
    if not ok:
        raise ContractError(reason)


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


def _official_readonly(path, *, directory=None):
    """Only the fixed official rootfs may retain image UID1000 metadata."""
    from executor.account_native_client import OFFICIAL_FT10_ENGINE
    p=_path(str(path));root=Path(OFFICIAL_FT10_ENGINE['rootfs'])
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
    _official_readonly(root,directory=True)
    targets=[(root/engine['python_entry'].lstrip('/'),None,engine['python_entry_sha256'])]
    targets += [(root/'freqtrade/freqtrade'/name,engine['sdk_bytes'][name],pin) for name,pin in engine['sdk_sha256'].items()]
    for path,size,pin in targets:
        _official_readonly(path,directory=False)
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
            for source,_ in self.readonly_runtime_mounts:_official_readonly(source)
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

    def __init__(self, consumer: Consumer, limits: NativeLimits, *, runner=subprocess.run):
        self.consumer, self.limits, self.runner = consumer, limits, runner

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
        require_runtime_adapter(record)
        l = self.limits
        l.validate()
        record = self.consumer._authoritative(record)
        version=record.get('freqtrade_version_required','2026.9')
        _need((version=='2026.9' and l.execution_profile is None) or
              (version=='2026.10' and l.execution_profile==record.get('execution_profile')),
              'native_run_engine_profile_mismatch')
        _need(RUN.fullmatch(record["run_id"]) and record["mode"] == "DRYRUN", "native_only_prepared_dryrun")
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
        bw += ["--ro-bind", str(inp), "/input", "--ro-bind", str(control), "/control",
               "--bind", str(state), "/state", "--ro-bind", l.hosts_path, "/etc/hosts",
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
        argv += ["PYTHONPATH="+l.release_root, l.host_python_entry, "-B", "-m",
                 "executor.freqtrade_native_supervisor", "--launch-fixed"]
        payload = {"unit": unit, "argv": argv, "bwrap_argv": bw,
                   "package_sha256": record["package_sha256"], "run_id": record["run_id"],
                   "hosts_sha256": l.hosts_sha256, "resolv_sha256": l.resolv_sha256,
                   "collector_sha256": l.collector_source_sha256,
                   "state_bytes": l.state_bytes, "network_mode": "IPTABLES_OWNER_UID_FROZEN_HOSTS"}
        from executor.native_child_code_adoption_v1 import apply_plan
        payload=apply_plan(self,record,payload)
        return dict(payload, plan_sha256=sha256(_json(payload)))

    def _preflight(self, record, plan, proof):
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
            rows = [shlex.split(x) for x in out.stdout.decode("ascii").splitlines() if x.strip()]
            expected = ["-A", "OUTPUT", "-m", "owner", "--uid-owner", str(l.uid), "-j", chain]
            _need(len(rows) >= 2 and rows[0][:2] == ["-P", "OUTPUT"] and rows[1] == expected,
                  "native_firewall_uid_first_jump_required")
            rows = [shlex.split(x) for x in rules.stdout.decode("ascii").splitlines() if x.strip()]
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
        names = ("LoadState", "ActiveState", "SubState", "MainPID", "ControlGroup", "User", "Group",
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
                "plan_sha256": plan["plan_sha256"], "live": False}

    def start_or_resume(self, record, *, local_preflight):
        record = self.consumer._authoritative(record)
        plan = self.plan(record)
        self._preflight(record, plan, local_preflight)
        self._firewall()
        base = self.consumer.directory / record["package_sha256"]
        self._quota(base/"state")
        total, available = _host_memory()
        _need(available-self.limits.memory_bytes >= total//4, "native_host_memory_reserve_below_25_percent")
        from executor import freqtrade_supervisor as reviewed
        from executor.native_child_code_adoption_v1 import collector_pin
        _need(self.limits.collector_source_sha256 != UNBOUNDED_COLLECTOR_V2
              and sha256(_read(Path(reviewed.__file__))) == collector_pin(self,record),
              "native_reviewed_collector_pin_mismatch")
        bootstrap = _read(Path(reviewed.__file__).with_name("freqtrade_bootstrap.py"))
        target = base/"input/qf_runtime_bootstrap.py"
        if target.exists():
            _need(not target.is_symlink() and (target.read_bytes()==bootstrap or
                  record.get('freqtrade_version_required','2026.9')=='2026.9' and sha256(target.read_bytes())=='726c608661f6eb4e46cb8b71bc1dc171649f73d710c8404e3c84efed6fd0b51a'), "native_trusted_bootstrap_changed")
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
        if record.get('freqtrade_version_required')=='2026.10':
            from executor.account_native_root import ordinary_test_record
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

    def _start_current_test(self, record, plan, local_preflight):
        """One ordinary signed TEST package; preserve the account and old runs."""
        from executor.account_native_root import ordinary_slot
        from executor.native_recovery_v1 import _quiet
        import time
        base = self.consumer.directory / record['package_sha256']
        with open(self.consumer.directory / 'single_bot.lock', 'a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            self._preflight(record, plan, local_preflight)
            attempt = base / 'control/native_current_start_attempt.json'
            raw = _json({'schema_version': 1, 'reason': 'CURRENT_TEST_PACKAGE',
                         'run_id': record['run_id'], 'package_sha256': record['package_sha256'],
                         'plan_sha256': plan['plan_sha256'],
                         'preflight_sha256': sha256(_json(local_preflight))})
            row = self._inspect(plan['unit'])
            if row is None:
                _need(not os.path.lexists(attempt), 'native_current_start_unknown_inspect_only')
                _need(not os.path.lexists(base/'control/native_engine_upgrade_start_attempt.json'),
                      'native_current_old_start_requires_same_run_recovery')
                _quiet(self, record)
                with self.consumer.connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    ordinary_slot(self.consumer, record, c)
                    _write(attempt, raw, mode=0o600)
                    fd = os.open(attempt.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try: os.fsync(fd)
                    finally: os.close(fd)
                    changed = c.execute("UPDATE runs SET status='STARTING' WHERE digest=? AND status='PREPARED'",
                                        (record['package_sha256'],)).rowcount
                    _need(changed == 1, 'native_current_start_reservation_CAS')
                started = self._command(plan['argv'])
                _need(started.returncode == 0, 'native_current_start_unknown_inspect_only')
            else:
                _need(row.get('ActiveState') == 'active' and _read(attempt) == raw,
                      'native_current_existing_unit_or_attempt_changed')
            deadline = time.monotonic() + 10
            while True:
                try:
                    result = self._verify_unit(self._inspect(plan['unit']), plan)
                    break
                except ContractError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.25)
            with self.consumer.connect() as c:
                c.execute('BEGIN')
                ordinary_slot(self.consumer, record, c)
            return result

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

    def observe_once(self, record, *, quote_source=public_quotes, collector=collect_native,
                     controller=risk_control):
        """No unbounded JSON read; a fresh file alone cannot sign RUNNING."""
        self._warm_health_pending=None
        record = self.consumer._authoritative(record)
        base = self.consumer.directory/record["package_sha256"]
        gate, snapshot = base/"control/entry_gate.json", None
        cost_optional, cost_samples, snapshot_at, cost_buffer_bad = None, [], None, False
        def remember_cost_response(*row):
            nonlocal cost_buffer_bad
            if (len(row) != 4 or type(row[1]) is not bytes or not 0 < len(row[1]) <= 50000
                    or len(cost_samples) >= 3):
                cost_buffer_bad = True  # Entire optional batch waits; never truncate an ACKed source.
                return
            cost_samples.append(row)
        prior = json.loads(_read(gate)) if gate.exists() else None
        stage = "runtime_inspect"
        try:
            row = self._inspect("qf-native-"+record["run_id"]+".service")
            self._verify_unit(row, self.plan(record))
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
            from executor.native_child_code_adoption_v1 import verify_loaded
            verify_loaded(self,record,loaded)
            stage = "heartbeat_receipt_read"
            heartbeat = json.loads(_read(base/"state/guardian_heartbeat.json", owner=self.limits.uid))
            _need(all(loaded.get(k) == record[k] for k in ("run_id", "package_sha256", "strategy_class",
                  "strategy_sha256", "params_sha256")) and loaded.get("freqtrade_version") == record.get("freqtrade_version_required","2026.9")
                  and loaded.get("dry_run") is True and loaded.get("exchange_credentials_present") is False
                  and heartbeat.get("run_id") == record["run_id"]
                  and type(heartbeat.get("pid")) is int and heartbeat["pid"] == loaded.get("pid")
                  and 0 <= (datetime.now(timezone.utc)-utc(heartbeat["at"])).total_seconds() <= 30,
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
                    if matches and record.get('freqtrade_version_required')=='2026.10':
                        _check_process_engine(pid,record['execution_profile'])
                        from executor.native_child_code_adoption_v1 import verify_process
                        verify_process(self,record,pid)
                        engine=record['execution_profile']['engine']
                        _need(loaded.get('execution_profile_sha256')==record['execution_profile_sha256']
                              and loaded.get('engine_image')==engine['image'] and loaded.get('engine_platform')==engine['platform']
                              and loaded.get('python_entry_sha256')==engine['python_entry_sha256']
                              and loaded.get('sdk_sha256')==engine['sdk_sha256'],'native_actual_loaded_engine_not_bound')
                    alive |= matches
                except (OSError, KeyError, ValueError):
                    continue
            _need(alive, "native_actual_bootstrap_process_not_alive")
            stage = "native_sqlite_read"
            snapshot = collector(base/"state", record)
            snapshot_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            stage = "risk_control"
            # This sink only buffers the very same bounded raw HTTP response.
            # Cost filesystem I/O is deferred until AFTER the old gate is saved.
            quotes = (public_quotes(record["pairs"], observation_sink=remember_cost_response)
                      if quote_source is public_quotes
                      else quote_source(record["pairs"]))
            value = controller(snapshot, quotes, record, prior)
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
                account_adapter = NativeAccountRoot(self.consumer,record,worker_uid=self.limits.uid)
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
                    and native_incident_entry_allowed(account_adapter, account))
            if 'account_gate_scope' in record and account_adapter.incident is not None:
                account_adapter.incident.final_sample_fresh()
        except Exception as exc:
            now = datetime.now(timezone.utc)
            reason = str(exc) if isinstance(exc, ContractError) and re.fullmatch(r"[a-z0-9_]{1,90}", str(exc)) else (
                "native_"+stage+"_"+type(exc).__name__.lower())
            value = dict(prior or {}, schema_version=1, package_sha256=record["package_sha256"],
                run_id=record["run_id"], observed_at=now.isoformat().replace("+00:00", "Z"),
                valid_until=(now+timedelta(seconds=15)).isoformat().replace("+00:00", "Z"),
                reconciliation="UNKNOWN_OR_FAILED", new_entries_allowed=False, reason=reason)
            snapshot = None
            from executor.keyless_test_incident_v1 import FinalSampleExpired
            if not isinstance(exc,FinalSampleExpired):
                with self.consumer.connect() as c:
                    c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?", (record["package_sha256"],))
        _atomic(gate, value)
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
        result = {"control": value, "native_snapshot": snapshot, "live": False,
                  "stage_promotion": "NOT_PERFORMED"}
        if feedback is not None:
            result['feedback'] = feedback
        return result

    def serve(self, record, stop_event, *, local_preflight):
        """Two total failed start attempts per unchanged proof; observe persists.

        No stop/kill/restart command exists here. Supervisor exit lets the original
        15s gate expire while the bot keeps native exits/reconciliation running.
        """
        from executor.keyless_test_incident_v1 import load_optional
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
        failures = int(old.get("start_failures", 0)) if old.get("start_identity_sha256") == start_identity else 0
        while not stop_event.is_set():
            try:
                row = self._inspect("qf-native-"+record["run_id"]+".service")
                if row is None or row.get("ActiveState") != "active":
                    _need(not warm_mode,"native_warm_same_child_missing_no_start")
                    if failures >= 2:
                        self.observe_once(record)  # still closes gate / reads retained ledger
                        stop_event.wait(5)
                        continue
                    try:
                        policy=CONFIG.with_name('native_boot_recovery_v1.json')
                        if os.path.lexists(policy):
                            # Protected deployment only. One attempt per real boot
                            # and previously loaded child generation; retain
                            # original intent and all financial history.
                            from executor.native_recovery_v1 import recover_same_run
                            recover_same_run(self,record)
                            local_preflight=_configuration()['preflight']
                            proof_hash=sha256(_json(local_preflight));failures=0
                            start_identity=_start_identity(self.limits,local_preflight)
                        else:
                            self.start_or_resume(record, local_preflight=local_preflight)
                    except Exception:
                        failures += 1
                        raise
                else:
                    self._verify_unit(row, self.plan(record))
                result = self.observe_once(record)
                if (result["native_snapshot"] is not None
                        and result["control"]["reconciliation"] == "PASS"):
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
            except Exception as exc:
                # Sanitized fixed fault, no command output or credentials.
                reason = str(exc) if isinstance(exc, ContractError) and re.fullmatch(r"[a-z0-9_]{1,90}", str(exc)) else "native_supervisor_exception"
                _atomic(fault, {"reason": reason, "run_id": record["run_id"],
                    "preflight_sha256": proof_hash, "start_identity_sha256":start_identity, "start_failures": failures,
                    "start_branch_paused": failures >= 2, "new_entries_allowed": False})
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
            stop_event.wait(5)


class F70EngineUpgrade:
    """Root-only one F70→2026.10 transition; no new service or remote verb.

    The existing flock spans the operation. SQLite transactions never span a
    stop command or a wait. Unknown sends remain inspect-only; no status reset,
    rollback of money, forced close, expiry extension or repeated stop exists.
    """
    def __init__(self,consumer,*,runner=None,clock=None):
        from executor import account_native_root as a
        self.a=a;self.p=a._isolated_source();self.consumer=consumer
        self.clock=clock or(lambda:datetime.now(timezone.utc))
        self.runner=runner or subprocess.run
        self.work=self.p.CONTROL/'f70_engine_upgrade_v1'

    def _write(self,name,value):
        # Exclusive and private before publication; a partial file means HOLD.
        raw=self.p.post_bytes(value)
        _need(len(raw)<=200000,'engine_upgrade_document_bound')
        _write(self.work/name,raw,mode=0o600)
        fd=os.open(self.work,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)

    def _held(self,c):
        from executor.account_gate_v1 import HELD
        row=c.execute('SELECT COUNT(*) FROM account_gate_intents WHERE scope=? AND state IN (?,?,?,?)',
                      (self.a._F70_SCOPE,*HELD)).fetchone()
        _need(row==(0,),'engine_upgrade_old_intent_still_held')

    def _scope(self,c):
        rows=self.p._rows(c,'SELECT scope,policy_hash,body FROM account_gate_scope WHERE scope=?',(self.a._F70_SCOPE,))
        _need(len(rows)==1 and rows[0]['policy_hash']==self.a.digest({**self.a.POLICY,'signal_ttl_seconds':120}),
              'engine_upgrade_same_account_policy')
        _need(type(rows[0]['body'])is str,'engine_upgrade_original_scope_TEXT_required')
        return rows[0]

    def _old(self):
        rows=None
        with self.consumer.connect()as c:
            rows=self.p._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=?',(self.a._F70_PACKAGE,))
            _need(len(rows)==1,'engine_upgrade_original_F70_missing')
            self._held(c);self._scope(c)
        old=self.a._engine_upgrade_old(self.p._json_sql(rows[0]['record']))
        return rows[0],old

    def _live_f70(self,*,check_gate=True):
        unit='qf-native-'+self.a._F70_RUN+'.service';row=self.p._unit(unit)
        _need(row.get('ActiveState')=='active'and row.get('SubState')=='running'
          and row.get('MainPID')=='3209920'and row.get('ControlPID')=='0'
          and self.p._cgroup_members(unit)=={int(x)for x in self.a._F70_BIRTHS},
          'engine_upgrade_original_child_unit_changed')
        _need(all(self.p._birth(int(pid))==birth for pid,birth in self.a._F70_BIRTHS.items()),
              'engine_upgrade_original_child_birth_changed')
        base=self.consumer.directory/self.a._F70_PACKAGE
        loaded=json.loads(_read(base/'state/loaded_runtime.json',owner=65532))
        _need(loaded.get('run_id')==self.a._F70_RUN and loaded.get('package_sha256')==self.a._F70_PACKAGE
          and loaded.get('freqtrade_version')=='2026.9'and loaded.get('dry_run')is True
          and loaded.get('exchange_credentials_present')is False,'engine_upgrade_original_engine_changed')
        if check_gate:
            gate=json.loads(_read(base/'control/entry_gate.json'))
            _need(gate.get('reconciliation')=='PASS'and gate.get('run_id')==self.a._F70_RUN
              and gate.get('package_sha256')==self.a._F70_PACKAGE
              and 0<=(self.clock()-utc(gate['observed_at'])).total_seconds()<=15
              and self.clock()<utc(gate['valid_until']),'engine_upgrade_old_gate_not_fresh')

    def readiness(self,spec):
        """All evidence is fixed Root input; no producer self-certified gate."""
        from executor.intake_v1 import unpack,validate_contents
        from producer.contract_v1 import canonical,identity_hash,verify,validate_manifest
        from executor.native_prepare_profile import prepare_profile
        fields={'schema_version','reason','package_sha256','native_profile_sha256','readiness_sha256',
                'parent_pid','parent_birth','receiver_intake_sha256','release_sha256',
                'original_runtime_sha256','next_runtime_sha256'}
        _need(type(spec)is dict and set(spec)==fields and spec['schema_version']==1
          and spec['reason']=='ENGINE_UPGRADE'and all(type(spec[k])is str and HEX.fullmatch(spec[k])
          for k in('package_sha256','native_profile_sha256','readiness_sha256','receiver_intake_sha256','release_sha256',
                   'original_runtime_sha256','next_runtime_sha256'))
          and spec['package_sha256']!=self.a._F70_PACKAGE and type(spec['parent_pid'])is int
          and spec['parent_pid']>1 and type(spec['parent_birth'])is int and spec['parent_birth']>0,
          'engine_upgrade_fixed_spec_required')
        _need(os.geteuid()==0 and self.consumer.directory==self.p.BASE
          and self.consumer.db==self.p.BASE/'consumer.sqlite3','engine_upgrade_fixed_Root_consumer')
        self.p.root_tree(self.p.CONTROL)
        raw=self.p.protected(self.p.CONTROL/'f70_engine_upgrade_readiness_v1.json',50000,private=True)
        _need(self.p.sha(raw)==spec['readiness_sha256'],'engine_upgrade_readiness_pin')
        ready=self.p.parse(raw)
        _need(set(ready)=={'schema_version','package_sha256','signed_evidence_sha256','frozen_input_sha256',
          'analyses','receiver_intake_sha256','release_sha256','TEST','LIVE'}
          and ready['schema_version']==1 and ready['package_sha256']==spec['package_sha256']
          and ready['receiver_intake_sha256']==spec['receiver_intake_sha256']
          and ready['release_sha256']==spec['release_sha256']and ready['TEST']is True and ready['LIVE']is False
          and type(ready['frozen_input_sha256'])is str and HEX.fullmatch(ready['frozen_input_sha256']),
          'engine_upgrade_receiver_and_package_not_ready')
        with self.consumer.intake.connect()as c:
            row=c.execute('SELECT status,manifest,archive FROM packages WHERE digest=?',(spec['package_sha256'],)).fetchone()
        _need(row is not None and row[0]in('VERIFIED','DRYRUN')and bool(row[2]),'engine_upgrade_verified_full_package_required')
        manifest,files=unpack(row[2]);validate_manifest(manifest,now=self.clock())
        _need(manifest['test']is True and canonical(manifest)==row[1]
          and identity_hash(manifest)==spec['package_sha256'],'engine_upgrade_signed_TEST_package')
        verify(manifest,self.consumer.intake.key(manifest['producer_id']));validate_contents(manifest,files)
        evidence=self.p.parse(files['evidence.json'])
        _need(evidence['freqtrade_version']=='2026.10'and evidence['decision']=='TEST'
          and evidence['lookahead']==evidence['recursive']=='PASS'
          and type(evidence['trade_count'])is int and evidence['trade_count']>=10
          and self.p.sha(files['evidence.json'])==ready['signed_evidence_sha256'],
          'engine_upgrade_real_same_input_analyses_required')
        _need(set(ready['analyses'])=={'lookahead','recursive'},'engine_upgrade_analysis_pair')
        for tag,item in ready['analyses'].items():
            _need(set(item)=={'input_binding_sha256','returncode','argv','stdout','stderr','artifact','execution'}
              and item['input_binding_sha256']==ready['frozen_input_sha256']
              and type(item['returncode'])is int and item['returncode']==0
              and type(item['argv'])is list and item['argv'][:3]==['-m','freqtrade',tag+'-analysis'],
              'engine_upgrade_analysis_execution_binding')
            self.p._pin_row(item['execution'])
            execution=self.p.parse(self.p.protected(self.p.CONTROL/('f70_'+tag+'.execution.json'),
              50000,pin=item['execution'],private=True))
            invocation=execution['invocation'];result=execution['result'];frozen=invocation['input_binding']
            _need(execution['status']=='EXITED'and invocation['argv']==item['argv']
              and execution['binding']==self.p.sha(self.p.canonical(invocation))==result['invocation_binding']
              and self.p.sha(self.p.canonical(frozen))==ready['frozen_input_sha256']
              and frozen['data_sha256']==evidence['data_sha256']
              and frozen['strategy_sha256']==manifest['files']['strategy.py']['sha256']
              and invocation['attempt_id']==result['attempt_id']
              and type(result['exit_code'])is int and result['exit_code']==0
              and not result.get('timed_out')and not result.get('resource_stop'),
              'engine_upgrade_original_analysis_execution_required')
            output=[]
            for stream in('stdout','stderr'):
                self.a._isolated_file_pin(item[stream],allow_empty=True)
                _need(item[stream]['sha256']==result[stream+'_sha256'],'engine_upgrade_analysis_log_binding')
                output.append(self.p.protected(self.p.CONTROL/('f70_'+tag+'.'+stream),
                  8*1024**2,pin=item[stream],private=True,empty=True).decode('utf-8'))
            if tag=='lookahead':
                import csv,io
                self.p._pin_row(item['artifact'])
                rawcsv=self.p.protected(self.p.CONTROL/'f70_lookahead.csv',50000,pin=item['artifact'],private=True)
                _need(any(row.get('sha256')==item['artifact']['sha256']for row in result['artifacts']),
                      'engine_upgrade_analysis_csv_not_from_execution')
                rows=list(csv.DictReader(io.StringIO(rawcsv.decode('utf-8'))))
                _need(len(rows)==1 and rows[0].get('strategy')==manifest['strategy_class']
                  and rows[0].get('has_bias')=='False'and int(rows[0].get('total_signals','0'))>0
                  and rows[0].get('biased_entry_signals')==rows[0].get('biased_exit_signals')=='0'
                  and rows[0].get('biased_indicators')in('',None),'engine_upgrade_lookahead_not_passed')
            else:
                text='\n'.join(output)
                _need(item['artifact']is None and 'No variance on indicator(s) found due to recursive formula.'in text
                  and 'No lookahead bias on indicators found.'in text and 'Recursive Analysis'not in text
                  and '=> found lookahead in indicator'not in text,'engine_upgrade_recursive_not_passed')
        profile=self.p.CONTROL/'f70_next_native_profile_v1.json'
        profile_raw=self.p.protected(profile,16384,private=True)
        _need(self.p.sha(profile_raw)==spec['native_profile_sha256'],'engine_upgrade_native_profile_pin')
        _,old=self._old();cfg=self.p.parse(profile_raw)
        for relative,pin in self.a._F70_ACTUAL_SOURCE_PINS.items():
            self.p.protected(Path(self.a._F70_ACTUAL_SDK_ROOT)/relative,200000,pin=pin)
        self.p.protected(self.consumer.directory/self.a._F70_PACKAGE/'input/strategies/strategy.py',5000,
          pin={'bytes':2612,'sha256':'33b00927c6255872395be813d40c29f7a5b6dfab187f198b1254013f8786101f'})
        _need(all(cfg[k]==old['account_gate_scope'][k]for k in('environment','exchange','account_id','signal_ttl_seconds'))
          and cfg['legacy_run_ids']==[]and cfg['daily_diagnostic']is False,'engine_upgrade_same_account_profile')
        from executor.native_prepare_profile import execution_run_id
        prepare_profile(profile,owner=0,record={'mode':'DRYRUN','freqtrade_version_required':'2026.10',
          'run_id':execution_run_id(spec['package_sha256'],'2026.10'),'package_sha256':spec['package_sha256'],
          'pairs':self.p.parse(files['config_fragment.json'])['pairs'],'expires_at':manifest['expires_at']},
          manifest=manifest,now=self.clock())
        return profile

    def _quiet(self,unit,*,clean=False):
        row=self.p._unit(unit)
        _need(row.get('LoadState')in('loaded','not-found')and row.get('ActiveState')in('inactive','failed')
          and row.get('MainPID')==row.get('ControlPID')=='0'and not self.p._cgroup_members(unit),
          'engine_upgrade_unit_not_quiet')
        if row['LoadState']=='loaded':
            _need(row.get('Restart')=='no'and row.get('Transient')=='yes'
              and all(row.get(k)==''for k in('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure',
                'PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),'engine_upgrade_auto_revive_source')
        if clean:
            if row['LoadState']=='not-found':
                _need(unit=='qf-native-'+self.a._F70_RUN+'.service','engine_upgrade_gc_only_original_F70')
                self._gc_stop_boundary()
            else:
                q=self.runner(['/usr/bin/systemctl','show',unit,'--property=Result,ExecMainCode,ExecMainStatus','--no-pager'],
                  capture_output=True,timeout=4,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
                _need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'engine_upgrade_exit_unknown')
                exitrow=dict(line.split('=',1)for line in q.stdout.decode().splitlines()if'='in line)
                _need(exitrow=={'Result':'success','ExecMainCode':'1','ExecMainStatus':'0'},'engine_upgrade_cleanup_exit_not_clean')
        return row

    def _gc_stop_boundary(self):
        """Explicit safe-stop boundary for this captured GC, not exitcode=0.

        The unchanged child guard adds all retired births/whole-UID checks.
        Repeated checks during finalization compare both actual stopped DBs;
        account observation is in the consumer DB and cannot change this pair.
        """
        evidence=self.a._engine_upgrade_gc_evidence(self.consumer,current_work=True)
        _,old=self._old();snapshot=self._flat(old);logical={}
        state=self.consumer.directory/self.a._F70_PACKAGE/'state'
        for name in self.p.STATE_NAMES:
            with self.p.readonly_db(state/name,65532,historical_quiet=True)as c:
                _need(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)],
                      'engine_upgrade_gc_current_database_integrity')
                logical[name]=self.p.sha(self.p.post_bytes(self.p.dump_connection(c)))
        current={'logical':logical,'snapshot_sha256':snapshot['snapshot_sha256']}
        prior=getattr(self,'_gc_boundary_snapshot',None)
        _need(prior is None or prior==current,'engine_upgrade_gc_stopped_databases_changed')
        self._gc_boundary_snapshot=current;self._gc_evidence=evidence

    def resume_stopped_gc(self):
        """Finish the one already-sent F70 stop; never send a service command."""
        _need(set(p.name for p in self.work.iterdir())==
          {'INTENT.json','PARENT_STOP_SENT.json','FENCE_CONFIRMED.json','CHILD_STOP_SENT.json'},
          'engine_upgrade_gc_existing_finalize_inspect_only')
        self.a._engine_upgrade_gc_evidence(self.consumer,current_work=True)
        _need(self.p._proc_read(Path('/proc/sys/kernel/random/boot_id'),100).decode().strip()==
          '71259fa8-1ce1-4f3d-9610-c5b7ce23bee5','engine_upgrade_gc_resume_original_boot')
        intent=self.p.parse(self.p.protected(self.work/'INTENT.json',200000,private=True))
        spec=intent['spec'];self.readiness(spec);row,old=self._old()
        _need(row['status']=='RUNNING'and {k:self.p.typed(v)for k,v in row.items()}==intent['original_row'],
          'engine_upgrade_gc_original_row_not_running')
        _need(not os.path.lexists(self.p.CONTROL/self.a._F70_STOP_NAME),
              'engine_upgrade_gc_stop_certificate_already_exists')
        prior=self.p.parse(self.p.protected(self.work/'FENCE_CONFIRMED.json',200000,private=True))['prior_risk']
        with open(self.consumer.directory/'single_bot.lock','a')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            self._quiet('qf-native-supervisor.service');self._child_quiet()
            self._write('GC_FINALIZE_INTENT.json',{'reason':'ENGINE_UPGRADE','basis':self.a._F70_GC_BASIS,
              'gc_evidence':self._gc_evidence,'no_service_commands':True,'LIVE':False})
            result=self._finalize_stopped(row,old,prior)
            self._write('GC_FINALIZE_RESULT.json',{'stop_sha256':self.p.sha(self.p.post_bytes(result)),
              'no_service_commands':True,'LIVE':False})
            return result

    def _child_quiet(self):
        self._quiet('qf-native-'+self.a._F70_RUN+'.service',clean=True)
        for pid,birth in self.a._F70_BIRTHS.items():
            try:_need(self.p._birth(int(pid))!=birth,'engine_upgrade_original_child_birth_live')
            except FileNotFoundError:pass
        # Includes all UID writers and all eleven old-history tokens, not just
        # the bot PID; ref3's ordinary guard repeats this after start and view.
        _,old=self._old();ref=self.a._isolated_reference(self.consumer,old)
        _need(not self.a._isolated_kernel(ref,old,'native_slot',65532),'engine_upgrade_extra_UID_writer')

    def _flat(self,old):
        value=collect_native(self.consumer.directory/self.a._F70_PACKAGE/'state',old)
        _need(not any(bool(t['is_open'])for t in value['trades'])
          and not any(bool(o['ft_is_open'])or o['status']=='open'for o in value['orders']),
          'engine_upgrade_wait_natural_flat')
        with self.consumer.connect()as c:self._held(c)
        return value

    def inspect(self):
        # No actuator and no automatic interpretation of an unknown send.
        return {'parent':self.p._unit('qf-native-supervisor.service'),
          'child':self.p._unit('qf-native-'+self.a._F70_RUN+'.service'),
          'evidence_files':sorted(x.name for x in self.work.iterdir())if self.work.exists()else[],
          'run':self._old()[0],'actuators':False,'LIVE':False}

    def stop_once(self,spec):
        """One send per service. A prior intent requires explicit inspection."""
        import time
        profile=self.readiness(spec);row,old=self._old()
        _need(row['status']=='RUNNING','engine_upgrade_original_RUN_not_running')
        _need(not self.work.exists(),'engine_upgrade_existing_attempt_inspect_only')
        self.work.mkdir(mode=0o700);self.p.root_tree(self.work)
        with open(self.consumer.directory/'single_bot.lock','a')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            parent=self.p._unit('qf-native-supervisor.service')
            _need(parent.get('MainPID')==str(spec['parent_pid'])and self.p._birth(spec['parent_pid'])==spec['parent_birth'],
              'engine_upgrade_parent_preimage_changed')
            self._live_f70()
            self._write('INTENT.json',{'spec':spec,'original_row':{k:self.p.typed(v)for k,v in row.items()},
              'profile_sha256':spec['native_profile_sha256'],'LIVE':False})
            for unit,marker in(('qf-native-supervisor.service','PARENT_STOP_SENT.json'),):
                self._write(marker,{'unit':unit,'at':self.clock().isoformat(),'one_send_only':True})
                q=self.runner(['/usr/bin/systemctl','stop','--no-block',unit],capture_output=True,timeout=6,
                  env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
                _need(q.returncode==0 and not q.stderr,'engine_upgrade_parent_stop_unknown_inspect_only')
            deadline=time.monotonic()+30
            while True:
                try:self._quiet('qf-native-supervisor.service');break
                except ContractError:
                    _need(time.monotonic()<deadline,'engine_upgrade_parent_stop_pending_inspect_only');time.sleep(.25)
            prior=json.loads(_read(self.consumer.directory/self.a._F70_PACKAGE/'control/entry_gate.json'))
            _need(prior['run_id']==self.a._F70_RUN and prior['package_sha256']==self.a._F70_PACKAGE
              and prior['reconciliation']=='PASS','engine_upgrade_original_gate_basis_unknown')
            while self.clock()<utc(prior['valid_until']):
                _need(time.monotonic()<deadline+20,'engine_upgrade_gate_expiry_unknown');time.sleep(.25)
            self._flat(old)  # An open position/order means HOLD; never force-close.
            self._live_f70(check_gate=False)
            self._write('FENCE_CONFIRMED.json',{'prior_risk':prior,'at':self.clock().isoformat()})
            unit='qf-native-'+self.a._F70_RUN+'.service'
            self._write('CHILD_STOP_SENT.json',{'unit':unit,'at':self.clock().isoformat(),'one_send_only':True})
            q=self.runner(['/usr/bin/systemctl','stop','--no-block',unit],capture_output=True,timeout=6,
              env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
            _need(q.returncode==0 and not q.stderr,'engine_upgrade_child_stop_unknown_inspect_only')
            deadline=time.monotonic()+60
            while True:
                try:self._child_quiet();break
                except ContractError:
                    _need(time.monotonic()<deadline,'engine_upgrade_cleanup_pending_inspect_only');time.sleep(.25)
            return self._finalize_stopped(row,old,prior)

    def _finalize_stopped(self,row,old,prior):
        from executor.account_gate_v1 import AccountGate,POLICY,digest,encoded,stamp
        self._quiet('qf-native-supervisor.service');self._child_quiet()
        snapshot=self._flat(old);databases={};state=self.consumer.directory/self.a._F70_PACKAGE/'state'
        for name in self.p.STATE_NAMES:
            with self.p.readonly_db(state/name,65532,historical_quiet=True)as c:logical=self.p.dump_connection(c)
            raw=self.p.post_bytes(logical);self._write(name+'.final.logical.json',logical)
            files={}
            for suffix in('','-wal','-shm','-journal'):
                path=state/(name+suffix)
                if not os.path.lexists(path):continue
                b=self.p.protected(path,160000000,owner=65532,empty=bool(suffix))
                files[path.name]={'bytes':len(b),'sha256':self.p.sha(b)}
            databases[name]={'logical':{'bytes':len(raw),'sha256':self.p.sha(raw)},'files':files}
        now=self.clock();quotes=public_quotes(old['pairs']);now=self.clock()
        final=risk_control(snapshot,quotes,old,prior,now=now)
        final.update(new_entries_allowed=False,reason='ENGINE_UPGRADE_STOPPED')
        with self.consumer.connect()as c:before=self._scope(c);self._held(c)
        scope=old['account_gate_scope'];gate=AccountGate(self.consumer.db,environment='TEST',exchange=scope['exchange'],
          account_id=scope['account_id'],policy={**POLICY,'signal_ttl_seconds':120},clock=self.clock)
        observation={'environment':'TEST','exchange':scope['exchange'],'account_id':scope['account_id'],
          'source_kind':'SIMULATOR_ALL_RUNS','source_sha256':digest({'record_sha256':self.a._F70_RECORD_SHA,
          'databases':databases,'final_risk':final,'snapshot_sha256':snapshot['snapshot_sha256']}),
          'observed_at':final['observed_at'],'equity':final['equity'],'position_margin':'0','pair_notionals':{},
          'unknown_orders':0,'reconciled':True,'execution_version':scope['source_commit']}
        gate.observe_account(observation)  # Existing row/peak/day state, no bootstrap.
        self._quiet('qf-native-supervisor.service');self._child_quiet()
        _need(self._flat(old)['snapshot_sha256']==snapshot['snapshot_sha256'],
              'engine_upgrade_final_collector_changed')
        for item in databases.values():
            for name,pin in item['files'].items():self.a._isolated_file(state/name,pin,65532)
        with self.consumer.connect()as c:
            c.execute('BEGIN IMMEDIATE');self._held(c);after=self._scope(c)
            ref=self.a._isolated_reference(self.consumer,old)
            self.a._isolated_stream_root(c,old,ref,recheck_current=True)
            changed=c.execute("UPDATE runs SET status='STOPPED' WHERE digest=? AND run_id=? AND status=? AND prepared_at=? AND record=?",
              (row['digest'],row['run_id'],row['status'],row['prepared_at'],row['record'])).rowcount
            _need(changed==1,'engine_upgrade_STOPPED_CAS_changed')
            stopped=dict(row,status='STOPPED');stopped={k:self.p.typed(v)for k,v in stopped.items()}
        certificate={'schema_version':1,'kind':self.a._F70_KIND,'reason':'ENGINE_UPGRADE',
          'run_id':self.a._F70_RUN,'package_sha256':self.a._F70_PACKAGE,'record_sha256':self.a._F70_RECORD_SHA,
          'reference2':self.a._F70_REF2_PIN,'stopped_at':stamp(now),'pid_births':self.a._F70_BIRTHS,
          'quiet':True,'clean_exit':True,'no_auto_revive':True,'databases':databases,'snapshot':snapshot,
          'prior_risk':prior,'final_risk':final,'quotes':{p:{k:str(v)for k,v in q.items()}for p,q in quotes.items()},
          'initial_equity':final['equity'],'account_scope_before':before,'account_scope_final':after,'row':stopped,
          'financial_reconciliation':'UNVERIFIED_HISTORY_RETAINED','restore_authorized':False,'LIVE':False}
        if hasattr(self,'_gc_evidence'):
            certificate.pop('clean_exit')
            certificate.update(schema_version=2,stop_boundary_verified=True,clean_basis=self.a._F70_GC_BASIS,
              exec_status='UNKNOWN_UNIT_GC',gc_evidence=self._gc_evidence)
        self.a._engine_upgrade_stop(self.consumer,certificate)
        _write(self.p.CONTROL/self.a._F70_STOP_NAME,self.p.post_bytes(certificate),mode=0o600)
        self._write('STOPPED.json',{'stop_sha256':self.p.sha(self.p.post_bytes(certificate)),'LIVE':False})
        return certificate

    def _replace_exact(self,path,before,after,mode):
        """Only called for this new run's two files or the fixed config CAS."""
        import tempfile
        _need(self.p.protected(path,50000)==before,'engine_upgrade_file_CAS_changed')
        fd,tmp=tempfile.mkstemp(prefix='.f70-upgrade-',dir=path.parent)
        try:
            with os.fdopen(fd,'wb')as out:
                os.fchmod(out.fileno(),mode);out.write(after);out.flush();os.fsync(out.fileno())
            os.replace(tmp,path)
            directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:os.fsync(directory)
            finally:os.close(directory)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)

    def prepare_next(self,spec):
        """Capital inheritance is an executor derivation, never a new signature."""
        profile=self.readiness(spec);self._quiet('qf-native-supervisor.service');self._child_quiet()
        raw=self.p.protected(self.p.CONTROL/self.a._F70_STOP_NAME,200000,private=True)
        stop=self.p.parse(raw);self.a._engine_upgrade_stop(self.consumer,stop)
        _need(raw==self.p.post_bytes(stop),'engine_upgrade_stop_canonical')
        _need(self._old()[0]['status']=='STOPPED','engine_upgrade_old_slot_not_released')
        with open(self.consumer.directory/'single_bot.lock','a')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            cfgraw=self.p.protected(CONFIG,50000,private=True)
            _need(self.p.sha(cfgraw)==spec['original_runtime_sha256']
              and self.p.parse(cfgraw)['selected_package_sha256']==self.a._F70_PACKAGE,
              'engine_upgrade_original_selection_changed')
            _need(not os.path.lexists(self.work/'WALLET_DERIVATION_INTENT.json'),
                  'engine_upgrade_preparation_unknown_inspect_only')
            prepared=self.consumer.prepare(spec['package_sha256'],now=self.clock(),native_profile=profile)
            record=self.consumer._authoritative(prepared)
            _need(not prepared['resumed'],'engine_upgrade_existing_preparation_requires_inspection')
            _need(self.a._isolated_scope(record)==self.a._F70_SCOPE,'engine_upgrade_account_changed')
            base=self.consumer.directory/record['package_sha256'];unit='qf-native-'+record['run_id']+'.service'
            u=self.p._unit(unit)
            _need(u.get('LoadState')=='not-found'and not self.p._cgroup_members(unit)
              and not any((base/'state'/name).exists()for name in('trades.dryrun.sqlite','entry_attempts.sqlite3','loaded_runtime.json')),
              'engine_upgrade_new_run_already_started')
            (base/'control').mkdir(mode=0o755)
            _write(base/'control/entry_gate.json',_json({'schema_version':1,'run_id':record['run_id'],
              'package_sha256':record['package_sha256'],'reconciliation':'UNKNOWN',
              'new_entries_allowed':False,'reason':'ENGINE_UPGRADE_WAIT_ORIGINAL_OBSERVER'}))
            original=self.p.protected(base/'input/config.json',50000)
            oldbinding=self.p.protected(base/'input/binding.json',50000)
            conf=self.p.parse(original);equity=self.a.number(stop['initial_equity']);wallet=float(equity)
            _need(self.a.Decimal(str(wallet))==equity,'engine_upgrade_wallet_precision_loss')
            _need(conf['dry_run_wallet']==500,'engine_upgrade_unexpected_new_default')
            conf['dry_run_wallet']=wallet;newconfig=_json(conf)
            new=dict(record,config_sha256=sha256(newconfig),engine_upgrade_f70_v1={
              'stop_sha256':self.p.sha(raw),'previous_run_id':self.a._F70_RUN,
              'initial_equity':stop['initial_equity'],'scope':self.a._F70_SCOPE})
            from producer.contract_v1 import canonical
            binding=canonical(new)
            self._write('WALLET_DERIVATION_INTENT.json',{'package_sha256':spec['package_sha256'],
              'original_record_sha256':sha256(canonical(record)),'new_record_sha256':sha256(binding),
              'original_config_sha256':sha256(original),'new_config_sha256':sha256(newconfig),
              'stop_sha256':self.p.sha(raw),'LIVE':False})
            _write(self.work/'NEW_DEFAULT_CONFIG.original',original,mode=0o600)
            _write(self.work/'NEW_DEFAULT_BINDING.original',oldbinding,mode=0o600)
            # If either replace or SQL commit is unknown, no ref3 is published:
            # the mandatory admission guard then keeps this run unstartable.
            self._replace_exact(base/'input/config.json',original,newconfig,0o444)
            self._replace_exact(base/'input/binding.json',oldbinding,binding,0o444)
            with self.consumer.connect()as c:
                c.execute('BEGIN IMMEDIATE');self._held(c)
                changed=c.execute("UPDATE runs SET record=? WHERE digest=? AND run_id=? AND status='PREPARED' AND record=?",
                  (binding,record['package_sha256'],record['run_id'],canonical(record))).rowcount
                _need(changed==1,'engine_upgrade_wallet_record_CAS_changed')
            self.consumer._authoritative(new)
            old=self.a._engine_upgrade_old(self.p._json_sql(stop['row']['record']))
            ref=self.a._isolated_reference(self.consumer,old)
            derived=dict(ref,schema_version=3,target_record=new,
              rows=sorted(ref['rows']+[stop['row']],key=lambda x:x['digest']),
              databases={**ref['databases'],**{self.a._F70_RUN+'/'+k:v for k,v in stop['databases'].items()}},
              pid_births={**ref['pid_births'],**self.a._F70_BIRTHS},
              engine_upgrade={'reference2':self.a._F70_REF2_PIN,'stop':stop})
            with self.consumer.connect()as c:
                c.execute('BEGIN')
                row=c.execute('SELECT prepared_at FROM runs WHERE digest=?',(new['package_sha256'],)).fetchone()
                derived['target_prepared_at']=row[0]
                schema=self.p._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
                def rows(name):
                    return iter(self.p._rows(c,'SELECT * FROM "'+name+'" ORDER BY '+','.join(self.a._ISOLATED_TABLES[name])))
                derived['root_summary']=self.a._isolated_summary(schema,rows,new,shared_scope=True)
            refraw=self.p.post_bytes(derived)
            _need(len(refraw)<=200000,'engine_upgrade_reference_bound')
            path=self.p.CONTROL/self.a._F70_REF3_NAME
            _write(path,refraw,mode=0o600)
            _write(self.p.CONTROL/(self.a._F70_REF3_NAME+'.sha256'),(sha256(refraw)+'\n').encode(),mode=0o600)
            directory=os.open(self.p.CONTROL,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:os.fsync(directory)
            finally:os.close(directory)
            self.a._engine_upgrade_reference(self.consumer,new)
            with self.consumer.connect()as c:
                c.execute('BEGIN')
                self.a._isolated_history_guard(self.consumer,new,c,derived,stage='native_slot',uid=65532)
            self._write('PREPARED_NEXT.json',{'record_sha256':sha256(binding),'reference_sha256':sha256(refraw),'LIVE':False})
            return new

    def select_next(self,spec,record):
        """Fixed config CAS only; ordinary original Native service starts it."""
        self.readiness(spec);self._quiet('qf-native-supervisor.service');self._child_quiet()
        newraw=self.p.protected(self.p.CONTROL/'f70_next_native_runtime_v1.json',50000,private=True)
        _need(self.p.sha(newraw)==spec['next_runtime_sha256'],'engine_upgrade_next_runtime_pin')
        cfg=self.p.parse(newraw)
        _need(set(cfg)=={'selected_package_sha256','limits','preflight'}
          and cfg['selected_package_sha256']==spec['package_sha256']==record['package_sha256'],
          'engine_upgrade_selection_identity')
        supervisor=NativeSupervisor(self.consumer,NativeLimits(**cfg['limits']))
        plan=supervisor.plan(record)
        supervisor._preflight(record,plan,cfg['preflight']);supervisor._firewall()
        supervisor._quota(self.consumer.directory/record['package_sha256']/'state')
        with open(self.consumer.directory/'single_bot.lock','a')as lock:
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
            ref=self.a._isolated_reference(self.consumer,record)
            with self.consumer.connect()as c:
                c.execute('BEGIN')
                self.a._isolated_history_guard(self.consumer,record,c,ref,stage='native_slot',uid=65532)
            before=self.p.protected(CONFIG,50000,private=True)
            _need(self.p.sha(before)==spec['original_runtime_sha256']
              and self.p.parse(before)['selected_package_sha256']==self.a._F70_PACKAGE,
              'engine_upgrade_selection_CAS_changed')
            self._write('SELECT_NEXT_INTENT.json',{'before_sha256':sha256(before),'after_sha256':sha256(newraw),'LIVE':False})
            self._replace_exact(CONFIG,before,newraw,0o600)
            self._write('SELECTED_NEXT.json',{'config_sha256':sha256(newraw),'start_sent':False,'LIVE':False})
        return {'selected_package_sha256':record['package_sha256'],'start_sent':False,'LIVE':False}


def _configuration():
    _need(os.geteuid() == 0 and CONFIG.stat().st_mode & 0o077 == 0,
          "native_protected_main_config_required")
    cfg = json.loads(_read(CONFIG))
    _need(set(cfg) == {"selected_package_sha256", "limits", "preflight"}, "native_config_fields")
    _need(type(cfg["selected_package_sha256"]) is str and HEX.fullmatch(cfg["selected_package_sha256"]),
          "native_selected_package_identity")
    if os.path.lexists(CONFIG.with_name('native_boot_recovery_v1.json')):
        from executor.native_recovery_v1 import configuration_policy
        configuration_policy(cfg)
    return cfg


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
    directory = ROOT/"14_ledgers/research_consumer_v1"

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
    supervisor = NativeSupervisor(consumer, NativeLimits(**cfg["limits"]))
    from executor import freqtrade_supervisor as reviewed
    from executor.native_child_code_adoption_v1 import collector_pin
    _need(supervisor.limits.collector_source_sha256 != UNBOUNDED_COLLECTOR_V2
          and sha256(_read(Path(reviewed.__file__))) == collector_pin(supervisor,record),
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
    cfg = _configuration()
    from executor.intake_v1 import Intake
    consumer = Consumer(Intake(ROOT/"14_ledgers/research_intake_v1"), ROOT/"14_ledgers/research_consumer_v1")
    record = consumer.prepare(cfg["selected_package_sha256"])
    supervisor = NativeSupervisor(consumer, NativeLimits(**cfg["limits"]))
    from dataclasses import replace
    parent = NativeSupervisor(consumer, replace(supervisor.limits, memory_bytes=256*1024**2,
                                               cpu_millis=250, pids=32))
    parent._cgroup(os.getpid(), "/system.slice/qf-native-supervisor.service")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    supervisor.serve(record, stop, local_preflight=cfg["preflight"])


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
