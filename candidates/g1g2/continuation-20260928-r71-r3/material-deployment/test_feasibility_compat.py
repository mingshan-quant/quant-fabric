#!/usr/bin/env python3
"""Pure compatibility tests of the two exact retained feasibility sources.

Run through test_material_deployment.py for OS isolation and durable receipt.
No source editing, model call, observer execution or production access.
"""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import types
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
B = HERE.parents[1]
OLD = B.parent / "economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure/build-r9/candidate/research_proposal_feasibility.py"
NEW = HERE.parent / "hub-readback/research_proposal_feasibility.py"
OLD_SHA = "56610023918b357d1560159cafdc07f24ec5975d11e9e704412e47582fd08143"
NEW_SHA = "615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f"
SOURCES = {}


def raw(path, expected):
    value = path.read_bytes()
    if hashlib.sha256(value).hexdigest() != expected:
        raise AssertionError("source_hash_mismatch:" + str(path))
    SOURCES[str(path)] = expected
    return value


def load(name, path, expected):
    module = types.ModuleType(name)
    exec(compile(raw(path, expected), str(path), "exec"), module.__dict__)
    return module


old = load("old_feasibility", OLD, OLD_SHA)
new = load("fresh_feasibility", NEW, NEW_SHA)
dsl = load("pinned_dsl", B / "fresh-dependencies/10_scripts/deterministic_hypothesis_dsl.py",
           "197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495")
SUPPLY_PINS = {
    "fresh-source": "df1b1f6c2377e20f5d0859328427db5f79dc819333fa54d1c3da4287fc5e4363",
    "research/candidate": "522b9a085185a9254457e2ddd7a63c32eb5734967217e44fc3198fc955bfb5d2",
}
CALL_SITES = []


def impossible_proof(module):
    contract = dsl.validate_execution_contract(dict(
        schema_version="deterministic_hypothesis_dsl_v2", research_only=True,
        live_forbidden=True, deploy_forbidden=True, dry_run_forbidden=True,
        timeframe="1h", startup_candle_count=240, can_short=False,
        runtime_inputs=dict(informative_pairs=[], informative_columns=[], sidecar_fields=[],
            data_quality=dict(schema_version="feature_sidecar_data_quality_v2",
                missing_value_policy="propagate_missing_no_fill", sidecar_payload_schema="quant_fabric_feature_sidecar_v2")),
        features=[dict(name="absolute_close", source=dict(kind="candle", column="close", lag_buckets=1),
                       transforms=[dict(op="abs")])],
        signals=dict(enter_long=dict(op="lt", feature="absolute_close", value=0), enter_short=None,
                     exit_long=dict(op="gt", feature="absolute_close", value=0), exit_short=None),
        risk=dict(stoploss=-0.05, minimal_roi={"0": 0.05})))
    try:
        module.reject_provably_impossible_entries(contract)
    except module.ImpossibleEntries as exc:
        return exc
    raise AssertionError("validated abs < 0 was not rejected")


class Compatibility(unittest.TestCase):
    def test_01_exact_delta_is_one_function(self):
        def without_function(path):
            return [ast.dump(node, include_attributes=False) for node in ast.parse(path.read_bytes()).body
                    if not isinstance(node, ast.FunctionDef) or node.name != "normalization_failure_record"]
        self.assertEqual(without_function(OLD), without_function(NEW))
        self.assertEqual(NEW.stat().st_size, 8292)

    def test_02_old_no_detail_calls_identical(self):
        for exc in (ValueError("ordinary"), TypeError("x" * 700), KeyError("missing")):
            self.assertEqual(old.normalization_failure_record(exc), new.normalization_failure_record(exc))
            self.assertNotIn("rejection_detail", new.normalization_failure_record(exc))

    def test_03_keyword_detail_preserves_values_and_input(self):
        detail = {"followup_keys": ["execution_contract"], "startup_candle_count": 240, 17: {"nested": True}}
        before = copy.deepcopy(detail)
        value = new.normalization_failure_record(ValueError("error"), detail=detail)
        self.assertEqual(value["rejection_detail"], {"followup_keys": ["execution_contract"],
                         "startup_candle_count": 240, "17": {"nested": True}})
        self.assertEqual(detail, before)
        with self.assertRaises(TypeError):
            new.normalization_failure_record(ValueError("error"), detail)

    def test_04_reason_500_and_detail_first_12(self):
        detail = {str(i): "value-" + str(i) for i in range(20)}
        value = new.normalization_failure_record(ValueError("r" * 701), detail=detail)
        self.assertEqual(value["reason"], "r" * 500)
        self.assertEqual(list(value["rejection_detail"]), [str(i) for i in range(12)])
        self.assertEqual(len(detail), 20)

    def test_05_empty_and_non_dict_detail_ignored(self):
        exc = ValueError("ordinary")
        for detail in (None, {}, [], ["x"], "text", 0, 1, False, ("x",)):
            with self.subTest(detail=repr(detail)):
                self.assertEqual(new.normalization_failure_record(exc, detail=detail), old.normalization_failure_record(exc))

    def test_06_real_impossibility_proof_old_new_equal(self):
        old_exc, new_exc = impossible_proof(old), impossible_proof(new)
        self.assertEqual(old.normalization_failure_record(old_exc), new.normalization_failure_record(new_exc))
        value = new.normalization_failure_record(new_exc, detail={"diagnostic": "retained"})
        self.assertEqual(value["proposal_feasibility"], new_exc.proof)
        self.assertTrue(value["proposal_feasibility"]["reject"])
        self.assertEqual(value["rejection_detail"], {"diagnostic": "retained"})

    def test_07_proof_deepcopy_and_long_reason(self):
        exc = impossible_proof(new)
        exc.proof["extra_nested_fixture"] = {"values": ["p" * 1000]}
        expected = copy.deepcopy(exc.proof)
        value = new.normalization_failure_record(exc, detail={"x": 1})
        self.assertLessEqual(len(value["reason"]), 500)
        self.assertEqual(value["proposal_feasibility"], expected)
        exc.proof["extra_nested_fixture"]["values"].append("mutated after capture")
        self.assertEqual(value["proposal_feasibility"], expected)

    def test_08_non_dict_never_drops_impossibility_proof(self):
        exc = impossible_proof(new)
        for detail in (None, [], "text", 1, False):
            value = new.normalization_failure_record(exc, detail=detail)
            self.assertEqual(value["proposal_feasibility"], exc.proof)
            self.assertNotIn("rejection_detail", value)

    def test_09_actual_baseline_and_candidate_error_calls(self):
        for location, expected in SUPPLY_PINS.items():
            path = B / location / ("10_scripts/research_development_supply.py" if location == "fresh-source"
                                   else "research_development_supply.py")
            tree = ast.parse(raw(path, expected))
            calls = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Name) and node.func.id == "normalization_failure_record"),
                           key=lambda node: node.lineno)
            self.assertEqual(len(calls), 2)
            self.assertEqual([bool(node.keywords) for node in calls], [False, True])
            for node in calls:
                compiled = compile(ast.Expression(body=node), str(path), "eval")
                exc = impossible_proof(new)
                detail = {"followup_keys": ["execution_contract"], "startup_allowed_range": "24..240"}
                result = eval(compiled, dict(normalization_failure_record=new.normalization_failure_record,
                                           exc=exc, _detail=detail))
                self.assertEqual(result["proposal_feasibility"], exc.proof)
                if node.keywords:
                    self.assertEqual(result["rejection_detail"], detail)
                    with self.assertRaises(TypeError):
                        eval(compiled, dict(normalization_failure_record=old.normalization_failure_record,
                                            exc=impossible_proof(old), _detail=detail))
                CALL_SITES.append(dict(source=str(path), line=node.lineno, detail_keyword=bool(node.keywords),
                                       fresh_helper="PASS", old_helper="TypeError" if node.keywords else "legacy signature"))


if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Compatibility))
    for path, expected in SOURCES.items():
        raw(Path(path), expected)
    print(json.dumps(dict(tests=result.testsRun, errors=len(result.errors), failures=len(result.failures),
        test_output=stream.getvalue(), old_pin=OLD_SHA, new_pin=NEW_SHA, source_identities=SOURCES,
        supply_call_sites=CALL_SITES, scope="LOCAL_SOURCE_COMPATIBILITY_NOT_HUB_OR_ACCEPTANCE"), indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
