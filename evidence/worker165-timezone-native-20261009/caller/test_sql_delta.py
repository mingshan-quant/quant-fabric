"""Six isolated cases for the actual unindexed schema and authoritative task IDs."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import d_once as d

SCHEMA = '''
CREATE TABLE commands(command_id TEXT PRIMARY KEY);
CREATE TABLE commits(commit_seq INTEGER PRIMARY KEY, command_id TEXT UNIQUE);
CREATE TABLE outbox(
 outbox_id TEXT PRIMARY KEY, commit_seq INTEGER NOT NULL, ordinal INTEGER NOT NULL,
 ledger_path TEXT NOT NULL, payload_sha256 TEXT NOT NULL, payload_json TEXT NOT NULL,
 projected_at TEXT, projection_error TEXT, UNIQUE(commit_seq, ordinal));
CREATE INDEX outbox_pending_idx ON outbox(projected_at,commit_seq,ordinal);
'''


def database(path=':memory:'):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def insert(db, seq, ledger, payload, projected=None):
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    db.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?,NULL)',
               (str(seq)+':0', seq, 0, str(d.ROOT/'14_ledgers'/ledger), d.sha(raw.encode()), raw, projected))


class SqlDeltaTests(unittest.TestCase):
    def test_complete_scan_past_collisions_and_unprojected_task(self):
        db = database()
        try:
            for seq in range(1, 501):
                insert(db, seq, 'tasks.jsonl', {'task_id': d.TASK+'suffix', 'params': {'task_id': d.TASK}})
            self.assertFalse(d.existing_task(db))
            insert(db, 501, 'tasks.jsonl', {'task_id': d.TASK, 'status': 'pending'}, projected=None)
            self.assertTrue(d.existing_task(db))
        finally:
            db.close()

    def test_result_evidence_orphan_reference_is_not_task_creation(self):
        db = database()
        try:
            for seq, ledger in enumerate(('results.jsonl', 'evidence_index.jsonl',
                                          'safe_task_ingestion_manifest.jsonl', 'root_package_events.jsonl'), 1):
                insert(db, seq, ledger, {'task_id': d.TASK, 'status': 'success'})
            self.assertFalse(d.existing_task(db))
            # A later committed task is still a conflict, irrespective of result order.
            insert(db, 5, 'tasks.jsonl', {'task_id': d.TASK, 'task_type': 'different', 'status': 'failed'})
            self.assertTrue(d.existing_task(db))
        finally:
            db.close()

    def test_exact_path_top_level_case_and_json_escape(self):
        db = database()
        try:
            insert(db, 1, 'tasks.jsonl', {'params': {'task_id': d.TASK}, 'task_id': d.TASK.upper()})
            insert(db, 2, 'archive/tasks.jsonl', {'task_id': d.TASK})
            insert(db, 3, 'tasks.jsonl.bak', {'task_id': d.TASK})
            self.assertFalse(d.existing_task(db))
            for seq, value in enumerate((None, 123, {}, [d.TASK], 'qf-worker165-D-readonly-20261009-00?'), 4):
                insert(db, seq, 'tasks.jsonl', {'task_id': value, 'note': '\u4e2d\u6587\ufffd'})
            self.assertFalse(d.existing_task(db))
            raw = json.dumps({'task_id': d.TASK}).replace('qf-', '\\u0071f-', 1)
            insert(db, 9, 'tasks.jsonl', raw)
            self.assertTrue(d.existing_task(db))
        finally:
            db.close()

    def test_malformed_authoritative_record_fails_closed(self):
        db = database()
        try:
            insert(db, 1, 'results.jsonl', '{bad-other-ledger')
            self.assertFalse(d.existing_task(db))
            for invalid in ('{bad-authoritative-task', '{\"task_id\":\"\u4e71\u7801', '{\"x\":}'):
                insert(db, 2, 'tasks.jsonl', invalid)
                with self.assertRaisesRegex(sqlite3.OperationalError, 'malformed JSON'):
                    d.existing_task(db)
                db.execute('DELETE FROM outbox WHERE commit_seq=2')
            insert(db, 2, 'tasks.jsonl', '{bad-authoritative-task')
            with self.assertRaisesRegex(sqlite3.OperationalError, "malformed JSON"):
                d.existing_task(db)
        finally:
            db.close()

    def test_14MiB_other_ledger_never_enters_json_parser_no_new_index(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'fixture.sqlite3'
            db = database(path)
            large = json.dumps({'graph': 'x'*(14*1024*1024), 'task_id': d.TASK})
            insert(db, 1, 'root_package_events.jsonl', large)
            insert(db, 2, 'tasks.jsonl', {'task_id': 'other-task'})
            db.commit(); db.close()
            db = sqlite3.connect('file:'+str(path)+'?mode=ro', uri=True)
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            end = time.monotonic()+5
            db.set_progress_handler(lambda: int(time.monotonic()>end), 10000)
            db.execute('BEGIN')
            seen, trace = [], []
            original_loads = json.loads
            def bounded_loads(raw):
                seen.append(len(raw))
                self.assertLess(len(raw), 1024)
                return original_loads(raw)
            db.set_trace_callback(trace.append)
            started = time.monotonic()
            with patch.object(d.json, 'loads', side_effect=bounded_loads):
                self.assertFalse(d.existing_task(db))
            elapsed = time.monotonic()-started
            self.assertEqual(len(seen), 0)
            self.assertLess(elapsed, 5)
            self.assertTrue(all(sql.startswith('SELECT') for sql in trace))
            sql = "SELECT payload_json FROM outbox WHERE ledger_path = ? AND json_extract(payload_json, '$.task_id') = ?"
            plan = [dict(row) for row in db.execute('EXPLAIN QUERY PLAN '+sql,
                                                  (str(d.ROOT/'14_ledgers/tasks.jsonl'), d.TASK))]
            opcodes = [dict(row) for row in db.execute('EXPLAIN '+sql,
                                                     (str(d.ROOT/'14_ledgers/tasks.jsonl'), d.TASK))]
            # Real schema: ledger metadata column3 is tested before payload column5.
            path_read = next(row['addr'] for row in opcodes if row['opcode']=='Column' and row['p2']==3)
            payload_read = next(row['addr'] for row in opcodes if row['opcode']=='Column' and row['p2']==5)
            skips = [row for row in opcodes if row['opcode']=='Ne' and path_read < row['addr'] < payload_read]
            self.assertTrue(any(row['p2'] > payload_read for row in skips))
            indices = [dict(row) for row in db.execute('PRAGMA index_list(outbox)')]
            self.assertEqual({row['name'] for row in indices},
                             {'sqlite_autoindex_outbox_1', 'sqlite_autoindex_outbox_2', 'outbox_pending_idx'})
            print(json.dumps({'fixture_only': True, 'sqlite_version': sqlite3.sqlite_version,
                  'other_payload_bytes': len(large), 'parsed_payload_lengths': seen,
                  'elapsed_seconds': elapsed, 'query_plan': plan, 'opcodes': opcodes,
                  'no_production_benchmark_claim': True}))
            db.close()

    def test_interrupted_scan_still_no_intent_or_entry(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            spec = importlib.util.spec_from_file_location('original_common',
                BASE.parents[1]/'worker163-candidate/maintenance010_common.py')
            common = importlib.util.module_from_spec(spec); spec.loader.exec_module(common)
            db = database()
            for seq in range(1, 101):
                insert(db, seq, 'tasks.jsonl', {'task_id': 'other-'+str(seq)})
            floor = common.ceiling(db)
            self.assertEqual(floor, 0)
            db.set_progress_handler(lambda: 1, 1)
            with patch.object(d, 'BASE', base), patch.object(common, 'database', return_value=db), \
                 patch.object(common, 'ceiling', return_value=floor), patch.object(d, 'snapshot', return_value={}), \
                 patch.object(d.subprocess, 'run') as call:
                with self.assertRaisesRegex(sqlite3.OperationalError, 'interrupted'):
                    d.invoke(common, {}, 'dryrun', 'a'*64)
                self.assertEqual(list(base.iterdir()), [])
                call.assert_not_called()
            import measure_query
            measured_db = database()
            insert(measured_db, 1, 'tasks.jsonl', {'task_id': d.TASK})
            fake_common = types.SimpleNamespace(database=lambda: measured_db, ceiling=lambda conn: 1)
            with patch.object(d, 'invoke', side_effect=AssertionError('NO_INVOKE')), \
                 patch.object(d.subprocess, 'run', side_effect=AssertionError('NO_ENTRY')):
                measured = measure_query.measure(d, fake_common)
            self.assertTrue(measured['existing_task'])
            self.assertEqual(measured['query_calls'], 1)
            self.assertFalse(measured['intent_created'])
            self.assertFalse(measured['dispatch_qualified'])
            self.assertEqual(list(base.iterdir()), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
