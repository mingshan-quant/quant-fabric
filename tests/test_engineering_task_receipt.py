import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "tools/engineering_task_receipt.py"
spec = importlib.util.spec_from_file_location("receipt", MODULE)
receipt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receipt)


class ReceiptTests(unittest.TestCase):
    def run_receipt(self, tasks, results):
        sources = [{"status": "READ", "parse_errors": 0, "history_complete": True}]
        return receipt.correlate("check-1", tasks, results, sources)

    def task(self, status="completed"):
        return {"task_id": "check-1", "target_node": "local-01", "status": status,
                "result_id": "result:" + "1" * 64}

    def result(self, **extra):
        value = dict(task_id="check-1", node_id="local-01", status="success", result_id="result:" + "1" * 64)
        value.update(extra)
        return value

    def test_terminal_is_not_acceptance_or_economic(self):
        r = self.run_receipt([self.task()], [self.result()])
        self.assertEqual(r["state"], "TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED")
        self.assertFalse(r["production_acceptance"])
        self.assertFalse(r["economic_evidence_created"])

    def test_exact_duplicate_result_dedup(self):
        r = self.run_receipt([self.task()], [self.result(), self.result()])
        self.assertEqual(len(r["results"]), 1)
        self.assertFalse(r["terminal_conflict"])

    def test_result_conflict_fail_closed(self):
        r = self.run_receipt([self.task()], [self.result(), self.result(result_id="result:" + "2" * 64)])
        self.assertEqual(r["state"], "CONFLICT_REQUIRES_ORIGINAL_CONSUMER")

    def test_wrong_node_fail_closed(self):
        bad = self.result()
        bad["node_id"] = "local-02"
        self.assertTrue(self.run_receipt([self.task()], [bad])["identity_conflict"])

    def test_claim_not_success(self):
        self.assertEqual(self.run_receipt([self.task("claimed")], [])[
            "state"], "CLAIMED_NOT_TERMINAL")

    def test_missing_history_not_no_work(self):
        self.assertEqual(self.run_receipt([], [self.result()])[
            "state"], "UNKNOWN_OR_INCOMPLETE_HISTORY")

    def test_secrets_not_disclosed(self):
        r = self.run_receipt([self.task()], [self.result(lease_token="private", details={"key": "private"})])
        self.assertNotIn("private", json.dumps(r))

    def test_pure_function_determinism_not_restart_proof(self):
        a = self.run_receipt([self.task()], [self.result()])
        b = self.run_receipt([self.task()], [self.result()])
        self.assertEqual(a, b)

    def test_missing_source(self):
        with tempfile.TemporaryDirectory() as d:
            r = receipt.observe(Path(d), "check-1")
            self.assertEqual(r["state"], "UNKNOWN_SOURCE_UNAVAILABLE_OR_CORRUPT")

    def test_long_line_bounded_and_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rows.jsonl"
            p.write_bytes(b"x" * 20000 + b"\n" + json.dumps(self.task()).encode() + b"\n")
            rows, source = receipt.read_tail(p, 4096)
            self.assertEqual(rows, [self.task()])
            self.assertFalse(source["history_complete"])
            self.assertEqual(source["parse_errors"], 0)

    def test_corrupt_source_fail_closed(self):
        r = receipt.correlate("check-1", [self.task()], [self.result()],
                              [{"status": "READ", "parse_errors": 1}])
        self.assertEqual(r["state"], "UNKNOWN_SOURCE_UNAVAILABLE_OR_CORRUPT")

    def test_missing_node_not_terminal(self):
        bad = self.result()
        del bad["node_id"]
        self.assertEqual(self.run_receipt([self.task()], [bad])["state"],
                         "UNKNOWN_IDENTITY_OR_STATUS_BINDING")

    def test_result_pin_mismatch(self):
        bad = self.result(result_id="result:" + "2" * 64)
        self.assertTrue(self.run_receipt([self.task()], [bad])["identity_conflict"])

    def test_generation_mismatch(self):
        a, b = self.task(), self.result()
        a["worker_generation"], b["worker_generation"] = "1" * 32, "2" * 32
        self.assertTrue(self.run_receipt([a], [b])["identity_conflict"])

    def test_generation_missing(self):
        a = self.task()
        a["worker_generation"] = "1" * 32
        self.assertEqual(self.run_receipt([a], [self.result()])["state"],
                         "UNKNOWN_IDENTITY_OR_STATUS_BINDING")

    def test_reverse_identity_missing(self):
        for key in ("worker_generation", "runtime_instance_id"):
            b = self.result()
            b[key] = "1" * 32
            self.assertEqual(self.run_receipt([self.task()], [b])["state"],
                             "UNKNOWN_IDENTITY_OR_STATUS_BINDING")

    def test_failed_success_conflict(self):
        self.assertTrue(self.run_receipt([self.task("failed")], [self.result()])["terminal_conflict"])

    def test_truncated_history_cannot_claim_replay_verified(self):
        r = receipt.correlate("check-1", [self.task()], [self.result()],
                              [{"status": "READ", "parse_errors": 0, "history_complete": False}])
        self.assertEqual(r["state"], "WINDOW_RESULT_OBSERVED_UNVERIFIED_HISTORY")

    def test_nested_public_field_is_not_exported(self):
        a = self.task()
        a["event"] = {"authorization": "synthetic-private"}
        r = self.run_receipt([a], [self.result()])
        self.assertEqual(r["state"], "UNKNOWN_PUBLIC_SCHEMA_INVALID")
        self.assertNotIn("synthetic-private", json.dumps(r))

    def test_nonfinite_parse_is_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rows.jsonl"
            p.write_text('{"value": NaN}\n')
            _, source = receipt.read_tail(p, 4096)
            self.assertEqual(source["parse_errors"], 1)


if __name__ == "__main__":
    unittest.main()
