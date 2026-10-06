"""Original-role zero-egress inspection; explicitly NOT a paid call entry.

Must run only under namespace_profile's effective verified process protections.
No Landlock dependency; no persistent mount/permission/security modification.
"""
import base64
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
import logging
import os
from pathlib import Path
import sqlite3
import stat
import sys
import time
import warnings


def require(ok, why):
    if not ok: raise ValueError('zero_egress_inspection:'+why)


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
        result.append(dict(path=fields[4], options=set(fields[5].split(',')),
                           fs=fields[sep+1], source=fields[sep+2]))
    return result


def effective_mount(entries, p):
    p = Path(p)
    found = [e for e in entries if p == Path(e['path']) or Path(e['path']) in p.parents]
    require(bool(found), 'mount_unobserved:'+str(p))
    # For stacked mounts at one path the last mountinfo entry is the active one.
    return max(enumerate(found), key=lambda x: (len(Path(x[1]['path']).parts), x[0]))[1]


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


def check_os(c):
    require(os.getuid() == 0 and os.environ.get('HERMES_HOME') == '/opt/quant-fabric/09_configs/hermes', 'actual_role_home')
    require(sys.executable == '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python', 'venv_entry')
    require(sys.prefix != sys.base_prefix, 'base_python_not_venv')
    require(digest(Path(sys.executable).read_bytes()) == c['python']['sha256'], 'resolved_python_binary')
    require(str(Path(__file__).resolve()) == c['child']['resolved']
            and digest(Path(__file__).read_bytes()) == c['child']['sha256'], 'actual_inspector_source')
    status = dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    require(status['NoNewPrivs'].strip() == '1' and status['Seccomp'].strip() == '2', 'process_protection')
    require(all(int(status[k],16) == 0 for k in ('CapEff','CapPrm','CapBnd','CapAmb')), 'capabilities_not_empty')
    require(os.readlink('/proc/self/ns/net') != c['host_netns'], 'private_network_namespace')
    libc = ctypes.CDLL(None, use_errno=True); probes = []
    for family in (1, 2, 10):
        ctypes.set_errno(0); fd = libc.socket(family, 1, 0); error = ctypes.get_errno()
        if fd >= 0: os.close(fd)
        require(fd == -1 and error in (errno.EPERM, errno.EACCES), 'native_socket_not_denied:'+str(family))
        probes.append(dict(family=family, errno=error))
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
    for n, size in [('cache',8),('logs',4),('sessions',8)]:
        p = Path(c['real_home'])/n; e = effective_mount(entries,p)
        require(e['path'] == str(p) and e['fs'] == 'tmpfs' and 'rw' in e['options'], 'ephemeral_sdk_dir:'+n)
        fs = os.statvfs(p); require(not fs.f_flag & os.ST_RDONLY and 0 < fs.f_blocks*fs.f_frsize <= size*1024*1024, 'sdk_dir_quota:'+n)
        require(not any(p.iterdir()), 'ephemeral_sdk_dir_not_empty:'+n)
    for n, backing in c['state_sources'].items():
        p = Path(c['real_home'])/n
        same_inode(p,backing)
        require('rw' in effective_mount(entries,p)['options'] and not os.statvfs(p).f_flag & os.ST_RDONLY
                and p.stat().st_size == 0, 'ephemeral_sdk_state:'+n)
        require((p.stat().st_dev,p.stat().st_ino) != (c['targets'][n]['dev'],c['targets'][n]['ino']), 'original_state_not_isolated:'+n)
    out = Path(c['stage'])/'output'; e = effective_mount(entries,out)
    fs = os.statvfs(out)
    require(e['path'] == str(out) and e['fs'] == 'tmpfs' and 'rw' in e['options']
            and not fs.f_flag & os.ST_RDONLY and 0 < fs.f_blocks*fs.f_frsize <= 8*1024*1024, 'bounded_output_tmpfs')
    require(not any(out.iterdir()), 'output_not_fresh')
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
    return dict(socket_probes=probes, source_mounts_readonly=True, actual_home_preserved=True,
                board_live_inode_preserved=True, ephemeral_state_not_current_resource=True)


def emit(v):
    sys.__stdout__.write(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n'); sys.__stdout__.flush()


def artifacts(out):
    """Persist bounded originals through original consumer stdout before tmpfs exit.

    Interrupted/timeout capture without a complete final stream remains UNKNOWN.
    These private local artifacts are NOT a request to upload the rejected pack.
    """
    total = 0; rows = []
    for p in sorted(out.iterdir()):
        require(p.is_file() and not p.is_symlink(), 'unexpected_output_type')
        raw = p.read_bytes(); total += len(raw)
        require(len(raw) <= 1048576 and total <= 4*1048576 and len(rows) < 32, 'artifact_bound')
        rows.append(dict(name=p.name,size_bytes=len(raw),sha256=digest(raw)))
        for offset in range(0,len(raw),24576):
            emit(dict(type='qualification_artifact',name=p.name,offset=offset,
                      bytes_b64=base64.b64encode(raw[offset:offset+24576]).decode()))
        emit(dict(type='qualification_artifact_end',**rows[-1]))
    return rows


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
    def __init__(self, file): self.file=file; self.count=0
    def write(self,text):
        self.count += len(text.encode()); require(self.count <= 262144, 'bootstrap_log_bound')
        return self.file.write(text)
    def flush(self): self.file.flush()


def inspect(c, out):
    now = dt.datetime.now(dt.timezone.utc)
    require(now < dt.datetime.fromisoformat(c['expires_at_utc']), 'expired')
    require(time.monotonic() < c['deadline_monotonic'], 'outer_deadline')
    oscheck = check_os(c); emit(dict(type='qualification_checkpoint',phase='OS_BOUNDARY_VERIFIED',checks=oscheck))
    # Source-backed empty-scratch recent-maintenance fixture: does NOT exercise
    # cold-prune/production-history cleanup. Only the new tmpfs is touched.
    scratch = Path(c['real_home'])/'cache/scratch'; scratch.mkdir(mode=0o700)
    (scratch/'.last_prune').touch(mode=0o600)
    os.environ['TMPDIR'] = str(scratch); os.environ['TMP'] = str(scratch); os.environ['TEMP'] = str(scratch)
    role = c['role']; at = dt.datetime.fromisoformat(role['observed_at_utc'])
    require(0 <= (now-at).total_seconds() <= 60, 'stale_actual_role')
    require(int((Path(c['real_home'])/'gateway.pid').read_text().strip()) == role['pid'], 'gateway_pid_drift')
    require(Path('/proc/'+str(role['pid'])).is_dir(), 'gateway_no_longer_present')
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
        with (out/'bootstrap-stdout.raw').open('x') as stdout, (out/'bootstrap-stderr.raw').open('x') as stderr:
            with contextlib.redirect_stdout(BoundedLog(stdout)), contextlib.redirect_stderr(BoundedLog(stderr)):
                import dotenv
                dotenv.load_dotenv(Path(c['real_home'])/'.env',override=False)
                import hermes_cli.config as config_module
                verify_loaded(config_module,c['sources']['config_getter'])
                require(type(config_module.load_config_readonly()) is dict and config_reads, 'actual_witnessed_config_getter')
                require(bool(os.environ.get('DEEPSEEK_API_KEY')), 'actual_provider_key_missing')
                AIAgent = sdk.load_sdk_guarded(guard,c['installation'])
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
                result, code = sdk.run_sdk(AIAgent,guard,httpx,prompt,out,Path('/opt/quant-fabric'),c['installation'],once)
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
    c = json.loads(Path(sys.argv[1]).read_text()); out = Path(c['stage'])/'output'
    result = dict(status='HELD',provider_calls=0,claim=False,acceptance=False,grant=False,
                  actual_cost=None,actual_cost_status='UNKNOWN')
    code = 2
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
            try: result = inspect(c,out)
            finally:
                warning_doc = dict(logging_warnings=logged_warnings,
                                   python_warnings=[str(w.message) for w in caught])
        require(not logged_warnings and not caught, 'warnings_require_review')
        code = 0
    except BaseException as exc:
        # No potentially secret exception values/config are exported by default.
        # Deliberate local boundary ValueErrors expose only their named reason.
        result['status'] = 'HELD'; result['error_class'] = type(exc).__name__
        if isinstance(exc,ValueError) and str(exc).startswith('zero_egress_inspection:'):
            result['reason'] = str(exc)
    finally:
        logging.getLogger().removeHandler(handler)
        try: (out/'warnings-original.json').write_text(json.dumps(warning_doc)+'\n')
        except BaseException as exc:
            result.update(status='HELD',warning_capture_complete=False,warning_capture_error_class=type(exc).__name__);code=2
        try: result['artifacts'] = artifacts(out); result['artifact_stream_complete'] = True
        except BaseException as exc:
            result.update(status='HELD',artifact_stream_complete=False,artifact_error_class=type(exc).__name__); code=2
        try: frame = terminal(result,out)
        except BaseException as exc:
            result.update(status='HELD',terminal_error_class=type(exc).__name__);code=2
            frame = dict(type='qualification_result',**result)
        emit(frame)
    return code


if __name__ == '__main__': raise SystemExit(main())
