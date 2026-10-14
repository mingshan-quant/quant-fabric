"""Current-WAL bounded read/search; no SessionDB constructor or integrity writes."""
import ast
import hashlib
import json
import signal
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

signal.alarm(5)
path = Path('/opt/quant-fabric/09_configs/hermes/state.db')
before = path.stat()
start = time.monotonic()
db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=1)
try:
    db.execute('PRAGMA query_only=ON')
    db.set_progress_handler(lambda: int(time.monotonic() - start > 2), 500)
    names = ('messages_fts_src', 'messages_fts', 'messages_fts_insert', 'messages_fts_delete', 'messages_fts_update')
    rows = db.execute('SELECT type,name,sql FROM sqlite_master WHERE name IN (?,?,?,?,?) ORDER BY name', names).fetchall()
    digest = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    source = Path('/opt/quant-fabric/06_services/hermes/hermes-agent/hermes_state_common.py')
    raw = source.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == 'b0f89a8b208f178a97057c820df8fa57689826e006fb9345a38320587b0b2bde'
    wanted = {'FTS_TOOL_CONTENT_PREFIX_CHARS', '_fts_indexed_content_sql',
              '_FTS_NEW_INDEXED_CONTENT_SQL', '_FTS_OLD_INDEXED_CONTENT_SQL', 'FTS_SQL'}
    nodes = [n for n in ast.parse(raw).body if
             (isinstance(n, ast.FunctionDef) and n.name in wanted) or
             (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in wanted for t in n.targets))]
    assert len(nodes) == len(wanted)
    definitions = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), definitions)
    oracle = sqlite3.connect(':memory:')
    try:
        oracle.execute('CREATE TABLE messages(id INTEGER PRIMARY KEY,content TEXT,tool_name TEXT,tool_calls TEXT,role TEXT)')
        oracle.execute('CREATE TABLE state_meta(key TEXT PRIMARY KEY,value TEXT)')
        oracle.executescript(definitions['FTS_SQL'])
        expected = oracle.execute('SELECT type,name,sql FROM sqlite_master WHERE name IN (?,?,?,?,?) ORDER BY name', names).fetchall()
    finally:
        oracle.close()
    expected_digest = hashlib.sha256(json.dumps(expected).encode()).hexdigest()
    read_present = db.execute('SELECT id FROM messages ORDER BY id LIMIT 1').fetchone() is not None
    search_present = db.execute('SELECT rowid FROM messages_fts WHERE messages_fts MATCH ? LIMIT 1', ('quant',)).fetchone() is not None
finally:
    db.close()
after = path.stat()
assert (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
print(json.dumps({'utc': datetime.now(timezone.utc).isoformat(),
                  'DB_identity': [before.st_dev, before.st_ino],
                  'official_FTS_objects_exact': rows == expected,
                  'official_FTS_objects_sha256': digest,
                  'same_interpreter_oracle_sha256': expected_digest,
                  'sqlite_version': sqlite3.sqlite_version,
                  'differences': [{'name': a[1], 'current_sql_sha256': hashlib.sha256(a[2].encode()).hexdigest(),
                                   'expected_sql_sha256': hashlib.sha256(e[2].encode()).hexdigest()}
                                  for a, e in zip(rows, expected) if a != e],
                  'WAL_aware': True, 'query_only': True,
                  'indexed_one_row_read_executed': True, 'read_present': read_present,
                  'indexed_one_term_search_executed': True, 'search_present': search_present,
                  'elapsed_seconds': time.monotonic() - start,
                  'message_or_row_id_exported': False,
                  'checkpoint_integrity_repair_write': False}))
