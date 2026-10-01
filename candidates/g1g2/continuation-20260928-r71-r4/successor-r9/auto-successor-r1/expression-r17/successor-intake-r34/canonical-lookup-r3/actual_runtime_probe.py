"""Injected PAYLOAD; exact API interpreter, live metadata only, synthetic memory."""
import ast
import hashlib
import json
import os
import re
import resource
import sqlite3
import _sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

INTERPRETER = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
ROOT = Path('/opt/quant-fabric')
PINS = {
    'research_development_supply.py': '712ba19d919eeb9be327d547c41a2d7d0d52a293ff4bcda77cbb30346f135d42',
    'research_consumer_bootstrap.py': '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b',
    'research_supply_migration.py': '7e62b0e5f6e72a67eb4795231425698741075993aded729dfc15bf2c7c7dc667',
    'v8_canonical_kernel.py': '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97',
}
resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
started = time.monotonic()
assert sys.executable == INTERPRETER and sys.dont_write_bytecode
live = {}
for name, pin in PINS.items():
    raw = (ROOT / '10_scripts' / name).read_bytes()
    assert len(raw) <= 524288 and hashlib.sha256(raw).hexdigest() == pin, 'source drift:' + name
    live[name] = raw
scope_path = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
    'r71-integration/auto-successor-r1/expression-r17/predecessor-source-r35/review/'
    'consumer_migration_scope.json')
scope_raw = scope_path.read_bytes()
scope_sha = hashlib.sha256(scope_raw).hexdigest()
assert scope_sha == 'cc9a202c1c5d8c95a598684b93320c1d5be29726ff6e441fcfa457bc9d4af01b'
assert json.loads(scope_raw)['replacement_source_pins']['research_development_supply.py'] == PINS['research_development_supply.py']

def parse_function(raw):
    tree = ast.parse(raw)
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'canonical_request')
    return tree, function

baseline, old_fn = parse_function(live['research_development_supply.py'])
candidate_raw = PAYLOAD['full_candidate'].encode()
isolated_raw = PAYLOAD['isolated_candidate'].encode()
assert hashlib.sha256(candidate_raw).hexdigest() == '82a5ee42bbc003ccb13b9dfa74ea967b391272b33c5401230d20dcf99b1c63cb'
assert hashlib.sha256(isolated_raw).hexdigest() == '09ca9658a712bc8143babfc887e29d2f7d90e0fc92ecb93076aaa27e1278b2dd'
full, new_fn = parse_function(candidate_raw)
_, isolated_fn = parse_function(isolated_raw)
assert ast.dump(new_fn) == ast.dump(isolated_fn)
for tree in (baseline, full):
    tree.body = [n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name != 'canonical_request']
assert ast.dump(baseline) == ast.dump(full)

original_sql = ("SELECT payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path=? "
    "AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,'$.task_id') "
    "ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101")
db = ROOT / '14_ledgers/v8_canonical_core.sqlite3'
c = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=2)
try:
    c.execute('PRAGMA query_only=ON')
    deadline = time.monotonic() + 2
    c.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    c.execute('BEGIN')
    schema = c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE tbl_name='outbox' ORDER BY type,name").fetchall()
    production_plan = c.execute('EXPLAIN QUERY PLAN ' + original_sql,
        (str(ROOT / '14_ledgers/tasks.jsonl'), 'synthetic-task-01', 'synthetic-task-01')).fetchall()
    production = {'mode': 'ro/query_only', 'progress_seconds': 2,
        'schema': schema, 'original_plan_explain_only': production_plan,
        'query_only': c.execute('PRAGMA query_only').fetchone()[0],
        'trusted_schema': c.execute('PRAGMA trusted_schema').fetchone()[0],
        'payload_queries_executed': False, 'floor_query_executed': False,
        'schema_ddl_executed': False, 'database_copied': False}
finally:
    c.close()

m = sqlite3.connect(':memory:')
m.execute(next(row[3] for row in schema if row[0] == 'table'))
m.execute('PRAGMA temp_store=MEMORY')
runtime = {'requested_executable': INTERPRETER, 'sys_executable': sys.executable,
    'executable_realpath': os.path.realpath(sys.executable), 'python_version': sys.version,
    'python_version_info': list(sys.version_info), 'dont_write_bytecode': sys.dont_write_bytecode,
    'sqlite_version': sqlite3.sqlite_version,
    'sqlite_source_id': m.execute('SELECT sqlite_source_id()').fetchone()[0],
    'sqlite_module_path': getattr(sqlite3, '__file__', None),
    'sqlite_extension_path': getattr(_sqlite3, '__file__', None),
    'sqlite_extension_origin': _sqlite3.__spec__.origin,
    'sqlite_extension_loader': type(_sqlite3.__spec__.loader).__name__,
    'compile_options': [r[0] for r in m.execute('PRAGMA compile_options')],
    'json_smoke': m.execute("""SELECT json_extract('{"task_id":"smoke-01"}','$.task_id'),
        json_valid('{"task_id":"smoke-01"}')""").fetchone()}
with open(os.path.realpath(sys.executable), 'rb') as stream:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(chunk)
runtime['executable_sha256'] = digest.hexdigest()
synthetic_root = Path('/synthetic/root')
task = 'synthetic-task-01'
ledgers = [str(synthetic_root / '14_ledgers' / (n + '.jsonl')) for n in ('tasks', 'evidence_index')]
scope_sql = ','.join("'" + p + "'" for p in ledgers)
ddl = ("CREATE INDEX outbox_request_task_v1 ON outbox(ledger_path,"
    "json_extract(payload_json,'$.task_id'),commit_seq,ordinal) WHERE ledger_path IN (" + scope_sql + ")")
m.execute('PRAGMA trusted_schema=OFF')
m.execute(ddl)
m.commit()
captured = []
class ProxyConnection:
    def execute(self, sql, bindings=()):
        if sql.startswith('SELECT payload_json'):
            plan = m.execute('EXPLAIN QUERY PLAN ' + sql, bindings).fetchall()
            captured.append({'query': sql, 'bindings': bindings, 'plan': plan})
        return m.execute(sql, bindings)
    def set_progress_handler(self, fn, interval):
        m.set_progress_handler(fn, interval)
    def close(self):
        m.set_progress_handler(None, 0)
        if m.in_transaction:
            m.rollback()
class SyntheticSQLite:
    def connect(self, database, **kwargs):
        assert database == (synthetic_root / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro'
        assert kwargs == {'uri': True, 'timeout': 5}
        return ProxyConnection()
def bind(function):
    ns = {'json': json, 're': re, 'sqlite3': SyntheticSQLite(), 'time': time}
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<synthetic-only-function>', 'exec'), ns)
    return ns['canonical_request']
old = bind(old_fn)
new = bind(new_fn)
checks = []
def check(name, fn):
    fn()
    checks.append({'name': name, 'status': 'PASS'})
def reset():
    m.execute('DELETE FROM outbox')
    m.commit()
def put(seq, raw=None, ledger=0, ordinal=0, oid=None):
    raw = raw or json.dumps({'task_id': task}, separators=(',', ':'))
    m.execute('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json) '
        'VALUES(?,?,?,?,?,?)', (oid or str(seq) + ':' + str(ordinal), seq, ordinal,
        ledgers[ledger] if ledger in (0, 1) else '/synthetic/other.jsonl', 'synthetic', raw))
    m.commit()
def equal(floor=0, tid=task):
    a, b = old(synthetic_root, tid, floor), new(synthetic_root, tid, floor)
    assert a == b
    return b
def negative():
    for i, value in enumerate(({'task_id': task + '-suffix'}, {'nested': {'task_id': task}},
        {'task_id': task.upper()}, {'task_id': None, 'note': task}, {'task_id': [task]}), 1):
        put(i, json.dumps(value))
    put(10, ledger=2)
    assert equal() == {'tasks': [], 'evidence_index': []}
check('exact_identity_negative_and_ledger_scope', negative)
reset()
put(9, ordinal=8); put(3); put(9, ordinal=2); put(10, ledger=1)
check('commit_ordinal_duplicates_order', lambda: (
    equal()['tasks'] == [{ 'task_id': task, '_v8_commit_seq': seq } for seq in (3, 9, 9)]
    or (_ for _ in ()).throw(AssertionError('order'))))
def floors():
    for floor in (-100, 0, 3, 1000000000, None, 'stale'):
        assert len(equal(floor)['tasks']) == 3
check('stale_future_floor_not_filter', floors)
def replay():
    before = equal()
    try:
        put(3, oid='duplicate-seq')
    except sqlite3.IntegrityError:
        m.rollback()
    else:
        raise AssertionError('storage replay accepted')
    assert equal() == before
check('storage_replay_repeat_read', replay)
reset()
escaped = ''.join('\\u%04x' % ord(ch) for ch in task)
put(1, '{"task_id":"' + escaped + '"}')
put(2, '{"task_id":"' + escaped + '","note":"' + task + '"}')
check('escaped_lexical_guard', lambda: (
    [r['_v8_commit_seq'] for r in equal()['tasks']] == [2]
    or (_ for _ in ()).throw(AssertionError('escaped'))))
reset()
put(1, '{"task_id":"' + task + '","task_id":"other"}')
put(2, '{"task_id":"other","task_id":"' + task + '"}')
check('duplicate_json_key_equivalence', lambda: (
    equal()['tasks'] == [{'task_id': 'other', '_v8_commit_seq': 1}]
    or (_ for _ in ()).throw(AssertionError('duplicate keys'))))
reset()
for i in range(100):
    put(i + 1); put(i + 1, ledger=1, ordinal=1)
check('100_per_ledger_preserved', lambda: (
    all(len(v) == 100 for v in equal().values())
    or (_ for _ in ()).throw(AssertionError('limit100'))))
def overflow():
    for ledger in (0, 1):
        put(101, ledger=ledger, ordinal=ledger)
        for function in (old, new):
            try:
                function(synthetic_root, task, 0)
            except ValueError as exc:
                assert str(exc) == 'supply_request_history_limit'
            else:
                raise AssertionError('overflow unguarded')
        m.execute('DELETE FROM outbox WHERE commit_seq=101')
        m.commit()
check('101_overflow_each_ledger', overflow)
reset()
def malformed_write():
    put(1, 'not-json-' + task, ledger=2)
    assert equal() == {'tasks': [], 'evidence_index': []}
    try:
        put(2, 'not-json-' + task)
    except sqlite3.OperationalError as exc:
        assert 'malformed JSON' in str(exc)
        m.rollback()
    else:
        raise AssertionError('malformed scoped write accepted')
check('scoped_json_error_unrelated_exclusion', malformed_write)
def plan_check():
    new(synthetic_root, task, 0)
    plans = captured[-2:]
    for entry in plans:
        text = repr(entry['plan'])
        assert 'SEARCH' in text and 'outbox_request_task_v1' in text
        assert 'SCAN' not in text and 'TEMP B-TREE' not in text
    assert m.execute('PRAGMA trusted_schema').fetchone()[0] == 0
check('exact_candidate_search_without_sort_trusted_schema_off', plan_check)
def missing():
    m.execute('DROP INDEX outbox_request_task_v1')
    m.commit()
    try:
        new(synthetic_root, task, 0)
    except sqlite3.OperationalError as exc:
        assert 'no such index' in str(exc)
    else:
        raise AssertionError('fallback')
check('missing_index_fail_closed', missing)
reset()
def failed_build():
    put(1, 'not-json-' + task)
    m.execute('BEGIN IMMEDIATE')
    try:
        m.execute(ddl)
    except sqlite3.OperationalError as exc:
        assert 'malformed JSON' in str(exc)
        m.rollback()
    else:
        raise AssertionError('invalid build succeeded')
    assert not m.execute("SELECT name FROM sqlite_master WHERE name='outbox_request_task_v1'").fetchall()
check('invalid_build_rollback', failed_build)
reset()
json5 = "{task_id:'" + task + "'}"
try:
    extracted = m.execute("SELECT json_extract(?,'$.task_id'),json_valid(?)", (json5, json5)).fetchone()
    json5_behavior = {'json_extract': extracted[0], 'strict_json_valid': extracted[1]}
except sqlite3.OperationalError as exc:
    json5_behavior = {'error': str(exc)}
m.close()
for name, raw in live.items():
    assert (ROOT / '10_scripts' / name).read_bytes() == raw
assert scope_path.read_bytes() == scope_raw
print(json.dumps({'status': 'ACTUAL_API_RUNTIME_SYNTHETIC_PROOF_NOT_ACCEPTANCE',
    'captured_utc': datetime.now(timezone.utc).isoformat(), 'host': 'cloud-hub-01',
    'runtime': runtime, 'production_metadata': production, 'live_source_pins': PINS,
    'scope_sha256': scope_sha, 'source_rechecked': True,
    'candidate_sha256': hashlib.sha256(candidate_raw).hexdigest(),
    'isolated_candidate_sha256': hashlib.sha256(isolated_raw).hexdigest(),
    'candidate_changed_only_canonical_request': True,
    'synthetic': {'storage': ':memory:', 'connection_routing': 'synthetic_only',
        'checks': checks, 'check_count': len(checks), 'json5_behavior': json5_behavior,
        'candidate_plans': [r for r in captured if 'INDEXED BY outbox_request_task_v1' in r['query']][-4:],
        'concurrent_wal_snapshot_tested_here': False},
    'production_module_imported': False, 'verified_loader_gate_invoked': False,
    'elapsed_seconds': time.monotonic() - started}, indent=2, sort_keys=True))
