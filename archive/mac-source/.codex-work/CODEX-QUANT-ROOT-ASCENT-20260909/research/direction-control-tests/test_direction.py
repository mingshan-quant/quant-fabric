"""Bounded AST-pinned pure derive tests. Never import/call the production main."""
import ast
import copy
import hashlib
import io
import json
import unittest
import warnings
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
ROOT = RESEARCH.parent
SOURCE = RESEARCH / "freeze_direction_control.py"
SOURCE_SHA = "c64dee648bee2c61a800908e4c44aaa627cd472d7c188eee73461656a4450fa9"
EVIDENCE_SHA = "49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733"
RECEIPT_SHA = "70d46a23cf76e615722fb5cc780648b9b06cec94369749e94c188371c076cda1"
PROGRAM = ROOT / (
    "storage/initial-balance-audit/prospective-program/builder-v1/activation/"
    "followup-v4/inputs/11_packages/research_programs/carry-cashflow-development-20260909-v7"
)
STAMP = "2026-09-09T17:00:00+00:00"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, expected):
    raw = path.read_bytes()
    if sha(raw) != expected:
        raise ValueError("input_pin_changed:" + path.name)
    return raw


def ast_diff(a, b, path=""):
    if isinstance(a, ast.AST) and isinstance(b, ast.AST) and type(a) is type(b):
        return sum((ast_diff(getattr(a, key), getattr(b, key), path + "." + key)
                    for key in a._fields), [])
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return sum((ast_diff(x, y, path + "[" + str(i) + "]")
                    for i, (x, y) in enumerate(zip(a, b))), [])
    return [] if a == b else [(path, a, b)]


def load_pure():
    tree = ast.parse(pinned(SOURCE, SOURCE_SHA))
    assignments = [node for node in tree.body if isinstance(node, ast.Assign)]
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in {"sha", "derive"}]
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    member_reader = next(node for node in main.body if isinstance(node, ast.FunctionDef) and node.name == "data_members")
    identity_guard = next(node for node in main.body if isinstance(node, ast.Assert)
                          and isinstance(node.msg, ast.Constant)
                          and node.msg.value == "raw_input_revision_changed_control_not_comparable")
    namespace = {"Path": Path, "copy": copy, "hashlib": hashlib, "zipfile": zipfile}
    # Only constants, pure derive and the bounded ZIP reader are compiled.
    module = ast.Module(body=assignments + functions + [member_reader], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(SOURCE), "exec"), namespace)
    return namespace, tree, identity_guard


def strategy_class(source):
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    namespace = {"pd": pd, "IStrategy": type("IStrategy", (), {})}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "<strategy-component-only>", "exec"), namespace)
    return namespace[cls.name]


class DirectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api, cls.tree, cls.identity_guard = load_pure()
        cls.program = json.loads(pinned(PROGRAM / "program.json", cls.api["OLD_HASH"]))
        trial = cls.program["trials"][0]
        cls.task = json.loads(pinned(PROGRAM / "baseline.task.json", trial["task_payload_sha256"]))
        cls.contract = json.loads(pinned(PROGRAM / "carry-cashflow-development-20260909-v7-baseline.contract.json",
                                        trial["strategy_contract_sha256"]))
        cls.code = pinned(PROGRAM / "QFCarryDevelopmentBaseline.py", cls.task["params"]["strategy_file_sha256"]).decode()
        cls.evidence = json.loads(pinned(RESEARCH / "v7-economic-recompute/EVIDENCE.json", EVIDENCE_SHA))
        cls.receipt = json.loads(pinned(RESEARCH / "v7-economic-recompute/TEST_RECEIPT.json", RECEIPT_SHA))
        cls.derived = cls.api["derive"](cls.program, cls.task, cls.contract, cls.code, STAMP)

    def test_v7_prerequisite_and_result_pins(self):
        self.assertTrue(self.receipt["passed"])
        self.assertEqual(self.receipt["tests"], 14)
        self.assertFalse(self.evidence["formal_hermes_acceptance"])
        self.assertEqual(self.evidence["inputs"]["summary"]["sha256"], self.api["RESULT_HASH"])
        pinned(RESEARCH / "v7-result.json", self.api["RESULT_HASH"])
        pinned(RESEARCH / "v7-native.zip", self.evidence["inputs"]["capsule"]["sha256"])

    def test_pure_deterministic_and_no_argument_mutation(self):
        before = copy.deepcopy((self.program, self.task, self.contract, self.code))
        again = self.api["derive"](*before, STAMP)
        self.assertEqual(again, self.derived)
        self.assertEqual(before, (self.program, self.task, self.contract, self.code))
        altered = copy.deepcopy(again)
        altered[1]["params"]["cost_model"]["fee_per_side"] = 42
        self.assertEqual(self.task["params"]["cost_model"]["fee_per_side"], 0.0005)

    def test_exact_three_strategy_ast_changes(self):
        changes = ast_diff(ast.parse(self.code), ast.parse(self.derived[3]))
        self.assertEqual(len(changes), 3)
        self.assertCountEqual([(old, new) for _, old, new in changes], [
            ("QFCarryDevelopmentBaseline", "QFCarryDevelopmentDirectionControl"),
            ("enter_short", "enter_long"),
            ("unconditional_weekly_short_control", "unconditional_weekly_long_control")])

    def test_actual_entry_method_only_side_changes(self):
        old, new = strategy_class(self.code)(), strategy_class(self.derived[3])()
        for funding in [float("nan"), -0.1, 0.1]:
            frame = pd.DataFrame({"date": pd.date_range("2026-04-06", periods=336, freq="h", tz="UTC"),
                                  "volume": 1, "carry_rate": funding, "enter_short": 0, "enter_long": 0})
            frame.loc[9, "volume"] = 0
            old_frame = old.populate_entry_trend(frame.copy(), {})
            new_frame = new.populate_entry_trend(frame.copy(), {})
            pd.testing.assert_series_equal(old_frame["enter_short"], new_frame["enter_long"], check_names=False)
            self.assertEqual(int(new_frame["enter_long"].sum()), 1)
            self.assertEqual(int(new_frame["enter_short"].sum()), 0)
            self.assertEqual(new_frame.loc[new_frame.enter_long == 1, "enter_tag"].tolist(),
                             ["unconditional_weekly_long_control"])
        self.assertEqual(old.MODE, new.MODE)
        self.assertEqual(old.HOLD_HOURS, new.HOLD_HOURS)
        self.assertEqual(old.stoploss, new.stoploss)

    def test_task_economic_and_authority_settings_preserved(self):
        old, new = self.task["params"], self.derived[1]["params"]
        allowed = {"candidate_id", "strategy", "strategy_class", "strategy_file_name", "strategy_file_content",
                   "strategy_file_sha256", "strategy_artifact_sha256", "strategy_artifact_id", "knowledge_cutoff",
                   "parameter_set", "outcome_exposure", "cashflow_evidence_contract"}
        self.assertEqual({k: v for k, v in old.items() if k not in allowed},
                         {k: v for k, v in new.items() if k not in allowed})
        old_cf, new_cf = copy.deepcopy(old["cashflow_evidence_contract"]), copy.deepcopy(new["cashflow_evidence_contract"])
        new_cf["preregistered_stress"]["registration_id"] = old_cf["preregistered_stress"]["registration_id"]
        self.assertEqual(old_cf, new_cf)
        self.assertEqual(new["initial_balance"], 1000)
        self.assertEqual(new["parameter_set"], {"mode": "direction_control_long", "holding_hours": 168})
        self.assertEqual({k: v for k, v in self.task.items() if k != "task_id" and k != "params"},
                         {k: v for k, v in self.derived[1].items() if k != "task_id" and k != "params"})

    def test_contract_cost_window_and_exposure_preserved(self):
        new = self.derived[2]
        for field in ("cost_model", "time_semantics", "data_requirements", "independent_mechanism_increment",
                      "sample_class", "research_only", "live_forbidden", "deploy_forbidden", "dry_run_forbidden"):
            self.assertEqual(new[field], self.contract[field])
        self.assertTrue(new["direction_control"]["outcome_exposed_before_design"])
        self.assertFalse(new["direction_control"]["paired_round_trip_times_guaranteed"])
        self.assertTrue(new["direction_control"]["stoploss_can_produce_different_execution_times"])
        self.assertEqual(sha(self.derived[3].encode()), new["artifact_sha256"])
        self.assertEqual(new["artifact_sha256"], self.derived[1]["params"]["strategy_file_sha256"])

    def test_one_control_no_future_parameter_search_or_refund(self):
        program = self.derived[0]
        self.assertEqual(len(program["trials"]), 1)
        self.assertEqual(program["budget"], self.program["budget"])
        self.assertEqual(program["budget"]["max_executions"], 1)
        trial = program["trials"][0]
        self.assertNotIn("when", trial)
        self.assertEqual(trial["depends_on"], [])
        self.assertFalse(trial["independent_mechanism_increment"])
        self.assertEqual(program["continuation_lineage"]["old_attempts_charged"], 4)
        self.assertEqual(program["continuation_lineage"]["future_slots_unallocated"], 1)
        self.assertEqual(program["continuation_lineage"]["this_revision_allocation"], 1)
        self.assertEqual(program["continuation_lineage"]["lineage_max_attempts"], 6)
        self.assertTrue(program["no_automatic_promotion"])
        self.assertEqual(program["owner_contract"], self.api["MISSION"])
        derive = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "derive")
        self.assertFalse(any(isinstance(n, (ast.For, ast.While, ast.ListComp, ast.Import, ast.ImportFrom))
                             for n in ast.walk(derive)))

    def test_invalid_pure_inputs_rejected(self):
        for mutation in ("program", "trials", "task", "source"):
            p, t, c, s = copy.deepcopy((self.program, self.task, self.contract, self.code))
            if mutation == "program": p["program_id"] = "another-root"
            elif mutation == "trials": p["trials"].append(copy.deepcopy(p["trials"][0]))
            elif mutation == "task": t["task_id"] = "other"
            else: s += "\n# changed\n"
            with self.subTest(mutation=mutation), self.assertRaises(AssertionError):
                self.api["derive"](p, t, c, s, STAMP)

    def test_actual_raw_reader_matches_approved_v7_bytes(self):
        fixture = self.evidence["inputs"]["input_container"]
        raw = pinned(Path(fixture["path"]), fixture["sha256"])
        actual = self.api["data_members"](io.BytesIO(raw))
        expected = {item["member"]: item["sha256"] for item in self.evidence["input_material"]["members"]}
        self.assertEqual(actual, expected)
        self.assertEqual(self.task["params"]["research_input_artifact"],
                         self.derived[1]["params"]["research_input_artifact"])

    def test_raw_identity_guard_denies_one_changed_byte(self):
        fixture = self.evidence["inputs"]["input_container"]
        raw = pinned(Path(fixture["path"]), fixture["sha256"])
        source = self.api["data_members"](io.BytesIO(raw))
        changed = dict(source)
        first = sorted(changed)[0]
        changed[first] = sha(b"changed-byte")
        namespace = {"old_bundle": "old", "new_bundle": "new",
                     "data_members": lambda label: source if label == "old" else changed}
        guard = compile(ast.fix_missing_locations(ast.Module(body=[self.identity_guard], type_ignores=[])),
                        "<actual-main-raw-identity-assert-only>", "exec")
        with self.assertRaisesRegex(AssertionError, "raw_input_revision_changed"):
            exec(guard, namespace)
        namespace["data_members"] = lambda _: source
        exec(guard, namespace)

    def test_raw_reader_duplicate_or_missing_members_denied(self):
        for names in [["data/a", "data/b"], ["data/a", "data/b", "data/c", "data/a"]]:
            buffer = io.BytesIO()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(buffer, "w") as z:
                    for name in names: z.writestr(name, b"1")
            with self.subTest(names=names), self.assertRaises(AssertionError):
                self.api["data_members"](io.BytesIO(buffer.getvalue()))

    def test_parent_and_main_files_still_unchanged(self):
        pinned(SOURCE, SOURCE_SHA)
        pinned(PROGRAM / "program.json", self.api["OLD_HASH"])
        pinned(PROGRAM / "baseline.task.json", self.program["trials"][0]["task_payload_sha256"])
        pinned(RESEARCH / "v7-economic-recompute/EVIDENCE.json", EVIDENCE_SHA)


if __name__ == "__main__":
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(DirectionTests))
    receipt = {"observed_at_utc": datetime.now(timezone.utc).isoformat(),
               "scope": "AST-pinned pure derive and raw-input reader/guard only; main/publication/admission not run",
               "main_source_sha256": SOURCE_SHA, "test_source_sha256": sha(Path(__file__).read_bytes()),
               "v7_evidence_sha256": EVIDENCE_SHA, "v7_test_receipt_sha256": RECEIPT_SHA,
               "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
               "passed": result.wasSuccessful(), "production_mutation": False, "main_file_modified": False,
               "native_backtest_run": False, "new_program_registered": False,
               "derived_source_sha256": sha(DirectionTests.derived[3].encode()) if hasattr(DirectionTests, "derived") else None,
               "output": log.getvalue()}
    print(json.dumps(receipt, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
