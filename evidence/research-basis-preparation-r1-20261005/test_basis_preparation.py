import copy
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from prepare_basis import (validate_preview, prepare, lagged_basis, prior_z,
                           row_hash, feature_fragment)
from probe_compiler import compiler_core, load_dsl

HERE = Path(__file__).parent


def preview():
    return json.loads((HERE / "preview.json").read_text())


def repin(p):
    for item in [p["ohlcv"], *p["feature_materials"]]:
        item["rows_sha256"] = row_hash(item["rows"])


class DataAndCausality(unittest.TestCase):
    def test_real_preview_no_loss_normalized_hash(self):
        p = preview()
        o, f = validate_preview(p)
        self.assertEqual((len(o), len(f)), (48, 48))
        # Existing projection canonicalization, not raw float/int JSON spelling.
        self.assertEqual(row_hash(o), p["ohlcv"]["rows_sha256"])
        self.assertEqual(row_hash(f), p["feature_materials"][0]["rows_sha256"])
        result, rows = prepare(p)
        self.assertEqual(len(rows), 48)
        self.assertEqual(result["finite_lagged_basis"], 47)
        self.assertEqual(result["finite_current_full_window_z"], 0)
        self.assertEqual(result["finite_legacy_partial_z_diagnostic"], 11)
        self.assertEqual(result["history_rows_missing_for_first_full_z"], 44)
        self.assertIsNone(result["net_profit"])

    def test_missing_rows_not_filled(self):
        p = preview(); p["feature_materials"][0]["rows"].pop()
        with self.assertRaisesRegex(ValueError, "preview_rows_missing"):
            validate_preview(p)

    def test_duplicate_timestamp_even_after_repin(self):
        p = preview(); p["ohlcv"]["rows"][5][0] = p["ohlcv"]["rows"][4][0]; repin(p)
        with self.assertRaisesRegex(ValueError, "cadence_or_duplicate"):
            validate_preview(p)

    def test_shifted_mark_grid_even_after_repin(self):
        p = preview()
        for r in p["feature_materials"][0]["rows"]: r[0] += 3600000
        repin(p)
        with self.assertRaisesRegex(ValueError, "timestamp_parity"):
            validate_preview(p)

    def test_timestamp_boolean_not_integer(self):
        p = preview(); p["ohlcv"]["rows"][0][0] = True
        with self.assertRaisesRegex(ValueError, "timestamp_type"):
            validate_preview(p)

    def test_drift_does_not_pass_old_row_hash(self):
        p = preview(); p["feature_materials"][0]["rows"][2][1] += 1
        with self.assertRaisesRegex(ValueError, "row_hash_drift"):
            validate_preview(p)

    def test_nonfinite_missing_and_boolean_prices(self):
        for bad in (float("nan"), float("inf"), None, True):
            with self.subTest(value=bad):
                p = preview(); p["feature_materials"][0]["rows"][2][1] = bad
                with self.assertRaisesRegex(ValueError, "nonfinite_or_missing"):
                    validate_preview(p)

    def test_bad_ohlcv_geometry_after_repin(self):
        p = preview(); p["ohlcv"]["rows"][2][2] = 1; repin(p)
        with self.assertRaisesRegex(ValueError, "ohlcv_geometry"):
            validate_preview(p)

    def test_zero_mark_rejected_after_repin(self):
        p = preview(); p["feature_materials"][0]["rows"][2][1] = 0; repin(p)
        with self.assertRaisesRegex(ValueError, "mark_nonpositive"):
            validate_preview(p)

    def test_wrong_market_or_false_independence(self):
        for field in ("market", "sample_class", "time_semantics"):
            p = preview()
            if field == "market": p[field]["pair"] = "ETH/USDT:USDT"
            elif field == "sample_class": p[field] = "INDEPENDENT_OOS"
            else: p[field]["historical_as_of_revision_availability"] = "PROVEN"
            with self.subTest(field=field), self.assertRaises(ValueError): validate_preview(p)

    def test_actual_prefix_causality_and_tail_perturbation(self):
        p = preview(); closes = [r[4] for r in p["ohlcv"]["rows"]]
        marks = [r[1] for r in p["feature_materials"][0]["rows"]]
        all_values = lagged_basis(closes, marks)
        for length in range(1, 49):
            self.assertEqual(lagged_basis(closes[:length], marks[:length]), all_values[:length])
        changed = list(marks); changed[20:] = [v * 1.1 for v in changed[20:]]
        self.assertEqual(lagged_basis(closes, changed)[:21], all_values[:21])

    def test_missing_zero_and_zero_std_do_not_become_values(self):
        self.assertEqual(lagged_basis([100, 100, 100, 100], [0, None, float("inf"), 100]),
                         [None, None, None, None])
        self.assertTrue(all(v is None for v in prior_z([0.0] * 120, 90)))
        vals = [float(i % 7) for i in range(120)]; vals[40] = None
        self.assertIsNone(prior_z(vals, 90)[100])  # No fill through hole in full90.


@unittest.skipUnless(os.environ.get("QF_PREPARATION_DSL_SOURCE"), "Pinned source path explicitly required")
class RealCompilerMethods(unittest.TestCase):
    def core(self, fragment=None):
        return compiler_core(os.environ["QF_PREPARATION_DSL_SOURCE"], fragment)

    def test_real_preview_matches_pinned_generated_feature_core(self):
        import pandas as pd
        p = preview(); o, f = validate_preview(p); result, rows = prepare(p)
        frame = pd.DataFrame(o, columns=p["ohlcv"]["columns"])
        frame["mark_close"] = [r[1] for r in f]
        core, proof = self.core(); frame = core.populate_indicators(frame, {})
        for actual, prepared in zip(frame["basis_value"], rows):
            if prepared["basis_value"] is None: self.assertTrue(math.isnan(actual))
            else: self.assertEqual(actual, prepared["basis_value"])
        self.assertEqual(frame["basis_z90_full_prior"].notna().sum(), 0)
        self.assertFalse(proof["full_strategy_imported"])
        self.assertFalse(proof["signals_executed"])

    def test_synthetic_full_window_ddof_and_lag_match(self):
        import pandas as pd
        closes = [100 + (i % 13) * 0.1 for i in range(120)]; marks = [100] * 120
        core, _ = self.core(); frame = core.populate_indicators(pd.DataFrame({"close": closes, "mark_close": marks}), {})
        expected = prior_z(lagged_basis(closes, marks), 90)
        self.assertTrue(all(v is None for v in expected[:91]))
        self.assertIsNotNone(expected[91])
        for a, b in zip(frame["basis_z90_full_prior"], expected):
            if b is None: self.assertTrue(math.isnan(a))
            else: self.assertAlmostEqual(a, b, places=10)

    def test_renderer_zero_division_and_source_lag_rejection(self):
        import pandas as pd
        core, _ = self.core()
        x = core.populate_indicators(pd.DataFrame({"close": [100, 101, 102], "mark_close": [0, 100, 100]}), {})
        self.assertTrue(math.isnan(x["basis_value"].iloc[1]))
        fragment = feature_fragment(); fragment["features"][0]["source"]["lag_buckets"] = 0
        with self.assertRaises(ValueError): self.core(fragment)

    def test_wrong_consumer_pin_never_imported(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "fake.py"; path.write_text('raise RuntimeError("SHOULD_NEVER_RUN")')
            with self.assertRaisesRegex(ValueError, "consumer_source_pin"): load_dsl(path)


if __name__ == "__main__": unittest.main()
