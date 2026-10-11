"""Bounded read-only view of existing V8 task projections.

Never initializes SQLite, projects an outbox, creates a lock, or updates SQL.
An unprojected task command makes resource/task inventory unknown and denies
this execution. Reconciliation remains the original authorized writer's job.
"""
import fcntl
import json
from pathlib import Path
import hashlib
import subprocess
import sys
import stat
import time
import os

MAX_LEDGER_BYTES = 16777216
MAX_ROWS = 65536
MAX_ROW_BYTES = 262144
GUARD_ID = 'LINUX_X86_64_SECCOMP_READONLY_NETWORK_DENIED_V1'
# Approved pins are part of this reader's independently reviewable source.
# First-import disk changes cannot create a new self-approved helper identity.

READ_CODES = frozenset(('preengine_snapshot_helper_bound_or_alias',
    'preengine_snapshot_unapproved_helper_source', 'preengine_snapshot_node_projection_unknown',
    'preengine_snapshot_node_projection_changed', 'preengine_snapshot_node_authority_unknown',
    'preengine_snapshot_physical_file', 'preengine_snapshot_ledger_bound',
    'preengine_snapshot_row_bound_or_incomplete', 'preengine_snapshot_row_object',
    'preengine_snapshot_ledger_changed', 'preengine_snapshot_helper_source_drift',
    'preengine_snapshot_query_identity', 'preengine_snapshot_root',
    'preengine_snapshot_task_projection_unknown', 'preengine_snapshot_task_id',
    'preengine_snapshot_database_changed','STREAM_HISTORY_SCAN_BOUND',
    'STREAM_CURRENT_STATE_BOUND','STREAM_SCAN_TIME_BOUND'))
CHILD_STAGES = frozenset(('QUERY_SOURCE','SANDBOX_INSTALL','SQLITE_OPEN','SQLITE_READONLY_QUERY'))
CHILD_CODES = frozenset(('snapshot_query_source_bound','snapshot_query_physical_file',
    'snapshot_query_database_unknown','snapshot_query_WAL_index_unknown',
    'snapshot_query_database_changed','snapshot_query_root','snapshot_query_compiled_source_identity',
    'snapshot_linux_x86_64_required','SQLITE_ERROR','SQLITE_INTERNAL','SQLITE_PERM','SQLITE_BUSY',
    'SQLITE_LOCKED','SQLITE_NOMEM','SQLITE_READONLY','SQLITE_INTERRUPT','SQLITE_IOERR',
    'SQLITE_CORRUPT','SQLITE_FULL','SQLITE_CANTOPEN','SQLITE_PROTOCOL','SQLITE_SCHEMA',
    'SQLITE_MISUSE','SQLITE_NOTADB','SQLITE_OTHER','FILE_ABSENT','ACCESS_DENIED',
    'SECCOMP_INSTALL_REFUSED','OS_UNPROVEN','QUERY_UNMAPPED'))
class RoutedFailure(ValueError):
    def __init__(self, stage, predicate, process=None):
        super().__init__('bounded_Hub_original_reader_failure_v2')
        self.stage=stage;self.predicate=predicate;self.process=process

def classify(error):
    code=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if isinstance(code,str) and code in READ_CODES:return code
    if isinstance(error,BlockingIOError):return 'LOCK_BUSY'
    if isinstance(error,FileNotFoundError):return 'FILE_ABSENT'
    if isinstance(error,PermissionError):return 'ACCESS_DENIED'
    if isinstance(error,json.JSONDecodeError):return 'JSON_INVALID'
    if isinstance(error,OSError):return 'OS_UNPROVEN'
    return 'READER_UNMAPPED'

def helper_bytes(path):
    if path.resolve()!=path or not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_size>524288:
        raise ValueError('preengine_snapshot_helper_bound_or_alias')
    with path.open('rb') as stream:raw=stream.read(524289)
    if len(raw)>524288:raise ValueError('preengine_snapshot_helper_bound_or_alias')
    return raw

_HELPER_PINS={'deterministic_snapshot_query_diagnostic_v2.py': '24604cf9f24fb7f703eae87d42885d0a966c42ce512d88a9febfbbf06f99c4f5', 'deterministic_snapshot_sandbox.py': '0ce4e6940cabbd168c96268c71c32167cf8b9fbbd3c15ddc0339057c301b8e8e'}
_HELPERS={name:helper_bytes(Path(__file__).parent/name) for name in _HELPER_PINS}
if any(hashlib.sha256(raw).hexdigest()!=_HELPER_PINS[name] for name,raw in _HELPERS.items()):
    raise ValueError('preengine_snapshot_unapproved_helper_source')

def file_identity(path):
    try:
        path=regular(path);st=path.stat()
    except FileNotFoundError:return None
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)

def node_snapshot(root, node_id):
    """Read the existing authoritative projection; never rebuild stale state."""
    directory=Path(root)/'14_ledgers'
    path=regular(directory/'latest_node_state.json')
    sources=[path,regular(directory/'nodes.jsonl'),regular(directory/'heartbeats.jsonl')]
    def identity(p):
        st=p.stat();return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
    before=[identity(p) for p in sources]
    if not 0 < before[0][2] <= 1048576 or before[0][3] < max(v[3] for v in before[1:]):
        raise ValueError('preengine_snapshot_node_projection_unknown')
    with path.open('rb') as stream:raw=stream.read(1048577)
    if len(raw) > 1048576 or before != [identity(p) for p in sources]:
        raise ValueError('preengine_snapshot_node_projection_changed')
    value=json.loads(raw)
    workers=value.get('workers',value) if type(value) is dict else {}
    node=workers.get(node_id) if type(workers) is dict else None
    if type(node) is not dict or node.get('canonical_authoritative') is not True:
        raise ValueError('preengine_snapshot_node_authority_unknown')
    return node

def regular(path):
    path = Path(path)
    if path.resolve() != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('preengine_snapshot_physical_file')
    return path

def rows(path):
    path = regular(path)
    before = path.stat()
    if before.st_size > MAX_LEDGER_BYTES:
        raise ValueError('preengine_snapshot_ledger_bound')
    result = []
    with path.open('rb') as stream:
        while True:
            raw = stream.readline(MAX_ROW_BYTES + 1)
            if not raw: break
            if len(raw) > MAX_ROW_BYTES or not raw.endswith(b'\n') or len(result) >= MAX_ROWS:
                raise ValueError('preengine_snapshot_row_bound_or_incomplete')
            if raw.strip():
                row = json.loads(raw)
                if type(row) is not dict: raise ValueError('preengine_snapshot_row_object')
                result.append(row)
    after = path.stat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) != (
            after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('preengine_snapshot_ledger_changed')
    return result

def pending_query(root, *, include_legacy=False):
    # Compile exactly the source bytes captured by this qualified reader, not
    # a second unpinned filesystem import. Both disk identities are rechecked.
    for name,raw in _HELPERS.items():
        if helper_bytes(Path(__file__).parent/name)!=raw:
            raise ValueError('preengine_snapshot_helper_source_drift')
    query_path=str(Path(__file__).parent/'deterministic_snapshot_query_diagnostic_v2.py')
    guard_path=str(Path(__file__).parent/'deterministic_snapshot_sandbox.py')
    argv=[query_path,'--root',str(root)]+(['--include-legacy'] if include_legacy else [])
    source=('import sys,types\n'
            + 'm=types.ModuleType("deterministic_snapshot_sandbox")\n'
            + 'm.__file__='+repr(guard_path)+'\n'
            + 'm._QF_VERIFIED_SOURCE_SHA='+repr(_HELPER_PINS['deterministic_snapshot_sandbox.py'])+'\n'
            + 'exec(compile('+repr(_HELPERS['deterministic_snapshot_sandbox.py'])+','+repr(guard_path)+',"exec"),m.__dict__)\n'
            + 'sys.modules[m.__name__]=m\n'
            + 'sys.argv='+repr(argv)+'\n'
            + 'exec(compile('+repr(_HELPERS['deterministic_snapshot_query_diagnostic_v2.py'])+','+repr(query_path)+',"exec"),'
              + repr({'__name__':'__main__','__file__':query_path,
                      '_QF_VERIFIED_SOURCE_SHA':_HELPER_PINS['deterministic_snapshot_query_diagnostic_v2.py']})+')\n')
    try:
        result=subprocess.run([sys.executable,'-I','-B','-'],input=source.encode(),
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={},close_fds=True,timeout=3)
    except subprocess.TimeoutExpired as error:
        raise RoutedFailure('QUERY_PROCESS','QUERY_TIMEOUT',dict(returncode=None,timeout=True,
            stderr_present=None,stdout_bounded=False,child_failure=None)) from error
    except (subprocess.SubprocessError, OSError) as error:
        raise RoutedFailure('QUERY_PROCESS','QUERY_LAUNCH_UNPROVEN') from error
    process=dict(returncode=result.returncode if type(result.returncode) is int else None,
        timeout=False,stderr_present=bool(result.stderr),stdout_bounded=len(result.stdout)<=4096,
        child_failure=None)
    if len(result.stdout)>4096:
        raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_BOUND',process)
    try:value=json.loads(result.stdout)
    except (ValueError,TypeError):
        raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_INVALID',process)
    if result.returncode!=0 or result.stderr:
        if (type(value) is dict and set(value)=={'schema','stage','predicate','exception_class','raw_error_exported'}
            and value.get('schema')=='bounded_Hub_query_failure_v2'
            and type(value.get('stage')) is str and value.get('stage') in CHILD_STAGES
            and type(value.get('predicate')) is str and value.get('predicate') in CHILD_CODES
            and type(value.get('exception_class')) is str and value.get('exception_class') in {'SQLITE','ValueError','OSError'}
            and value.get('raw_error_exported') is False):process['child_failure']=value
        raise RoutedFailure('QUERY_PROCESS','QUERY_NONZERO' if result.returncode!=0
            else 'QUERY_STDERR_PRESENT',process)
    if type(value) is not dict:raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_INVALID',process)
    if value.get('guard')!=GUARD_ID or value.get('query_sha256')!=_HELPER_PINS['deterministic_snapshot_query_diagnostic_v2.py'] or value.get('sandbox_sha256')!=_HELPER_PINS['deterministic_snapshot_sandbox.py']:
        raise ValueError('preengine_snapshot_query_identity')
    return value

MAX_HISTORY_SCAN_BYTES = 134217728
MAX_CURRENT_STATE_BYTES = MAX_LEDGER_BYTES
MAX_LEDGER_SCAN_SECONDS = 2.0

def fold_current_stream(path, states, state_sizes):
    """Complete EOF fold, bounded history I/O and latest-state retention.

    This does not certify DB-only history or truncate a ledger. Original legacy
    then canonical order and last occurrence wins remain exact. The former
    materialized history list is never created; the original 16MiB bound now
    applies to retained latest row bytes, independently of historical scan I/O.
    """
    path=regular(path)
    before=path.stat()
    shape=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    if before.st_size>MAX_HISTORY_SCAN_BYTES:
        raise ValueError('STREAM_HISTORY_SCAN_BOUND')
    began=time.monotonic(); scanned=0; count=0; current=sum(state_sizes.values())
    with path.open('rb') as stream:
        if shape(before)!=shape(os.fstat(stream.fileno())):
            raise ValueError('preengine_snapshot_ledger_changed')
        while True:
            if time.monotonic()-began>MAX_LEDGER_SCAN_SECONDS:
                raise ValueError('STREAM_SCAN_TIME_BOUND')
            raw=stream.readline(MAX_ROW_BYTES+1)
            if not raw:break
            scanned+=len(raw);count+=1
            if len(raw)>MAX_ROW_BYTES or not raw.endswith(b'\n') or count>MAX_ROWS:
                raise ValueError('preengine_snapshot_row_bound_or_incomplete')
            if scanned>MAX_HISTORY_SCAN_BYTES:
                raise ValueError('STREAM_HISTORY_SCAN_BOUND')
            if not raw.strip():continue
            row=json.loads(raw)
            if type(row) is not dict:raise ValueError('preengine_snapshot_row_object')
            task_id=row.get('task_id')
            if not task_id:continue
            if type(task_id) is not str:raise ValueError('preengine_snapshot_task_id')
            current+=len(raw)-state_sizes.get(task_id,0)
            if current>MAX_CURRENT_STATE_BYTES or task_id not in states and len(states)>=MAX_ROWS:
                raise ValueError('STREAM_CURRENT_STATE_BOUND')
            states[task_id]=row;state_sizes[task_id]=len(raw)
        if scanned!=before.st_size or shape(before)!=shape(os.fstat(stream.fileno())) \
            or shape(before)!=shape(path.stat()):
            raise ValueError('preengine_snapshot_ledger_changed')
    ended=time.monotonic()
    if not began<=ended<=began+MAX_LEDGER_SCAN_SECONDS:
        raise ValueError('STREAM_SCAN_TIME_BOUND')
    return dict(rows_scanned=count,bytes_scanned=scanned,current_state_bytes=current,
        complete_eof=True,history_materialized=False)


def task_snapshot(root, *, include_legacy=False):
    root=Path(root)
    if not root.is_absolute() or root.resolve()!=root:
        raise ValueError('preengine_snapshot_root')
    directory=root/'14_ledgers';paths=[directory/'tasks.jsonl']
    if include_legacy:paths.insert(0,root/'02_tasks/tasks.jsonl')
    try:lock=regular(directory/'v8_canonical_core.project.lock')
    except (ValueError,OSError) as error:raise RoutedFailure('PROJECTION_LOCK_SOURCE',classify(error)) from error
    try:database=regular(directory/'v8_canonical_core.sqlite3')
    except (ValueError,OSError) as error:raise RoutedFailure('SQLITE_SOURCE',classify(error)) from error
    with lock.open('rb') as handle:
        # This is the original projection writer's lock, not a claimed global
        # SQL writer fence. Stable DB/WAL identities exclude concurrent commits;
        # transient changes deny this read and leave reconciliation to its owner.
        try:fcntl.flock(handle.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError as error:raise RoutedFailure('PROJECTION_LOCK',classify(error)) from error
        observed=[database,Path(str(database)+'-wal'),Path(str(database)+'-shm'),Path(str(database)+'-journal')]
        value=pending_query(root,include_legacy=include_legacy)
        if value.get('pending') is not False:
            raise RoutedFailure('TASK_PROJECTION','preengine_snapshot_task_projection_unknown')
        states={};state_sizes={}
        for path in paths:
            try:fold_current_stream(path,states,state_sizes)
            except (ValueError,OSError,TypeError) as error:
                raise RoutedFailure('LEGACY_LEDGER' if path==root/'02_tasks/tasks.jsonl'
                    else 'CANONICAL_LEDGER',classify(error)) from error
        if value['source_files']!=[list(v) if v else None for v in map(file_identity,observed)]:
            raise ValueError('preengine_snapshot_database_changed')
        return states
