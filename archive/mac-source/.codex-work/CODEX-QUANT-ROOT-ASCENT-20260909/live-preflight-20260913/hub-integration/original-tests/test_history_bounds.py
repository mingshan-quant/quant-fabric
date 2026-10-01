"""R2 actual SQLite reader boundaries; synthetic roots only, no remote context."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE / "10_scripts"))
import paired_research_contract as gate

spec = importlib.util.spec_from_file_location("r1_boundary", HERE.parent / "test_live_boundary.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
assert base.gate is gate
PROOF = []


class HistoryBounds(unittest.TestCase):
    def write_original(self):
        base.PreflightTests.write_original(self)

    def setUp(self):
        base.PreflightTests.setUp(self)
        self.original["_v8_commit_seq"] = 1  # This isolated history starts at sequence one.
        self.con.execute("PRAGMA journal_mode=WAL")
        self.program = {"program_id": base.ORIGINAL["params"]["research_program_id"],
                        "trials": [{"research_identity": {"test": "isolated"}}]}
        path = HERE / "10_scripts/research_program_controller.py"
        fn = next(n for n in ast.parse(path.read_bytes()).body
                  if isinstance(n, ast.FunctionDef) and n.name == "canonical_program_rows")
        ns = {"ROOT": self.root, "sqlite3": sqlite3, "time": time, "digest": gate.digest, "json": json}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)
        self.reader = ns["canonical_program_rows"]

    def tearDown(self):
        base.PreflightTests.tearDown(self)

    def populate(self, count, probes=1):
        rows = [self.original] + [copy.deepcopy(self.task) for _ in range(probes)]
        while len(rows) < count - 1:
            rows.append({"task_id": "ordinary-" + str(len(rows)), "status": "pending",
                         "params": {"research_program_id": self.program["program_id"]}})
        rows.append({"task_id": "decisive-tail", "status": "completed",
                     "params": {"research_program_id": self.program["program_id"]}})
        self.con.execute("DELETE FROM outbox")
        self.con.executemany("INSERT INTO outbox VALUES(?,?,?,1)", [
            (str(self.root / "14_ledgers/tasks.jsonl"), json.dumps(row), index + 1)
            for index, row in enumerate(rows)])
        self.con.commit()

    def check_boundary(self, count, probes):
        self.populate(count, probes)
        if count > 1000:
            with self.assertRaisesRegex(ValueError, "program_history_budget_exceeded"):
                self.reader(self.program, self.root)
            outcome = "FAIL_CLOSED_RAW_COUNT"
        else:
            tasks, evidence = self.reader(self.program, self.root)
            self.assertEqual(len(tasks), count - probes)
            self.assertEqual(tasks[-1]["task_id"], "decisive-tail")
            self.assertEqual(tasks[-1]["status"], "completed")
            self.assertNotIn(self.task["task_id"], {t["task_id"] for t in tasks})
            self.assertEqual(evidence, [])
            outcome = "COMPLETE_TAIL_INCLUDED_PROBE_EXCLUDED"
        PROOF.append({"case": self.id(), "raw_rows": count, "valid_probes": probes, "outcome": outcome})

    def test_1000_with_valid_probe_and_terminal_tail(self): self.check_boundary(1000, 1)
    def test_1001_with_valid_probe_and_terminal_tail(self): self.check_boundary(1001, 1)
    def test_1002_with_valid_probe_and_terminal_tail(self): self.check_boundary(1002, 1)
    def test_1000_without_probe(self): self.check_boundary(1000, 0)
    def test_1001_without_probe(self): self.check_boundary(1001, 0)
    def test_1002_without_probe(self): self.check_boundary(1002, 0)

    def test_shared_deadline_exhausts_across_real_probe_validations(self):
        self.populate(6, probes=3)
        clock, calls = [100.0], []
        actual = gate.validate_live_preflight_task
        def wrapped(task, root, **kwargs):
            result = actual(task, root, **kwargs)
            calls.append((kwargs["deadline_monotonic"], id(kwargs["connection"]),
                          kwargs["connection"].in_transaction))
            clock[0] += 0.6
            return result
        with patch.object(time, "monotonic", lambda: clock[0]), \
                patch.object(gate, "validate_live_preflight_task", wrapped), \
                self.assertRaisesRegex(ValueError, "history_deadline_exhausted"):
            self.reader(self.program, self.root, deadline_monotonic=101.0)
        self.assertEqual(len(calls), 2)
        self.assertEqual({c[0] for c in calls}, {101.0})
        self.assertEqual(len({c[1] for c in calls}), 1)
        self.assertTrue(all(c[2] for c in calls))
        PROOF.append({"case": self.id(), "actual_validations_before_timeout": len(calls),
                      "shared_deadline": 101.0, "no_third_probe": True, "one_read_transaction": True})

    def test_expired_parent_deadline_never_connects(self):
        with patch.object(sqlite3, "connect") as connect, \
                self.assertRaisesRegex(ValueError, "history_deadline_exhausted"):
            self.reader(self.program, self.root, deadline_monotonic=0)
        connect.assert_not_called()

    def test_expired_direct_preflight_deadline_never_connects(self):
        with patch.object(sqlite3, "connect") as connect, \
                self.assertRaisesRegex(ValueError, "history_deadline_exhausted"):
            gate.validate_live_preflight_task(self.task, self.root, deadline_monotonic=0)
        connect.assert_not_called()

    def test_deadline_expires_inside_shared_probe_query(self):
        self.populate(3)
        clock = [100.0]
        actual = gate.parse
        def parsed(raw):
            result = actual(raw)
            clock[0] = 102.0
            return result
        with patch.object(time, "monotonic", lambda: clock[0]), patch.object(gate, "parse", parsed), \
                self.assertRaisesRegex(ValueError, "history_deadline_exhausted"):
            self.reader(self.program, self.root, deadline_monotonic=101.0)

    def test_probe_and_parent_share_snapshot_no_cross_call_cache(self):
        self.populate(3)
        actual = gate.validate_live_preflight_task
        fired = []
        def wrapped(task, root, **kwargs):
            if not fired:
                changed = dict(self.original, status="running")
                self.con.execute("UPDATE outbox SET payload_json=? WHERE commit_seq=1", (json.dumps(changed),))
                self.con.commit()
                fired.append(True)
            return actual(task, root, **kwargs)
        with patch.object(gate, "validate_live_preflight_task", wrapped):
            tasks, _ = self.reader(self.program, self.root)
        self.assertEqual(tasks[0]["status"], self.original["status"])
        with self.assertRaisesRegex(ValueError, "original_not_terminal"):
            self.reader(self.program, self.root)
        PROOF.append({"case": self.id(), "concurrent_wal_change": True,
                      "same_read_snapshot": True, "next_call_sees_new_history": True})

    def test_invalid_marker_still_rejected_before_exclusion(self):
        self.task["params"]["paired_live_preflight"]["economic_execution_forbidden"] = False
        self.populate(3)
        with self.assertRaisesRegex(ValueError, "execution_forbidden"):
            self.reader(self.program, self.root)

    def test_other_functions_and_original_claimgate_unchanged(self):
        for name, changed in (("paired_research_contract.py", {"validate_live_preflight_task", "deadline_check"}),
                              ("research_program_controller.py", {"canonical_program_rows"})):
            before = ast.parse((HERE.parent / "candidate/10_scripts" / name).read_bytes())
            after = ast.parse((HERE / "10_scripts" / name).read_bytes())
            def rest(tree):
                return [ast.dump(n, include_attributes=False) for n in tree.body
                        if not isinstance(n, ast.FunctionDef) or n.name not in changed]
            self.assertEqual(rest(before), rest(after), name)


def identity(path):
    raw = path.read_bytes()
    return {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


if __name__ == "__main__":
    start = datetime.now(timezone.utc)
    parents = [HERE.parent / "candidate/10_scripts" / name for name in
               ("paired_research_contract.py", "research_program_controller.py")]
    sources = [HERE / "10_scripts" / p.name for p in parents] + [Path(__file__).resolve()]
    before, source_before = [identity(p) for p in parents], [identity(p) for p in sources]
    loader = unittest.TestLoader()
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(HistoryBounds),
                               loader.loadTestsFromTestCase(base.PreflightTests),
                               loader.loadTestsFromTestCase(base.WireTests)])
    stream = io.StringIO()
    with tempfile.TemporaryDirectory(prefix="isolated-", dir=HERE) as scratch:
        previous, tempfile.tempdir = tempfile.tempdir, scratch
        try:
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        finally:
            tempfile.tempdir = previous
    after, source_after = [identity(p) for p in parents], [identity(p) for p in sources]
    receipt = {"at": start.isoformat(), "success": result.wasSuccessful(), "run": result.testsRun,
               "failures": len(result.failures), "errors": len(result.errors), "raw_output": stream.getvalue(),
               "proof": PROOF, "parent_r1": before, "parent_unchanged": before == after,
               "tested_sources": source_after, "sources_stable": source_before == source_after,
               "cache": "NONE; one read-only transaction per call", "hub_writes": False,
               "independent_acceptance": False, "economic_attempts": 0}
    out = HERE / ("receipt-" + start.strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    with out.open("x") as handle:
        json.dump(receipt, handle, indent=2)
    print(stream.getvalue())
    print(json.dumps(identity(out)))
    raise SystemExit(0 if result.wasSuccessful() and before == after and source_before == source_after else 1)
