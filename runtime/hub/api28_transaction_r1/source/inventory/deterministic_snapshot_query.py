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
    conn=sqlite3.connect(uri,uri=True,timeout=0.05,isolation_level=None)
    started=time.monotonic();steps=0
    def progress():
        nonlocal steps
        steps+=100
        return steps>20000 or time.monotonic()-started>0.5
    try:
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

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--include-legacy',action='store_true');args=parser.parse_args()
    root=args.root
    if not root.is_absolute() or root.resolve()!=root:raise ValueError('snapshot_query_root')
    own=hashlib.sha256(source_bytes(Path(__file__))).hexdigest()
    sandbox=hashlib.sha256(source_bytes(Path(__file__).parent/'deterministic_snapshot_sandbox.py')).hexdigest()
    if own != globals().get('_QF_VERIFIED_SOURCE_SHA') or sandbox != getattr(sandbox_module,'_QF_VERIFIED_SOURCE_SHA',None):
        raise ValueError('snapshot_query_compiled_source_identity')
    guard=install()
    paths=[root/'14_ledgers/tasks.jsonl']
    if args.include_legacy:paths.insert(0,root/'02_tasks/tasks.jsonl')
    result=query(root,paths);result.update(guard=guard,query_sha256=own,sandbox_sha256=sandbox)
    print(json.dumps(result,sort_keys=True));return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,sqlite3.Error):
        print('{"status":"SNAPSHOT_UNKNOWN_NO_WRITE_NO_RETRY"}');raise SystemExit(2)
