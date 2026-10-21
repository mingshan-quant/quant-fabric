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
import marshal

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
    'preengine_snapshot_database_changed','preengine_snapshot_task_frontier_unknown',
    'preengine_snapshot_task_frontier_changed','STREAM_HISTORY_SCAN_BOUND',
    'STREAM_CURRENT_STATE_BOUND','STREAM_SCAN_TIME_BOUND','COMMITMENT_METADATA_BOUND',
    'QUARANTINE_INDEX_BOUND','QUARANTINE_INDEX_SHAPE','QUARANTINE_LEDGER_BINDING',
    'QUARANTINE_DIGEST_OR_DUPLICATE','QUARANTINE_INDEX_CHANGED',
    'QUARANTINE_VALID_ROW_FORBIDDEN','QUARANTINE_RECOVERY_UNPROVEN',
    'LEDGER_UTF8_INVALID','JSON_DEPTH_UNSUPPORTED','RETIREMENT_CONTROL_BOUND','RETIREMENT_CONTROL_SHAPE','HISTORY_LIFECYCLE_SHAPE','HISTORY_FOREIGN_MATCH','HISTORY_MATCH_BOUND','HISTORY_QUERY_BOUND'))
CHILD_STAGES = frozenset(('QUERY_SOURCE','SANDBOX_INSTALL','SQLITE_OPEN','SQLITE_READONLY_QUERY'))
CHILD_CODES = frozenset(('snapshot_query_source_bound','snapshot_query_physical_file',
    'snapshot_query_database_unknown','snapshot_query_WAL_index_unknown',
    'snapshot_query_database_changed','snapshot_query_frontier_shape',
    'snapshot_query_frontier_anchor_unknown','snapshot_query_frontier_delta_bound','snapshot_query_root','snapshot_query_compiled_source_identity',
    'snapshot_linux_x86_64_required','SQLITE_ERROR','SQLITE_INTERNAL','SQLITE_PERM','SQLITE_BUSY',
    'SQLITE_LOCKED','SQLITE_NOMEM','SQLITE_READONLY','SQLITE_INTERRUPT','SQLITE_IOERR',
    'SQLITE_CORRUPT','SQLITE_FULL','SQLITE_CANTOPEN','SQLITE_PROTOCOL','SQLITE_SCHEMA',
    'SQLITE_MISUSE','SQLITE_NOTADB','SQLITE_OTHER','FILE_ABSENT','ACCESS_DENIED',
    'SECCOMP_INSTALL_REFUSED','OS_UNPROVEN','QUERY_UNMAPPED'))
class RoutedFailure(ValueError):
    def __init__(self, stage, predicate, process=None, scan_context=None):
        super().__init__('bounded_Hub_original_reader_failure_v2')
        self.stage=stage;self.predicate=predicate;self.process=process;self.scan_context=scan_context

class ScanTimeFailure(ValueError):
    def __init__(self,context):
        super().__init__('STREAM_SCAN_TIME_BOUND');self.scan_context=context

def classify(error):
    if isinstance(error,ScanTimeFailure):return 'STREAM_SCAN_TIME_BOUND'
    code=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if isinstance(code,str) and code in READ_CODES:return code
    if isinstance(error,BlockingIOError):return 'LOCK_BUSY'
    if isinstance(error,FileNotFoundError):return 'FILE_ABSENT'
    if isinstance(error,PermissionError):return 'ACCESS_DENIED'
    if isinstance(error,json.JSONDecodeError):return 'JSON_INVALID'
    if isinstance(error,RecursionError):return 'JSON_DEPTH_UNSUPPORTED'
    if isinstance(error,OSError):return 'OS_UNPROVEN'
    return 'READER_UNMAPPED'

def helper_bytes(path):
    if path.resolve()!=path or not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_size>524288:
        raise ValueError('preengine_snapshot_helper_bound_or_alias')
    with path.open('rb') as stream:raw=stream.read(524289)
    if len(raw)>524288:raise ValueError('preengine_snapshot_helper_bound_or_alias')
    return raw

_HELPER_PINS={'deterministic_snapshot_query.py': 'cc6c5e1d42cc87de0c90058d03e04fc299df56311ef5bd0359f4bf7a9d5cced5', 'deterministic_snapshot_sandbox.py': '0ce4e6940cabbd168c96268c71c32167cf8b9fbbd3c15ddc0339057c301b8e8e'}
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

def pending_query(root, *, include_legacy=False, task_frontier=None):
    # Compile exactly the source bytes captured by this qualified reader, not
    # a second unpinned filesystem import. Both disk identities are rechecked.
    for name,raw in _HELPERS.items():
        if helper_bytes(Path(__file__).parent/name)!=raw:
            raise ValueError('preengine_snapshot_helper_source_drift')
    query_path=str(Path(__file__).parent/'deterministic_snapshot_query.py')
    guard_path=str(Path(__file__).parent/'deterministic_snapshot_sandbox.py')
    argv=[query_path,'--root',str(root)]+(['--include-legacy'] if include_legacy else [])
    if task_frontier is not None:
        argv+=['--task-frontier',json.dumps(task_frontier,sort_keys=True,separators=(',',':'),allow_nan=False)]
    source=('import sys,types\n'
            + 'm=types.ModuleType("deterministic_snapshot_sandbox")\n'
            + 'm.__file__='+repr(guard_path)+'\n'
            + 'm._QF_VERIFIED_SOURCE_SHA='+repr(_HELPER_PINS['deterministic_snapshot_sandbox.py'])+'\n'
            + 'exec(compile('+repr(_HELPERS['deterministic_snapshot_sandbox.py'])+','+repr(guard_path)+',"exec"),m.__dict__)\n'
            + 'sys.modules[m.__name__]=m\n'
            + 'sys.argv='+repr(argv)+'\n'
            + 'exec(compile('+repr(_HELPERS['deterministic_snapshot_query.py'])+','+repr(query_path)+',"exec"),'
              + repr({'__name__':'__main__','__file__':query_path,
                      '_QF_VERIFIED_SOURCE_SHA':_HELPER_PINS['deterministic_snapshot_query.py']})+')\n')
    try:
        result=subprocess.run([sys.executable,'-I','-B','-'],input=source.encode(),
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={'LC_ALL':'C','LANG':'C'},close_fds=True,timeout=3)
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
    if value.get('guard')!=GUARD_ID or value.get('query_sha256')!=_HELPER_PINS['deterministic_snapshot_query.py'] or value.get('sandbox_sha256')!=_HELPER_PINS['deterministic_snapshot_sandbox.py']:
        raise ValueError('preengine_snapshot_query_identity')
    return value

MAX_HISTORY_SCAN_BYTES = 134217728
MAX_CURRENT_STATE_BYTES = MAX_LEDGER_BYTES
MAX_LEDGER_SCAN_SECONDS = 2.0

MAX_QUARANTINE_BYTES = 1048576
MAX_QUARANTINE_ENTRIES = 256

def quarantine_shape(path):
    """Absence and every concrete identity are retained, never created."""
    try:
        st=regular(path).lstat()
    except FileNotFoundError:return None
    if st.st_nlink!=1:raise ValueError('preengine_snapshot_physical_file')
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

def quarantine_source(ledger):
    path=ledger.with_name(ledger.name[:-6]+'_quarantine_index.json')
    before=quarantine_shape(path)
    proof=dict(index_present=before is not None,index_bytes=None,index_sha256=None,
        index_identity=list(before) if before is not None else None)
    if before is None:return path,before,{},proof
    if not 0<before[2]<=MAX_QUARANTINE_BYTES:
        raise ValueError('QUARANTINE_INDEX_BOUND')
    with path.open('rb') as handle:
        st=os.fstat(handle.fileno())
        opened=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        raw=handle.read(MAX_QUARANTINE_BYTES+1)
        st=os.fstat(handle.fileno())
        ended=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    if before!=opened or before!=ended or before!=quarantine_shape(path) or len(raw)!=before[2]:
        raise ValueError('QUARANTINE_INDEX_CHANGED')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('QUARANTINE_INDEX_SHAPE')
            result[key]=value
        return result
    def constant(_):raise ValueError('QUARANTINE_INDEX_SHAPE')
    try:document=json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=constant)
    except (UnicodeError,RecursionError) as error:
        raise ValueError('QUARANTINE_INDEX_SHAPE') from error
    if type(document) is not dict or type(document.get('quarantined_lines')) is not list:
        raise ValueError('QUARANTINE_INDEX_SHAPE')
    if document.get('ledger_path')!=str(ledger):
        raise ValueError('QUARANTINE_LEDGER_BINDING')
    items=document['quarantined_lines']
    if len(items)>MAX_QUARANTINE_ENTRIES:raise ValueError('QUARANTINE_INDEX_BOUND')
    entries={}
    for item in items:
        if type(item) is not dict:raise ValueError('QUARANTINE_INDEX_SHAPE')
        digest=item.get('line_sha256')
        if type(digest) is not str or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest) or digest in entries:
            raise ValueError('QUARANTINE_DIGEST_OR_DUPLICATE')
        if 'ledger_path' in item and item['ledger_path']!=str(ledger):
            raise ValueError('QUARANTINE_LEDGER_BINDING')
        entries[digest]=item
    proof.update(index_bytes=len(raw),index_sha256=hashlib.sha256(raw).hexdigest())
    return path,before,entries,proof

def fold_current_stream(path, states, state_sizes, *, quarantine_evidence=False, commitment_fields=False, lifecycle_events=False, retirement_controls=None, source_number=0, current_task_id=None, history_query=None, history_matches=None, dispatch_states=None):
    """Complete EOF fold, bounded history I/O and latest-state retention.

    This does not certify DB-only history or truncate a ledger. Original legacy
    then canonical order and last occurrence wins remain exact. The former
    materialized history list is never created; the original 16MiB bound now
    applies to retained latest row bytes, independently of historical scan I/O.
    """
    path=regular(path)
    if commitment_fields and not quarantine_evidence:
        raise ValueError("COMMITMENT_METADATA_BOUND")
    try:
        index_path,index_before,quarantine,index_proof=quarantine_source(path) if quarantine_evidence else (None,None,{},None)
    except (ValueError,OSError) as error:
        raise RoutedFailure('QUARANTINE_INDEX',classify(error)) from error
    before=path.stat()
    shape=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    if before.st_size>MAX_HISTORY_SCAN_BYTES:
        raise ValueError('STREAM_HISTORY_SCAN_BOUND')
    began=time.monotonic(); scanned=0; count=0; current=sum(state_sizes.values())
    history_hash=hashlib.sha256();excluded=[];control_rows=[]
    parameter_cache={'values':{},'bytes':0,'hits':0,'misses':0,'limit':min(MAX_ROW_BYTES,max(0,MAX_CURRENT_STATE_BYTES-current))}
    if retirement_controls is None:retirement_controls={}
    def time_failure(position):
        return ScanTimeFailure(dict(schema='bounded_lifecycle_scan_failure_v1',
            phase=position,source_number=source_number,physical_rows=count,
            bytes_scanned=scanned,cache_hits=parameter_cache['hits'],
            cache_misses=parameter_cache['misses'],retained_identity_count=len(states),
            retirement_identity_count=len(retirement_controls),
            current_state_bytes=current,cache_retained_bytes=parameter_cache['bytes'],
            complete_eof=False,raw_content_exported=False))
    with path.open('rb') as stream:
        if shape(before)!=shape(os.fstat(stream.fileno())):
            raise ValueError('preengine_snapshot_ledger_changed')
        while True:
            if time.monotonic()-began>MAX_LEDGER_SCAN_SECONDS:
                raise time_failure('BEFORE_ROW')
            raw=stream.readline(MAX_ROW_BYTES+1)
            if not raw:break
            scanned+=len(raw);count+=1
            history_hash.update(raw)
            if len(raw)>MAX_ROW_BYTES or not raw.endswith(b'\n') or count>MAX_ROWS:
                raise ValueError('preengine_snapshot_row_bound_or_incomplete')
            if scanned>MAX_HISTORY_SCAN_BYTES:
                raise ValueError('STREAM_HISTORY_SCAN_BOUND')
            stripped=raw.strip()
            if not stripped:continue
            digest=hashlib.sha256(stripped).hexdigest() if quarantine else None
            item=quarantine.get(digest)
            try:text=raw.decode('utf-8') if quarantine_evidence else raw
            except UnicodeDecodeError as error:raise ValueError('LEDGER_UTF8_INVALID') from error
            try:row=json.loads(text)
            except json.JSONDecodeError:
                if item is None:raise
                # Original accepted projection excludes this exact artifact.
                # No sidecar object, task ID, reservation or zero is inferred.
                if item.get('recovered_valid_object') is not None:
                    raise ValueError('QUARANTINE_RECOVERY_UNPROVEN')
                excluded.append(dict(physical_line=count,line_bytes=len(raw),stripped_sha256=digest,
                    authenticated_task=False,storage_obligation_released=False))
                if len(excluded)>MAX_QUARANTINE_ENTRIES:raise ValueError('QUARANTINE_INDEX_BOUND')
                continue
            if item is not None:raise ValueError('QUARANTINE_VALID_ROW_FORBIDDEN')
            if type(row) is not dict:raise ValueError('preengine_snapshot_row_object')
            task_id=row.get('task_id')
            if not task_id:continue
            if type(task_id) is not str:raise ValueError('preengine_snapshot_task_id')
            if dispatch_states is not None:
                # Same physical row/order as the original last-record selector.
                # This shares, rather than increases, the original current-state
                # memory ceiling; no full history object/list is materialized.
                summary=dispatch_summary(row,raw,source_number,count)
                dispatch_key=('dispatch',task_id)
                current+=len(commitment_encoded(summary))+len(task_id.encode('utf-8'))-state_sizes.get(dispatch_key,0)
                trim_parameter_cache(parameter_cache,MAX_CURRENT_STATE_BYTES-current)
                parameter_cache['limit']=min(MAX_ROW_BYTES,max(0,MAX_CURRENT_STATE_BYTES-current))
                if current>MAX_CURRENT_STATE_BYTES:raise ValueError('STREAM_CURRENT_STATE_BOUND')
                dispatch_states[task_id]=summary
                state_sizes[dispatch_key]=len(commitment_encoded(summary))+len(task_id.encode('utf-8'))
            if lifecycle_events and row.get('event') in RETIREMENT_EVENTS:
                # A control event is not a lifecycle replacement or a storage release.
                # Hash the original object; no status, owner, params or terminality
                # is manufactured from original_status or from the retirement date.
                control=retirement_control(row,raw,count)
                previous=retirement_controls.get(task_id)
                if previous is not None:
                    control['first_row_sha256']=previous['first_row_sha256']
                    control['observations']=previous['observations']+1
                control_bytes=len(commitment_encoded(control))+len(task_id.encode('utf-8'))
                key=('retirement',task_id)
                current+=control_bytes-state_sizes.get(key,0)
                trim_parameter_cache(parameter_cache,MAX_CURRENT_STATE_BYTES-current)
                parameter_cache['limit']=min(MAX_ROW_BYTES,max(0,MAX_CURRENT_STATE_BYTES-current))
                if current>MAX_CURRENT_STATE_BYTES or len(retirement_controls)>=MAX_ROWS and previous is None:
                    raise ValueError('RETIREMENT_CONTROL_BOUND')
                retirement_controls[task_id]=control;state_sizes[key]=control_bytes
                control_rows.append(dict(task_id=task_id,physical_line=count,row_sha256=control['last_row_sha256']))
                if len(control_rows)>MAX_ROWS:raise ValueError('RETIREMENT_CONTROL_BOUND')
                continue
            identities=None
            if history_query is not None:
                identities=history_visit(row,history_query,history_matches,source_number,count-1,parameter_cache)
            if current_task_id is not None:
                if task_id != current_task_id:row=resource_row(row)
                retained_bytes=len(commitment_encoded(row))+len(task_id.encode('utf-8'))
            elif commitment_fields:
                row=commitment_row(row,identities,parameter_cache)
                if lifecycle_events:
                    row['source_record']=dict(source_number=source_number,physical_line=count,
                        row_sha256=hashlib.sha256(raw).hexdigest(),status_field_type=field_type(row.get('status')))
                retained_bytes=len(commitment_encoded(row))+len(task_id.encode('utf-8'))
            else:retained_bytes=len(raw)
            current+=retained_bytes-state_sizes.get(task_id,0)
            trim_parameter_cache(parameter_cache,MAX_CURRENT_STATE_BYTES-current)
            parameter_cache['limit']=min(MAX_ROW_BYTES,max(0,MAX_CURRENT_STATE_BYTES-current))
            if current>MAX_CURRENT_STATE_BYTES or task_id not in states and len(states)>=MAX_ROWS:
                raise ValueError('STREAM_CURRENT_STATE_BOUND')
            states[task_id]=row;state_sizes[task_id]=retained_bytes
        if scanned!=before.st_size or shape(before)!=shape(os.fstat(stream.fileno())) \
            or shape(before)!=shape(path.stat()):
            raise ValueError('preengine_snapshot_ledger_changed')
    if quarantine_evidence and index_before!=quarantine_shape(index_path):
        raise ValueError('QUARANTINE_INDEX_CHANGED')
    # This final source read has a real cost; include it before the pure clock.
    ended=time.monotonic()
    if not began<=ended<=began+MAX_LEDGER_SCAN_SECONDS:
        raise time_failure('TERMINAL_SOURCE_CHECK')
    return dict(rows_scanned=count,bytes_scanned=scanned,current_state_bytes=current,
        complete_eof=True,history_materialized=False,ledger_sha256=history_hash.hexdigest(),
        ledger_identity=list(shape(before)),quarantine_source=index_proof,quarantined_artifacts=excluded,
        retirement_control_rows=control_rows if lifecycle_events else [])


def task_frontier_value(value):
    frontier=value.get('task_frontier_anchor')
    if (type(frontier) is not dict or set(frontier)!={'writer_epoch','head_seq','head_sha256'}
        or type(frontier['writer_epoch']) is not str or len(frontier['writer_epoch'])!=32
        or any(c not in '0123456789abcdef' for c in frontier['writer_epoch'])
        or type(frontier['head_seq']) is not int or frontier['head_seq']<0):
        raise ValueError('preengine_snapshot_task_frontier_unknown')
    seq=frontier['head_seq'];pin=frontier['head_sha256']
    if ((seq==0 and pin is not None) or (seq>0 and (type(pin) is not str or len(pin)!=64
        or any(c not in '0123456789abcdef' for c in pin)))):
        raise ValueError('preengine_snapshot_task_frontier_unknown')
    return frontier


def source_physical_identities(value):
    files=value.get('source_files')
    if type(files) is not list or len(files)!=4 or files[0] is None:
        raise ValueError('preengine_snapshot_database_changed')
    for item in files:
        if item is not None and (type(item) is not list or len(item)!=4 or
            any(type(v) is not int or v<0 for v in item)):
            raise ValueError('preengine_snapshot_database_changed')
    # The durable generation is the main database dev/inode. WAL/SHM are
    # legitimate short-lived SQLite sidecars; each query still qualifies their
    # physical shape and complete metadata inside its real readonly snapshot.
    return files[0][:2]


def _task_snapshot(root, *, include_legacy=False, quarantine_evidence=False, commitment_fields=False, lifecycle_events=False, current_task_id=None, history_query=None, dispatch_states=None):
    root=Path(root)
    if not root.is_absolute() or root.resolve()!=root:
        raise ValueError('preengine_snapshot_root')
    directory=root/'14_ledgers';paths=[directory/'tasks.jsonl']
    if include_legacy:paths.insert(0,root/'02_tasks/tasks.jsonl')
    try:lock=regular(directory/'v8_canonical_core.project.lock')
    except (ValueError,OSError) as error:raise RoutedFailure('PROJECTION_LOCK_SOURCE',classify(error)) from error
    try:database=regular(directory/'v8_canonical_core.sqlite3')
    except (ValueError,OSError) as error:raise RoutedFailure('SQLITE_SOURCE',classify(error)) from error
    lock_before=file_identity(lock)
    with lock.open('rb') as handle:
        opened=os.fstat(handle.fileno())
        if lock_before!=(opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns):
            raise ValueError('preengine_snapshot_database_changed')
        # Original SH projection lock holds physical task append. Individual
        # queries retain full real-WAL guards; a canonical anchor/range cut
        # distinguishes unrelated commits across the complete physical fold.
        try:fcntl.flock(handle.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError as error:raise RoutedFailure('PROJECTION_LOCK',classify(error)) from error
        observed=[database,Path(str(database)+'-wal'),Path(str(database)+'-shm'),Path(str(database)+'-journal')]
        value=pending_query(root,include_legacy=include_legacy)
        if value.get('pending') is not False:
            raise RoutedFailure('TASK_PROJECTION','preengine_snapshot_task_projection_unknown')
        states={};state_sizes={};proofs=[];identities=[];retirement_controls={};history_matches={}
        for source_number,path in enumerate(paths):
            try:
                proof=fold_current_stream(path,states,state_sizes,quarantine_evidence=quarantine_evidence,commitment_fields=commitment_fields,
                    lifecycle_events=lifecycle_events,retirement_controls=retirement_controls,source_number=source_number,current_task_id=current_task_id,
                    history_query=history_query,history_matches=history_matches,dispatch_states=dispatch_states)
                proofs.append(proof);identities.append((path,proof['ledger_identity']))
            except (ValueError,OSError,TypeError,RecursionError) as error:
                if isinstance(error,RoutedFailure):raise
                raise RoutedFailure('LEGACY_LEDGER' if path==root/'02_tasks/tasks.jsonl'
                    else 'CANONICAL_LEDGER',classify(error),
                    scan_context=error.scan_context if isinstance(error,ScanTimeFailure) else None) from error
        frontier=task_frontier_value(value)
        terminal=pending_query(root,include_legacy=include_legacy,task_frontier=frontier)
        if terminal.get('pending') is not False:
            raise RoutedFailure('TASK_PROJECTION','preengine_snapshot_task_projection_unknown')
        if task_frontier_value(terminal)!=frontier or terminal.get('task_delta_present') is not False:
            raise ValueError('preengine_snapshot_task_frontier_changed')
        first_files=source_physical_identities(value)
        if first_files!=source_physical_identities(terminal):
            raise ValueError('preengine_snapshot_database_changed')
        if lock_before!=file_identity(lock):
            raise ValueError('preengine_snapshot_database_changed')
        for path,identity in identities:
            st=regular(path).stat()
            if identity!=[st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns]:
                raise ValueError('preengine_snapshot_ledger_changed')
        if quarantine_evidence:
            for path,proof in zip(paths,proofs):
                _,_,_,current=quarantine_source(path)
                if current!=proof['quarantine_source']:raise ValueError('QUARANTINE_INDEX_CHANGED')
        if terminal['source_files']!=[list(v) if v else None for v in map(file_identity,observed)] or lock_before!=file_identity(lock):
            raise ValueError('preengine_snapshot_database_changed')
        if lifecycle_events:
            # Marker-only identities remain explicit unknown obligations, not an
            # empty state or an invented terminal task. Last real lifecycle wins.
            if len(set(states)|set(retirement_controls))>MAX_ROWS:
                raise ValueError('RETIREMENT_CONTROL_BOUND')
            for task_id,control in retirement_controls.items():
                if task_id not in states:
                    placeholder=dict(task_id=task_id,retirement_only=True,
                        representation=COMMITMENT_REPRESENTATION,status=None)
                    state_sizes[task_id]=len(commitment_encoded(placeholder))+len(task_id.encode('utf-8'))
                    if sum(state_sizes.values())>MAX_CURRENT_STATE_BYTES:
                        raise ValueError('RETIREMENT_CONTROL_BOUND')
                    states[task_id]=placeholder
            proofs.append(dict(retirement_controls=retirement_controls,history_matches=history_matches,
                retirement_is_dispatch_control_only=True,storage_obligation_released=False))
            if sum(p['rows_scanned'] for p in proofs[:-1])>MAX_ROWS:
                raise ValueError('preengine_snapshot_row_bound_or_incomplete')
            # Both match retention and current state share the original memory ceiling.
            if sum(state_sizes.values())+len(commitment_encoded(history_matches))>MAX_CURRENT_STATE_BYTES:
                raise ValueError('STREAM_CURRENT_STATE_BOUND')
        return states,proofs

def task_snapshot(root, *, include_legacy=False):
    """Execution API remains strict; evidence mode cannot silently authorize."""
    return _task_snapshot(root,include_legacy=include_legacy)[0]

def task_snapshot_evidence(root, *, include_legacy=False):
    """Separate accepted records and quarantined artifacts, never full P."""
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,quarantine_evidence=True)
    return states,dict(schema='bounded_original_quarantine_task_evidence_v1',
        ledgers=proofs,accepted_projection_complete_eof=True,
        physical_storage_obligation_coverage=False,full_external_pending_coverage=False,
        historical_charge_released=False,execution_eligible=False,admission_issued=False,
        currentP_authenticated=False,external_pending_growth_bytes=None,external_pending_peak_bytes=None)


COMMITMENT_FIELDS = ('task_id','task_type','status','target_node','claimed_by',
    'claim_id','worker_generation','lease_expires_at')
COMMITMENT_REPRESENTATION = 'fixed_Hub_D_lifecycle_commitment_fields_v2'

_CANONICAL_ENCODER=json.JSONEncoder(sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False)
def commitment_encoded(value):
    return _CANONICAL_ENCODER.encode(value).encode('ascii')

def parameter_identities(row,cache=None):
    params=row.get('params');kind=row.get('task_type')
    if type(params) is not dict:return None,None
    key=None
    if cache is not None:
        # This key is local to one scan and consists only of json.loads output.
        # The in-process binary encoding preserves scalar types and float bits.
        # It is neither a wire/hash representation nor deserialized anywhere.
        key=marshal.dumps((kind,params),2)
        hit=cache['values'].get(key)
        if hit is not None:
            cache['hits']+=1;return hit
        cache['misses']+=1
    # Canonical sorted wrapper has exactly params,task_type in that order.
    # Reuse the identical canonical params bytes; do not re-encode its tree.
    encoded=commitment_encoded(params)
    params_sha=hashlib.sha256(encoded).hexdigest()
    input_sha=None
    if type(kind) is str:
        h=hashlib.sha256();h.update(b'{"params":');h.update(encoded)
        h.update(b',"task_type":');h.update(commitment_encoded(kind.lower().replace('-','_')));h.update(b'}')
        input_sha=h.hexdigest()
    result=params_sha,input_sha
    if key is not None and len(key)+128<=cache['limit']:
        charge=len(key)+128
        trim_parameter_cache(cache,cache['limit']-charge)
        if len(cache['values'])>=64:
            first=next(iter(cache['values']));cache['bytes']-=len(first)+128;del cache['values'][first]
        cache['values'][key]=result;cache['bytes']+=charge
    return result

def trim_parameter_cache(cache,limit):
    while cache['bytes']>max(0,limit) and cache['values']:
        first=next(iter(cache['values']));cache['bytes']-=len(first)+128;del cache['values'][first]

def commitment_row(row,identities=None,cache=None):
    """No task reconstruction. Hash full original params before discarding them.

    The source-fixed view includes every latest task/status/owner tombstone;
    filtering belongs to its finite consumer after complete EOF. It is neither
    an execution task nor a params dictionary and cannot be passed to claim_guard.
    """
    result={key:row.get(key) for key in COMMITMENT_FIELDS}
    params=row.get('params');kind=row.get('task_type')
    valid=type(params) is dict
    params_sha,input_sha=parameter_identities(row,cache) if identities is None else identities
    result.update(representation=COMMITMENT_REPRESENTATION,params_object=valid,
        params_sha256=params_sha,input_sha256=input_sha,
        D_storage_request=params.get('D_storage_request') if valid else None,
        deterministic_resource_reservation=params.get('deterministic_resource_reservation') if valid else None)
    if len(commitment_encoded([result['D_storage_request'],
        result['deterministic_resource_reservation']]))>16384:
        raise ValueError('COMMITMENT_METADATA_BOUND')
    return result

def task_commitment_snapshot_evidence(root, *, include_legacy=False):
    """Separate typed component with the unchanged row/scan/state/time ceilings."""
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,commitment_fields=True)
    return states,dict(schema='bounded_original_quarantine_task_evidence_v2',
        representation=COMMITMENT_REPRESENTATION,retained_fields=list(COMMITMENT_FIELDS),
        full_params_hash_before_discard=True,latest_replacement=True,
        full_task_objects=False,ledgers=proofs,accepted_projection_complete_eof=True,
        physical_storage_obligation_coverage=False,full_external_pending_coverage=False,
        historical_charge_released=False,execution_eligible=False,admission_issued=False,
        currentP_authenticated=False,external_pending_growth_bytes=None,external_pending_peak_bytes=None)

RETIREMENT_EVENTS=frozenset(('task_retired_l02_decommissioned','task_retired','task_retired_decommissioned'))

def retirement_control(row,raw,ordinal):
    tid=row.get('task_id')
    if type(tid) is not str or not 0<len(tid)<=256 or tid!=tid.strip() or any(c in tid for c in '\x00\r\n'):
        raise ValueError('RETIREMENT_CONTROL_SHAPE')
    # Original monitors identify retirement by event only. This view records it,
    # never trusts marker payload as replacement task/resource/authentication.
    digest=hashlib.sha256(raw).hexdigest()
    return dict(task_id=tid,event=row['event'],first_row_sha256=digest,last_row_sha256=digest,
        observations=1,dispatch_retirement_observed=True,storage_obligation_released=False)

def lifecycle_commitment_snapshot_evidence(root, *, include_legacy=False):
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,commitment_fields=True,lifecycle_events=True)
    controls=proofs[-1]['retirement_controls'];ledgers=proofs[:-1]
    return states,dict(schema='bounded_original_lifecycle_component_evidence_v3',
        representation=COMMITMENT_REPRESENTATION,retained_fields=list(COMMITMENT_FIELDS),
        full_params_hash_before_discard=True,last_lifecycle_replacement=True,
        sticky_retirement_controls=controls,retirement_is_storage_release=False,
        full_task_objects=False,ledgers=ledgers,accepted_projection_complete_eof=True,
        physical_storage_obligation_coverage=False,full_external_pending_coverage=False,
        historical_charge_released=False,execution_eligible=False,admission_issued=False,
        currentP_authenticated=False,external_pending_growth_bytes=None,external_pending_peak_bytes=None)

def field_type(value):
    return 'null' if value is None else 'string' if type(value) is str else 'boolean' if type(value) is bool else 'integer' if type(value) is int else 'number' if type(value) is float else 'object' if type(value) is dict else 'array' if type(value) is list else 'other'

RESOURCE_FIELDS=('task_id','task_type','status','target_node','claimed_by','claim_id','worker_generation','lease_expires_at')
def resource_row(row):
    result={key:row.get(key) for key in RESOURCE_FIELDS}
    params=row.get('params')
    # Do not manufacture a params object from invalid original material.
    result['params']={key:params[key] for key in ('deterministic_grant','deterministic_resource_reservation') if key in params} if type(params) is dict else params
    if len(commitment_encoded(result.get('params')))>16384:raise ValueError('COMMITMENT_METADATA_BOUND')
    return result

def component_evidence(proofs,*,preengine=False):
    controls=proofs[-1]['retirement_controls']
    return dict(schema='bounded_original_API_lifecycle_component_v1',
        representation='full_current_plus_original_resource_fields_v1' if preengine else COMMITMENT_REPRESENTATION,
        sticky_retirement_controls=controls,retirement_is_storage_release=False,
        full_task_objects=False,ledgers=proofs[:-1],accepted_projection_complete_eof=True,
        physical_storage_obligation_coverage=False,full_external_pending_coverage=False,
        historical_charge_released=False,execution_eligible=False,admission_issued=False)

def preengine_snapshot_evidence(root,current_task_id,*,include_legacy=False):
    if type(current_task_id) is not str or not 0<len(current_task_id)<=256:
        raise ValueError('preengine_snapshot_task_id')
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,lifecycle_events=True,current_task_id=current_task_id)
    return states,component_evidence(proofs,preengine=True)

def inventory_snapshot_evidence(root,*,include_legacy=False):
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,lifecycle_events=True,commitment_fields=True)
    return states,component_evidence(proofs)

def history_visit(row,query,found,source_number,ordinal,cache=None):
    def ident(value,limit=256):return type(value) is str and 0<len(value)<=limit and value==value.strip() and not any(c in value for c in '\x00\r\n')
    if not (ident(row.get('task_id')) and ident(row.get('task_type'),128)
        and ident(row.get('status'),64) and type(row.get('params')) is dict):
        raise ValueError('HISTORY_LIFECYCLE_SHAPE')
    normalized=row['task_type'].lower().replace('-','_')
    params_sha,fingerprint=parameter_identities(row,cache)
    reasons=[]
    if row['task_id'] in query['task_ids']:reasons.append('task_id')
    if fingerprint in query['input_sha256s']:reasons.append('input_sha256')
    if not reasons:return params_sha,fingerprint
    if row.get('target_node')!=query['node_id'] and row.get('claimed_by')!=query['node_id']:
        raise ValueError('HISTORY_FOREIGN_MATCH')
    key=row['task_id']+':'+fingerprint
    ref=dict(source_number=source_number,ordinal=ordinal)
    if key in found:
        found[key]['last_original_row']=ref;found[key]['original_row_count']+=1
    else:
        found[key]=dict(task_id=row['task_id'],input_sha256=fingerprint,
            params_sha256=params_sha,
            normalized_task_type=normalized,match_reasons=reasons,first_original_row=ref,
            last_original_row=ref,original_row_count=1,local_started_or_UNKNOWN_released=False)
    if len(found)>256 or len(commitment_encoded(found))>1048576:
        raise ValueError('HISTORY_MATCH_BOUND')
    return params_sha,fingerprint

def scoped_history_snapshot_evidence(root,query,*,include_legacy=False):
    # API validates the finite domain before this source-owned visitor executes.
    if type(query) is not dict or set(query)!={'task_ids','input_sha256s','node_id'} or not all(type(query[k]) is list and 1<=len(query[k])<=3 for k in ('task_ids','input_sha256s')):
        raise ValueError('HISTORY_QUERY_BOUND')
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,lifecycle_events=True,commitment_fields=True,history_query=query)
    return states,component_evidence(proofs),[proofs[-1]['history_matches'][key] for key in sorted(proofs[-1]['history_matches'])]


def dispatch_summary(row,raw,source_number,ordinal):
    """Read-time projection of the actual last raw record; never backfill."""
    result={field:row.get(field) for field in COMMITMENT_FIELDS}
    params=row.get('params')
    result.update(lease_token_sha256=row.get('lease_token_sha256'),
        status_present='status' in row,params_present='params' in row,
        params_target_node=params.get('target_node') if type(params) is dict else None,
        params_type=type(params).__name__,
        retirement_control=row.get('event') in RETIREMENT_EVENTS and 'status' not in row,
        record_identity_sha256=hashlib.sha256(raw).hexdigest(),
        source_number=source_number,physical_line=ordinal)
    return result


def inventory_current_dispatch_snapshot_evidence(root,*,include_legacy=False):
    """One bounded EOF component for history and raw dispatcher selection.

    Existing public preengine/history methods are unchanged. This typed method
    proves neither old storage release nor native child absence. Old API/RUN
    installation alone cannot consume it; the explicit fixed source must bind.
    """
    dispatch_states={}
    states,proofs=_task_snapshot(root,include_legacy=include_legacy,
        quarantine_evidence=True,lifecycle_events=True,commitment_fields=True,
        dispatch_states=dispatch_states)
    evidence=component_evidence(proofs)
    evidence.update(schema='bounded_API_current_dispatch_lifecycle_component_r8_r2',
        original_dispatch_view=dict(schema='original_last_record_dispatch_view_r8_r2',
            states=dispatch_states,
            retirement_control_task_ids=sorted(task for task,value in dispatch_states.items() if value['retirement_control']),
            historical_charge_released=False),
        original_last_record_selection=True,dispatch_fields_backfilled=False)
    return states,evidence
