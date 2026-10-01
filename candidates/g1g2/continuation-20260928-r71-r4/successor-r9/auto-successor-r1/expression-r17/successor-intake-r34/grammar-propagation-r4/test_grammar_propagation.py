"""Offline candidate tests. All scratch writes remain beside this file."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
EXPRESSION = HERE.parents[1]
sys.path[:0] = [str(HERE / "candidate/10_scripts"),
               str(EXPRESSION / "candidate/10_scripts"), str(EXPRESSION / "source/10_scripts")]
import research_proposal_interface as interface
import research_material_contract as material
import research_material_projection as projection
import research_development_material_reopen as reopen
import research_development_materializer as materializer
import research_supply_migration as migration
import research_supply_versions as versions
import research_proposal_rejection as rejection
import deterministic_hypothesis_dsl as dsl

RENDERER_SHA = "7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300"
INTERFACE_SHA = "1d4322759f7e762287e68dfd3df4e140ff1cce791b4cfaec9ac988dd21e33130"
REQUEST_SHA = "b62d76ebb243ed502ff43d1841d4a2129285218cc47c8a7cb6837aaa8c684b99"
PACKAGE = EXPRESSION / "successor-intake-r34/remaining-review-r3/economic-loop-c01-finite-governed-successor-11"
REQUEST_PATH = PACKAGE / "requests/001/request.json"
REQUEST_RAW = REQUEST_PATH.read_bytes()
REQUEST = json.loads(REQUEST_RAW)
POLICY = json.loads((PACKAGE / "policy.json").read_bytes())
TEMPLATE_PATH = EXPRESSION / "successor-intake-r34/template-current34.json"
TEMPLATE_RAW = TEMPLATE_PATH.read_bytes()
TEMPLATE = json.loads(TEMPLATE_RAW)
SCOPE = REQUEST["context"]["material_projection"]["feature_scope"]
PARAMS = {"pair": "BTC/USDT:USDT", "timerange": "20250111-20250115",
          "strategy_file_content": '@informative("1h", candle_type="mark", fmt="mark_{column}")\ndef x(): pass',
          "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]}
MANIFEST = {"requested_window": {"start_inclusive_ms": 1735689600000}}
INPUTS = (dsl, PARAMS, MANIFEST, POLICY["risk_limits"])


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


OLD_INTERFACE = load_module("baseline_interface", EXPRESSION / "candidate/10_scripts/research_proposal_interface.py")
OLD_MATERIAL = load_module("baseline_material", EXPRESSION / "candidate/10_scripts/research_material_contract.py")
OLD_MATERIAL.legacy = OLD_INTERFACE
OLD_DSL = load_module("historical_renderer", EXPRESSION / "source/10_scripts/deterministic_hypothesis_dsl.py")


def ratio_fixture(op="divide"):
    value = interface.fixture(SCOPE)
    value["schema_version"] = "deterministic_hypothesis_dsl_v3"
    transform = {"op": op, "feature": "mark_lag"}
    if op == "divide":
        transform["zero_denominator_policy"] = "propagate_missing_no_fill"
    value["features"] = [
        {"name": "mark_lag", "source": {"kind": "informative", "column": "mark_close", "lag_buckets": 1}, "transforms": []},
        {"name": "basis", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
         "transforms": [transform] + ([{"op": "subtract", "value": 1}] if op == "divide" else [])}]
    for key in ("enter_long", "exit_long"):
        value["signals"][key]["feature"] = "basis"
    return value


def indicators(value, close, mark):
    package = types.ModuleType("freqtrade")
    strategy = types.ModuleType("freqtrade.strategy")
    strategy.IStrategy = object
    strategy.informative = lambda *a, **kw: lambda fn: fn
    namespace = {}
    with patch.dict(sys.modules, {"freqtrade": package, "freqtrade.strategy": strategy}):
        exec(dsl.render_strategy_source("OfflineRatioProof", value), namespace)
    frame = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=len(close), freq="h", tz="UTC"),
                          "close": close, "mark_close": mark, "volume": np.ones(len(close))})
    return namespace["OfflineRatioProof"]().populate_indicators(frame, {})


def material_summary():
    prompt = REQUEST["task"]["params"]["research_request"]
    tail = prompt.split("Verified material summary: ", 1)[1]
    return json.JSONDecoder().raw_decode(tail)[0]


class GrammarTests(unittest.TestCase):
    def test_actual_frozen_counterexample_and_template_identity(self):
        self.assertEqual(hashlib.sha256(REQUEST_RAW).hexdigest(), REQUEST_SHA)
        self.assertEqual(hashlib.sha256(TEMPLATE_RAW).hexdigest(), POLICY["template"]["sha256"])
        self.assertEqual(TEMPLATE["materializer"]["dsl_source"]["sha256"], RENDERER_SHA)
        self.assertEqual(hashlib.sha256(Path(dsl.__file__).read_bytes()).hexdigest(), RENDERER_SHA)
        self.assertEqual(hashlib.sha256(Path(OLD_INTERFACE.__file__).read_bytes()).hexdigest(), INTERFACE_SHA)
        prompt = REQUEST["task"]["params"]["research_request"]
        self.assertIn("No cross-feature divide/ratio/subtract/add operator", prompt)
        self.assertNotIn("deterministic_hypothesis_dsl_v3", prompt)
        self.assertNotIn("expression_capability", REQUEST["context"])
        self.assertEqual(POLICY["budget"]["max_proposals"], 2)
        self.assertEqual(REQUEST["sequence"], 1)

    def test_authenticated_template_selection_without_migration(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp)
            (root / "09_configs").mkdir()
            (root / "09_configs/research_programs_v1.json").write_text(json.dumps({"development_supply": {}}))
            (root / "template.json").write_bytes(TEMPLATE_RAW)
            policy = {"template": {"path": "template.json", "sha256": hashlib.sha256(TEMPLATE_RAW).hexdigest()}}
            self.assertEqual(migration.renderer_reference(root, policy, REQUEST["context"]), TEMPLATE["materializer"]["dsl_source"])
            (root / "template.json").write_text("{}")
            with self.assertRaises(versions.VersionDrift):
                migration.renderer_reference(root, policy, REQUEST["context"])

    def test_validator_inputs_verifies_exact_renderer_bytes_before_probe(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp)
            files = {"renderer.py": Path(dsl.__file__).read_bytes(),
                     "task.json": json.dumps({"params": PARAMS}).encode(),
                     "manifest.json": json.dumps(MANIFEST).encode()}
            refs = {}
            for name, raw in files.items():
                (root / name).write_bytes(raw)
                refs[name] = {"path": name, "sha256": hashlib.sha256(raw).hexdigest()}
            proof = {"descriptor": {"source_inputs": {"task": refs["task.json"], "manifest": refs["manifest.json"]}}}
            with patch.object(reopen, "verify_material_context", return_value=proof), patch.object(migration, "renderer_reference", return_value=refs["renderer.py"]):
                inputs = interface.validator_inputs(root, POLICY, REQUEST["context"])
                self.assertTrue(interface.request_expression_v3(SCOPE, inputs))
                (root / "renderer.py").write_bytes(b"raise AssertionError('must not execute')\n")
                with self.assertRaises(interface.InterfaceDrift):
                    interface.validator_inputs(root, POLICY, REQUEST["context"])

    def test_behavior_not_enum_and_historical_renderer(self):
        without_enum = types.SimpleNamespace(validate_execution_contract=dsl.validate_execution_contract,
                    render_strategy_source=dsl.render_strategy_source, ContractError=dsl.ContractError)
        self.assertTrue(interface.request_expression_v3(SCOPE, (without_enum, *INPUTS[1:])))
        with patch.object(OLD_DSL, "SUPPORTED_SCHEMA_VERSIONS", dsl.SUPPORTED_SCHEMA_VERSIONS):
            with self.assertRaises(interface.InterfaceDrift):
                interface.request_expression_v3(SCOPE, (OLD_DSL, *INPUTS[1:]))
        self.assertFalse(interface.request_expression_v3(SCOPE, (OLD_DSL, *INPUTS[1:])))

    def test_capability_failure_never_silently_downgrades(self):
        with patch.object(dsl, "render_strategy_source", return_value="bad syntax !"):
            with self.assertRaises(interface.InterfaceDrift):
                interface.request_expression_v3(SCOPE, INPUTS)
        with patch.object(dsl, "render_strategy_source", return_value=""):
            with self.assertRaises(interface.InterfaceDrift):
                interface.request_expression_v3(SCOPE, INPUTS)
        with patch.object(dsl, "validate_execution_contract", side_effect=dsl.ContractError("unexpected_failure")):
            with self.assertRaises(interface.InterfaceDrift):
                interface.request_expression_v3(SCOPE, INPUTS)

    def test_interface_route_and_exact_legacy_grammar(self):
        self.assertEqual(interface.fixture(SCOPE), OLD_INTERFACE.fixture(SCOPE))
        self.assertEqual(interface.grammar(SCOPE), OLD_INTERFACE.grammar(SCOPE))
        self.assertEqual(interface.grammar(SCOPE, True), OLD_INTERFACE.grammar(SCOPE, True))
        self.assertEqual(material.grammar(SCOPE, material_summary(), True, True),
                         OLD_MATERIAL.grammar(SCOPE, material_summary(), True, True))
        for renderer, expected in ((dsl, False), (OLD_DSL, False)):
            with patch.object(interface, "verify_interface"), patch.object(interface, "validator_inputs", return_value=(renderer, *INPUTS[1:])), patch.object(projection, "build_initial_material_request", return_value={}) as builder, patch.object(projection, "request_transport_proof"):
                interface.build_request(HERE, POLICY, 2, REQUEST["context"], [])
                grammar = builder.call_args.args[-1]
                self.assertEqual("deterministic_hypothesis_dsl_v3" in grammar, expected)

    def test_actual_material_route_offline_transport_and_replay_boundary(self):
        context = copy.deepcopy(REQUEST["context"])
        # Archive verification is mocked here, NOT production qualification.
        with patch.object(OLD_MATERIAL, "verified_material", return_value=material_summary()), patch.object(OLD_INTERFACE, "validator_inputs", return_value=INPUTS):
            baseline = OLD_MATERIAL.build_request(HERE, POLICY, 1, context, TEMPLATE["model_observations"])
        self.assertEqual(baseline, REQUEST["task"])
        with patch.object(material, "verified_material", return_value=material_summary()), patch.object(interface, "validator_inputs", return_value=INPUTS):
            candidate = material.build_request(HERE, POLICY, 1, context, TEMPLATE["model_observations"])
        self.assertEqual(candidate, baseline)  # No silent rewrite of existing contexts.
        context["request_grammar_projection"] = {
            "schema_version": interface.REQUEST_GRAMMAR["schema_version"],
            "execution_schema": "deterministic_hypothesis_dsl_v3",
            "renderer": TEMPLATE["materializer"]["dsl_source"]}
        with patch.object(material, "verified_material", return_value=material_summary()), patch.object(interface, "validator_inputs", return_value=INPUTS), patch.object(migration, "renderer_reference", return_value=TEMPLATE["materializer"]["dsl_source"]), patch.object(interface, "read_reference", return_value=Path(dsl.__file__).read_bytes()):
            # Pure prospective counterfactual, not a rewrite/admission of request001.
            candidate = material.build_request(HERE, POLICY, 2, context, TEMPLATE["model_observations"])
        prompt = candidate["params"]["research_request"]
        self.assertIn("deterministic_hypothesis_dsl_v3", prompt)
        self.assertIn(interface.REQUEST_GRAMMAR["schema_version"], prompt)
        self.assertIn("No extra keys; in particular do not emit a type field.", prompt)
        self.assertNotIn("No cross-feature divide/ratio/subtract/add operator", prompt)
        projection.request_transport_proof(candidate)
        for key, value in baseline["params"].items():
            if key not in {"research_request", "challenge_nonce", "dedup_key", "input_artifact", "supply_sequence"}:
                self.assertEqual(candidate["params"][key], value)
        context.pop("request_grammar_projection")
        self.assertEqual(context, REQUEST["context"])
        self.assertEqual(REQUEST_PATH.read_bytes(), REQUEST_RAW)

    def test_material_historical_renderer_exact_task_replay(self):
        with patch.object(material, "verified_material", return_value=material_summary()), patch.object(interface, "validator_inputs", return_value=(OLD_DSL, *INPUTS[1:])):
            task = material.build_request(HERE, POLICY, 1, REQUEST["context"], TEMPLATE["model_observations"])
        self.assertEqual(task, REQUEST["task"])

    def test_projection_identity_and_capability_mismatch_fail_closed(self):
        context = copy.deepcopy(REQUEST["context"])
        marker = {"schema_version": interface.REQUEST_GRAMMAR["schema_version"],
                  "execution_schema": "deterministic_hypothesis_dsl_v3",
                  "renderer": TEMPLATE["materializer"]["dsl_source"]}
        with patch.object(migration, "renderer_reference", return_value=marker["renderer"]), patch.object(interface, "read_reference", return_value=Path(dsl.__file__).read_bytes()):
            for bad in (None, {}, marker | {"extra": True}, marker | {"renderer": marker["renderer"] | {"sha256": "0" * 64}}):
                context["request_grammar_projection"] = bad
                with self.assertRaises(interface.InterfaceDrift):
                    interface.projected_request_expression_v3(HERE, POLICY, context, SCOPE, INPUTS)
            context["request_grammar_projection"] = marker
            with self.assertRaises(interface.InterfaceDrift):
                interface.projected_request_expression_v3(HERE, POLICY, context, SCOPE, (OLD_DSL, *INPUTS[1:]))
            self.assertTrue(interface.projected_request_expression_v3(HERE, POLICY, context, SCOPE, INPUTS))

    def test_abstention_proof_uses_exact_old_prompt_not_migration(self):
        params = REQUEST["task"]["params"]
        bound = rejection._bound_input(params, REQUEST["task"]["task_id"])
        transport = projection.request_transport_proof(REQUEST["task"])
        self.assertEqual(bound[0], transport["input_sha256"])
        self.assertEqual(bound[1], transport["prompt_sha256"])
        changed = copy.deepcopy(params)
        changed["research_request"] = interface.grammar(SCOPE, True)
        new_bound = rejection._bound_input(changed, REQUEST["task"]["task_id"])
        self.assertNotEqual(bound[:2], new_bound[:2])
        self.assertEqual(bound, rejection._bound_input(params, REQUEST["task"]["task_id"]))
        self.assertEqual(REQUEST_PATH.read_bytes(), REQUEST_RAW)

    def test_v3_fixture_validates_exact_and_executes_feature_math(self):
        self.assertEqual(json.loads((HERE / "v3-ratio-fixture.json").read_bytes()), ratio_fixture())
        for op, expected in (("divide", [.02, .05]), ("subtract", [2., 5.]), ("add", [202., 205.])):
            value = ratio_fixture(op)
            self.assertEqual(interface.strict_validate(value, *INPUTS), value)
            out = indicators(value, [102., 105., 90.], [100., 100., 100.])
            np.testing.assert_allclose(out.basis, [np.nan, *expected], equal_nan=True)

    def test_zero_missing_nonfinite_and_negative_denominator_no_fill(self):
        out = indicators(ratio_fixture(), [2.] * 7, [1., 0., np.nan, np.inf, -0., -1., 1.])
        self.assertTrue(out.basis.iloc[2:6].isna().all())
        self.assertEqual(out.basis.iloc[6], -3.)
        self.assertTrue(np.isnan(indicators(ratio_fixture(), [1e308, 1.], [1e-308, 1.]).basis.iloc[1]))

    def test_arithmetic_lookback_max_then_rolling_boundary(self):
        value = ratio_fixture()
        value["features"][0]["source"]["lag_buckets"] = 239
        value["features"][1]["transforms"].append({"op": "rolling_mean", "window": 2})
        self.assertEqual(interface.strict_validate(value, *INPUTS), value)
        value["features"][1]["transforms"][-1]["window"] = 3
        with self.assertRaisesRegex(ValueError, "composed_lookback"):
            interface.strict_validate(value, *INPUTS)

    def test_prior_operand_and_graph_fail_closed(self):
        value = ratio_fixture()
        value["features"].reverse()
        with self.assertRaises(ValueError):
            interface.strict_validate(value, *INPUTS)
        value = ratio_fixture()
        value["features"].append({"name": "unused", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": []})
        with self.assertRaisesRegex(ValueError, "declared_features_not_executed"):
            interface.strict_validate(value, *INPUTS)

    def test_old_dsl_math_and_bytes_unchanged(self):
        for version in ("deterministic_hypothesis_dsl_v1", "deterministic_hypothesis_dsl_v2"):
            value = ratio_fixture()
            value["schema_version"] = version
            with self.assertRaises(dsl.ContractError):
                dsl.validate_execution_contract(value)
            value["features"][1]["transforms"] = [{"op": "multiply", "feature": "mark_lag"}]
            self.assertEqual(dsl.render_strategy_source("OldProof", value), OLD_DSL.render_strategy_source("OldProof", value))

    def test_versioned_projection_and_no_scope_resource_mutation(self):
        self.assertEqual(interface.SCHEMA, "research_proposal_interface_v2")
        self.assertEqual(material.SCHEMA, "research_material_contract_v2")
        context, policy = copy.deepcopy(REQUEST["context"]), copy.deepcopy(POLICY)
        interface.request_expression_v3(SCOPE, INPUTS)
        self.assertEqual(policy, POLICY)
        self.assertEqual(context, REQUEST["context"])
        self.assertFalse(interface.REQUEST_GRAMMAR["changes_old_requests"])


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GrammarTests))
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
                      "paid_calls": 0, "production_writes": 0, "signing_or_registration": False}))
    sys.exit(not result.wasSuccessful())
