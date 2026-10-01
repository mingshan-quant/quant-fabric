"""Synthetic equivalence tests; no production imports, database or loader."""
import ast
import hashlib
import json
import re
import random
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import canonical_request_candidate as candidate

HERE = Path(__file__).resolve().parent
PIN = '712ba19d919eeb9be327d547c41a2d7d0d52a293ff4bcda77cbb30346f135d42'
BASE = (HERE / 'baseline_supply.py').read_bytes()
assert hashlib.sha256(BASE).hexdigest() == PIN
node = next(n for n in ast.parse(BASE).body if isinstance(n, ast.FunctionDef) and n.name == 'canonical_request')
namespace = {'json': json, 're': re, 'sqlite3': sqlite3, 'time': time}
exec(compile(ast.Module(body=[node], type_ignores=[]), '<pinned-synthetic-function>', 'exec'), namespace)
original = namespace['canonical_request']
SCHEMA = """CREATE TABLE outbox (
outbox_id TEXT PRIMARY KEY, commit_seq INTEGER NOT NULL, ordinal INTEGER NOT NULL,
ledger_path TEXT NOT NULL, payload_sha256 TEXT NOT NULL, payload_json TEXT NOT NULL,
projected_at TEXT, projection_error TEXT, UNIQUE(commit_seq,ordinal));"""
TASK = 'fixture-task-01'


def index_ddl(root, name='outbox_request_task_v1'):
    scope = ','.join("'" + str(root / '14_ledgers' / (n + '.jsonl')).replace("'", "''") + "'"
                     for n in ('tasks', 'evidence_index'))
    return ("CREATE INDEX " + name + " ON outbox(ledger_path,"
            "json_extract(payload_json,'$.task_id'),commit_seq,ordinal) WHERE ledger_path IN (" + scope + ")")


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE)
        self.root = Path(self.tmp.name)
        (self.root / '14_ledgers').mkdir()
        self.db = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        self.c = sqlite3.connect(self.db)
        self.c.executescript(SCHEMA)
        self.c.execute(index_ddl(self.root))
        self.serial = 0

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def add(self, ledger='tasks', seq=1, ordinal=0, value=None, raw=None, oid=None):
        self.serial += 1
        if raw is None:
            raw = json.dumps(value if value is not None else {'task_id': TASK}, separators=(',', ':'))
        self.c.execute('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json) '
                       'VALUES(?,?,?,?,?,?)',
                       (oid or str(self.serial), seq, ordinal, str(self.root / '14_ledgers' / (ledger + '.jsonl')),
                        hashlib.sha256(raw.encode()).hexdigest(), raw))
        self.c.commit()

    def equal(self, floor=0, task=TASK):
        a = original(self.root, task, floor)
        b = candidate.canonical_request(self.root, task, floor)
        self.assertEqual(a, b)
        return b

    def test_empty_and_negative_identity(self):
        self.add(value={'task_id': TASK + '-suffix'})
        self.add(seq=2, value={'task_id': 'prefix-' + TASK})
        self.add(seq=3, value={'nested': {'task_id': TASK}, 'task_id': 'other', 'note': TASK})
        self.add(seq=4, value={'task_id': None, 'note': TASK})
        self.add(seq=5, value={'task_id': [TASK]})
        self.add(seq=6, value={'task_id': 123, 'note': TASK})
        self.add(seq=7, value={'task_id': {'id': TASK}})
        self.assertEqual(self.equal(), {'tasks': [], 'evidence_index': []})

    def test_ledger_identity_and_unprojected_rows(self):
        self.add(ledger='tasks-copy')
        self.add(seq=2)
        self.add(ledger='evidence_index', seq=3)
        self.c.execute("UPDATE outbox SET projected_at='already-projected' WHERE commit_seq=3")
        self.c.commit()
        out = self.equal()
        self.assertEqual([r['_v8_commit_seq'] for r in out['tasks']], [2])
        self.assertEqual([r['_v8_commit_seq'] for r in out['evidence_index']], [3])

    def test_order_commit_then_ordinal_duplicates_not_deduplicated(self):
        self.add(seq=9, ordinal=8, value={'task_id': TASK, 'version': 'second'})
        self.add(seq=3, ordinal=9, value={'task_id': TASK, 'version': 'first'})
        self.add(seq=9, ordinal=2, value={'task_id': TASK, 'version': 'same'})
        self.add(seq=10, value={'task_id': TASK, 'version': 'same'})
        self.assertEqual([v['version'] for v in self.equal()['tasks']], ['first', 'same', 'second', 'same'])

    def test_commit_annotation_overrides_payload(self):
        self.add(seq=7, value={'task_id': TASK, '_v8_commit_seq': -100})
        self.assertEqual(self.equal()['tasks'][0]['_v8_commit_seq'], 7)

    def test_stale_future_negative_and_noninteger_floors_are_not_filters(self):
        self.add(seq=3)
        self.add(seq=10, ledger='evidence_index')
        for floor in (-100, 0, 3, 10, 1000000000, None, 'stale-hint'):
            self.assertEqual(self.equal(floor)['tasks'][0]['_v8_commit_seq'], 3)

    def test_task_validation_no_sql_injection_or_coercion(self):
        for task in (None, 1, '', 'x', '../escape', "x';--", 'x y', 'x' * 162, 'éé'):
            for f in (original, candidate.canonical_request):
                with self.assertRaisesRegex(ValueError, 'supply_request_task_identity'):
                    f(self.root, task, 0)

    def test_boundary_task_length(self):
        self.add(value={'task_id': 'x' * 161})
        self.assertEqual(len(self.equal(task='x' * 161)['tasks']), 1)

    def test_case_sensitive_binary_identity(self):
        self.add(value={'task_id': TASK.upper()})
        self.assertEqual(self.equal()['tasks'], [])

    def test_seeded_mixed_history_equivalence(self):
        rng = random.Random(20261001)
        ids = ['synthetic-task-%02d' % i for i in range(10)]
        for i in range(1200):
            tid = rng.choice(ids)
            value = {'task_id': tid, 'nested': {'task_id': rng.choice(ids)}, 'note': TASK}
            raw = json.dumps(value)
            if rng.randrange(5) == 0:
                raw = raw.replace(tid, ''.join('\\u%04x' % ord(c) for c in tid))
            self.add(seq=i + 1, ledger=rng.choice(('tasks', 'evidence_index', 'other')), raw=raw)
        for tid in ids:
            self.equal(task=tid, floor=99999999)

    def test_root_quote_literals_and_partial_scope_match(self):
        quoted = self.root / "root's"
        (quoted / '14_ledgers').mkdir(parents=True)
        db = sqlite3.connect(quoted / '14_ledgers/v8_canonical_core.sqlite3')
        try:
            db.executescript(SCHEMA)
            db.execute(index_ddl(quoted))
            db.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?,?)',
                ('one', 1, 0, str(quoted / '14_ledgers/tasks.jsonl'), 'synthetic',
                 json.dumps({'task_id': TASK}), None, None))
            db.commit()
            self.assertEqual(original(quoted, TASK, 0), candidate.canonical_request(quoted, TASK, 0))
        finally:
            db.close()

    def test_escaped_identity_retains_original_lexical_guard(self):
        escaped = ''.join('\\u%04x' % ord(c) for c in TASK)
        self.add(raw='{"task_id":"' + escaped + '"}')
        self.assertEqual(self.equal()['tasks'], [])
        self.add(seq=2, raw='{"task_id":"' + escaped + '","note":"' + TASK + '"}')
        self.assertEqual([r['_v8_commit_seq'] for r in self.equal()['tasks']], [2])

    def test_duplicate_json_keys_same_sqlite_and_python_behavior(self):
        self.add(raw='{"task_id":"' + TASK + '","task_id":"other"}')
        self.add(seq=2, raw='{"task_id":"other","task_id":"' + TASK + '"}')
        out = self.equal()
        self.assertEqual(len(out['tasks']), 1)
        self.assertEqual(out['tasks'][0]['task_id'], 'other')

    def test_exact_100_and_101_guard_each_ledger(self):
        for ledger in ('tasks', 'evidence_index'):
            for i in range(100):
                self.add(ledger=ledger, seq=i + 1, ordinal=0 if ledger == 'tasks' else 1)
        out = self.equal()
        self.assertEqual(len(out['tasks']), 100)
        self.assertEqual(len(out['evidence_index']), 100)
        for ledger in ('tasks', 'evidence_index'):
            self.add(ledger=ledger, seq=101, ordinal=0 if ledger == 'tasks' else 1)
            for f in (original, candidate.canonical_request):
                with self.assertRaisesRegex(ValueError, 'supply_request_history_limit'):
                    f(self.root, TASK, 0)
            self.c.execute('DELETE FROM outbox WHERE commit_seq=101')
            self.c.commit()

    def test_escaped_nonmatches_before_limit_do_not_consume_history(self):
        escaped = ''.join('\\u%04x' % ord(c) for c in TASK)
        for i in range(110):
            self.add(seq=i + 1, raw='{"task_id":"' + escaped + '"}')
        self.add(seq=111)
        self.assertEqual(len(self.equal()['tasks']), 1)

    def test_replay_unique_storage_identity_and_repeat_reads(self):
        self.add(seq=3, oid='idempotent-outbox')
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(seq=3, oid='idempotent-outbox')
        self.c.rollback()
        first = self.equal()
        for _ in range(3):
            self.assertEqual(first, self.equal(floor=100000))

    def test_missing_index_fails_closed_no_fallback(self):
        self.c.execute('DROP INDEX outbox_request_task_v1')
        self.c.commit()
        with self.assertRaisesRegex(sqlite3.OperationalError, 'no such index'):
            candidate.canonical_request(self.root, TASK, 0)

    def test_partial_index_excludes_unrelated_malformed_json(self):
        self.add(ledger='other', raw='not-json-' + TASK)
        self.add(seq=2)
        self.assertEqual(len(self.equal()['tasks']), 1)

    def test_migration_and_future_write_reject_malformed_scoped_json(self):
        self.c.execute('DROP INDEX outbox_request_task_v1')
        self.add(raw='not-json-' + TASK)
        with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):
            self.c.execute(index_ddl(self.root))
        self.c.execute('DELETE FROM outbox')
        self.c.execute(index_ddl(self.root))
        self.c.commit()
        with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):
            self.add(raw='not-json-' + TASK)
        self.c.rollback()

    def test_migration_abort_rolls_back_and_conflicting_name_refused(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.c.execute(index_ddl(self.root))
        self.c.execute('DROP INDEX outbox_request_task_v1')
        self.c.commit()
        self.c.execute('BEGIN IMMEDIATE')
        self.c.execute(index_ddl(self.root))
        self.c.rollback()
        self.assertEqual(self.c.execute("SELECT name FROM sqlite_master WHERE name='outbox_request_task_v1'").fetchall(), [])

    def test_snapshot_across_task_and_evidence_selects(self):
        self.c.execute('PRAGMA journal_mode=WAL')
        self.add(seq=1)
        real_connect = sqlite3.connect
        fired = []
        writer = self.c
        root = self.root
        class Reader(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                if sql.startswith('SELECT payload_json') and fired:
                    writer.execute('INSERT INTO outbox(outbox_id,commit_seq,ordinal,ledger_path,payload_sha256,payload_json) '
                        'VALUES(?,?,?,?,?,?)', ('new', 2, 0, str(root / '14_ledgers/evidence_index.jsonl'),
                        'synthetic', json.dumps({'task_id': TASK})))
                    writer.commit()
                    fired.clear()
                cursor = super().execute(sql, parameters)
                if sql.startswith('SELECT payload_json') and not parameters[0].endswith('evidence_index.jsonl'):
                    fired.append(True)
                return cursor
        def connect(*args, **kwargs):
            return real_connect(*args, factory=Reader, **kwargs)
        with patch.object(candidate.sqlite3, 'connect', connect):
            result = candidate.canonical_request(self.root, TASK, 0)
        self.assertEqual(result['evidence_index'], [])
        self.assertEqual(len(candidate.canonical_request(self.root, TASK, 0)['evidence_index']), 1)

    def test_deadline_remains_10_seconds_shared_handler(self):
        real_connect = sqlite3.connect
        observed = []
        class Reader(sqlite3.Connection):
            def set_progress_handler(self, handler, interval):
                observed.append((handler, interval))
                return super().set_progress_handler(handler, interval)
        def connect(*args, **kwargs):
            return real_connect(*args, factory=Reader, **kwargs)
        with patch.object(candidate.sqlite3, 'connect', connect), patch.object(candidate.time, 'monotonic', return_value=100):
            candidate.canonical_request(self.root, TASK, 0)
        handler, interval = observed[0]
        self.assertEqual(interval, 10000)
        with patch.object(candidate.time, 'monotonic', return_value=109.9):
            self.assertEqual(handler(), 0)
        with patch.object(candidate.time, 'monotonic', return_value=110.1):
            self.assertEqual(handler(), 1)

    def test_candidate_plan_is_search_without_sort(self):
        captured = []
        self.add()
        real_connect = sqlite3.connect
        class Reader(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                if sql.startswith('SELECT payload_json'):
                    captured.extend(super().execute('EXPLAIN QUERY PLAN ' + sql, parameters).fetchall())
                return super().execute(sql, parameters)
        with patch.object(candidate.sqlite3, 'connect',
                          lambda *a, **k: real_connect(*a, factory=Reader, **k)):
            candidate.canonical_request(self.root, TASK, 0)
        text = repr(captured)
        self.assertIn('SEARCH', text)
        self.assertIn('outbox_request_task_v1', text)
        self.assertNotIn('TEMP B-TREE', text)
        self.assertNotIn('SCAN', text)

    def test_only_canonical_function_changed_no_loader_pin_bypass(self):
        baseline = ast.parse(BASE)
        full = ast.parse((HERE / 'research_development_supply_candidate.py').read_bytes())
        standalone = ast.parse((HERE / 'canonical_request_candidate.py').read_bytes())
        modified = next(n for n in full.body if isinstance(n, ast.FunctionDef) and n.name == 'canonical_request')
        isolated = next(n for n in standalone.body if isinstance(n, ast.FunctionDef) and n.name == 'canonical_request')
        self.assertEqual(ast.dump(modified), ast.dump(isolated))
        for tree in (baseline, full):
            tree.body = [n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name != 'canonical_request']
        self.assertEqual(ast.dump(baseline), ast.dump(full))


if __name__ == '__main__':
    unittest.main(verbosity=2)
