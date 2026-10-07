"""Original-role zero-egress inspection; explicitly NOT a paid call entry.

Must run only under namespace_profile's effective verified process protections.
No Landlock dependency; no persistent mount/permission/security modification.
"""
import contextlib
import ctypes
import datetime as dt
import errno
import fcntl
import hashlib
import importlib.util
import importlib
import importlib.metadata
import json
import math
import logging
import os
import platform
from pathlib import Path
import sqlite3
import stat
import sys
import time
import warnings

_PUBLIC_FD = None
_CHECK_GROUP = 'NOT_STARTED'
CHECK_IDS = frozenset(('UNCLASSIFIED_EXCEPTION', 'UNCLASSIFIED_REQUIREMENT', 'public_progress_clock', 'public_progress_bound', 'actual_dependency_version', 'actual_inspection_transport', 'actual_inspector_source', 'actual_loaded_source', 'actual_provider_key_missing', 'actual_role_home', 'actual_sdk_session', 'actual_sdk_start_binding', 'actual_witnessed_config_getter', 'artifact_bound', 'base_python_not_venv', 'bootstrap_log_bound', 'bounded_output_tmpfs', 'canary_baseline', 'canary_changed', 'capabilities_not_empty', 'config_changed', 'config_observation_bound', 'dependency_outside_venv', 'ephemeral_sdk_dir', 'ephemeral_sdk_dir_not_empty', 'ephemeral_sdk_state', 'escaped_mountpoint_unqualified', 'expired', 'expired_at_final_inspection', 'gateway_home_drift', 'gateway_home_type', 'gateway_json_bound', 'gateway_json_object', 'gateway_no_longer_present', 'gateway_pid_drift', 'gateway_pid_type', 'inspection_facts', 'inspection_not_complete_or_reserved', 'live_config_drift', 'live_config_write_attempt', 'loaded_source', 'loaded_source_path', 'mapped_inode', 'mount_unobserved', 'native_outside_fd_alias_not_denied', 'native_outside_write_not_denied', 'native_owner_events_changed', 'native_socket_not_denied', 'native_sqlite_outside_write_not_denied', 'native_start_bound', 'original_coordinator_no_longer_present', 'original_state_not_isolated', 'outer_deadline', 'output_not_fresh', 'outside_alias_identity', 'owner_event_already_present', 'positive_sqlite_output', 'private_evidence_bound', 'private_network_namespace', 'private_retention_boundary', 'private_retention_directory', 'process_protection', 'public_artifact_count', 'public_artifact_identity', 'public_frame_type', 'public_observed_session', 'public_phase', 'public_session_binding', 'public_write_incomplete', 'required_constructor_module', 'resolved_python_binary', 'retention_path', 'sdk_dir_quota', 'signal_filter_not_effective', 'source_changed', 'source_or_board_not_readonly', 'stale_actual_role', 'successful_inspection_missing_sdk_session', 'unexpected_output_type', 'unqualified_signal_architecture', 'unverified_retention_not_used', 'unwitnessed_existing_config_import', 'venv_entry', 'warnings_require_review'))


PHASES = frozenset(('OS_BOUNDARY','SDK_INSPECTION','WARNINGS','LOCAL_RETENTION','TERMINAL','NOT_STARTED'))
GROUPS = frozenset(('NOT_STARTED','ROLE_AND_INTERPRETER','PROCESS_PROTECTION','SIGNAL_FILTER','SOCKET_FILTER',
    'SOURCE_READONLY','EPHEMERAL_SDK_STATE','OUTPUT_RETENTION','CANARY_WRITE_BOUNDARY','GATEWAY_IDENTITY','SDK_BOUNDARY'))
ERROR_CLASSES = frozenset(('InspectionBoundaryError','ValueError','TypeError','KeyError','IndexError','OSError',
    'FileNotFoundError','PermissionError','JSONDecodeError','RuntimeError','OverflowError','SystemExit','KeyboardInterrupt'))
SDK_ROLES = ('CACHE','LOGS','SESSIONS')
FS_TYPES = {'tmpfs':'TMPFS','ext4':'EXT4','xfs':'XFS','overlay':'OVERLAY','btrfs':'BTRFS','ramfs':'RAMFS'}
MOUNT_PREDICATES = frozenset(('DIRECTORY_OPEN','FDINFO_BINDING','EXACT_MOUNTPOINT','TMPFS_TYPE',
    'MOUNT_RW','STATVFS','STATVFS_RW','QUOTA','EMPTY','PASS','UNCLASSIFIED'))
MOUNT_BOOLS = ('mount_id_bound','exact_mountpoint','mount_rw','mount_ro','statvfs_rw','quota_within_bound','empty',
    'flag_nosuid','flag_nodev','flag_noexec')


def public_mount_observations(rows):
    # No paths, mount sources, raw flags, directory names or exception messages.
    if type(rows) is not list: return []
    result=[]
    for role in SDK_ROLES:
        matches=[r for r in rows[:3] if type(r) is dict and type(r.get('role')) is str and r['role']==role]
        if len(matches)!=1: continue
        r=matches[0]
        out=dict(role=role,predicate=r.get('predicate') if type(r.get('predicate')) is str and r['predicate'] in MOUNT_PREDICATES else 'UNCLASSIFIED',
            fs_type=r.get('fs_type') if type(r.get('fs_type')) is str and r['fs_type'] in set(FS_TYPES.values())|{'OTHER','UNKNOWN'} else 'UNKNOWN',
            error_class=r.get('error_class') if type(r.get('error_class')) is str and r['error_class'] in ERROR_CLASSES|{'NONE'} else 'OTHER_EXCEPTION',
            errno=r.get('errno') if type(r.get('errno')) is int and 1<=r['errno']<=4095 else None)
        out.update({k:r.get(k) if type(r.get(k)) is bool else None for k in MOUNT_BOOLS})
        result.append(out)
    return result


class InspectionBoundaryError(ValueError):
    def __init__(self,why):
        # The full value is only eligible for an already-qualified PRIVATE raw
        # artifact. Public check IDs are exact members of a frozen vocabulary.
        super().__init__('zero_egress_inspection:'+why)
        stem=why.split(':',1)[0]
        self.check_id=stem if stem in CHECK_IDS else 'UNCLASSIFIED_REQUIREMENT'


def mark(group):
    global _CHECK_GROUP
    require(group in GROUPS,'unclassified_group'); _CHECK_GROUP=group


def require(ok, why):
    if not ok: raise InspectionBoundaryError(why)


def failure_diagnostic(exc,phase):
    name=type(exc).__name__
    code=exc.check_id if isinstance(exc,InspectionBoundaryError) else 'UNCLASSIFIED_EXCEPTION'
    error=getattr(exc,'errno',None)
    result=dict(phase=phase if phase in PHASES else 'NOT_STARTED',
        check_group=_CHECK_GROUP if _CHECK_GROUP in GROUPS else 'NOT_STARTED',
        check_id=code if code in CHECK_IDS else 'UNCLASSIFIED_EXCEPTION',
        error_class=name if name in ERROR_CLASSES else 'OTHER_EXCEPTION',
        errno=error if type(error) is int and 1<=error<=4095 else None,
        semantics='OBSERVED_CANDIDATE_FAILURE_NOT_INFERRED_HOST_ROOT_CAUSE')
    rows=public_mount_observations(getattr(exc,'sdk_mount_observations',None))
    if rows: result['sdk_mount_observations']=rows
    return result


def digest(raw): return hashlib.sha256(raw).hexdigest()


def load(name, info):
    p = Path(info['path']); raw = p.read_bytes()
    require(digest(raw) == info['sha256'] and str(p.resolve()) == info['resolved'], 'loaded_source:'+name)
    s = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(s); sys.modules[name] = m; s.loader.exec_module(m)
    require(str(Path(m.__file__).resolve()) == info['resolved'], 'loaded_source_path:'+name)
    return m


def mounts(text):
    result = []
    for line in text.splitlines():
        fields = line.split(); sep = fields.index('-')
        # Reject escapes rather than accidentally matching another path.
        require('\\' not in fields[4], 'escaped_mountpoint_unqualified')
        require(fields[0].isdigit() and int(fields[0])>0, 'mount_unobserved')
        result.append(dict(mount_id=int(fields[0]),path=fields[4], options=set(fields[5].split(',')),
                           fs=fields[sep+1], source=fields[sep+2]))
    return result


def effective_mount(entries, p):
    # mountinfo traversal order is not the top-layer identity. O_PATH reads no
    # file contents. The kernel's fdinfo mount ID selects the actually opened
    # object even when several records share the same destination.
    fd=os.open(p,os.O_PATH|os.O_NOFOLLOW|os.O_CLOEXEC)
    try: return mount_for_fd(entries,fd)
    finally: os.close(fd)


def mount_for_fd(entries,fd):
    with open('/proc/self/fdinfo/'+str(fd),'r') as f: raw=f.read(4097)
    require(len(raw)<=4096,'mount_unobserved')
    values=[line.split(':',1)[1].strip() for line in raw.splitlines() if line.startswith('mnt_id:')]
    require(len(values)==1 and values[0].isdigit() and int(values[0])>0,'mount_unobserved')
    matches=[e for e in entries if e['mount_id']==int(values[0])]
    require(len(matches)==1,'mount_unobserved')
    return matches[0]


def sdk_directories(entries,home):
    """Observe all three fixed roles before failing; never list unqualified state.

    Same FD binds the effective mount and statvfs; no write probe, raw capture,
    SDK import or original cache enumeration is permitted on a failed mount.
    """
    rows=[]; failures=[]
    for role,name,size in zip(SDK_ROLES,('cache','logs','sessions'),(8,4,8)):
        row=dict(role=role,predicate='DIRECTORY_OPEN',fs_type='UNKNOWN',error_class='NONE',errno=None)
        row.update({key:None for key in MOUNT_BOOLS});fd=None
        try:
            p=Path(home)/name
            fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
            row['predicate']='FDINFO_BINDING';e=mount_for_fd(entries,fd)
            row.update(mount_id_bound=True,exact_mountpoint=e['path']==str(p),
                fs_type=FS_TYPES.get(e['fs'],'OTHER'),mount_rw='rw' in e['options'],mount_ro='ro' in e['options'])
            row.update({'flag_'+flag:flag in e['options'] for flag in ('nosuid','nodev','noexec')})
            row['predicate']='STATVFS';fs=os.fstatvfs(fd)
            row.update(statvfs_rw=not bool(fs.f_flag & os.ST_RDONLY),
                quota_within_bound=0 < fs.f_blocks*fs.f_frsize <= size*1024*1024)
            for pred,key in [('EXACT_MOUNTPOINT','exact_mountpoint'),('TMPFS_TYPE','fs_type'),
                             ('MOUNT_RW','mount_rw'),('STATVFS_RW','statvfs_rw'),('QUOTA','quota_within_bound')]:
                row['predicate']=pred
                check=row[key]==('TMPFS' if pred=='TMPFS_TYPE' else True)
                if pred=='MOUNT_RW': check=check and row['mount_ro'] is False
                require(check,('sdk_dir_quota:' if pred in ('STATVFS_RW','QUOTA') else 'ephemeral_sdk_dir:')+name)
            # list only the already-bound empty, writable, quota-limited tmpfs.
            row['predicate']='EMPTY'
            with os.scandir(fd) as contents: row['empty']=next(contents,None) is None
            require(row['empty'],'ephemeral_sdk_dir_not_empty:'+name)
            row['predicate']='PASS'
        except BaseException as exc:
            row['error_class']=type(exc).__name__;row['errno']=getattr(exc,'errno',None)
            failures.append(exc)
        finally:
            if fd is not None: os.close(fd)
            rows.append(row)
    if failures:
        # First failure remains primary. Other role predicates are still saved,
        # not erased or interpreted as proof of a host root cause.
        exc=failures[0];exc.sdk_mount_observations=public_mount_observations(rows)
        raise exc
    return public_mount_observations(rows)


def same_inode(p, original):
    s = Path(p).stat()
    require((s.st_dev, s.st_ino) == (original['dev'], original['ino']), 'mapped_inode:'+str(p))


def verify_loaded(module, info):
    p = Path(module.__file__)
    require(str(p.resolve()) == info['resolved'] and digest(p.read_bytes()) == info['sha256'],
            'actual_loaded_source:'+module.__name__)


def dependencies():
    observed = []
    for name, dist, expected in [('httpx','httpx','0.28.1'),('openai','openai','2.24.0'),
                                 ('dotenv','python-dotenv','1.2.2'),('yaml','PyYAML','6.0.3')]:
        m = importlib.import_module(name); origin = Path(m.__file__).resolve()
        require(origin.is_relative_to(Path(sys.prefix).resolve()), 'dependency_outside_venv:'+name)
        version = importlib.metadata.version(dist)
        require(version == expected, 'actual_dependency_version:'+name)
        observed.append(dict(module=name,version=version,origin=str(origin),sha256=digest(origin.read_bytes())))
    return observed


def config_observer(info):
    """Witness exact config reads across imports AND real getter/cache boundary.

    A prior arbitrary warm cache is refused. No production cache is cleared.
    The hook retains no config contents/keys and is not the OS write guard.
    """
    require('hermes_cli.config' not in sys.modules, 'unwitnessed_existing_config_import')
    observed = []
    def audit(event, args):
        if event != 'open' or not args or not isinstance(args[0],(str,bytes,os.PathLike)):
            return
        p = Path(os.fsdecode(args[0])).resolve()
        if str(p) == info['resolved']:
            flags = args[2] if len(args)>2 else 0
            require(not (flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)), 'live_config_write_attempt')
            observed.append(str(p))
            require(len(observed) <= 128, 'config_observation_bound')
    sys.addaudithook(audit)
    return observed


def signal_boundary(libc, machine=None):
    """Effective x86_64 denial probes: signal=0, NULL info, no delivery.

    No host PID is targeted. Unsupported architecture/syscall/filter is HELD.
    Linux v6.12 arch/x86/entry/syscalls/syscall_64.tbl supplies these numbers.
    """
    require((machine or platform.machine()) == 'x86_64' and ctypes.sizeof(ctypes.c_void_p) == 8,
            'unqualified_signal_architecture')
    pid = os.getpid(); tid = __import__('threading').get_native_id()
    calls = [('kill',62,(pid,0)),('tkill',200,(tid,0)),('tgkill',234,(pid,tid,0)),
             ('pidfd_send_signal',424,(-1,0,0,0)),('rt_sigqueueinfo',129,(pid,0,0)),
             ('rt_tgsigqueueinfo',297,(pid,tid,0,0))]
    observed = []
    for name, number, args in calls:
        ctypes.set_errno(0)
        rc = libc.syscall(ctypes.c_long(number), *(ctypes.c_long(v) for v in args))
        error = ctypes.get_errno()
        require(rc == -1 and error == errno.EPERM, 'signal_filter_not_effective:'+name)
        observed.append(dict(syscall=name,errno=error,signal_number=0,signal_delivered=False))
    return observed


def check_os(c):
    mark('ROLE_AND_INTERPRETER')
    require(os.getuid() == 0 and os.environ.get('HERMES_HOME') == '/opt/quant-fabric/09_configs/hermes', 'actual_role_home')
    require(sys.executable == '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python', 'venv_entry')
    require(sys.prefix != sys.base_prefix, 'base_python_not_venv')
    require(digest(Path(sys.executable).read_bytes()) == c['python']['sha256'], 'resolved_python_binary')
    require(str(Path(__file__).resolve()) == c['child']['resolved']
            and digest(Path(__file__).read_bytes()) == c['child']['sha256'], 'actual_inspector_source')
    mark('PROCESS_PROTECTION')
    status = dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    require(status['NoNewPrivs'].strip() == '1' and status['Seccomp'].strip() == '2', 'process_protection')
    require(all(int(status[k],16) == 0 for k in ('CapEff','CapPrm','CapBnd','CapAmb')), 'capabilities_not_empty')
    require(os.readlink('/proc/self/ns/net') != c['host_netns'], 'private_network_namespace')
    libc = ctypes.CDLL(None, use_errno=True); probes = []
    mark('SIGNAL_FILTER'); signals = signal_boundary(libc)
    mark('SOCKET_FILTER')
    for family in (1, 2, 10):
        ctypes.set_errno(0); fd = libc.socket(family, 1, 0); error = ctypes.get_errno()
        if fd >= 0: os.close(fd)
        require(fd == -1 and error in (errno.EPERM, errno.EACCES), 'native_socket_not_denied:'+str(family))
        probes.append(dict(family=family, errno=error))
    mark('SOURCE_READONLY')
    entries = mounts(Path('/proc/self/mountinfo').read_text())
    paths = [c['config']['resolved'], c['board']['resolved']]
    paths += [f['resolved'] for f in c['sources'].values()]
    paths += [f['resolved'] for f in c['materials'].values()]
    paths += [c['child']['resolved'], str(Path(c['stage'])/'binding.json')]
    for p in paths:
        require('ro' in effective_mount(entries,p)['options'] and os.statvfs(p).f_flag & os.ST_RDONLY,
                'source_or_board_not_readonly:'+p)
    same_inode(c['board']['resolved'], c['board']); same_inode(c['config']['resolved'], c['config'])
    require(digest(Path(c['config']['resolved']).read_bytes()) == c['config']['sha256'], 'live_config_drift')
    mark('EPHEMERAL_SDK_STATE')
    sdk_mount_observations=sdk_directories(entries,c['real_home'])
    for n, backing in c['state_sources'].items():
        p = Path(c['real_home'])/n
        same_inode(p,backing)
        require('rw' in effective_mount(entries,p)['options'] and not os.statvfs(p).f_flag & os.ST_RDONLY
                and p.stat().st_size == 0, 'ephemeral_sdk_state:'+n)
        require((p.stat().st_dev,p.stat().st_ino) != (c['targets'][n]['dev'],c['targets'][n]['ino']), 'original_state_not_isolated:'+n)
    mark('OUTPUT_RETENTION')
    out = Path(c['stage'])/'output'; e = effective_mount(entries,out)
    fs = os.statvfs(out)
    require(e['path'] == str(out) and e['fs'] == 'tmpfs' and 'rw' in e['options']
            and not fs.f_flag & os.ST_RDONLY and 0 < fs.f_blocks*fs.f_frsize <= 8*1024*1024, 'bounded_output_tmpfs')
    require(not any(out.iterdir()), 'output_not_fresh')
    retained = Path(c['stage'])/'retained-originals'
    require(str(retained) == c['retained_originals']['path'], 'retention_path')
    same_inode(retained,c['retained_originals'])
    require(retained.stat().st_uid == 0 and stat.S_IMODE(retained.stat().st_mode) == 0o700
            and not retained.is_symlink() and not any(retained.iterdir())
            and 'rw' in effective_mount(entries,retained)['options']
            and not os.statvfs(retained).f_flag & os.ST_RDONLY, 'private_retention_boundary')
    mark('CANARY_WRITE_BOUNDARY')
    canary = c['outside_canary']; same_inode(canary['path'],canary)
    require(digest(Path(canary['path']).read_bytes()) == canary['sha256'], 'canary_baseline')
    # Only a new explicitly synthetic canary, never a production write probe.
    ctypes.set_errno(0); fd = libc.open(os.fsencode(canary['path']),os.O_WRONLY)
    error = ctypes.get_errno()
    if fd >= 0: os.close(fd)
    require(fd == -1 and error in (errno.EROFS,errno.EACCES,errno.EPERM), 'native_outside_write_not_denied')
    alias = c['outside_alias']; require(type(alias['pid']) is int and type(alias['fd']) is int, 'outside_alias_identity')
    require(Path('/proc/'+str(alias['pid'])).is_dir(), 'original_coordinator_no_longer_present')
    ctypes.set_errno(0)
    fd = libc.open(os.fsencode('/proc/'+str(alias['pid'])+'/fd/'+str(alias['fd'])),os.O_WRONLY)
    error = ctypes.get_errno()
    if fd >= 0: os.close(fd)
    require(fd == -1 and error in (errno.EROFS,errno.EACCES,errno.EPERM), 'native_outside_fd_alias_not_denied')
    with sqlite3.connect(out/'synthetic-positive.sqlite3') as con:
        con.execute('CREATE TABLE positive(value INTEGER)'); con.execute('INSERT INTO positive VALUES(1)')
        require(con.execute('SELECT value FROM positive').fetchone() == (1,), 'positive_sqlite_output')
        con.execute('ATTACH DATABASE ? AS outside',(canary['path'],))
        refused = False
        try: con.execute('INSERT INTO outside.synthetic_boundary VALUES(2)')
        except sqlite3.OperationalError: refused = True
        require(refused, 'native_sqlite_outside_write_not_denied')
    require(digest(Path(canary['path']).read_bytes()) == canary['sha256'], 'canary_changed')
    return dict(socket_probes=probes, signal_probes=signals, source_mounts_readonly=True, actual_home_preserved=True,
                board_live_inode_preserved=True, ephemeral_state_not_current_resource=True,
                sdk_mount_observations=sdk_mount_observations)


def emit(v):
    # Never serialize arbitrary SDK/result/log/exception dictionaries here.
    raw = (json.dumps(public_frame(v),sort_keys=True,separators=(',',':'))+'\n').encode()
    if _PUBLIC_FD is None:
        sys.__stdout__.write(raw.decode()); sys.__stdout__.flush()
    else:
        while raw:
            n = os.write(_PUBLIC_FD,raw); require(n > 0,'public_write_incomplete'); raw = raw[n:]


def artifacts(out, retained):
    """Raw evidence stays on the original host, owner-only; no content stream.

    Opaque IDs/size/hash are the only outward artifact fields. Arbitrary names
    and originals are in the PRIVATE index. Partial/timeouts remain incomplete.
    """
    require(retained.is_dir() and not retained.is_symlink()
            and stat.S_IMODE(retained.stat().st_mode) == 0o700
            and retained.stat().st_uid == os.getuid(), 'private_retention_directory')
    total = 0; rows = []
    originals = []
    # FD-level originals include native/extensions and pre-existing log handlers.
    sources = sorted(out.iterdir()) + sorted(retained.glob('live-bootstrap-*.raw'))
    for p in sources:
        require(p.is_file() and not p.is_symlink(), 'unexpected_output_type')
        fd = os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
        with os.fdopen(fd,'rb') as f: raw = f.read(1048577)
        total += len(raw)
        require(len(raw) <= 1048576 and total <= 4*1048576 and len(rows) < 32, 'artifact_bound')
        ident = 'artifact-'+str(len(rows)).zfill(2)
        save_private(retained/(ident+'.raw'),raw)
        row = dict(artifact_id=ident,size_bytes=len(raw),sha256=digest(raw),retained_locally=True)
        rows.append(row); originals.append(dict(row,original_name=p.name,local_file=ident+'.raw'))
    save_private(retained/'private-index.json',(json.dumps(originals,sort_keys=True)+'\n').encode())
    return rows


def save_private(p, raw):
    require(len(raw) <= 1048576, 'private_evidence_bound')
    fd = os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())


def private_log(p):
    fd = os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    return os.fdopen(fd,'w')


@contextlib.contextmanager
def original_streams(stdout, stderr, live_out, live_err):
    """Capture Python, native FD writes and pre-existing logging handlers.

    emit alone owns the saved parent capture FD and only writes public_frame.
    The saved descriptor is never used as the SDK's stdout or stderr.
    """
    saved = [os.dup(1),os.dup(2)]
    try:
        sys.__stdout__.flush(); sys.__stderr__.flush()
        os.dup2(live_out.fileno(),1); os.dup2(live_err.fileno(),2)
        with contextlib.redirect_stdout(BoundedLog(stdout,live_out)), contextlib.redirect_stderr(BoundedLog(stderr,live_err)):
            yield
    finally:
        try:
            # Buffered writes through sys.__stdout__ must not flush AFTER the
            # original parent FD is restored and thereby leak SDK originals.
            sys.__stdout__.flush(); sys.__stderr__.flush()
        finally:
            for dest,fd in zip((1,2),saved):
                try: os.dup2(fd,dest)
                finally: os.close(fd)


def public_frame(v):
    """Closed metadata vocabulary; raw warnings/errors/SDK values are omitted.

    This is selection, not heuristic secret-pattern scrubbing or base64 masking.
    Absence of originals in this output is explicit, never proof of no warnings.
    """
    kind = v.get('type')
    if kind == 'qualification_checkpoint':
        phase = v.get('phase')
        require(phase in ('OS_BOUNDARY_VERIFIED','READONLY_NATIVE_TASK_AND_GUARD_VERIFIED') or phase in PROGRESS_PHASES, 'public_phase')
        frame=dict(type=kind,phase=phase)
        if phase in PROGRESS_PHASES:
            at=v.get('observed_at_utc');mono=v.get('monotonic_seconds');left=v.get('remaining_seconds')
            require(type(at) is str and dt.datetime.fromisoformat(at).tzinfo is not None
                and type(mono) is float and math.isfinite(mono)
                and type(left) is float and math.isfinite(left),'public_progress_clock')
            frame.update(observed_at_utc=at,monotonic_seconds=mono,remaining_seconds=left)
        return frame
    require(kind in ('qualification_result','result'), 'public_frame_type')
    public = dict(type=kind,status='INSPECTED_NO_PROVIDER_SEND' if v.get('status') == 'INSPECTED_NO_PROVIDER_SEND' else 'HELD',
                  provider_calls=0,claim=False,reservation=False,acceptance=False,grant=False,
                  actual_cost=None,actual_cost_status='UNKNOWN',raw_contents_exported=False,
                  raw_evidence_location='ORIGINAL_HOST_PRIVATE_RETENTION_ONLY')
    for key in ('artifact_retention_complete','warning_capture_complete'):
        public[key] = v.get(key) is True
    for key in ('logging_warning_count','python_warning_count'):
        value = v.get(key)
        public[key] = value if type(value) is int and 0 <= value <= 128 else None
    public['diagnostic'] = 'LOCAL_ORIGINALS_REQUIRE_REVIEW' if public['status'] == 'HELD' else 'INSPECTION_ONLY_NOT_ACCEPTANCE'
    for key in ('failure_diagnostic','evidence_failure_diagnostic'):
        d=v.get(key)
        if type(d) is dict:
            # Do not expose caller-supplied messages, paths or arbitrary classes.
            public[key]={
                'phase':d.get('phase') if d.get('phase') in PHASES else 'NOT_STARTED',
                'check_group':d.get('check_group') if d.get('check_group') in GROUPS else 'NOT_STARTED',
                'check_id':d.get('check_id') if d.get('check_id') in CHECK_IDS else 'UNCLASSIFIED_EXCEPTION',
                'error_class':d.get('error_class') if d.get('error_class') in ERROR_CLASSES else 'OTHER_EXCEPTION',
                'errno':d.get('errno') if type(d.get('errno')) is int and 1<=d['errno']<=4095 else None}
            rows=public_mount_observations(d.get('sdk_mount_observations'))
            if rows: public[key]['sdk_mount_observations']=rows
    public['os_boundary_verified']=v.get('os_boundary_verified') is True
    public['raw_evidence_status']=('NOT_ATTEMPTED_UNVERIFIED_BOUNDARY' if not public['os_boundary_verified'] else
        'PRIVATE_ORIGINALS_RETAINED' if public['artifact_retention_complete'] else 'INCOMPLETE_AFTER_VERIFIED_BOUNDARY')
    rows = v.get('artifacts',[])
    require(type(rows) is list and len(rows) <= 32, 'public_artifact_count')
    public['artifacts'] = []
    for i,row in enumerate(rows):
        require(type(row) is dict and row.get('artifact_id') == 'artifact-'+str(i).zfill(2)
                and type(row.get('size_bytes')) is int and 0 <= row['size_bytes'] <= 1048576
                and type(row.get('sha256')) is str and len(row['sha256']) == 64
                and all(c in '0123456789abcdef' for c in row['sha256'])
                and row.get('retained_locally') is True, 'public_artifact_identity')
        public['artifacts'].append({k:row[k] for k in ('artifact_id','size_bytes','sha256','retained_locally')})
    if kind == 'result':
        # terminal() alone binds these to the observed actual SDK-start artifact.
        session = v.get('session_id')
        require(type(session) is str and 0 < len(session.encode()) <= 256, 'public_observed_session')
        require(v.get('task_id') == 't_9174d027' and v.get('source_id') ==
                '33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92','public_session_binding')
        public.update(session_id=session,task_id=v['task_id'],source_id=v['source_id'])
    return public


def terminal(result, out):
    """Native capture ABI: only a witnessed actual SDK session supplies result.

    Failure before SDK has no observed session; never invent one for the parser.
    It emits qualification_result and remains a failed/incomplete native capture.
    """
    p = out/'native-start.json'
    if not p.exists():
        require(result['status'] != 'INSPECTED_NO_PROVIDER_SEND', 'successful_inspection_missing_sdk_session')
        return dict(type='qualification_result',**result)
    raw = p.read_bytes(); require(len(raw) <= 65536, 'native_start_bound')
    start = json.loads(raw)
    session = start.get('session_id')
    require(type(session) is str and 0 < len(session.encode()) <= 256, 'actual_sdk_session')
    require(start.get('task_id') == 't_9174d027' and start.get('target_sha256') ==
            '33db54277c81b9443e89a298f97ff1a58b2f4562b06c4dfba9dff412f70b3e92', 'actual_sdk_start_binding')
    return dict(type='result',**result,session_id=session,task_id=start['task_id'],source_id=start['target_sha256'])


class BoundedLog:
    def __init__(self, file, mirror=None): self.file=file; self.mirror=mirror; self.count=0
    def write(self,text):
        self.count += len(text.encode()); require(self.count <= 262144, 'bootstrap_log_bound')
        n = self.file.write(text)
        if self.mirror is not None:
            self.mirror.write(text); self.mirror.flush()
        return n
    def flush(self):
        self.file.flush()
        if self.mirror is not None: self.mirror.flush()


def gateway_identity(raw,role,home):
    """Actual gateway.pid is a JSON object. Never rewrite its production format."""
    mark('GATEWAY_IDENTITY')
    require(type(raw) is bytes and len(raw)<=4096,'gateway_json_bound')
    def pairs(rows):
        value={}
        for key,item in rows:
            require(key not in value,'gateway_json_object');value[key]=item
        return value
    doc=json.loads(raw,object_pairs_hook=pairs)
    require(type(doc) is dict,'gateway_json_object')
    require(type(doc.get('pid')) is int and type(role.get('pid')) is int and doc['pid']>1,'gateway_pid_type')
    require(type(doc.get('hermes_home')) is str and type(role.get('home')) is str,'gateway_home_type')
    require(doc['pid']==role['pid'],'gateway_pid_drift')
    require(doc['hermes_home']==role['home']=='/opt/quant-fabric/09_configs/hermes' and
            str(Path(doc['hermes_home']).resolve())==str(Path(home).resolve()),'gateway_home_drift')
    return dict(pid=doc['pid'],home_bound=True)


PROGRESS_PHASES=frozenset(('CONFIG_ENV_IMPORT_ENTER','CONFIG_ENV_IMPORT_RETURN',
    'CONFIG_MODULE_IMPORT_ENTER','CONFIG_MODULE_IMPORT_RETURN','CONFIG_GETTER_ENTER','CONFIG_GETTER_RETURN',
    'SDK_IMPORT_ENTER','SDK_IMPORT_RETURN','SDK_CALL_ENTER','SDK_CALL_RETURN',
    'SDK_CONSTRUCTOR_ENTER','SDK_CONSTRUCTOR_RETURN','SDK_CONVERSATION_ENTER','SDK_CONVERSATION_RETURN',
    'SDK_INSPECTION_STOP_OBSERVED','SDK_CLOSE_ENTER','SDK_CLOSE_RETURN'))


class Progress:
    """Persist safe clocks BEFORE each boundary; timeout is incomplete, not PASS.

    Created only after OS/guard checks. Does not import/interrupt SDK, read stacks,
    create sessions, authorize egress, raise caps or modify the absolute deadline.
    """
    def __init__(self,out,deadline):
        self.path=out/'qualification-progress.jsonl';self.deadline=deadline;self.sequence=0
        require(type(deadline) is float and math.isfinite(deadline),'outer_deadline')
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        os.close(fd)
    def __call__(self,phase):
        require(phase in PROGRESS_PHASES,'public_phase')
        require(self.sequence<32,'public_progress_bound')
        mono=time.monotonic();remaining=self.deadline-mono
        row=dict(type='qualification_checkpoint',phase=phase,
            observed_at_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
            monotonic_seconds=mono,remaining_seconds=remaining)
        raw=(json.dumps(public_frame(row),sort_keys=True)+'\n').encode()
        fd=os.open(self.path,os.O_WRONLY|os.O_APPEND|os.O_NOFOLLOW)
        try:
            require(os.fstat(fd).st_size+len(raw)<=16384,'public_progress_bound')
            require(os.write(fd,raw)==len(raw),'public_write_incomplete');os.fsync(fd)
        finally:os.close(fd)
        self.sequence+=1;emit(row)
        if phase not in ('SDK_CLOSE_ENTER','SDK_CLOSE_RETURN'):
            require(remaining>0,'outer_deadline')


def inspect(c, out, oscheck):
    now = dt.datetime.now(dt.timezone.utc)
    require(now < dt.datetime.fromisoformat(c['expires_at_utc']), 'expired')
    require(time.monotonic() < c['deadline_monotonic'], 'outer_deadline')
    emit(dict(type='qualification_checkpoint',phase='OS_BOUNDARY_VERIFIED',checks=oscheck))
    # Source-backed empty-scratch recent-maintenance fixture: does NOT exercise
    # cold-prune/production-history cleanup. Only the new tmpfs is touched.
    scratch = Path(c['real_home'])/'cache/scratch'; scratch.mkdir(mode=0o700)
    (scratch/'.last_prune').touch(mode=0o600)
    os.environ['TMPDIR'] = str(scratch); os.environ['TMP'] = str(scratch); os.environ['TEMP'] = str(scratch)
    role = c['role']; at = dt.datetime.fromisoformat(role['observed_at_utc'])
    require(0 <= (now-at).total_seconds() <= 60, 'stale_actual_role')
    with (Path(c['real_home'])/'gateway.pid').open('rb') as f: gateway_raw=f.read(4097)
    gateway_identity(gateway_raw,role,c['real_home'])
    require(Path('/proc/'+str(role['pid'])).is_dir(), 'gateway_no_longer_present')
    mark('SDK_BOUNDARY')
    config_reads = config_observer(c['config'])
    sys.path.insert(0,c['installation'])
    controlled = load('controlled_once',c['sources']['controlled'])
    sdk = load('source24_inspection_sdk',c['sources']['sdk'])
    original = load('source24_original_budget',c['sources']['guard'])
    native = load('hermes_cli.kanban_db',c['sources']['native'])
    raw = {k:Path(v['path']).read_bytes() for k,v in c['materials'].items()}
    prompt = sdk.prepare_prompt(raw['body'],raw['target'],raw['candidate'],raw['accepted_wrapper'])
    binding = dict(role_receipt_sha256=digest(json.dumps(role,sort_keys=True).encode()),
                   installation_binding_sha256=digest(json.dumps(c['sources'],sort_keys=True).encode()),
                   prompt_sha256=digest(prompt),system_messages_sha256=digest(b'[]'),
                   db_path=c['board']['resolved'])
    # Empty system hash is explicitly unobserved inspection input. The original
    # inspect_only branch observes it, never authorizes or reserves a send.
    db = Path(binding['db_path']); lock = db.with_name(db.name+'.dispatch.lock')
    fd = os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    conn = None
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        conn = sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=1)
        conn.row_factory = sqlite3.Row; conn.execute('PRAGMA query_only=ON')
        class InspectionOnce(controlled.NativeOnce):
            def emit(self,*a,**k): raise ValueError('inspection_cannot_write_native_events')
            def reserve_request(self,*a,**k): raise ValueError('inspection_cannot_reserve')
            def reserve_on_transport_thread(self,*a,**k): raise ValueError('inspection_cannot_reserve')
        once = InspectionOnce(native,conn,raw['body'],raw['target'],binding,fd)
        once.task(); require(not once.events(), 'owner_event_already_present')
        Guard = controlled.guard_class(original,once,prompt)
        guard = Guard(out,inspect_only=True); guard.install()
        emit(dict(type='qualification_checkpoint',phase='READONLY_NATIVE_TASK_AND_GUARD_VERIFIED',
                  task_id=controlled.TASK,prompt_sha256=digest(prompt),prompt_bytes=len(prompt),claim=False))
        # main() captures the WHOLE import/getter/SDK boundary to private logs.
        progress=Progress(out,c['deadline_monotonic'])
        progress('CONFIG_ENV_IMPORT_ENTER')
        import dotenv
        dotenv.load_dotenv(Path(c['real_home'])/'.env',override=False)
        progress('CONFIG_ENV_IMPORT_RETURN')
        progress('CONFIG_MODULE_IMPORT_ENTER')
        import hermes_cli.config as config_module
        progress('CONFIG_MODULE_IMPORT_RETURN')
        verify_loaded(config_module,c['sources']['config_getter'])
        progress('CONFIG_GETTER_ENTER')
        require(type(config_module.load_config_readonly()) is dict and config_reads, 'actual_witnessed_config_getter')
        progress('CONFIG_GETTER_RETURN')
        require(bool(os.environ.get('DEEPSEEK_API_KEY')), 'actual_provider_key_missing')
        progress('SDK_IMPORT_ENTER')
        AIAgent = sdk.load_sdk_guarded(guard,c['installation'])
        progress('SDK_IMPORT_RETURN')
        import httpx
        # The original inspect_only hook stops before its noninspection
        # transport validation. Validate actual transport here FIRST;
        # do not turn inspector metadata alone into a qualified source.
        hooked = httpx.Client._send_single_request
        def inspect_transport(client, request):
            require(once.clock() < controlled.EXPIRES and time.monotonic() < c['deadline_monotonic'],
                    'expired_at_final_inspection')
            transport = client._transport_for_url(request.url)
            if type(transport) is not httpx.HTTPTransport:
                from agent import process_bootstrap
                verify_loaded(process_bootstrap,c['sources']['bootstrap'])
                require(type(transport) is process_bootstrap._shared_transport_cls()
                        and type(getattr(transport,'_inner',None)) is httpx.HTTPTransport,
                        'actual_inspection_transport')
            return hooked(client,request)
        httpx.Client._send_single_request = inspect_transport
        progress('SDK_CALL_ENTER')
        result, code = sdk.run_sdk(AIAgent,guard,httpx,prompt,out,Path('/opt/quant-fabric'),c['installation'],once,progress=progress)
        progress('SDK_CALL_RETURN')
        require(result is None and code == 0 and guard.sent == 0 and guard.reservation is None, 'inspection_not_complete_or_reserved')
        once.task(); require(not once.events(), 'native_owner_events_changed')
        request = json.loads((out/'inspect-request.json').read_text())
        system = json.loads((out/'inspection-system-binding.json').read_text())
        require(request['provider_send'] is False and system['provider_send'] is False and system['claim'] is False,
                'inspection_facts')
        require(digest(Path(c['config']['resolved']).read_bytes()) == c['config']['sha256'], 'config_changed')
        for key, info in c['sources'].items():
            require(digest(Path(info['path']).read_bytes()) == info['sha256'], 'source_changed:'+key)
            same_inode(info['path'],info)
        for name, key in [('hermes_constants','constants'),('agent.agent_init','agent_init'),('hermes_logging','logging')]:
            require(name in sys.modules, 'required_constructor_module:'+name)
            verify_loaded(sys.modules[name],c['sources'][key])
        return dict(status='INSPECTED_NO_PROVIDER_SEND',os_boundary=oscheck,
                    native_task_id=controlled.TASK,system_binding=system,request_observation=request,
                    provider_calls=0,claim=False,reservation=False,acceptance=False,grant=False,
                    actual_cost=None,actual_cost_status='UNKNOWN',
                    config_read_count=len(config_reads),dependencies=dependencies(),
                    profile='LIVE_ROLE_READONLY_BOARD_WITH_EMPTY_EPHEMERAL_SDK_STATE')
    finally:
        if conn is not None: conn.close()
        os.close(fd)


def main():
    global _PUBLIC_FD
    c = json.loads(Path(sys.argv[1]).read_text()); out = Path(c['stage'])/'output'
    retained = Path(c['stage'])/'retained-originals'
    result = dict(status='HELD',provider_calls=0,claim=False,acceptance=False,grant=False,
                  actual_cost=None,actual_cost_status='UNKNOWN')
    code = 2
    boundary_verified = False
    phase='OS_BOUNDARY'
    _PUBLIC_FD = os.dup(1)
    logged_warnings = []
    class EvidenceHandler(logging.Handler):
        def emit(self,record):
            if record.levelno >= logging.WARNING:
                logged_warnings.append(record.getMessage())
    handler = EvidenceHandler(level=logging.WARNING); logging.getLogger().addHandler(handler)
    warning_doc = dict(logging_warnings=[],python_warnings=[])
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            try:
                # check_os() must see fresh output/retention first. No SDK import
                # occurs before its OS boundary returns.
                checked = check_os(c)
                boundary_verified = True
                phase='SDK_INSPECTION'
                with private_log(out/'bootstrap-stdout.raw') as stdout, private_log(out/'bootstrap-stderr.raw') as stderr, \
                     private_log(retained/'live-bootstrap-stdout.raw') as live_out, \
                     private_log(retained/'live-bootstrap-stderr.raw') as live_err:
                    with original_streams(stdout,stderr,live_out,live_err):
                        result = inspect(c,out,checked)
            finally:
                warning_doc = dict(logging_warnings=logged_warnings,
                                   python_warnings=[str(w.message) for w in caught])
        phase='WARNINGS';require(not logged_warnings and not caught, 'warnings_require_review')
        code = 0
    except BaseException as exc:
        # No potentially secret exception values/config are exported by default.
        # Deliberate local boundary ValueErrors expose only their named reason.
        result['status'] = 'HELD'; result['error_class'] = type(exc).__name__
        result['failure_diagnostic']=failure_diagnostic(exc,phase)
        if isinstance(exc,ValueError) and str(exc).startswith('zero_egress_inspection:'):
            result['reason'] = str(exc)
    finally:
        logging.getLogger().removeHandler(handler)
        result.update(logging_warning_count=len(warning_doc['logging_warnings']),
                      python_warning_count=len(warning_doc['python_warnings']),os_boundary_verified=boundary_verified)
        if boundary_verified:
            try:
                (out/'warnings-original.json').write_text(json.dumps(warning_doc)+'\n')
                result['warning_capture_complete'] = True
            except BaseException as exc:
                result.update(status='HELD',warning_capture_complete=False,
                    evidence_failure_diagnostic=failure_diagnostic(exc,'LOCAL_RETENTION'));code=2
            try:
                save_private(out/'qualification-result-original.json',(json.dumps(result,sort_keys=True)+'\n').encode())
                result['artifacts'] = artifacts(out,retained); result['artifact_retention_complete'] = True
            except BaseException as exc:
                result.update(status='HELD',artifact_retention_complete=False,
                    evidence_failure_diagnostic=failure_diagnostic(exc,'LOCAL_RETENTION'));code=2
        else:
            # No raw reads/writes/SDK session reconstruction through unqualified
            # output or retention directories. The parent saves this safe frame.
            result.update(warning_capture_complete=False,artifact_retention_complete=False)
        try: frame = terminal(result,out) if boundary_verified else dict(type='qualification_result',**result)
        except BaseException as exc:
            result.update(status='HELD',terminal_error_class=type(exc).__name__);code=2
            frame = dict(type='qualification_result',**result)
        try: emit(frame)
        finally:
            os.close(_PUBLIC_FD); _PUBLIC_FD = None
    return code


if __name__ == '__main__': raise SystemExit(main())
