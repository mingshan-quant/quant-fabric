"""Read-only candidate imports; all adversarial inputs are in memory."""
import copy
import importlib.util
import itertools
from pathlib import Path
import unittest

EXPRESSION = Path(__file__).resolve().parents[2]


def load_candidate(name, filename):
    spec = importlib.util.spec_from_file_location(name, EXPRESSION / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


layout = load_candidate("sidecar_layout", "layout-resume-r21/candidate/10_scripts/research_proposal_layout_derivation.py")
behavior = load_candidate("sidecar_behavior", "layout-resume-r21/candidate/10_scripts/fresh_behavior_identity.py")
dsl = load_candidate("sidecar_dsl", "candidate/10_scripts/deterministic_hypothesis_dsl.py")


def contract():
    return {
        "schema_version": "deterministic_hypothesis_dsl_v3",
        "research_only": True, "live_forbidden": True, "deploy_forbidden": True,
        "dry_run_forbidden": True, "timeframe": "1h",
        "runtime_inputs": {"informative_columns": ["mark_close"], "sidecar_fields": [],
            "informative_pairs": [], "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                "missing_value_policy": "propagate_missing_no_fill", "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
        "startup_candle_count": 180,
        "features": [
            {"name": "mark", "source": {"kind": "informative", "column": "mark_close", "lag_buckets": 1}, "transforms": []},
            {"name": "ratio", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": [
                {"op": "divide", "feature": "mark", "zero_denominator_policy": "propagate_missing_no_fill"}]},
            {"name": "deviation", "source": {"kind": "feature", "feature": "ratio"}, "transforms": [
                {"op": "subtract", "feature": "mean"}, {"op": "multiply", "value": -2.5}]},
            {"name": "mean", "source": {"kind": "feature", "feature": "ratio"}, "transforms": [
                {"op": "rolling_mean", "window": 90, "min_periods": 90, "baseline_lag": 1}]},
        ],
        "signals": {"enter_long": {"op": "gt", "feature": "deviation", "value": 0.25},
                    "exit_long": {"op": "lt", "feature": "deviation", "value": -0.25}},
        "risk": {"stoploss": -0.03, "minimal_roi": {"0": 0.01}}, "costs": {"fee": 0.001},
    }


class LayoutSemantics(unittest.TestCase):
    def test_real_dsl_exact_original_failure_and_derived_acceptance(self):
        value = contract()
        with self.assertRaisesRegex(dsl.ContractError, r"^feature_deviation\.transform_0\.feature_not_prior:mean$"):
            dsl.validate_execution_contract(value)
        out, _ = layout.derive(value)
        self.assertEqual(dsl.validate_execution_contract(out), out)

    def test_all_24_declaration_permutations_have_same_fresh_behavior(self):
        base = contract()
        expected, _ = layout.derive(base)
        identity = behavior.behavior_dsl(expected)
        for rows in itertools.permutations(base["features"]):
            with self.subTest(order=[row["name"] for row in rows]):
                value = copy.deepcopy(base)
                value["features"] = list(copy.deepcopy(rows))
                saved = copy.deepcopy(value)
                out, receipt = layout.derive(value)
                self.assertEqual(value, saved)
                self.assertEqual(behavior.behavior_dsl(out), identity)
                self.assertEqual({r["name"]: r for r in out["features"]},
                                 {r["name"]: r for r in saved["features"]})
                self.assertEqual({k: v for k, v in out.items() if k != "features"},
                                 {k: v for k, v in saved.items() if k != "features"})
                self.assertEqual(receipt["raw_contract_sha256"], layout.digest(saved))
                self.assertEqual(receipt["derived_contract_sha256"], layout.digest(out))

    def test_whole_declarations_deepcopied_and_lag_math_untouched(self):
        raw = contract()
        saved = copy.deepcopy(raw)
        out, receipt = layout.derive(raw)
        self.assertEqual([r["name"] for r in out["features"]], ["mark", "ratio", "mean", "deviation"])
        for key in ("formula_changed", "data_time_or_lag_changed", "costs_or_risk_changed",
                    "automatic_dispatch", "original_rejection_superseded", "production_adapter_enabled"):
            self.assertIs(receipt[key], False)
        out["features"][2]["transforms"][0]["baseline_lag"] = 99
        out["risk"]["stoploss"] = -0.9
        self.assertEqual(raw, saved)

    def test_repeated_derivation_stable(self):
        a, receipt = layout.derive(contract())
        b, again = layout.derive(a)
        self.assertEqual(a, b)
        self.assertFalse(again["changed"])
        self.assertEqual(receipt["derived_contract_sha256"], again["raw_contract_sha256"])

    def test_unknown_operands_and_sources(self):
        for where in ("source", "operand"):
            value = contract()
            if where == "source":
                value["features"][2]["source"]["feature"] = "unknown"
            else:
                value["features"][2]["transforms"][0]["feature"] = "unknown"
            with self.subTest(where=where), self.assertRaisesRegex(ValueError, "unknown_dependency"):
                layout.derive(value)

    def test_self_cycle_and_two_node_cycle(self):
        for target in ("mean", "deviation"):
            value = contract()
            value["features"][3]["source"]["feature"] = target
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "cyclic_dependency"):
                layout.derive(value)

    def test_invalid_bounded_nonfinite_and_legacy_inputs_rejected(self):
        values = []
        for version in ("deterministic_hypothesis_dsl_v1", "deterministic_hypothesis_dsl_v2"):
            value = contract(); value["schema_version"] = version; values.append(value)
        value = contract(); value["features"] = []; values.append(value)
        value = contract(); value["features"] *= 5; values.append(value)
        value = contract(); value["features"][3]["name"] = "deviation"; values.append(value)
        value = contract(); value["features"][2]["transforms"][1]["value"] = float("nan"); values.append(value)
        value = contract(); value["features"][2]["transforms"] *= 9; values.append(value)
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                layout.derive(value)


if __name__ == "__main__":
    unittest.main()
