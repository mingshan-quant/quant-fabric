"""Synthetic syntax/causality probes; no research or economic execution."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
B = D.parent
sys.path[:0] = [str(HERE), str(D / "parentless-publication-r7/candidate"),
    str(D / "parentless-publication-r7/source/10_scripts"),
    str(D / "transport-r4/bundle/g1g2-ascent-20260926/research/candidate"),
    str(B / "fresh-source/10_scripts"), str(B / "fresh-report/10_scripts")]
import research_proposal_interface as api
import deterministic_hypothesis_dsl as dsl
import research_development_materializer as materializer
import research_development_supply_contract as contract


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.scope = {"informative_pairs": [], "informative": [], "sidecars": [],
            "candle": ["open", "high", "low", "close", "volume"],
            "native_mark_and_funding": "mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only"}
        self.value = api.fixture(self.scope)
        self.params = {"strategy_file_content": "class Fixture: pass", "timerange": "20250601-20250602",
                       "pair": "BTC/USDT:USDT", "informative_pairs": []}
        start = int(datetime(2025, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
        self.manifest = {"requested_window": {"start_inclusive_ms": start - 240 * 3600000}}
        self.limits = {"max_lookback_bars": 240, "max_loss_fraction": .1,
                       "max_roi_fraction": .2, "max_roi_minutes": 4320}

    def check(self, value=None):
        return api.strict_validate(value or self.value, dsl, self.params, self.manifest, self.limits)

    def test_valid_and_replay(self):
        self.assertEqual(self.check(), self.check())
        self.assertEqual(self.value, self.check())

    def test_root_unknown_fee(self):
        self.value["fee"] = .0005
        with self.assertRaisesRegex(ValueError, "dsl_unknown_field"):
            self.check()

    def test_source_extra_field(self):
        self.value["features"][0]["source"]["unpriced_fill"] = True
        with self.assertRaisesRegex(ValueError, "source_unknown_field"):
            self.check()

    def test_composed_boundary(self):
        self.value["features"][0]["transforms"] = [{"op": "rolling_std", "window": 240, "min_periods": 240}]
        self.check()
        self.value["features"][0]["transforms"].append({"op": "difference", "periods": 1})
        with self.assertRaisesRegex(ValueError, "composed_lookback_exceeds_policy"):
            self.check()

    def test_rolling_z_lag_included(self):
        self.value["features"][0]["transforms"] = [{"op": "rolling_z", "window": 240, "min_periods": 240, "baseline_lag": 1}]
        with self.assertRaisesRegex(ValueError, "composed_lookback_exceeds_policy"):
            self.check()

    def test_unused_feature_rejected(self):
        extra = copy.deepcopy(self.value["features"][0]); extra["name"] = "unused_mark_claim"
        self.value["features"].append(extra)
        with self.assertRaisesRegex(ValueError, "declared_features_not_executed:unused_mark_claim"):
            self.check()

    def test_transitive_feature_used(self):
        self.value["features"].append({"name": "later", "source": {"kind": "feature", "feature": "shape_only"},
                                        "transforms": [{"op": "abs"}]})
        self.value["signals"]["enter_long"]["feature"] = "later"
        self.value["signals"]["exit_long"]["feature"] = "later"
        self.check()

    def test_multiply_parent_used(self):
        self.value["features"].append({"name": "product", "source": {"kind": "candle", "column": "volume", "lag_buckets": 1},
                                      "transforms": [{"op": "multiply", "feature": "shape_only"}]})
        for key in ("enter_long", "exit_long"):
            self.value["signals"][key]["feature"] = "product"
        self.check()

    def test_future_source_rejected(self):
        self.value["features"][0]["source"]["lag_buckets"] = 0
        with self.assertRaises(ValueError):
            self.check()

    def test_partial_aggregation_rejected(self):
        self.value["features"][0]["transforms"] = [{"op": "rolling_mean", "window": 10, "min_periods": 2}]
        with self.assertRaisesRegex(ValueError, "partial_rolling_window_forbidden"):
            self.check()

    def test_no_old_policy_change(self):
        with patch.object(contract, "model_request", return_value={"original": "bytes"}) as old:
            self.assertEqual(api.build_request(None, {}, 1, {}, []), {"original": "bytes"})
            old.assert_called_once_with({}, 1, {}, [])
        api.validate_received(None, {}, {}, None)

    def test_unknown_interface_and_mutation_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); (root / "10_scripts").mkdir()
            for name in api.SOURCES:
                (root / "10_scripts" / name).write_text("# isolated fixture\n")
            descriptor = api.interface_descriptor(root)
            (root / "pin.json").write_bytes(contract.encoded(descriptor))
            policy = {"proposal_interface": {"path": "pin.json", "sha256": contract.sha((root / "pin.json").read_bytes())}}
            with self.assertRaisesRegex(api.InterfaceDrift, "loaded_source_drift"):
                api.verify_interface(root, policy)
            (root / "10_scripts" / "research_development_supply.py").write_text("# mutated\n")
            with self.assertRaisesRegex(api.InterfaceDrift, "source_or_contract_drift"):
                api.verify_interface(root, policy)

    def test_followup_exact_and_abstention_preserved(self):
        with patch.object(api, "verify_interface", return_value={}), patch.object(api, "validator_inputs") as inputs:
            api.validate_received(None, {"proposal_interface": {}}, {}, {"abstain": True})
            inputs.assert_not_called()
            with self.assertRaisesRegex(ValueError, "exact_followup_fields"):
                api.validate_received(None, {"proposal_interface": {}}, {}, {"freqtrade_followup": {"annotation": "extra"}})

    def test_startup_over_cap_rejected(self):
        self.value["startup_candle_count"] = 241
        self.manifest["requested_window"]["start_inclusive_ms"] -= 3600000
        with self.assertRaisesRegex(ValueError, "startup_range"):
            self.check()

    def test_rules_match_real_materializer_top_level(self):
        import ast
        tree = ast.parse(Path(materializer.__file__).read_text())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                 and n.func.id == "keys" and len(n.args) == 3 and isinstance(n.args[2], ast.Constant)
                 and n.args[2].value == "dsl_unknown_field"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(api.RULES["root_fields"], ast.literal_eval(calls[0].args[1]).split())
        guidance = api.grammar(self.scope)
        self.assertIn("window-1+baseline_lag", guidance)
        self.assertIn("Temporal difference is NOT close-minus-mark", guidance)

    def test_real_retained_transport_no_paid_request(self):
        from research_material_projection import build_initial_material_request, request_transport_proof
        base = D / "handoff-r7-20260928T1233Z/sources/11_packages/research_supply/economic-loop-c01-governed-successor-06"
        policy = json.loads((base / "policy.json").read_bytes())
        for sequence in (1, 2):
            request = json.loads((base / "requests" / str(sequence).zfill(3) / "request.json").read_bytes())
            observations = [r for r in request["task"]["params"]["input_artifact"]["observations"]
                            if r.get("kind") != "frozen_material_projection"]
            scope = request["context"]["material_projection"]["feature_scope"]
            task = build_initial_material_request(policy, sequence, request["context"], observations, api.grammar(scope))
            proof = request_transport_proof(task)
            self.assertLess(proof["conservative_argv_utf16_units"], proof["worker_actual_guard_units"])
            self.assertEqual(task["params"]["challenge_nonce"], request["task"]["params"]["challenge_nonce"])
            self.assertEqual(task["params"]["input_artifact"], request["task"]["params"]["input_artifact"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
