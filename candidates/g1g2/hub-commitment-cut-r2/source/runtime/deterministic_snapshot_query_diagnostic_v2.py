"""Bounded original pending query. No projection, SDK, credentials or grant."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import stat
import resource
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import deterministic_snapshot_sandbox as sandbox_module
from deterministic_snapshot_sandbox import install

def source_bytes(path):
    if path.stat().st_size>524288:raise ValueError('snapshot_query_source_bound')
    with path.open('rb') as stream:raw=stream.read(524289)
    if len(raw)>524288:raise ValueError('snapshot_query_source_bound')
    return raw

def identity(path):
    try:
        st=path.lstat()
        if path.resolve()!=path or not stat.S_ISREG(st.st_mode):raise ValueError('snapshot_query_physical_file')
        return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns]
    except FileNotFoundError:return None

def query(root,paths):
    database=root/'14_ledgers/v8_canonical_core.sqlite3'
    files=[database,Path(str(database)+'-wal'),Path(str(database)+'-shm'),Path(str(database)+'-journal')]
    before=[identity(p) for p in files]
    if not before[0] or before[3] and before[3][2]:raise ValueError('snapshot_query_database_unknown')
    # Active WAL goes through SQLite's real readonly WAL reader, never immutable.
    active_wal=bool(before[1] and before[1][2])
    uri=database.as_uri()+('?mode=ro' if active_wal else '?mode=ro&immutable=1')
    if active_wal and not before[2]:raise ValueError('snapshot_query_WAL_index_unknown')
    global STAGE
    STAGE='SQLITE_OPEN'
    conn=sqlite3.connect(uri,uri=True,timeout=0.05,isolation_level=None)
    started=time.monotonic();steps=0
    def progress():
        nonlocal steps
        steps+=100
        return steps>20000 or time.monotonic()-started>0.5
    try:
        STAGE='SQLITE_READONLY_QUERY'
        conn.execute('PRAGMA query_only=ON');conn.execute('PRAGMA cache_size=-2048');conn.execute('PRAGMA mmap_size=0')
        conn.set_progress_handler(progress,100);conn.execute('BEGIN')
        pending=conn.execute('SELECT 1 FROM outbox INDEXED BY outbox_pending_idx WHERE projected_at IS NULL AND ledger_path IN ('+
            ','.join('?' for _ in paths)+') LIMIT 1',tuple(str(p) for p in paths)).fetchone() is not None
        after=[identity(p) for p in files]
        if before!=after:raise ValueError('snapshot_query_database_changed')
        return dict(pending=pending,source_files=before,active_WAL=active_wal,
            elapsed_seconds=time.monotonic()-started,vm_steps_upper=steps+100,cache_kib=2048,
            database_bytes=before[0][2],whole_database_read=False,
            max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    finally:conn.close()

STAGE = 'QUERY_SOURCE'
QUERY_CODES = frozenset(('snapshot_query_source_bound', 'snapshot_query_physical_file',
    'snapshot_query_database_unknown', 'snapshot_query_WAL_index_unknown',
    'snapshot_query_database_changed', 'snapshot_query_root',
    'snapshot_query_compiled_source_identity', 'snapshot_linux_x86_64_required'))
SQLITE_CODES = {1:'SQLITE_ERROR', 2:'SQLITE_INTERNAL', 3:'SQLITE_PERM', 5:'SQLITE_BUSY',
    6:'SQLITE_LOCKED', 7:'SQLITE_NOMEM', 8:'SQLITE_READONLY', 9:'SQLITE_INTERRUPT',
    10:'SQLITE_IOERR', 11:'SQLITE_CORRUPT', 13:'SQLITE_FULL', 14:'SQLITE_CANTOPEN',
    15:'SQLITE_PROTOCOL', 17:'SQLITE_SCHEMA', 21:'SQLITE_MISUSE', 26:'SQLITE_NOTADB'}

def failure(error):
    code = error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if isinstance(code,str) and code in QUERY_CODES: predicate=code
    elif isinstance(error, sqlite3.Error):
        numeric=getattr(error,'sqlite_errorcode',None)
        predicate=SQLITE_CODES.get(numeric & 255 if type(numeric) is int else None,'SQLITE_OTHER')
    elif isinstance(error, FileNotFoundError): predicate='FILE_ABSENT'
    elif isinstance(error, PermissionError): predicate='ACCESS_DENIED'
    elif isinstance(error, OSError): predicate='SECCOMP_INSTALL_REFUSED' if STAGE=='SANDBOX_INSTALL' else 'OS_UNPROVEN'
    else: predicate='QUERY_UNMAPPED'
    return dict(schema='bounded_Hub_query_failure_v2', stage=STAGE, predicate=predicate,
        exception_class=('SQLITE' if isinstance(error,sqlite3.Error) else
            'ValueError' if isinstance(error,ValueError) else 'OSError'), raw_error_exported=False)

def main():
    global STAGE
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--include-legacy',action='store_true');args=parser.parse_args()
    root=args.root
    if not root.is_absolute() or root.resolve()!=root:raise ValueError('snapshot_query_root')
    own=hashlib.sha256(source_bytes(Path(__file__))).hexdigest()
    sandbox=hashlib.sha256(source_bytes(Path(__file__).parent/'deterministic_snapshot_sandbox.py')).hexdigest()
    if own != globals().get('_QF_VERIFIED_SOURCE_SHA') or sandbox != getattr(sandbox_module,'_QF_VERIFIED_SOURCE_SHA',None):
        raise ValueError('snapshot_query_compiled_source_identity')
    STAGE='SANDBOX_INSTALL'
    guard=install()
    STAGE='SQLITE_READONLY_QUERY'
    paths=[root/'14_ledgers/tasks.jsonl']
    if args.include_legacy:paths.insert(0,root/'02_tasks/tasks.jsonl')
    result=query(root,paths);result.update(guard=guard,query_sha256=own,sandbox_sha256=sandbox)
    print(json.dumps(result,sort_keys=True));return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,sqlite3.Error):
        print(json.dumps(failure(sys.exc_info()[1]),sort_keys=True));raise SystemExit(2)
