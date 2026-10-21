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

MAX_LEDGER_BYTES = 16777216
MAX_ROWS = 65536
MAX_ROW_BYTES = 262144
GUARD_ID = 'LINUX_X86_64_SECCOMP_READONLY_NETWORK_DENIED_V1'
# Approved pins are part of this reader's independently reviewable source.
# First-import disk changes cannot create a new self-approved helper identity.
def helper_bytes(path):
    if path.resolve()!=path or not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_size>524288:
        raise ValueError('preengine_snapshot_helper_bound_or_alias')
    with path.open('rb') as stream:raw=stream.read(524289)
    if len(raw)>524288:raise ValueError('preengine_snapshot_helper_bound_or_alias')
    return raw

_HELPER_PINS={'deterministic_snapshot_query.py': '24604cf9f24fb7f703eae87d42885d0a966c42ce512d88a9febfbbf06f99c4f5', 'deterministic_snapshot_sandbox.py': '0ce4e6940cabbd168c96268c71c32167cf8b9fbbd3c15ddc0339057c301b8e8e'}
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
    query_path=str(Path(__file__).parent/'deterministic_snapshot_query.py')
    guard_path=str(Path(__file__).parent/'deterministic_snapshot_sandbox.py')
    argv=[query_path,'--root',str(root)]+(['--include-legacy'] if include_legacy else [])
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
    except subprocess.SubprocessError as error:
        raise ValueError('preengine_snapshot_bounded_query_unknown') from error
    if result.returncode!=0 or result.stderr or len(result.stdout)>4096:
        raise ValueError('preengine_snapshot_bounded_query_unknown')
    value=json.loads(result.stdout)
    if value.get('guard')!=GUARD_ID or value.get('query_sha256')!=_HELPER_PINS['deterministic_snapshot_query.py'] or value.get('sandbox_sha256')!=_HELPER_PINS['deterministic_snapshot_sandbox.py']:
        raise ValueError('preengine_snapshot_query_identity')
    return value

def task_snapshot(root, *, include_legacy=False):
    root=Path(root)
    if not root.is_absolute() or root.resolve()!=root:
        raise ValueError('preengine_snapshot_root')
    directory=root/'14_ledgers';paths=[directory/'tasks.jsonl']
    if include_legacy:paths.insert(0,root/'02_tasks/tasks.jsonl')
    lock=regular(directory/'v8_canonical_core.project.lock')
    database=regular(directory/'v8_canonical_core.sqlite3')
    with lock.open('rb') as handle:
        # This is the original projection writer's lock, not a claimed global
        # SQL writer fence. Stable DB/WAL identities exclude concurrent commits;
        # transient changes deny this read and leave reconciliation to its owner.
        fcntl.flock(handle.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        observed=[database,Path(str(database)+'-wal'),Path(str(database)+'-shm'),Path(str(database)+'-journal')]
        value=pending_query(root,include_legacy=include_legacy)
        if value.get('pending') is not False:
            raise ValueError('preengine_snapshot_task_projection_unknown')
        states={}
        for path in paths:
            for row in rows(path):
                task_id=row.get('task_id')
                if task_id:
                    if type(task_id) is not str:raise ValueError('preengine_snapshot_task_id')
                    states[task_id]=row
        if value['source_files']!=[list(v) if v else None for v in map(file_identity,observed)]:
            raise ValueError('preengine_snapshot_database_changed')
        return states
