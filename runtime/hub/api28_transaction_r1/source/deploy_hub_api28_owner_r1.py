"""R4-r2 candidate inheriting R3 recovery; independent binding review pending; inert unless explicitly applied on Hub.

No API/daemon imports, SSH, signer, task/result/fee writes or daemon restart.
The independent review of this deployer must bind these exact source bytes.
"""
from __future__ import annotations

import argparse
import copy
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time

ROOT = Path('/opt/quant-fabric')
BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/api-inventory-b24b1729a4c3ad818827202929281d5c75bb2be26ea76d2d4e23f1742f969858')
SCOPE_DIR = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1/review-v2'
MAIN = ROOT / '06_services/cloud-hub-api/main.py'
BOOT = ROOT / '10_scripts/research_consumer_bootstrap.py'
OLD_OWNER = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/api-guard-binding-r4-r2/consumer_owner_scope.json')
DAEMON_LOADED_OWNER = SCOPE_DIR / 'consumer_owner_scope.json'
SCOPE = SCOPE_DIR / 'consumer_migration_scope.json'
NEW_OWNER = BASE / 'consumer_owner_scope.json'
OBSERVER_LOCK = Path('/run/lock/quant-fabric-research-observer.lock')
CLAIM_LOCK = ROOT / '14_ledgers/task_claim.lock'
APIS = ('cloud-hub-api.service', 'cloud-hub-api-tls.service')
DAEMON = 'quant-fabric-self-operating-daemon.service'
CROND = 'crond.service'
CRON = Path('/etc/cron.d/quant-fabric-research-observer')
OLD_MAIN_SHA = '3d7b30de943a0dcc6971aec8752bcc764712c15ecda153ba1e1488be8dd4e407'
NEW_MAIN_SHA = '5c897a45dcb89cbf2a04b8f4010c251088533df3141fda3991e6ec7ee7b0f0d6'
DAEMON_LOADED_OWNER_SHA = '5fb6bdd6ea78514ef66a401c0b3359156cdbcfc56095d69663f51a15a785b187'
OLD_OWNER_SHA = '3a2c0c84d2a043bd6d58f52d3100a5bef1930ad389110279e57f008d7653c92a'
NEW_OWNER_SHA = '0d55e582c737abc55b127936bac7c9a711d6f88f1720bde64b0dde3bd614331c'
BOOT_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
SCOPE_SHA = 'f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3'
MANIFEST_SHA = '687b8fa72ae5e57e5afe97b6f8a7748a6b66bad031b04958abef3618fdafd343'
BINDING_REVIEW_SHA = '5d847537597e9f36948b7f7dd42d7a6886ebf9256bbcbf4adb8bfd64a0193e0a'
SOURCE_REVIEW_SHA = 'd7f175dd487033d1623d22df31146058dbde833c55f34af98ffe4752b3460d01'
LAUNCHERS = (
    (Path('/opt/quant-fabric/06_services/cloud-hub-api/run.sh'), 'run.sh', 'f3023e79dc30be015c8e0245da64642ae2c53819e01f23005b0fc04db1008580', '94207e0bf9f390dcb42d1357d7d49413b07571f6240f811c987fecdd5ad9687b'),
    (Path('/opt/quant-fabric/06_services/cloud-hub-api/run-tls.sh'), 'run-tls.sh', '17ff5618dcf996e0841442b5d4ca2a64b526b20fbf815932eda8c4ce9eafd247', '6c0a9ab83d12ef9381115c446485410489b12671a93865c73028b419331c6478'),
    (Path('/etc/cron.d/quant-fabric-research-observer'), 'quant-fabric-research-observer', '4e414e10f881e1cd8d7cf51c20ec13d17ad448adf7be3cdf38a01d35f52b35bd', '68b9b936c85845b0f7d39d5eb71326e9b8e836bcf0d458be2bfe4658c90fdb5e'),
    (Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'), 'consumer-migration.conf', 'a749fc59ff52694385dcc93966f4e5a43f068c7fc4c8c074b1b4f57c8442500f', '5d1e766a574f4ee80bdd6417a2ace8696967b3b71ed6a6e0475f25e1a613d7c9'),
)

API_SCOPE = BASE / 'consumer_migration_scope.json'
API_SCOPE_SHA = '1a58e02bf783d9c25f6c0b3eb381c3a9ca4b528d198f5428b68904a762dcc616'


class Refuse(RuntimeError):
    """Messages contain fixed diagnostic codes, never command output/secrets."""


def require(ok, code):
    if not ok:
        raise Refuse(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require_final_binding():
    pins = [NEW_MAIN_SHA, NEW_OWNER_SHA, MANIFEST_SHA, BINDING_REVIEW_SHA,
            *(row[3] for row in LAUNCHERS)]
    require(all(isinstance(pin, str) and len(pin) == 64 and
                all(c in '0123456789abcdef' for c in pin) for pin in pins),
            'r4_r2_final_binding_review_pending')


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def now():
    return datetime.now(timezone.utc).isoformat()


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require(parsed.tzinfo is not None, 'timestamp_timezone_missing')
        return parsed.timestamp()
    except (TypeError, ValueError, AttributeError):
        raise Refuse('invalid_timestamp') from None


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def physical(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path, 'symlink_or_nonphysical_path')
    return path


def read(path, limit=2 * 1024 * 1024):
    path = physical(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= limit, 'not_bounded_single_regular_file')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit, 'read_bound')
        return raw
    finally:
        os.close(fd)


def checked(path, pin):
    raw = read(path)
    require(sha(raw) == pin, 'source_hash_mismatch:' + str(path))
    return raw


def immutable(path, raw, mode=0o600):
    path = physical(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


@dataclass
class Image:
    raw: bytes
    dev: int
    ino: int
    mode: int
    uid: int
    gid: int
    mtime: int
    ctime: int

    @classmethod
    def capture(cls, path):
        before = physical(path).stat()
        raw = read(path)
        after = path.stat()
        require((before.st_ino, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_ino, after.st_mtime_ns, after.st_ctime_ns), 'unstable_preimage')
        return cls(raw, after.st_dev, after.st_ino, stat.S_IMODE(after.st_mode),
                   after.st_uid, after.st_gid, after.st_mtime_ns, after.st_ctime_ns)

    def same(self, path):
        try:
            return self == Image.capture(path)
        except (OSError, Refuse):
            return False

    def public(self):
        return {k: v for k, v in vars(self).items() if k != 'raw'} | {'sha256': sha(self.raw), 'bytes': len(self.raw)}


class Journal:
    def __init__(self, directory):
        self.directory = physical(directory)
        self.directory.mkdir(mode=0o700)  # Existing attempt means no automatic rerun.
        fsync_dir(directory.parent)
        self.step = 0

    def event(self, event, **fields):
        self.step += 1
        immutable(self.directory / ('step-%03d.json' % self.step), encoded(dict(event=event, utc=now(), **fields)))

    def result(self, **fields):
        immutable(self.directory / 'result.json', encoded(dict(utc=now(), **fields)))


@contextmanager
def existing_lock(path):
    """Never replace/create an existing governance lock or wait for its owner."""
    path = physical(path)
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'unsafe_lock_inode')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refuse('lock_busy:' + str(path)) from None
        require(path.stat().st_ino == st.st_ino, 'lock_path_replaced')
        yield
    finally:
        os.close(fd)


def cas_replace(path, expected, raw, label, journal, installed_callback=None):
    """Optimistic inode+metadata+bytes CAS within the held maintenance fences."""
    require(expected.same(path), 'cas_precondition:' + str(path))
    temp = path.with_name('.' + path.name + '.guard-r4-r2-' + label)
    immutable(temp, raw, expected.mode)
    os.chown(temp, expected.uid, expected.gid)
    os.chmod(temp, expected.mode)
    fd = os.open(temp, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    staged = Image.capture(temp)
    journal.event('replace_intent', target=str(path), before=expected.public(), staged=staged.public(), temp=str(temp))
    require(expected.same(path), 'cas_concurrent_change:' + str(path))
    os.replace(temp, path)
    installed = Image.capture(path)
    require(installed.raw == raw and installed.ino == staged.ino, 'replace_readback_drift')
    if installed_callback is not None:
        installed_callback(installed)
    fsync_dir(path.parent)
    journal.event('replace_done', target=str(path), installed=installed.public())
    return installed


def validate_bundle(base, main_candidate):
    require_final_binding()
    directory = base / 'deployment-supplement'
    manifest = json.loads(checked(directory / 'manifest.json', MANIFEST_SHA))
    for filename, pin, schema, verdict in (
        ('source-review.json', SOURCE_REVIEW_SHA, 'independent_hub_API28_load_only_source_profile_review_r1', 'NO_MUST_FIX_IN_SCOPED_LOAD_ONLY_PROFILE'),
        ('binding-review.json', BINDING_REVIEW_SHA, 'hub_nonapi_owner_binding_source_review_r1', 'NO_MUST_FIX_IN_EXACT_TWO_BINDING_SOURCE_DELTA')):
        report = json.loads(checked(directory / filename, pin))
        require(report.get('schema') == schema and report.get('verdict') == verdict and report.get('must_fix') == [], 'source_binding_review_mismatch')
    require(manifest.get('schema') == 'Hub_API28_four_launcher_binding_candidate_v1'
            and manifest.get('source_review_sha256') == SOURCE_REVIEW_SHA
            and manifest.get('binding_review_sha256') == BINDING_REVIEW_SHA
            and manifest.get('API_scope_sha256') == API_SCOPE_SHA
            and manifest.get('old_signed_scope_sha256') == SCOPE_SHA, 'manifest_identity_mismatch')
    old = json.loads(checked(directory / 'preimages/consumer_owner_scope.json', OLD_OWNER_SHA))
    new = json.loads(checked(NEW_OWNER, NEW_OWNER_SHA))
    expected = copy.deepcopy(old)
    require(len(old['entrypoints']) == 10 and len(old['import_modules']) == 2
            and old['entrypoints'][str(MAIN)] == old['import_modules']['main']['sha256'] == OLD_MAIN_SHA,
            'old_owner_closure')
    expected['entrypoints'][str(MAIN)] = NEW_MAIN_SHA
    expected['import_modules']['main']['sha256'] = NEW_MAIN_SHA
    require(new == expected, 'unexpected_owner_delta')
    signed = json.loads(checked(SCOPE, SCOPE_SHA))
    forward = json.loads(checked(API_SCOPE, API_SCOPE_SHA))
    prior = signed['replacement_source_pins']; pins = forward['replacement_source_pins']
    extra = {'research_deterministic_grant.py', 'deterministic_preengine_snapshot.py',
             'deterministic_snapshot_query.py', 'deterministic_snapshot_sandbox.py'}
    require(len(prior) == 24 and len(pins) == 28 and set(pins) == set(prior) | extra
            and all(pins[n] == pin for n,pin in prior.items()), 'API28_profile_contract')
    for name,pin in pins.items():
        require(Path(name).name == name and name.endswith('.py'), 'API_pin_path')
        checked(ROOT / '10_scripts' / name, pin)
    before_owner = '--owner-scope ' + str(OLD_OWNER) + ' --owner-scope-sha256 ' + OLD_OWNER_SHA
    after_owner = '--owner-scope ' + str(NEW_OWNER) + ' --owner-scope-sha256 ' + NEW_OWNER_SHA
    before_scope = '--scope ' + str(SCOPE) + ' --scope-sha256 ' + SCOPE_SHA
    after_scope = '--scope ' + str(API_SCOPE) + ' --scope-sha256 ' + API_SCOPE_SHA
    payloads = {MAIN: checked(main_candidate, NEW_MAIN_SHA)}
    compile(payloads[MAIN], str(MAIN), 'exec')
    rows = manifest['launchers']
    require(len(rows) == 4 and len({r['target'] for r in rows}) == 4, 'launcher_count')
    for index,(path,name,old_sha,new_sha) in enumerate(LAUNCHERS):
        row = next((r for r in rows if r['target'] == str(path)), {})
        require(row.get('candidate') == name and row.get('preimage_sha256') == old_sha
                and row.get('candidate_sha256') == new_sha
                and row.get('preimage') == 'deployment-supplement/preimages/' + name, 'launcher_manifest_binding')
        original = checked(base / row['preimage'], old_sha)
        candidate = checked(directory / name, new_sha)
        require(original.count(before_owner.encode()) == 1 and original.count(before_scope.encode()) == 1, 'launcher_original_binding')
        wanted = original.replace(before_owner.encode(), after_owner.encode())
        if index < 2:
            wanted = wanted.replace(before_scope.encode(), after_scope.encode())
        require(wanted == candidate, 'launcher_role_delta_not_exact')
        payloads[path] = candidate
    return old,new,payloads


class Host:
    """Small fixed-command production adapter; tests supply a separate fake."""
    def __init__(self, journal):
        self.journal = journal
        self.pinned_worker = None

    def command(self, args, timeout=12):
        proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        self.journal.event('command', command=args[:3], returncode=proc.returncode,
                           stdout_sha256=sha(proc.stdout), stderr_sha256=sha(proc.stderr))
        require(proc.returncode == 0 and len(proc.stdout) <= 2 * 1024 * 1024, 'command_failed_or_output_bound')
        return proc.stdout

    def unit(self, name):
        require(name in (*APIS, DAEMON, CROND), 'unit_not_allowlisted')
        keys = ('Id', 'LoadState', 'ActiveState', 'SubState', 'MainPID', 'NRestarts',
                'ExecMainStartTimestampMonotonic', 'ExecStart', 'InvocationID',
                'ConsistsOf', 'BoundBy', 'PropagatesStopTo', 'NeedDaemonReload')
        raw = self.command(['systemctl', 'show', '--no-pager', name, *('--property=' + k for k in keys)])
        return dict(line.split('=', 1) for line in raw.decode().splitlines() if '=' in line)

    def action(self, action):
        require(action in ('stop', 'start', 'daemon-reload'), 'forbidden_service_action')
        args = ['systemctl', action] + ([] if action == 'daemon-reload' else list(APIS))
        return self.command(args, timeout=20)

    def proc_binding(self, unit):
        pid = int(unit.get('MainPID', '0'))
        require(pid > 0, 'missing_unit_pid')
        raw = read(Path('/proc') / str(pid) / 'cmdline', 16384)
        argv = raw.rstrip(b'\0').split(b'\0')
        def value(option):
            key = option.encode()
            return argv[argv.index(key) + 1].decode() if key in argv and argv.index(key) + 1 < len(argv) else ''
        # Never retain the command line or environment, only scoped public paths/pins.
        require(str(BOOT).encode() in argv, 'process_not_bootstrap')
        return {key: value(key) for key in ('--scope', '--scope-sha256', '--owner-scope', '--owner-scope-sha256', '--entry')}

    def workers(self, *, require_fresh=True):
        manifest_path = ROOT / '11_packages/local-worker-client_windows_v1_manifest.json'
        manifest_raw = read(manifest_path)
        manifest = json.loads(manifest_raw)
        desired = {'worker_version': str(manifest.get('worker_version', '')).lstrip('Vv'),
                   'package_hash': manifest.get('package_hash'), 'source_hash': manifest.get('source_hash'),
                   'manifest_identity_hash': sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())}
        require(desired['worker_version'] and all(isinstance(desired[k], str) and len(desired[k]) == 64
                and all(c in '0123456789abcdef' for c in desired[k]) for k in ('package_hash', 'source_hash')), 'desired_manifest_identity_missing')
        data = json.loads(read(ROOT / '14_ledgers/latest_node_state.json'))
        records = data['workers']
        require(isinstance(records, dict) and 'local-01' in records, 'worker_snapshot_missing')
        require(all(not row.get('current_task') and not row.get('current_claim_id') for row in records.values()),
                'worker_current_task_or_claim')
        row = records['local-01']
        age = time.time() - timestamp(row.get('timestamp'))
        require(age >= -3 and (not require_fresh or age <= 90), 'worker_heartbeat_stale')
        # A snapshot can be a registration. Require an actual authoritative heartbeat.
        path = ROOT / '14_ledgers/heartbeats.jsonl'
        physical(path)
        with path.open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            stream.seek(max(0, size - 2 * 1024 * 1024))
            if stream.tell():
                stream.readline()
            lines = stream.read(2 * 1024 * 1024).splitlines()[-1000:]
        heartbeats = [json.loads(line) for line in lines if line.strip()]
        matches = [r for r in heartbeats if r.get('node_id') == 'local-01']
        require(bool(matches), 'no_bounded_heartbeat')
        heartbeat = matches[-1]
        require(heartbeat.get('canonical_authoritative') is True
                and not heartbeat.get('current_task') and not heartbeat.get('current_claim_id'), 'heartbeat_not_idle_authoritative')
        age = time.time() - timestamp(heartbeat.get('timestamp'))
        require(age >= -3 and (not require_fresh or age <= 90), 'actual_heartbeat_stale')
        for observed in (row, heartbeat):
            actual = {'worker_version': str(observed.get('worker_version', '')).lstrip('Vv'),
                      'package_hash': observed.get('package_hash'),
                      'source_hash': observed.get('runtime_source_hash') or observed.get('source_hash'),
                      'manifest_identity_hash': observed.get('manifest_identity_hash')}
            require(actual == desired, 'worker_not_at_current_manifest')
        generation = heartbeat.get('worker_generation')
        require(isinstance(generation, str) and generation and row.get('worker_generation') == generation,
                'worker_generation_mismatch')
        pinned = {**desired, 'worker_generation': generation, 'manifest_bytes_sha256': sha(manifest_raw)}
        require(self.pinned_worker is None or pinned == self.pinned_worker, 'worker_or_manifest_changed_during_transaction')
        require(read(manifest_path) == manifest_raw, 'manifest_changed_during_observation')
        self.pinned_worker = pinned
        return {**pinned, **{k: heartbeat.get(k) for k in ('timestamp', 'runtime_pid', 'canonical_authoritative', 'current_task', 'current_claim_id')}}

    def recovery_exclusion(self):
        # The previously qualified identity/idle baseline is still mandatory.
        # Stale timestamps alone must not block repairing the heartbeat service.
        require(self.pinned_worker is not None, 'recovery_idle_baseline_missing')
        return self.workers(require_fresh=False)

    def no_window_claims(self, since):
        path = physical(ROOT / '14_ledgers/tasks.jsonl')
        with path.open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            stream.seek(max(0, size - 2 * 1024 * 1024))
            truncated = stream.tell() > 0
            if truncated:
                stream.readline()
            rows = [json.loads(line) for line in stream.read(2 * 1024 * 1024).splitlines() if line.strip()]
        require(not truncated or (rows and timestamp(rows[0].get('timestamp')) <= since), 'claim_window_not_covered')
        require(not any(timestamp(r.get('timestamp')) >= since and r.get('status') in ('running', 'claimed')
                        for r in rows), 'claim_during_maintenance_window')

    def cron_reload(self, since):
        # Only an actual post-write crond RELOAD acknowledgement counts, not mtime.
        raw = self.command(['journalctl', '-u', CROND, '--since=@' + str(since), '--no-pager',
                            '--grep= RELOAD .*' + re.escape('(' + str(CRON) + ')'),
                            '--output-fields=MESSAGE,_PID,__REALTIME_TIMESTAMP',
                            '-n', '256', '-o', 'json'], timeout=5)
        found = []
        for line in raw.splitlines():
            try:
                row = json.loads(line)
                message = row.get('MESSAGE', '')
                if (isinstance(message, str) and ' RELOAD ' in message
                        and '(' + str(CRON) + ')' in message
                        and int(row.get('__REALTIME_TIMESTAMP', '0')) / 1e6 >= since):
                    found.append({'timestamp_usec': row['__REALTIME_TIMESTAMP'], 'pid': str(row.get('_PID', '')),
                                  'message_sha256': sha(message.encode())})
            except (ValueError, TypeError):
                continue
        return found


def unit_identity(row):
    require(row.get('LoadState') == 'loaded' and row.get('ActiveState') == 'active'
            and row.get('SubState') == 'running' and int(row.get('MainPID', '0')) > 0,
            'unit_not_stably_active')
    require(str(row.get('NRestarts', '')).isdigit(), 'restart_counter_missing')
    return tuple(row.get(k) for k in ('MainPID', 'NRestarts', 'ExecMainStartTimestampMonotonic', 'InvocationID'))


def api_binding(index, new):
    return {'--scope': str(API_SCOPE if new else SCOPE),
            '--scope-sha256': API_SCOPE_SHA if new else SCOPE_SHA,
            '--owner-scope': str(NEW_OWNER if new else OLD_OWNER),
            '--owner-scope-sha256': NEW_OWNER_SHA if new else OLD_OWNER_SHA,
            '--entry': str(MAIN if index == 0 else ROOT / '06_services/cloud-hub-api/venv/bin/uvicorn')}


def check_daemon_next(row, new):
    # systemctl show serializes ExecStart; compare bounded exact option tokens,
    # not prefixes, without retaining environment or executing the command.
    command = row.get('ExecStart', '')
    expected = {'--scope': str(SCOPE), '--scope-sha256': SCOPE_SHA,
                '--owner-scope': str(NEW_OWNER if new else OLD_OWNER),
                '--owner-scope-sha256': NEW_OWNER_SHA if new else OLD_OWNER_SHA,
                '--entry': str(ROOT / '10_scripts/self_operating_daemon.py')}
    require(str(BOOT) in command.split(), 'effective_daemon_bootstrap_mismatch')
    for key, value in expected.items():
        values = re.findall(r'(?<!\S)' + re.escape(key) + r'\s+([^\s;]+)', command)
        require(values == [value], 'effective_daemon_config_mismatch')


class Transaction:
    def __init__(self, host, journal, old_owner, new_owner, payloads, *, lock=existing_lock,
                 sleep=time.sleep, clock=time.monotonic, wall=time.time):
        self.host, self.journal = host, journal
        self.old_owner, self.new_owner, self.payloads = old_owner, new_owner, payloads
        self.lock, self.sleep, self.clock, self.wall = lock, sleep, clock, wall
        self.preimages, self.installed = {}, {}
        self.paused = False
        self.changed = False
        self.cron_changed_at = None
        self.before_units = {}
        self.recovery_state = 'NOT_ATTEMPTED'

    def closure(self, owner, main_sha):
        checked(OLD_OWNER, OLD_OWNER_SHA)
        checked(DAEMON_LOADED_OWNER, DAEMON_LOADED_OWNER_SHA)
        checked(SCOPE, SCOPE_SHA)
        checked(BOOT, BOOT_SHA)
        for path, pin in owner['entrypoints'].items():
            checked(Path(path), pin)
        for ref in owner['import_modules'].values():
            checked(Path(ref['path']), ref['sha256'])
        scope = json.loads(checked(SCOPE, SCOPE_SHA))
        pins = scope['replacement_source_pins']
        require(len(pins) == 24, 'research_source24_count')
        for name, pin in pins.items():
            require(Path(name).name == name and name.endswith('.py'), 'research_pin_path')
            checked(ROOT / '10_scripts' / name, pin)
        # Preserve and verify original authority/request/descriptor material without invoking receivers.
        for group in ('original_descriptors', 'replacement_descriptors', 'prior_rejection'):
            for ref in scope[group].values():
                checked(ROOT / ref['path'], ref['sha256'])
        for ref in (scope['policy'], scope['source_authority']['manifest'], scope['source_authority']['signature']):
            checked(ROOT / ref['path'], ref['sha256'])
        require(owner['entrypoints'][str(MAIN)] == main_sha, 'main_closure_pin')
        if main_sha == NEW_MAIN_SHA:
            profile = json.loads(checked(API_SCOPE, API_SCOPE_SHA))
            require(len(profile['replacement_source_pins']) == 28, 'API28_target_count')
            for name, pin in profile['replacement_source_pins'].items():
                require(Path(name).name == name and name.endswith('.py'), 'API_pin_path')
                checked(ROOT / '10_scripts' / name, pin)

    def preflight(self):
        self.closure(self.old_owner, OLD_MAIN_SHA)
        for path, pin in [(MAIN, OLD_MAIN_SHA), *((p, old) for p, _, old, _ in LAUNCHERS)]:
            image = Image.capture(path)
            require(sha(image.raw) == pin, 'preimage_hash_mismatch:' + str(path))
            self.preimages[path] = image
            immutable(self.journal.directory / ('preimage-' + sha(str(path).encode()) + '.bin'), image.raw)
            self.journal.event('preimage', target=str(path), image=image.public())
        for path in (OLD_OWNER, SCOPE, BOOT):
            immutable(self.journal.directory / ('preserved-' + path.name), read(path))
        immutable(self.journal.directory / 'preserved-daemon-loaded-owner.json',
                  checked(DAEMON_LOADED_OWNER, DAEMON_LOADED_OWNER_SHA))
        # Candidate owner already at its immutable destination is legal; never overwrite it.
        checked(NEW_OWNER, NEW_OWNER_SHA)
        for name in (*APIS, DAEMON, CROND):
            row = self.host.unit(name)
            unit_identity(row)
            require(row.get('NeedDaemonReload') == 'no', 'unrelated_pending_systemd_reload')
            self.before_units[name] = row
        for index, name in enumerate(APIS):
            row = self.before_units[name]
            require(str(LAUNCHERS[index][0]) in row.get('ExecStart', ''), 'api_effective_launcher_mismatch')
            require(not any(row.get(k) for k in ('ConsistsOf', 'BoundBy', 'PropagatesStopTo')), 'api_stop_propagation')
            require(self.host.proc_binding(row) == api_binding(index, False), 'baseline_api_loaded_owner_mismatch')
        daemon = self.host.proc_binding(self.before_units[DAEMON])
        require(daemon == {'--scope': str(SCOPE), '--scope-sha256': SCOPE_SHA,
                           '--owner-scope': str(DAEMON_LOADED_OWNER), '--owner-scope-sha256': DAEMON_LOADED_OWNER_SHA,
                           '--entry': str(ROOT / '10_scripts/self_operating_daemon.py')},
                'daemon_original_process_binding_not_proved')
        self.daemon_binding = daemon
        check_daemon_next(self.before_units[DAEMON], False)
        self.journal.event('daemon_stop_withheld', reason='no_cycle_lock_or_graceful_signal_handler',
                           original_identity=unit_identity(self.before_units[DAEMON]), loaded_owner=DAEMON_LOADED_OWNER_SHA,
                           effective_next_owner=OLD_OWNER_SHA)
        self.initial_heartbeat = self.host.workers()
        # A boot loads unchanged cron files without a RELOAD event. Query support
        # is checked here; acceptance still requires a post-write current-PID ack.
        historical = self.host.cron_reload(self.wall() - 86400)
        self.journal.event('cron_observation_channel_readable', historical_ack_count=len(historical),
                           historical_ack_not_qualification=True)

    def target_closure(self, new):
        self.closure(self.new_owner if new else self.old_owner, NEW_MAIN_SHA if new else OLD_MAIN_SHA)
        for path, _, old, candidate in LAUNCHERS:
            checked(path, candidate if new else old)
        checked(NEW_OWNER, NEW_OWNER_SHA)

    def stopped(self):
        for name in APIS:
            row = self.host.unit(name)
            require(row.get('ActiveState') == 'inactive' and row.get('MainPID') == '0', 'api_stop_not_confirmed')

    def observe(self, new, since):
        identities = None
        first_sample = None
        samples = 0
        deadline = self.clock() + 90
        acknowledged = False
        newest = None
        while self.clock() < deadline:
            self.target_closure(new)
            current = {u: unit_identity(self.host.unit(u)) for u in APIS}
            for index, name in enumerate(APIS):
                row = self.host.unit(name)
                binding = self.host.proc_binding(row)
                require(binding == api_binding(index, new),
                        'api_process_loaded_owner_mismatch')
                require(current[name] != unit_identity(self.before_units[name]), 'api_old_process_not_replaced')
            if identities is None:
                identities = current
                first_sample = self.clock()
            require(current == identities, 'api_pid_or_restart_instability')
            daemon = self.host.unit(DAEMON)
            require(unit_identity(daemon) == unit_identity(self.before_units[DAEMON]), 'daemon_changed_during_transaction')
            require(unit_identity(self.host.unit(CROND)) == unit_identity(self.before_units[CROND]), 'crond_changed_during_transaction')
            expected_pin = NEW_OWNER_SHA if new else OLD_OWNER_SHA
            check_daemon_next(daemon, new)
            require(self.host.proc_binding(daemon) == self.daemon_binding, 'daemon_loaded_binding_changed')
            heartbeat = self.host.workers()
            newest = timestamp(heartbeat['timestamp']) > since and timestamp(heartbeat['timestamp']) > timestamp(self.initial_heartbeat['timestamp'])
            acks = self.host.cron_reload(self.cron_changed_at) if self.cron_changed_at is not None else [True]
            acknowledged = acknowledged or any(r is True or r.get('pid') == self.before_units[CROND]['MainPID'] for r in acks)
            samples += 1
            self.journal.event('stable_sample', api_identities=current, heartbeat=heartbeat,
                               newer_heartbeat=newest, cron_reload_acknowledged=acknowledged,
                               daemon_loaded_owner=DAEMON_LOADED_OWNER_SHA, daemon_effective_next_owner=expected_pin)
            if samples >= 3 and self.clock() - first_sample >= 10 and newest and acknowledged:
                return
            self.sleep(5)
        raise Refuse('stable_samples_new_heartbeat_or_cron_reload_missing')

    def rollback(self):
        # Do not overwrite a concurrent writer; restore independently owned files only.
        self.host.recovery_exclusion()
        self.host.no_window_claims(timestamp(self.initial_heartbeat['timestamp']))
        self.paused = True
        self.host.action('stop')
        self.stopped()
        try:
            with self.lock(CLAIM_LOCK):
                # Old renew/result writers do NOT all share this lock. Confirmed
                # API drain plus this post-drain read is required; lock alone is not proof.
                self.host.recovery_exclusion()
                self.host.no_window_claims(timestamp(self.initial_heartbeat['timestamp']))
                self.journal.event('rollback_post_drain_exclusion_passed', uniform_writer_mutex_claimed=False)
                conflicts = []
                for path in reversed(list(self.installed)):
                    current = self.installed[path]
                    if not current.same(path):
                        conflicts.append(str(path))
                        self.journal.event('rollback_cas_conflict', target=str(path))
                        continue
                    if path == CRON:
                        self.cron_changed_at = self.wall()
                    self.installed[path] = cas_replace(path, current, self.preimages[path].raw, 'restore', self.journal)
                self.target_closure(False)
                require(not conflicts, 'rollback_conflict_manual_recovery_required')
                self.host.action('daemon-reload')
                self.recovery_state = 'BASELINE_BYTES_RESTORED'
                self.journal.event('rollback_baseline_bytes_restored', heartbeat_qualification_pending=True)
        except BaseException:
            # A new claim after drain must not leave a coherent service down.
            # No more stop/kill, no file writes, no invented result/claim changes.
            self.resume_coherent_after_recovery_abort()
            raise
        self.host.action('start')
        self.paused = False
        self.recovery_state = 'BASELINE_RESTARTED_VALIDATION_PENDING'
        self.observe(False, self.wall())
        self.recovery_state = 'BASELINE_VERIFIED'
        self.journal.event('rollback_verified', original_history_untouched=True)

    def resume_coherent_after_recovery_abort(self):
        for new in (True, False):
            try:
                self.target_closure(new)
            except (Refuse, OSError):
                continue
            try:
                self.host.action('start')
                self.paused = False
                self.recovery_state = 'RETAINED_CANDIDATE_RESTARTED' if new else 'BASELINE_RESTARTED_VALIDATION_PENDING'
                self.journal.event('recovery_abort_service_start', retained_closure='candidate' if new else 'baseline',
                                   recovery_deferred=True, stable_health_verified=False)
            except BaseException as exc:
                self.journal.event('recovery_abort_service_start_failed', code=type(exc).__name__)
            return
        self.recovery_state = 'MIXED_OR_DRIFTED_CLOSURE_NO_BLIND_START'
        self.journal.event('recovery_abort_service_start_withheld', reason='no_verified_coherent_closure')

    def run(self):
        status = 'REFUSED_PREWRITE'
        error = None
        with ExitStack() as locks:
            try:
                locks.enter_context(self.lock(OBSERVER_LOCK))
                self.journal.event('fences_acquired', observer_nonblocking=True)
                self.preflight()
                self.journal.event('intent', targets={str(p): sha(b) for p, b in self.payloads.items()},
                                   daemon_policy='CONFIG_ONLY_PENDING_NATURAL_RESTART', canonical_acceptance=False,
                                   pinned_worker=self.initial_heartbeat)
                self.host.workers()
                self.host.no_window_claims(timestamp(self.initial_heartbeat['timestamp']))
                self.paused = True  # A timed-out stop is an uncertain action, not a no-op.
                self.host.action('stop')
                self.stopped()
                # Stop first so an API request blocked on flock cannot prevent graceful drain.
                with self.lock(CLAIM_LOCK):
                    self.host.workers()
                    self.host.no_window_claims(timestamp(self.initial_heartbeat['timestamp']))
                    self.closure(self.old_owner, OLD_MAIN_SHA)
                    for path, before in self.preimages.items():
                        require(before.same(path), 'prewrite_group_drift')
                    for path, raw in self.payloads.items():
                        if path == CRON:
                            self.cron_changed_at = self.wall()
                        self.changed = True
                        self.installed[path] = cas_replace(path, self.preimages[path], raw, 'install', self.journal,
                            installed_callback=lambda image, p=path: self.installed.__setitem__(p, image))
                    self.target_closure(True)
                    self.host.action('daemon-reload')
                # No paused process waits on claim flock when API service control runs.
                started = self.wall()
                self.host.action('start')
                self.paused = False
                self.observe(True, started)
                status = 'API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART'
            except BaseException as exc:
                error = str(exc) if isinstance(exc, Refuse) else type(exc).__name__
                self.journal.event('error', code=error)
                if self.changed:
                    try:
                        self.rollback()
                        status = 'FAILED_ROLLED_BACK_VERIFIED'
                    except BaseException as recovery:
                        status = 'FAILED_RECOVERY_REQUIRED_NO_FORCE'
                        self.journal.event('rollback_incomplete', code=str(recovery) if isinstance(recovery, Refuse) else type(recovery).__name__)
                elif self.paused:
                    try:
                        self.target_closure(False)
                        self.host.action('start')
                        self.paused = False
                        self.observe(False, self.wall())
                        status = 'REFUSED_OR_FAILED_ORIGINAL_APIS_RESTORED'
                    except BaseException as recovery:
                        status = 'FAILED_RECOVERY_REQUIRED_NO_FORCE'
                        self.journal.event('original_restart_unproved', code=type(recovery).__name__)
            finally:
                self.journal.result(status=status, error=error, daemon_stopped=False,
                                    daemon_loaded_owner_expected=DAEMON_LOADED_OWNER_SHA,
                                    daemon_preflight_loaded_owner=(self.daemon_binding['--owner-scope-sha256']
                                                                   if hasattr(self, 'daemon_binding') else None),
                                    original_history_modified=False,
                                    apis_may_be_paused=self.paused, recovery_state=self.recovery_state,
                                    formal_hermes_acceptance=False)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-reviewed', action='store_true')
    parser.add_argument('--deployer-review', type=Path)
    parser.add_argument('--deployer-review-sha256')
    parser.add_argument('--attempt-id', help='Explicit new attempt; existing attempt records are never reused.')
    args = parser.parse_args()
    require(args.apply_reviewed, 'candidate_only_explicit_apply_required')
    require_final_binding()
    require(sys.platform == 'linux' and os.geteuid() == 0 and Path(__file__).resolve().parent == BASE,
            'exact_hub_deployment_location_required')
    require(args.attempt_id is None or re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', args.attempt_id) is not None,
            'invalid_attempt_identity')
    suffix = '-' + args.attempt_id if args.attempt_id else ''
    journal = Journal(BASE / ('api28-four-launcher-deployment' + suffix))
    try:
        require(args.deployer_review is not None and args.deployer_review_sha256, 'independent_deployer_review_required')
        require(args.deployer_review.parent == BASE, 'review_outside_evidence_directory')
        review = json.loads(checked(args.deployer_review, args.deployer_review_sha256))
        require(review.get('API_scope_sha256') == API_SCOPE_SHA
                and review.get('old_signed_scope_sha256') == SCOPE_SHA, 'independent_review_scope_roles')
        require(review.get('schema') == 'qf_API28_four_launcher_deployer_review_v1'
                and review.get('verdict') == 'PASS'
                and review.get('deployer_sha256') == sha(read(Path(__file__).resolve()))
                and review.get('binding_review_sha256') == BINDING_REVIEW_SHA
                and review.get('owner_zero_paid_maintenance_scope') is True
                and review.get('exclusive_target_writer_confirmed') is True,
                'independent_deployer_review_binding_failed')
        old, new, payloads = validate_bundle(BASE, BASE / 'deployment-supplement/main.py')
        journal.event('review_bound', review_sha256=args.deployer_review_sha256,
                      binding_review_sha256=BINDING_REVIEW_SHA, signer_invoked=False)
        def interrupt(_signum, _frame):
            raise Refuse('interrupt_requested')
        signal.signal(signal.SIGTERM, interrupt)
        signal.signal(signal.SIGINT, interrupt)
        result = Transaction(Host(journal), journal, old, new, payloads).run()
        print(result)
        return 0 if result == 'API_CRON_VERIFIED_DAEMON_CONFIG_PENDING_NATURAL_RESTART' else 1
    except BaseException as exc:
        if not (journal.directory / 'result.json').exists():
            journal.result(status='REFUSED_BEFORE_TRANSACTION', error=str(exc) if isinstance(exc, Refuse) else type(exc).__name__)
        raise


if __name__ == '__main__':
    raise SystemExit(main())
