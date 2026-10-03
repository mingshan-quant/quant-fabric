import importlib.util
from pathlib import Path
import sqlite3
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "runtime/hub/reporting_snapshot.py"
SPEC = importlib.util.spec_from_file_location("snapshot_single_scan", SOURCE)
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)

class SingleScanTests(unittest.TestCase):
    def setUp(self):
        self.root = Path("/fixture")
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
        CREATE TABLE commits (commit_seq INTEGER PRIMARY KEY, created_at TEXT);
        CREATE TABLE outbox (commit_seq INTEGER, ordinal INTEGER,
          ledger_path TEXT, payload_sha256 TEXT, payload_json TEXT);
        """)
        self.db.execute("INSERT INTO commits VALUES (1,'2026-10-03T00:00:00+00:00')")
    def tearDown(self):
        self.db.close()
    def row(self, ledger, body, ordinal=0):
        self.db.execute("INSERT INTO outbox VALUES (1,?,?,?,?)",
                        (ordinal, str(self.root/"14_ledgers"/ledger), "hash", body))
    def test_protected_result_body_is_not_parsed(self):
        self.row("tasks.jsonl", '{"task_id":"t1"}')
        self.row("results.jsonl", "NOT JSON: protected result sentinel", 1)
        tasks, keys = snapshot._task_and_result_headers(self.db, self.root, 10)
        self.assertEqual(snapshot._projection_row(snapshot.TASK_FIELDS, tasks[0][-1])["task_id"], "t1")
        self.assertEqual(keys, [(1, 1)])
    def test_other_ledgers_and_payloads_not_read(self):
        self.row("evidence.jsonl", "MALFORMED JSON")
        self.assertEqual(snapshot._task_and_result_headers(self.db, self.root, 10), ([], []))
    def test_order_and_exact_limit(self):
        self.row("tasks.jsonl", '{"task_id":"old"}', 0)
        self.row("tasks.jsonl", '{"task_id":"new"}', 2)
        rows, keys = snapshot._task_and_result_headers(self.db, self.root, 2)
        self.assertEqual([r[1] for r in rows], [2, 0])
        self.assertEqual(keys, [])
    def test_task_limit_fail_closed(self):
        self.row("tasks.jsonl", "{}", 0)
        self.row("tasks.jsonl", "{}", 1)
        with self.assertRaisesRegex(ValueError, "ROW_LIMIT"):
            snapshot._task_and_result_headers(self.db, self.root, 1)
    def test_result_limit_fail_closed(self):
        self.row("results.jsonl", "invalid", 0)
        self.row("results.jsonl", "invalid", 1)
        with self.assertRaisesRegex(ValueError, "ROW_LIMIT"):
            snapshot._task_and_result_headers(self.db, self.root, 1)
    def test_task_corruption_not_hidden(self):
        self.row("tasks.jsonl", "invalid")
        with self.assertRaises(sqlite3.Error):
            snapshot._task_and_result_headers(self.db, self.root, 1)
    def test_one_noncovering_scan_no_result_payload_extract(self):
        self.row("tasks.jsonl", "{}")
        trace = []
        self.db.set_trace_callback(trace.append)
        snapshot._task_and_result_headers(self.db, self.root, 1)
        self.assertEqual(len(trace), 1)
        self.assertIn("NOT INDEXED", trace[0])
        self.assertIn("CASE WHEN", trace[0])
    def test_non_economic_task_semantics_unchanged(self):
        self.row("tasks.jsonl", '{"task_id":"diag","task_type":"deepseek_harness_attestation","params":{"parent_mission":"CODEX-QUANT-ROOT-ASCENT-20260909","authorization_scope":"read_only_diagnostic_no_model_no_trade"}}')
        rows, _ = snapshot._task_and_result_headers(self.db, self.root, 2)
        row = snapshot._projection_row(snapshot.TASK_FIELDS, rows[0][-1])
        self.assertEqual(row["task_id"], "diag")

if __name__ == "__main__":
    unittest.main()

