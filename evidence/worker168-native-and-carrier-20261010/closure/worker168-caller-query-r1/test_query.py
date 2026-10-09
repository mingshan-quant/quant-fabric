"""Canonical read-path fixtures only; no original CLI, Hub, SDK or task creation."""
import ast
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
TASK = 'qf-worker168-D-readonly-20261010-001'
LEDGER = str(ROOT / '14_ledgers/tasks.jsonl')


def need(ok, reason):
    if not ok: raise ValueError(reason)


def extract(path, names):
    tree = ast.parse(path.read_bytes())
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(functions) == len(names)
    namespace = {'need': need, 'ROOT': ROOT, 'TASK': TASK}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


NEW = extract(HERE / 'candidate/d_once.py', {'existing_task'})['existing_task']
OLD = extract(HERE / 'history/d_once.before.py', {'existing_task'})['existing_task']
DDL = '''CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY, commit_seq INTEGER NOT NULL,
 ordinal INTEGER NOT NULL, ledger_path TEXT NOT NULL, payload_json TEXT NOT NULL,
 projected_at TEXT, UNIQUE(commit_seq,ordinal));
 CREATE INDEX pending_idx ON outbox(projected_at,commit_seq,ordinal);
 CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY);'''


def database(rows=(), path=':memory:'):
    db = sqlite3.connect(str(path))
    db.executescript(DDL)
    db.executemany('INSERT INTO outbox VALUES(?,?,?,?,?,?)', rows)
    db.commit()
    return db


def row(key, payload, ledger=LEDGER, projected='already-projected', ordinal=0):
    return (str(key) + ':' + str(ordinal), key, ordinal, ledger,
            payload if isinstance(payload, str) else json.dumps(payload), projected)


def begin(db):
    db.execute('PRAGMA query_only=ON'); db.execute('BEGIN')
    # Same snapshot-establishing read as the original ceiling/floor operation.
    db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()
    return db


class QueryTests(unittest.TestCase):
    def query(self, rows, fn=NEW):
        db = database(rows)
        try: return fn(begin(db))
        finally: db.close()

    def test_empty_and_exact_task_semantics_against_original(self):
        cases = [[], [row(1, {'task_id': TASK})], [row(1, {'task_id': TASK+'x'})],
            [row(1, {'task_id': 'x'+TASK})], [row(1, {'task_id': TASK.upper()})],
            [row(1, {'params': {'task_id': TASK}})], [row(1, {'task_id': None})],
            [row(1, {'task_id': 168})], [row(1, {'task_id': TASK}, ledger=LEDGER+'.other')],
            [row(1, {'task_id': TASK}, ledger=LEDGER.upper())],
            [row(1, {'note': TASK})], [row(1, {'task_id': TASK, 'status': 'failed'}, projected=None)]]
        for rows in cases:
            with self.subTest(rows=rows): self.assertEqual(self.query(rows), self.query(rows, OLD))

    def test_all_status_and_projected_unprojected_are_duplicates(self):
        for status in ('pending', 'claimed', 'failed', 'success', 'stale_claim', 'cancelled', None):
            for projected in (None, '', 'historical'):
                with self.subTest(status=status, projected=projected):
                    self.assertTrue(self.query([row(-500, {'task_id': TASK, 'status': status}, projected=projected)]))

    def test_keyset_same_commit_many_ordinals_gaps_and_old_negative_keys(self):
        rows = [row(-8, {'task_id': 'different'}, ordinal=i) for i in range(257)]
        rows += [row(20000, {'task_id': 'different'}, ordinal=99), row(999999, {'task_id': TASK}, ordinal=8)]
        self.assertTrue(self.query(rows))
        rows[-1] = row(999999, {'task_id': 'different'}, ordinal=8)
        self.assertFalse(self.query(rows))

    def test_unrelated_huge_malformed_payloads_never_enter_json_function(self):
        rows = [row(0, '{' + 'X'*3_000_000, ledger='/other/ledger'),
                row(1, '{not json', ledger='/other/ledger'), row(2, {'task_id': 'not-the-task'})]
        db = database(rows); called = []
        def observed_json_extract(raw, path):
            called.append(len(raw)); self.assertEqual(path, '$.task_id')
            return json.loads(raw).get('task_id')
        db.create_function('json_extract', 2, observed_json_extract)
        try:
            self.assertFalse(NEW(begin(db)))
            self.assertEqual(called, [len(rows[-1][4])])
        finally: db.close()
        self.assertFalse(self.query(rows))  # Also exercise native SQLite JSON, not just the call tracer.

    def test_malformed_canonical_payload_stays_error_not_absent(self):
        with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):
            self.query([row(1, '{not-json')])

    def test_metadata_queries_do_not_select_payload_and_point_queries_use_index(self):
        db = database([row(n, {'task_id': 'different'}, ledger=LEDGER if n % 2 else '/other') for n in range(300)])
        traced = []; db.set_trace_callback(traced.append)
        try: self.assertFalse(NEW(begin(db)))
        finally: db.close()
        metadata = [q for q in traced if q.startswith('SELECT commit_seq')]
        self.assertEqual(len(metadata), 3)
        self.assertTrue(all('payload_json' not in q and 'OFFSET' not in q for q in metadata))
        self.assertNotIn('WHERE', metadata[0])
        self.assertTrue(all('status' not in q and 'projected_at' not in q for q in metadata))
        point = next(q for q in traced if q.startswith('WITH wanted'))
        plan_db = database()
        try: plans = [r[3] for r in plan_db.execute('EXPLAIN QUERY PLAN ' + point)]
        finally: plan_db.close()
        self.assertTrue(any('SEARCH o USING INDEX sqlite_autoindex_outbox_2' in p and
                            'commit_seq=? AND ordinal=?' in p for p in plans), plans)
        self.assertFalse(any(p.startswith('SCAN o ') for p in plans), plans)

    def test_fixed_snapshot_excludes_concurrent_append_but_next_read_detects_it(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            path = Path(tmp) / 'fixture.sqlite'
            setup = database([row(i, {'task_id': 'other'}, ledger='/other') for i in range(129)], path)
            setup.execute('PRAGMA journal_mode=WAL'); setup.close()
            reader, writer = sqlite3.connect(path), sqlite3.connect(path)
            done = []
            def trace(sql):
                if sql.startswith('SELECT commit_seq') and not done:
                    writer.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?)', row(1000, {'task_id': TASK}, projected=None))
                    writer.commit(); done.append(True)
            reader.set_trace_callback(trace)
            try:
                begin(reader); self.assertFalse(NEW(reader))
                self.assertTrue(done)
            finally: reader.close(); writer.close()
            reader = sqlite3.connect(path)
            try: self.assertTrue(NEW(begin(reader)))
            finally: reader.close()

    def test_page_budget_cannot_be_reported_as_absent(self):
        rows = [row(i, {}, ledger='/other') for i in range(128*128)]
        with self.assertRaisesRegex(ValueError, 'page_budget_exhausted'): self.query(rows)
        self.assertFalse(self.query(rows[:-1]))

    def test_after_query_deadline_and_total_budget_fail_closed(self):
        for advance, pattern in ((5.01, 'read_deadline'), (30.01, 'read_deadline')):
            db = database([row(1, {})]); begin(db)
            tick = [0.0]
            db.set_trace_callback(lambda sql: tick.__setitem__(0, advance) if sql.startswith('SELECT commit_seq') else None)
            try:
                with patch('time.monotonic', side_effect=lambda: tick[0]):
                    with self.assertRaisesRegex(ValueError, pattern): NEW(db)
            finally: db.close()

    def test_progress_handler_interrupted_remains_exception(self):
        db = database([row(i, {'task_id': 'other'}) for i in range(128)])
        begin(db)
        clock = [0.0]
        calls = []
        def expensive_json(raw, path):
            calls.append(True); clock[0] = 6.0
            return 'other'
        db.create_function('json_extract', 2, expensive_json)
        class ProgressEveryInstruction:
            in_transaction = True
            def execute(self, *a): return db.execute(*a)
            def set_progress_handler(self, handler, count): db.set_progress_handler(handler, 1)
        try:
            with patch('time.monotonic', side_effect=lambda: clock[0]):
                with self.assertRaisesRegex(sqlite3.OperationalError, 'interrupted'): NEW(ProgressEveryInstruction())
            self.assertTrue(calls)
        finally: db.close()

    def test_no_transaction_or_wrong_index_fails_closed(self):
        db = database()
        try:
            with self.assertRaisesRegex(ValueError, 'snapshot_required'): NEW(db)
        finally: db.close()
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY, commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT, UNIQUE(ordinal,commit_seq))')
        db.execute('BEGIN')
        try:
            with self.assertRaisesRegex(ValueError, 'index_contract'): NEW(db)
        finally: db.close()

    def test_only_existing_task_changed_and_original_deadline_source_preserved(self):
        old = ast.parse((HERE / 'history/d_once.before.py').read_bytes())
        new = ast.parse((HERE / 'candidate/d_once.py').read_bytes())
        changed = [getattr(a, 'name', type(a).__name__) for a,b in zip(old.body,new.body) if ast.dump(a) != ast.dump(b)]
        self.assertEqual(changed, ['existing_task'])
        refs = json.loads((HERE / 'SOURCE_REFERENCES.json').read_bytes())
        self.assertTrue(all(r['new_sha256'] == r['old_sha256'] for r in refs[:6] if r['name'] != 'd_once.py'))
        source = (HERE.parent.parent / 'worker163-candidate/maintenance010_common.py').read_text()
        self.assertIn('end=time.monotonic()+5', source)
        self.assertIn('db.set_progress_handler(lambda:int(time.monotonic()>end),10000)', source)

    def test_original_invoke_error_is_before_intent_or_cli(self):
        ns = extract(HERE / 'candidate/d_once.py', {'invoke', 'existing_task'})
        events = []
        db = database([row(1, '{bad-canonical')]); begin(db)
        class Common:
            def database(self): return db
            def ceiling(self, conn): events.append('floor'); return 100
            def exclusive(self, *args): raise AssertionError('intent must not be created')
        ns.update(require_generation=lambda: None, no_prior=lambda *a: None,
                  BASE=Path('/fixture-not-production'), snapshot=lambda common: {'worker': {}},
                  INPUT='INPUT.json')
        with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):
            ns['invoke'](Common(), {}, 'dryrun', 'fixture-review')
        self.assertEqual(events, ['floor'])


if __name__ == '__main__': unittest.main(verbosity=2)
