"""Rerun independent R1 boundaries with the repaired pin; preserve R1 originals."""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD_PIN = "b7cd1fabdc23726f609fb8a08ff4d2ba04b875ce286176015a5aed35fa36aec7"
NEW_PIN = "5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b"
SOURCE = HERE / "independent_observed_history_test.py"
R1 = HERE / "independent-receipt-r1.json"
original_hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (SOURCE, R1)}
assert original_hashes[str(SOURCE)] == "7972dee217fdfe7e8aba73cfd3daef83dba0f5632a9cccdabe07a075c0b224b1"
assert original_hashes[str(R1)] == "246093fdf557bc92504c6fc08daf664eba34eab8e184d3c5743511cc25843ee3"
tree = ast.parse(SOURCE.read_bytes())
changed = 0
for node in ast.walk(tree):
    if isinstance(node, ast.Constant) and node.value == OLD_PIN:
        node.value = NEW_PIN
        changed += 1
assert changed == 1
T = types.ModuleType("independent_history_r2_base")
T.__file__ = str(SOURCE)
exec(compile(tree, str(SOURCE), "exec"), T.__dict__)
OBSERVATIONS = []


def export_guard(self):
    self.program["program_id"] = "carry-cashflow-development-20260909-v6"
    self.sync_program()
    for task in self.tasks:
        task["task_id"] = "root-ascent-20260909-carry-001-r1-compat1"
        task["params"]["research_program_id"] = self.program["program_id"]
        task["params"]["research_program_sha256"] = T.C.digest(self.program)
    valid = copy.deepcopy(self.tasks)
    for emitted, matched in ((0, True), (1, False)):
        cash = {"valid": True, "complete": True, "status": "VALID", "count": {"emitted": emitted}}
        ref = {"native_execution_settings": {"starting_balance_matches_requested": matched},
               "fixture_validated_export": True}
        for field, value, error in (
                ("research_program_sha256", "wrong", "program_mutation_after_execution"),
                ("research_program_trial_id", "unregistered", "unregistered_program_trial")):
            with self.subTest(emitted=emitted, matched=matched, field=field):
                self.tasks = copy.deepcopy(valid)
                for task in self.tasks:
                    task["params"][field] = value
                self.rows(False)
                with patch.object(T.EXPORT, "recovered_outcome", return_value=(cash, ref)) as recovery:
                    with self.assertRaisesRegex(ValueError, error):
                        self.evidence()
                    recovery.assert_not_called()
                OBSERVATIONS.append({"case": "guard_before_export", "emitted": emitted,
                                     "matched": matched, "field": field, "rejected": error})
        self.tasks = copy.deepcopy(valid)
        self.rows(False)
        with patch.object(T.EXPORT, "recovered_outcome", return_value=(cash, ref)):
            self.assertEqual(self.evidence(), {"trial1": ref})
            state, evidence = T.C.program_runtime(self.program, self.root)
            self.assertEqual(state["status"], "WAIT_ZERO_SIGNAL_REVIEW" if emitted == 0 else "WAIT_EXECUTION_SPEC_REVIEW")
            self.assertFalse(state["preregistered_result_eligible"])
            self.assertEqual(evidence, {"trial1": ref})


def predecessor_guard(self):
    with self.assertRaisesRegex(ValueError, "historical_program_bound"):
        T.S.observed_execution_keys(self.root, {"programs": self.registry["programs"] * 65})
    self.program["engineering_predecessors"] = [{"task_id": "absent", "trial_id": "trial1",
        "reason": "pre_execution_transport_repair", "evidence_sha256": "missing"}]
    self.sync_program()
    for task in self.tasks:
        task["params"]["research_program_sha256"] = T.C.digest(self.program)
    self.rows()
    with self.assertRaisesRegex(ValueError, "engineering_predecessor_custody_unproven"):
        self.evidence()


T.HistoryTests.test_09_program_bound_and_unproven_predecessor_remain_rejected = predecessor_guard
T.HistoryTests.test_10_export_early_return_must_not_skip_program_binding = export_guard
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(T.HistoryTests))
T.pincheck()
assert original_hashes == {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (SOURCE, R1)}
report = {
    "scope": "local repaired candidate boundary retest, not Hub/native acceptance",
    "pins": {str(p): h for p, h in T.PINS.items()}, "preserved_r1": original_hashes,
    "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
    "raw_unittest_output": stream.getvalue(), "observations": OBSERVATIONS,
    "test_change": "candidate pin; stronger test_10 checks rejection before helper and valid WAIT; test_09 binds modified fixture program SHA so it isolates missing predecessor custody",
    "prior_r2": "independent-receipt-r2.json retained: test_09 rejected earlier at program SHA due its stale fixture binding, not a fail-open regression",
    "real": ["candidate bodies", "readonly canonical SQL", "file/hash/inode guards"],
    "doubles": ["cashflow classifier", "recovery outcomes", "paired helper", "review result"],
    "Hub": False, "candidate_edited": False,
}
with (HERE / "independent-receipt-r2b.json").open("x") as output:
    json.dump(report, output, indent=2)
print(stream.getvalue(), end="")
print(json.dumps({k: v for k, v in report.items() if k not in ("raw_unittest_output", "pins")}))
raise SystemExit(0 if result.wasSuccessful() else 1)
