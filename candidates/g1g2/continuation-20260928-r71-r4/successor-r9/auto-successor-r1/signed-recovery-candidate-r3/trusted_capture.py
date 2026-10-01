"""External supervisor pipe witness. No launcher, signer, registry, or scheduler.

Must run OUTSIDE the native unit before it executes. Existing root/same-unit
capture cannot use this writer. Linux boundary checks are mandatory by default.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import selectors
import stat
import subprocess
import time

SCHEMA = 'trusted-native-pipe-witness/v1'
LIMIT = 8388608
STATE = '09_configs/research_settlement_receiver_state'
INPUTS = ('invocation.json', 'launch-intent.json', 'qualification-manifest.raw',
          'capture-manifest.raw', 'request.raw')

def require(ok, reason):
    if not ok:
        raise ValueError('trusted_capture:' + reason)

def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'),
                       ensure_ascii=True, allow_nan=False) + '\n').encode('ascii')

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, 'duplicate_json_key')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))

def now():
    return datetime.now(timezone.utc).isoformat()

def kernel_clock():
    require(hasattr(time, 'CLOCK_BOOTTIME'), 'linux_boot_clock_required')
    return dict(boot_id=read(Path('/proc/sys/kernel/random/boot_id')).decode().strip(),
                not_before_ticks=int(time.clock_gettime(time.CLOCK_BOOTTIME) * os.sysconf('SC_CLK_TCK')))

def physical(path):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts and path.resolve() == path,
            'physical_path')
    return path

def read(path, cap=LIMIT):
    path = physical(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        s = os.fstat(stream.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, 'single_regular_file')
        raw = stream.read(cap + 1)
    require(len(raw) <= cap, 'read_bound')
    return raw

def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def exclusive(path, raw):
    fd = os.open(physical(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_dir(path.parent)

def protection(folder, owner):
    folder = physical(folder)
    for parent in (folder, *folder.parents):
        s = parent.stat()
        require(s.st_uid in {0, owner} and not s.st_mode & 0o022, 'untrusted_ancestor')
    require(stat.S_IMODE(folder.stat().st_mode) == 0o700, 'witness_directory_mode')
    for p in folder.iterdir():
        require(not p.is_symlink() and p.is_file() and p.stat().st_uid == owner
                and stat.S_IMODE(p.stat().st_mode) == 0o600 and p.stat().st_nlink == 1,
                'witness_file_protection')

def identity_ok(value, unit, argv, owner):
    require(value['unit'] == unit and value['argv_sha256'] == sha(encoded(argv)), 'unit_argv_identity')
    require(value['observer_uid'] == owner and value['native_uid'] != owner
            and value['native_uid'] != 0 and value['native_caps'] == 0
            and type(value['native_uid']) is int and type(value['observer_pid']) is int
            and value['observer_pid'] > 0
            and value['no_new_privs'] is True, 'native_must_not_control_observer')
    require(type(value['pid']) is int and value['pid'] > 0
            and type(value['start_ticks']) is int and value['start_ticks'] > 0
            and len(value['boot_id']) == 36 and len(value['invocation_id']) == 32,
            'kernel_process_identity')
    require(value['cgroup'].endswith('/' + unit + '.service')
            and value['observer_cgroup'] != value['cgroup']
            and not value['observer_cgroup'].startswith(value['cgroup'] + '/'),
            'observer_outside_native_unit')
    require(value['stdout_pipe'] != value['stderr_pipe']
            and all(type(value[k]) is int and value[k] > 0 for k in ('stdout_pipe', 'stderr_pipe')),
            'distinct_kernel_pipes')

def linux_identity(proc, unit, argv):
    require(os.geteuid() == 0 and Path('/proc/self/status').exists(), 'linux_root_observer_required')
    base = Path('/proc') / str(proc.pid)
    status = dict(line.split(':', 1) for line in read(base / 'status').decode().splitlines() if ':' in line)
    native_uid = [int(x) for x in status['Uid'].split()]
    require(len(set(native_uid)) == 1, 'native_uid_consistency')
    caps = sum(int(status[k].strip(), 16) for k in ('CapInh', 'CapPrm', 'CapEff', 'CapAmb', 'CapBnd'))
    fields = read(base / 'stat').decode().rsplit(')', 1)[1].split()
    require(int(fields[1]) == os.getpid(), 'direct_observer_child_required')
    command = read(base / 'cmdline').rstrip(b'\0').split(b'\0')
    require(command == [a.encode() for a in argv], 'observed_argv')
    env = dict(part.split(b'=', 1) for part in read(base / 'environ').split(b'\0') if b'=' in part)
    inv = env.get(b'INVOCATION_ID', b'').decode('ascii')
    query = subprocess.run(['systemctl', 'show', unit + '.service', '--property=InvocationID',
                            '--property=ControlGroup'], capture_output=True, timeout=8, check=True)
    values = dict(line.split('=', 1) for line in query.stdout.decode().splitlines() if '=' in line)
    cgroup = read(base / 'cgroup').decode().strip()
    observer_cgroup = read(Path('/proc') / str(os.getpid()) / 'cgroup').decode().strip()
    require(cgroup.startswith('0::') and observer_cgroup.startswith('0::'), 'cgroup_v2_required')
    require(values['InvocationID'] == inv and values['ControlGroup'] == cgroup[3:], 'systemd_invocation_identity')
    pipes = {}
    for name, number in (('stdout', 1), ('stderr', 2)):
        source = getattr(proc, name)
        s = os.fstat(source.fileno())
        target = os.stat(base / 'fd' / str(number))
        require(stat.S_ISFIFO(s.st_mode) and (s.st_dev, s.st_ino) == (target.st_dev, target.st_ino),
                'inherited_native_pipe_required')
        pipes[name + '_pipe'] = s.st_ino
    value = dict(unit=unit, pid=proc.pid, start_ticks=int(fields[19]),
                 boot_id=read(Path('/proc/sys/kernel/random/boot_id')).decode().strip(),
                 invocation_id=inv, argv_sha256=sha(encoded(argv)), native_uid=native_uid[0],
                 observer_uid=os.geteuid(), observer_pid=os.getpid(), native_caps=caps,
                 no_new_privs=status['NoNewPrivs'].strip() == '1',
                 cgroup=cgroup[3:], observer_cgroup=observer_cgroup[3:], **pipes)
    identity_ok(value, unit, argv, os.geteuid())
    return value

class Witness:
    """Prepare before Popen; drain authentic pipes after OS identity validation.

    An incomplete directory is deliberately consumed forever, never resumed or
    re-created. The original charged launch intent remains the no-retry debit.
    """
    def __init__(self, folder, sources, *, identity_probe=linux_identity, owner=0):
        self.folder = physical(folder)
        self.owner = owner
        self.probe = identity_probe
        require(os.geteuid() == owner, 'trusted_writer_uid')
        require(set(sources) == set(INPUTS), 'prelaunch_input_set')
        self.folder.mkdir(mode=0o700)  # no exist_ok: crash/replay must not relaunch
        sync_dir(self.folder.parent)
        protection(self.folder, owner)
        self.sources = {name: physical(path) for name, path in sources.items()}
        refs = {}
        for name, path in self.sources.items():
            raw = read(path)
            exclusive(self.folder / name, raw)
            refs[name] = dict(original=str(path), sha256=sha(raw), bytes=len(raw))
        self.invocation = decode(read(self.folder / 'invocation.json'))
        self.intent = decode(read(self.folder / 'launch-intent.json'))
        args = self.invocation['args']
        self.argv = args[args.index('--') + 1:]
        self.prepared = dict(schema=SCHEMA, phase='PREPARED_BEFORE_NATIVE_PIPE_READ', at=now(),
                             kernel_clock=kernel_clock(), inputs=refs)
        exclusive(self.folder / 'prepared.json', encoded(self.prepared))

    def drain(self, proc, *, timeout=330):
        require(not (self.folder / 'process.json').exists(), 'one_observed_process_only')
        identity = self.probe(proc, self.intent['unit'], self.argv)
        identity_ok(identity, self.intent['unit'], self.argv, self.owner)
        clock = self.prepared['kernel_clock']
        require(identity['boot_id'] == clock['boot_id']
                and identity['start_ticks'] > clock['not_before_ticks'], 'process_must_start_after_prepare')
        exclusive(self.folder / 'process.json', encoded(identity))
        streams = {}
        total = 0
        first = bytearray()
        init = None
        deadline = time.monotonic() + timeout
        try:
            with selectors.DefaultSelector() as selector:
                for name in ('stdout', 'stderr'):
                    stream = getattr(proc, name)
                    os.set_blocking(stream.fileno(), False)
                    selector.register(stream, selectors.EVENT_READ, name)
                    fd = os.open(self.folder / (name + '.raw'), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    streams[name] = os.fdopen(fd, 'wb', buffering=0)
                sync_dir(self.folder)
                while selector.get_map():
                    require(time.monotonic() < deadline, 'pipe_timeout_incomplete_no_retry')
                    for key, _ in selector.select(0.05):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        total += len(chunk)
                        require(total <= LIMIT, 'pipe_bound_incomplete_no_retry')
                        streams[key.data].write(chunk)
                        os.fsync(streams[key.data].fileno())
                        if key.data == 'stdout' and init is None:
                            first.extend(chunk)
                            require(len(first.split(b'\n', 1)[0]) <= 1048576, 'init_line_bound')
                            if b'\n' in first:
                                line = bytes(first).split(b'\n', 1)[0] + b'\n'
                                row = decode(line)
                                require(row.get('type') == 'system' and row.get('subtype') == 'init'
                                        and isinstance(row.get('session_id'), str) and bool(row['session_id']),
                                        'current_init_first')
                                init = dict(session_id=row['session_id'], init_sha256=sha(line),
                                            init_bytes=len(line), timestamp=row.get('timestamp'))
                                exclusive(self.folder / 'init.json', encoded(init))
                                first.clear()
                code = proc.wait(timeout=max(0.01, deadline - time.monotonic()))
            require(init is not None, 'native_init_absent')
            execution = dict(origin='observed_process', native_exit_code=code, reason='exited',
                             wrapper_signal=None, raw_complete=True, error=None)
            exclusive(self.folder / 'execution.json', encoded(execution))
            for name, path in self.sources.items():
                require(read(path) == read(self.folder / name), 'prelaunch_original_changed')
            files = {p.name: dict(sha256=sha(read(p)), bytes=len(read(p))) for p in self.folder.iterdir()}
            complete = dict(schema=SCHEMA, kind='NEW_RUN_PIPE_WITNESS_NOT_HISTORIC_RESEAL',
                            at=now(), owner_uid=self.owner, files=files, native_status='EXIT_PRESERVED',
                            no_paid_retry=True)
            exclusive(self.folder / 'complete.json', encoded(complete))
            return execution
        finally:
            for stream in streams.values():
                stream.close()

def verify(R, root, manifest_path, out, attempt, *, owner=0):
    """Read-only. Absence is historic UNRECOVERABLE, not permission to reseal."""
    folder = physical(attempt / 'trusted-capture')
    require(folder.is_relative_to(root / STATE), 'protected_witness_scope')
    require((folder / 'complete.json').exists(), 'historic_provenance_unrecoverable_no_preexisting_witness')
    protection(folder, owner)
    complete_raw = read(folder / 'complete.json')
    complete = decode(complete_raw)
    require(complete['schema'] == SCHEMA and complete['owner_uid'] == owner
            and complete['kind'] == 'NEW_RUN_PIPE_WITNESS_NOT_HISTORIC_RESEAL'
            and complete['no_paid_retry'] is True, 'new_run_witness_identity')
    required = set(INPUTS) | {'prepared.json', 'process.json', 'init.json', 'stdout.raw', 'stderr.raw', 'execution.json'}
    require(set(complete['files']) == required, 'complete_file_set')
    raw = {}
    for name, ref in complete['files'].items():
        require(name in required, 'witness_file_scope')
        raw[name] = read(folder / name)
        require(ref == dict(sha256=sha(raw[name]), bytes=len(raw[name])), 'sealed_file_changed')
    prepared = decode(raw['prepared.json'])
    require(prepared['schema'] == SCHEMA and prepared['phase'] == 'PREPARED_BEFORE_NATIVE_PIPE_READ'
            and set(prepared['inputs']) == set(INPUTS), 'prelaunch_commitment')
    paths = {'invocation.json': attempt / 'invocation.json', 'launch-intent.json': attempt / 'launch-intent.json',
             'qualification-manifest.raw': manifest_path, 'request.raw': out / 'request.txt'}
    receipts = list((out / 'capture').glob('*/*/receipt.json'))
    require(len(receipts) == 1, 'unique_original_capture')
    capture = receipts[0].parent
    paths['capture-manifest.raw'] = capture / 'manifest.json'
    for name, path in paths.items():
        ref = prepared['inputs'][name]
        require(ref == dict(original=str(path), sha256=sha(raw[name]), bytes=len(raw[name]))
                and read(path) == raw[name], 'original_bytes_identity:' + name)
    invocation = decode(raw['invocation.json'])
    intent = decode(raw['launch-intent.json'])
    args = invocation['args']
    identity = decode(raw['process.json'])
    identity_ok(identity, intent['unit'], args[args.index('--') + 1:], owner)
    clock = prepared['kernel_clock']
    require(identity['boot_id'] == clock['boot_id']
            and type(clock['not_before_ticks']) is int
            and identity['start_ticks'] > clock['not_before_ticks'], 'process_must_start_after_prepare')
    capture_manifest = decode(raw['capture-manifest.raw'])
    require(capture_manifest['wrapper_pid'] == identity['observer_pid'], 'original_wrapper_pid')
    process = decode(read(capture / 'process.json'))
    require(process['pid'] == identity['pid'], 'original_native_pid')
    require(raw['stdout.raw'] == read(capture / 'stdout.raw')
            and raw['stderr.raw'] == read(capture / 'stderr.raw')
            and raw['execution.json'] == read(capture / 'execution.json'), 'original_pipe_bytes')
    first = raw['stdout.raw'].split(b'\n', 1)[0] + b'\n'
    init = decode(raw['init.json'])
    row = decode(first)
    require(init == dict(session_id=row.get('session_id'), init_sha256=sha(first),
                         init_bytes=len(first), timestamp=row.get('timestamp'))
            and row.get('type') == 'system' and row.get('subtype') == 'init', 'first_init_commitment')
    launch_at = datetime.fromisoformat(intent['at'])
    prepared_at = datetime.fromisoformat(prepared['at'])
    require(launch_at.tzinfo is not None and prepared_at.tzinfo is not None
            and launch_at <= prepared_at and type(init['timestamp']) is int
            and prepared_at.timestamp() * 1000 <= init['timestamp'], 'witness_precedes_current_init')
    require(read(folder / 'complete.json') == complete_raw, 'witness_changed_during_read')
    evidence = [dict(path=str((folder / name).relative_to(root)), sha256=sha(read(folder / name)),
                     bytes=len(read(folder / name))) for name in sorted(required | {'complete.json'})]
    return dict(session_id=init['session_id'], evidence=evidence,
                kind=complete['kind'], process_identity=identity)
