"""Offline shape and actual73 quality tests; all economic evaluators forbidden."""
import ast
import copy
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
N = HUB.parent
RELEASE = N / "publication114/worker-v114"
sys.path[:0] = [str(HUB), str(HUB / "dependencies"), str(N / "source/10_scripts"),
               str(N / "paired"), str(RELEASE)]
import paired_research_contract as gate
import qf_paired_calibration as core

BASE_SHA = "7b0c935bc3e84ddf292c0fa3047555bc6bdd5f9ec0839d88e9fcebeef8853a54"
CORE_SHA = "0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05"
SEMANTIC_SHA = "620b42b9e73a15f4e20c6219da2e7c3e59b9a58c3e3e87b55a58b8adc1c7cbab"
PROPOSAL_MANIFEST_SHA = "e4de3147d6f4e4dd5cf7c757e74ee619762823486fe6b39dce278ddb5b2c924d"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


c = module("compat_program", HERE / "research_program_controller.py")
old = module("preimage_program", HERE / "preimage/research_program_controller.py")
proposal = json.loads((HUB / "proposal/proposal.json").read_bytes())
pins = json.loads((N / "paired/prepared/task-bound-pins.json").read_bytes())
bundle_path = N / "paired/prepared" / ("qf_research_artifact_" + pins["bundle_sha256"] + ".json")
bundle_raw = bundle_path.read_bytes()
bundle = json.loads(bundle_raw)
spec = json.loads(bundle["spec"]["content"])
NOW = datetime(2026, 9, 13, tzinfo=timezone.utc)


def shape_fixture():
    # Required shape fields are inert test labels, not registered authority.
    return {"schema_version": c.SCHEMA, "program_id": "NOT_REGISTERED_SHAPE_FIXTURE",
            "owner_contract": "NO_OWNER_GRANT_SCHEMA_PROBE_ONLY", "enabled": False,
            "expires_at": "2026-09-14T00:00:00Z", "research_only": True,
            "no_real_funds": True, "no_automatic_promotion": True,
            "sample_class": gate.SAMPLE, "execution_task_type": gate.TASK_TYPE,
            "budget": {"max_executions": 1, "max_task_seconds": 1800},
            "owner_allocation": None, "paired_governance": {"allocation": None, "reopen": None},
            "cost_model": copy.deepcopy(proposal["cost_model_for_existing_program"]),
            "review_consumer": "OFFLINE_TEST_NOT_A_RUNTIME_CONSUMER",
            "trials": [{"trial_id": "shape-only", "experiment_kind": "EVALUATOR_CALIBRATION",
                "research_identity": copy.deepcopy(spec["semantic_identity"]),
                "parent_lineage": proposal["parent_lineage"],
                "fresh_reason": proposal["fresh_reason_candidate"],
                "independent_mechanism_increment": False,
                "task_payload_path": "inert-task.json", "task_payload_sha256": None}]}


class ProgramCompatibilityTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.forbidden = [stack.enter_context(patch.object(core, name, side_effect=AssertionError(
            "economic_computation_forbidden_in_actual73_quality_tests")))
            for name in ("calculate", "_leg", "verify_report")]
        stack.enter_context(patch("subprocess.Popen", side_effect=AssertionError("no_worker_or_engine_spawn")))
        stack.enter_context(patch("socket.create_connection", side_effect=AssertionError("no_network")))
        self.p = shape_fixture()
        self.t = copy.deepcopy(proposal["task_template_not_admissible"])

    def tearDown(self):
        for forbidden in self.forbidden:
            forbidden.assert_not_called()

    def quality(self, raw=bundle_raw, expected=None):
        return core.validate_bundle(raw, expected or pins, deadline_monotonic=time.monotonic() + 30)

    def variant(self, changed):
        raw = encode(changed)
        expected = dict(pins, bundle_sha256=sha(raw))
        return raw, expected

    def build(self):
        with tempfile.TemporaryDirectory(prefix="paired-shape-no-grant-") as temp:
            root = Path(temp)
            raw = encode(self.t)
            (root / "inert-task.json").write_bytes(raw)
            trial = self.p["trials"][0]
            trial["task_payload_sha256"] = sha(raw)
            selection = {"trial": trial, "research_semantic_sha256": c.digest(trial["research_identity"])}
            return c.build_task(self.p, selection, root)

    def test_source_preimage_core_and_proposal_pins(self):
        self.assertEqual(sha((HUB / "research_program_controller.py").read_bytes()), BASE_SHA)
        self.assertEqual(sha((HERE / "preimage/research_program_controller.py").read_bytes()), BASE_SHA)
        self.assertEqual(sha(Path(core.__file__).read_bytes()), CORE_SHA)
        self.assertEqual(sha((RELEASE / "qf_paired_calibration.py").read_bytes()), CORE_SHA)
        self.assertEqual(sha((HUB / "proposal/manifest.json").read_bytes()), PROPOSAL_MANIFEST_SHA)

    def test_actual73_quality_and_semantic_identity_unchanged(self):
        self.assertEqual(sha(bundle_raw), pins["bundle_sha256"])
        before = encode(self.p)
        self.assertNotIn("cost_model", self.p["trials"][0]["research_identity"])
        self.assertIs(c.validate_program(self.p, NOW), self.p)
        self.assertEqual(encode(self.p), before)
        self.assertEqual(c.digest(self.p["trials"][0]["research_identity"]), SEMANTIC_SHA)
        self.assertEqual(SEMANTIC_SHA, pins["semantic_sha256"])
        quality = self.quality()
        self.assertEqual(quality["events"], 73)
        self.assertTrue(quality["no_economic_results_computed"])
        self.assertEqual(quality["pins"], pins)
        self.assertEqual(bundle["execution"]["funding_boundary"], "(entry_ms,exit_ms]")

    def test_original_validator_reproduces_actual_shape_defect(self):
        with self.assertRaisesRegex(ValueError, "semantic_identity_incomplete"):
            old.validate_program(self.p, NOW)

    def test_fix_is_only_validate_program(self):
        def functions(path):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(path.read_bytes()).body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        original = functions(HERE / "preimage/research_program_controller.py")
        successor = functions(HERE / "research_program_controller.py")
        self.assertEqual(set(original), set(successor))
        self.assertEqual([k for k in original if original[k] != successor[k]], ["validate_program"])

    def test_legacy_required_cost_identity_unchanged(self):
        for task_type in (None, "freqtrade_min_backtest", "research_paired_result_recovery", "unknown"):
            with self.subTest(task_type=task_type):
                self.p["execution_task_type"] = task_type
                for controller in (old, c):
                    with self.assertRaisesRegex(ValueError, "semantic_identity_incomplete"):
                        controller.validate_program(self.p, NOW)
        self.p["execution_task_type"] = "freqtrade_min_backtest"
        self.p["trials"][0]["research_identity"]["cost_model"] = "SYNTHETIC_LEGACY_IDENTITY_ONLY"
        self.p.pop("cost_model")
        self.assertEqual(old.validate_program(copy.deepcopy(self.p), NOW), c.validate_program(self.p, NOW))

    def test_missing_or_invalid_program_cost_model_fails(self):
        for value in (None, [], "cost-v1", {}, {"fee_per_side": 0.0005}, {"slippage_per_side": 0.0005}):
            with self.subTest(value=value):
                self.p["cost_model"] = value
                with self.assertRaisesRegex(ValueError, "paired_program_cost_model"):
                    c.validate_program(self.p, NOW)

    def test_nonfinite_negative_boolean_string_program_costs_fail(self):
        for key in ("fee_per_side", "slippage_per_side"):
            for value in (-0.0005, float("nan"), float("inf"), -float("inf"), True, False, "0.0005", None):
                with self.subTest(key=key, value=repr(value)):
                    self.p = shape_fixture()
                    self.p["cost_model"][key] = value
                    with self.assertRaisesRegex(ValueError, "paired_program_cost_model_invalid:" + key):
                        c.validate_program(self.p, NOW)

    def test_missing_other_semantic_fields_still_fails(self):
        for key in ("mechanism", "information_source", "intervention", "window"):
            with self.subTest(key=key):
                self.p = shape_fixture()
                self.p["trials"][0]["research_identity"].pop(key)
                with self.assertRaisesRegex(ValueError, "semantic_identity_incomplete"):
                    c.validate_program(self.p, NOW)

    def test_task_program_cost_mismatch_fails_before_authority(self):
        for pkey, tkey, error in (("fee_per_side", "fee", "fee_contract_mismatch"),
                                 ("slippage_per_side", "slippage_assumption", "slippage_contract_mismatch")):
            for location in ("program", "task", "missing_task"):
                with self.subTest(key=tkey, location=location):
                    self.p = shape_fixture()
                    self.t = copy.deepcopy(proposal["task_template_not_admissible"])
                    if location == "program":
                        self.p["cost_model"][pkey] = 0.0006
                    elif location == "task":
                        self.t["params"][tkey] = 0.0006
                    else:
                        self.t["params"].pop(tkey)
                    with patch.object(gate, "authorize", side_effect=AssertionError("cost_check_must_precede_authority")) as auth:
                        with self.assertRaisesRegex(ValueError, error):
                            self.build()
                        auth.assert_not_called()

    def test_shape_pass_never_grants_actual_proposal(self):
        c.validate_program(self.p, NOW)
        self.assertIsNone(self.p["owner_allocation"])
        self.assertEqual(self.p["paired_governance"], {"allocation": None, "reopen": None})
        self.assertIsNone(self.t["task_id"])
        self.assertIsNone(self.t["params"]["paired_input"]["url"])
        with self.assertRaises((ValueError, TypeError, KeyError)):
            self.build()

    def test_bundle_missing_cost_spec_fails(self):
        b = copy.deepcopy(bundle)
        b.pop("cost_spec")
        raw, expected = self.variant(b)
        with self.assertRaises(core.CashflowError):
            self.quality(raw, expected)

    def test_missing_or_wrong_expected_cost_pin_fails(self):
        for value in (None, "0" * 64, "not-a-hash"):
            expected = copy.deepcopy(pins)
            if value is None:
                expected.pop("cost_spec_sha256")
            else:
                expected["cost_spec_sha256"] = value
            with self.subTest(pin=value), self.assertRaises(core.CashflowError):
                self.quality(bundle_raw, expected)

    def test_changed_cost_content_cannot_self_repin(self):
        b = copy.deepcopy(bundle)
        cost = json.loads(b["cost_spec"]["content"])
        cost["native_cashflow_evidence_contract"]["fee_rate_per_leg"] = "0"
        b["cost_spec"]["content"] = encode(cost).decode()
        for update_declared_hash in (False, True):
            if update_declared_hash:
                b["cost_spec"]["sha256"] = sha(b["cost_spec"]["content"].encode())
            raw, expected = self.variant(b)
            with self.subTest(rehashed=update_declared_hash), self.assertRaises(core.CashflowError):
                self.quality(raw, expected)

    def test_execution_cost_changes_fail_even_with_rehashed_bundle(self):
        for key in ("fee_rate", "base_slippage", "stress_slippage"):
            for value in ("0", "0.0006", "NaN"):
                b = copy.deepcopy(bundle)
                b["execution"][key] = value
                raw, expected = self.variant(b)
                with self.subTest(key=key, value=value), self.assertRaises(core.CashflowError):
                    self.quality(raw, expected)

    def test_semantic_mutation_cannot_keep_original_pins(self):
        b = copy.deepcopy(bundle)
        changed_spec = json.loads(b["spec"]["content"])
        changed_spec["semantic_identity"]["cost_model"] = "MUTATION_NOT_A_CORRECTION"
        b["spec"]["content"] = encode(changed_spec).decode()
        b["spec"]["sha256"] = sha(b["spec"]["content"].encode())
        raw, expected = self.variant(b)
        with self.assertRaises(core.CashflowError):
            self.quality(raw, expected)

    def test_duplicate_and_restart_keep_same_semantic_identity(self):
        self.p["trials"].append(copy.deepcopy(self.p["trials"][0]))
        self.p["trials"][1]["trial_id"] = "renamed-copy"
        with self.assertRaisesRegex(ValueError, "duplicate_semantic_trial"):
            c.validate_program(self.p, NOW)
        self.p = shape_fixture()
        replay = json.loads(encode(self.p))
        self.assertEqual(c.validate_program(self.p, NOW), c.validate_program(replay, NOW))
        self.assertEqual(c.digest(replay["trials"][0]["research_identity"]), SEMANTIC_SHA)

    def test_quality_replay_is_deterministic(self):
        self.assertEqual(self.quality(), self.quality(bytes(bundle_raw), json.loads(encode(pins))))


if __name__ == "__main__":
    unittest.main(verbosity=2)
