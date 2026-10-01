"""Outcome-blind numerical/compatibility checks; never dispatch or write evidence."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "candidate/10_scripts"), str(HERE / "source/10_scripts")]
import deterministic_hypothesis_dsl as dsl
import research_development_materializer as materializer

def legacy_module():
    spec = importlib.util.spec_from_file_location("old_dsl", HERE / "source/10_scripts/deterministic_hypothesis_dsl.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

def contract(op="divide"):
    transforms = [{"op": op, "feature": "mark_lag"}]
    if op == "divide":
        transforms[0]["zero_denominator_policy"] = "propagate_missing_no_fill"
        transforms += [{"op": "subtract", "value": 1}]
    return {
        "schema_version": dsl.SCHEMA_VERSION_V3, "research_only": True,
        "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
        "timeframe": "1h", "startup_candle_count": 240, "can_short": True,
        "runtime_inputs": {"informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h",
            "candle_type": "mark", "fmt": "mark_{column}", "method_name": "populate_informative_mark"}],
            "informative_columns": ["mark_close"], "sidecar_fields": [],
            "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                "missing_value_policy": "propagate_missing_no_fill",
                "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
        "features": [
            {"name": "mark_lag", "source": {"kind": "informative", "column": "mark_close", "lag_buckets": 1}, "transforms": []},
            {"name": "basis", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": transforms}],
        "signals": {"enter_long": {"op": "gt", "feature": "basis", "value": 0},
            "enter_short": None, "exit_long": {"op": "lt", "feature": "basis", "value": 0}, "exit_short": None},
        "risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.05}}}

def instance(value):
    package = types.ModuleType("freqtrade")
    strategy = types.ModuleType("freqtrade.strategy")
    strategy.IStrategy = object
    strategy.informative = lambda *args, **kwargs: lambda fn: fn
    sys.modules["freqtrade"] = package
    sys.modules["freqtrade.strategy"] = strategy
    namespace = {}
    exec(dsl.render_strategy_source("ExpressionProof", value), namespace)
    return namespace["ExpressionProof"]()

def frame(close, mark):
    return pd.DataFrame({"date": pd.date_range("2025-01-01", periods=len(close), freq="h", tz="UTC"),
        "close": close, "mark_close": mark, "volume": np.ones(len(close))})

class ExpressionTests(unittest.TestCase):
    def test_exact_ratio_not_temporal_return(self):
        out = instance(contract()).populate_indicators(frame([102., 105., 90.], [100., 100., 100.]), {})
        np.testing.assert_allclose(out.basis, [np.nan, .02, .05], equal_nan=True)
    def test_subtract_same_closed_bar(self):
        out = instance(contract("subtract")).populate_indicators(frame([102., 105., 90.], [100., 100., 100.]), {})
        np.testing.assert_allclose(out.basis, [np.nan, 2., 5.], equal_nan=True)
    def test_add(self):
        out = instance(contract("add")).populate_indicators(frame([102., 105., 90.], [100., 100., 100.]), {})
        np.testing.assert_allclose(out.basis, [np.nan, 202., 205.], equal_nan=True)
    def test_zero_missing_inf_no_fill(self):
        out = instance(contract()).populate_indicators(frame([2.] * 6, [1., 0., np.nan, np.inf, -0., 1.]), {})
        self.assertEqual(out.basis.iloc[1], 1.)
        self.assertTrue(out.basis.iloc[2:6].isna().all())
    def test_nonfinite_left(self):
        out = instance(contract()).populate_indicators(frame([np.inf, np.nan, 1.], [1.] * 3), {})
        self.assertTrue(out.basis.isna().all())
    def test_overflow_no_infinite_signal(self):
        out = instance(contract()).populate_indicators(frame([1e308, 1., 1.], [1e-308, 1., 1.]), {})
        self.assertTrue(np.isnan(out.basis.iloc[1]))
        self.assertEqual(instance(contract()).populate_entry_trend(out, {}).enter_long.iloc[1], 0)
    def test_negative_denominator_is_not_clamped(self):
        out = instance(contract()).populate_indicators(frame([2.] * 3, [-1.] * 3), {})
        self.assertEqual(out.basis.iloc[1], -3.)
    def test_future_tail_does_not_change_prefix(self):
        obj = instance(contract())
        old = obj.populate_indicators(frame([2.] * 10, [1.] * 10), {}).basis
        new = obj.populate_indicators(frame([2.] * 7 + [900.] * 3, [1.] * 7 + [9.] * 3), {}).basis
        pd.testing.assert_series_equal(old[:8], new[:8])
    def test_replay_exact(self):
        obj = instance(contract())
        pd.testing.assert_frame_equal(obj.populate_indicators(frame([2.] * 10, [1.] * 10), {}),
            obj.populate_indicators(frame([2.] * 10, [1.] * 10), {}))
    def test_missing_policy_rejected(self):
        value = contract(); del value["features"][1]["transforms"][0]["zero_denominator_policy"]
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_fill_policy_rejected(self):
        value = contract(); value["features"][1]["transforms"][0]["zero_denominator_policy"] = "ffill"
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_forward_reference_rejected(self):
        value = contract(); value["features"].reverse()
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_self_reference_rejected(self):
        value = contract(); value["features"][1]["transforms"][0]["feature"] = "basis"
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_ambiguous_operand_rejected(self):
        value = contract(); value["features"][1]["transforms"][0]["value"] = 1
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_zero_constant_rejected(self):
        value = contract(); row = value["features"][1]["transforms"][0]; del row["feature"]; row["value"] = 0
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_no_string_constant_coercion(self):
        value = contract(); row = value["features"][1]["transforms"][1]; row["value"] = "1"
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_raw_lag_zero_rejected(self):
        value = contract(); value["features"][0]["source"]["lag_buckets"] = 0
        with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_old_version_never_gains_new_op(self):
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            with self.subTest(version=version):
                value = contract(); value["schema_version"] = version
                with self.assertRaises(dsl.ContractError): dsl.validate_execution_contract(value)
    def test_v1_v2_render_bytes_unchanged(self):
        old = legacy_module()
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            for transform in [{"op": "pct_change", "periods": 2}, {"op": "multiply", "feature": "mark_lag"},
                {"op": "rolling_z", "window": 24, "min_periods": 24, "baseline_lag": 1}]:
                value = contract(); value["schema_version"] = version; value["features"][1]["transforms"] = [transform]
                self.assertEqual(dsl.render_strategy_source("LegacyProof", value), old.render_strategy_source("LegacyProof", value))
    def test_materializer_composed_lookback_and_version(self):
        params = {"pair": "BTC/USDT:USDT", "timerange": "20250111-20250115",
            "strategy_file_content": '@informative("1h", candle_type="mark", fmt="mark_{column}")\ndef x(): pass',
            "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}]}
        manifest = {"requested_window": {"start_inclusive_ms": int(pd.Timestamp("2025-01-01", tz="UTC").timestamp()*1000)}}
        limits = {"max_lookback_bars": 240, "max_loss_fraction": .1, "max_roi_fraction": .2, "max_roi_minutes": 4320}
        self.assertEqual(materializer._validate_dsl(contract(), dsl, params, manifest, limits)["schema_version"], dsl.SCHEMA_VERSION_V3)
        value = contract(); value["features"][0]["source"]["lag_buckets"] = 239
        value["features"][1]["transforms"].append({"op": "rolling_mean", "window": 3})
        with self.assertRaisesRegex(ValueError, "composed_lookback"): materializer._validate_dsl(value, dsl, params, manifest, limits)
    def test_constant_divide_valid(self):
        value = contract(); row = value["features"][1]["transforms"][0]; del row["feature"]; row["value"] = 2
        out = instance(value).populate_indicators(frame([4.] * 3, [1.] * 3), {})
        self.assertEqual(out.basis.iloc[1], 1.)
    def test_v3_keeps_no_fill_pct_change(self):
        value = contract(); value["features"][1]["transforms"] = [{"op": "pct_change", "periods": 1}]
        out = instance(value).populate_indicators(frame([1., np.nan, 2., 3.], [1.] * 4), {})
        self.assertTrue(out.basis.iloc[2:4].isna().all())

if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ExpressionTests))
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "source_hashes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((HERE/"candidate/10_scripts").glob("*.py"))}, "economic_execution": False}))
    sys.exit(not result.wasSuccessful())

