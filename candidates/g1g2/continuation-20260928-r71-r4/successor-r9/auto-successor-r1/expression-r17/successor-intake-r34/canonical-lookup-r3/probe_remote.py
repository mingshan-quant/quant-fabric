"""Read-only production metadata/plans plus a bounded IN-MEMORY comparison."""
import hashlib
import json
import os
import resource
import sqlite3
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
PINS = {
    'research_development_supply.py': '712ba19d919eeb9be327d547c41a2d7d0d52a293ff4bcda77cbb30346f135d42',
    'research_consumer_bootstrap.py': '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b',
    'research_supply_migration.py': '7e62b0e5f6e72a67eb4795231425698741075993aded729dfc15bf2c7c7dc667',
    'v8_canonical_kernel.py': '20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97',
}
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
started = time.monotonic()
pins = {}
for name, expected in PINS.items():
    raw = (ROOT / '10_scripts' / name).read_bytes()
    assert len(raw) <= 524288
    pins[name] = hashlib.sha256(raw).hexdigest()
    assert pins[name] == expected, 'source drift:' + name
scope_path = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
    'r71-integration/auto-successor-r1/expression-r17/predecessor-source-r35/review/'
    'consumer_migration_scope.json')
scope_raw = scope_path.read_bytes()
assert hashlib.sha256(scope_raw).hexdigest() == 'cc9a202c1c5d8c95a598684b93320c1d5be29726ff6e441fcfa457bc9d4af01b'
scope = json.loads(scope_raw)
assert scope['replacement_source_pins']['research_development_supply.py'] == pins['research_development_supply.py']
ledgers = [str(ROOT / '14_ledgers' / (n + '.jsonl')) for n in ('tasks', 'evidence_index')]
scope_sql = ','.join("'" + n.replace("'", "''") + "'" for n in ledgers)
original = ("SELECT payload_json,commit_seq FROM outbox {hint} WHERE ledger_path=? "
    "AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,'$.task_id') "
    "ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101")
candidate = ("SELECT payload_json,commit_seq FROM outbox INDEXED BY outbox_request_task_v1 "
    "WHERE ledger_path IN (" + scope_sql + ") AND ledger_path=? "
    "AND json_extract(payload_json,'$.task_id')=? "
    "AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,'$.task_id') "
    "ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101")
index_sql = ("CREATE INDEX outbox_request_task_v1 ON outbox("
    "ledger_path,json_extract(payload_json,'$.task_id'),commit_seq,ordinal) "
    "WHERE ledger_path IN (" + scope_sql + ")")
db = ROOT / '14_ledgers/v8_canonical_core.sqlite3'
c = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=2)
c.execute('PRAGMA query_only=ON')
deadline = time.monotonic() + 2
c.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
c.execute('BEGIN')
schema = c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master "
    "WHERE tbl_name IN ('outbox','commits') OR type='trigger' ORDER BY type,name").fetchall()
plans = {}
for hint in ('NOT INDEXED', '', 'INDEXED BY sqlite_autoindex_outbox_2'):
    t = time.monotonic()
    plans[hint or 'planner_choice'] = {
        'plan': c.execute('EXPLAIN QUERY PLAN ' + original.format(hint=hint),
                         (ledgers[0], 'synthetic-missing-01', 'synthetic-missing-01')).fetchall(),
        'elapsed_seconds': time.monotonic() - t,
    }
t = time.monotonic()
floor = c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
floor_elapsed = time.monotonic() - t
floor_plan = c.execute('EXPLAIN QUERY PLAN SELECT MAX(commit_seq) FROM outbox').fetchall()
production = {'file_bytes': db.stat().st_size, 'schema': schema,
    'indexes': c.execute('PRAGMA index_list(outbox)').fetchall(),
    'journal_mode': c.execute('PRAGMA journal_mode').fetchone()[0],
    'plans_explain_only': plans, 'floor': floor, 'floor_elapsed_seconds': floor_elapsed,
    'floor_plan': floor_plan, 'payload_queries_executed': False, 'mode': 'ro/query_only',
    'progress_seconds': 2, 'candidate_index_created': False}
c.close()

# SQLite/WAL mappings can reserve address space without consuming resident RAM.
# Bound synthetic incremental space, not the already reserved process space.
reserved = int(Path('/proc/self/statm').read_text().split()[0]) * os.sysconf('SC_PAGE_SIZE')
space_limit = reserved + 192 * 1024**2
resource.setrlimit(resource.RLIMIT_AS, (space_limit, space_limit))
m = sqlite3.connect(':memory:')
m.executescript(next(row[3] for row in schema if row[1] == 'outbox' and row[0] == 'table'))
m.execute('CREATE INDEX outbox_pending_idx ON outbox(projected_at,commit_seq,ordinal)')
rows = []
for i in range(20000):
    ledger = ledgers[i % 2] if i % 4 != 3 else '/synthetic/other.jsonl'
    tid = 'synthetic-hit-01' if i % 200 == 0 else 'noise-%06d' % i
    payload = json.dumps({'task_id': tid, 'noise': 'x' * 512}, sort_keys=True, separators=(',', ':'))
    rows.append((str(i), i + 1, 0, ledger, 'synthetic', payload))
m.executemany('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json) '
              'VALUES(?,?,?,?,?,?)', rows)
m.commit()
del rows
comparisons = []
variants = [
    ('original_table_scan', None, original.format(hint='NOT INDEXED'), 3),
    ('existing_commit_order', None, original.format(hint='INDEXED BY sqlite_autoindex_outbox_2'), 3),
    ('ledger_order', 'CREATE INDEX outbox_ledger_order ON outbox(ledger_path,commit_seq,ordinal)',
        original.format(hint='INDEXED BY outbox_ledger_order'), 3),
    ('full_expression', 'CREATE INDEX outbox_request_task_v1 ON outbox('
        "ledger_path,json_extract(payload_json,'$.task_id'),commit_seq,ordinal)", candidate, 4),
    ('partial_expression', index_sql, candidate, 4),
]
for name, ddl, query, arity in variants:
    build_elapsed = None
    if ddl:
        t = time.monotonic()
        m.execute(ddl)
        build_elapsed = time.monotonic() - t
    cases = {}
    for task in ('synthetic-hit-01', 'synthetic-missing-01'):
        args = (ledgers[0],) + (task,) * (arity - 1)
        times, steps, result = [], [], None
        plan = m.execute('EXPLAIN QUERY PLAN ' + query, args).fetchall()
        for _ in range(3):
            counter = [0]
            deadline = time.monotonic() + 3
            def progress():
                counter[0] += 100
                return int(time.monotonic() > deadline)
            m.set_progress_handler(progress, 100)
            t = time.monotonic()
            result = m.execute(query, args).fetchall()
            times.append(time.monotonic() - t)
            steps.append(counter[0])
        cases[task] = {'plan': plan, 'rows': len(result), 'median_seconds': statistics.median(times),
                       'vm_steps_approx': steps, 'samples_seconds': times}
    m.set_progress_handler(None, 0)
    comparisons.append({'name': name, 'build_seconds': build_elapsed, 'cases': cases})
    if ddl:
        m.execute('DROP INDEX ' + ('outbox_ledger_order' if name == 'ledger_order' else 'outbox_request_task_v1'))
m.close()
for name, expected in pins.items():
    assert hashlib.sha256((ROOT / '10_scripts' / name).read_bytes()).hexdigest() == expected
assert hashlib.sha256(scope_path.read_bytes()).hexdigest() == hashlib.sha256(scope_raw).hexdigest()
print(json.dumps({'status': 'CANDIDATE_ONLY_NOT_ACCEPTANCE',
    'captured_utc': datetime.now(timezone.utc).isoformat(), 'host': 'cloud-hub-01',
    'sqlite_version': sqlite3.sqlite_version, 'source_pins': pins, 'source_rechecked': True,
    'scope_sha256': hashlib.sha256(scope_raw).hexdigest(),
    'production': production, 'synthetic': {'storage': ':memory:', 'rows': 20000,
    'noise_bytes_per_row': 512, 'repetitions': 3, 'comparisons': comparisons,
    'reserved_address_bytes_before_synthetic': reserved,
    'synthetic_incremental_address_limit_bytes': 192 * 1024**2,
    'cold_production_latency_proven': False},
    'elapsed_seconds': time.monotonic() - started}, indent=2, sort_keys=True))
