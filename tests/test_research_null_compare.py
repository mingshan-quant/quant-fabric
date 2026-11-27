import importlib.util
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np


SPEC = importlib.util.spec_from_file_location(
    "research_null_compare", Path(__file__).resolve().parents[1] / "tools/research_null_compare.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class NullCompareTests(unittest.TestCase):
    def make_tiny_public_fixture(self, directory):
        root = Path(directory)
        start = MOD.utc_ms("2024-01-01T00:00:00Z")
        stamps = start + np.arange(72) * MOD.HOUR_MS
        bars = [[int(t), str(100 + i), str(101 + i), str(99 + i), str(100.5 + i)]
                for i, t in enumerate(stamps)]
        events = [dict(symbol="OTHER", fundingTime=int(t), fundingRate="0.0001", markPrice="100")
                  for t in stamps[::8]]
        path = root / "OTHER_raw.json"
        path.write_text(json.dumps(dict(symbol="OTHER", requests=[dict(name="OTHER_klines", result=bars),
            dict(name="OTHER_funding", result=events)])))
        protocol = dict(symbols=["OTHER"], prewarm_start_utc="2024-01-01T00:00:00Z",
            development_start_utc="2024-01-02T00:00:00Z", end_exclusive_utc="2024-01-04T00:00:00Z",
            lookbacks_hours=[2], holds_hours=[4], thresholds=[0.0], directions=[1],
            entry_lag_bars=2, fees_bps_per_side=1, slippage_bps_per_side=1, funding_interval_hours=8,
            source_sha256={"OTHER": hashlib.sha256(path.read_bytes()).hexdigest()},
            seed=1, resamples_per_method=2, shift_separation_hours=1, bootstrap_block_days=1,
            alpha=0.05, calibration_replications=1, calibration_sign_block_hours=8,
            calibration_planted_columns=[0], calibration_injection_sd=0.1)
        return root, path, protocol

    def test_experiment_identity_is_read_from_data_and_changed_source_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root, path, protocol = self.make_tiny_public_fixture(folder)
            mask, values, candidates, _, hours = MOD.build_panel(root, protocol)
            self.assertEqual((hours, len(candidates), candidates[0]["symbol"]), (48, 1, "OTHER"))
            self.assertEqual(mask.shape, values.shape)
            path.write_text(path.read_text() + "\n")
            with self.assertRaisesRegex(ValueError, "source bytes"):
                MOD.build_panel(root, protocol)

    def test_cli_never_overwrites_existing_result_or_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root, raw, protocol = self.make_tiny_public_fixture(folder)
            config = root / "protocol.json"
            config.write_text(json.dumps(protocol))
            out = root / "result.json"
            out.write_text("existing evidence")
            for target in (out, raw, config):
                before = target.read_bytes()
                run = subprocess.run([sys.executable, str(Path(MOD.__file__)), "--raw-dir", str(root),
                    "--protocol", str(config), "--output", str(target)], text=True, capture_output=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(target.read_bytes(), before)

    def test_funding_includes_exit_and_excludes_entry_for_both_sides(self):
        events = np.array([0.0, 1.0, 0.0, 0.0, 3.0, 0.0])
        prefix = np.r_[0.0, events.cumsum()]
        self.assertEqual(MOD.funding_between(prefix, 1, 4), 3.0)
        self.assertEqual(prefix[4] - prefix[1], 1.0)  # reproduced peer endpoint defect
        self.assertEqual(-MOD.funding_between(prefix, 1, 4), -3.0)
        np.testing.assert_array_equal(MOD.funding_between(prefix, [0, 1], [1, 4]), [1, 3])

    def test_nonoverlap_allows_close_then_reopen_at_same_boundary(self):
        signal = np.ones(12, dtype=bool)
        np.testing.assert_array_equal(np.flatnonzero(MOD.nonoverlap_entries(signal, 4)), [0, 4, 8])

    def test_zero_or_negative_holding_rejected_before_any_iteration(self):
        for hold in (0, -1, True, 1.0):
            with self.subTest(hold=hold), self.assertRaisesRegex(ValueError, "positive integer"):
                MOD.nonoverlap_entries(np.ones(4, dtype=bool), hold)

    def test_protocol_rejects_noncausal_or_nonprogressing_coordinates_before_read(self):
        with tempfile.TemporaryDirectory() as folder:
            _, _, protocol = self.make_tiny_public_fixture(folder)
            for field, value in (("holds_hours", []), ("holds_hours", [0]),
                                 ("lookbacks_hours", [-2]), ("lookbacks_hours", [True]),
                                 ("entry_lag_bars", 0), ("entry_lag_bars", -1),
                                 ("directions", [0]), ("directions", [True])):
                changed = deepcopy(protocol)
                changed[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    MOD.build_panel(Path(folder) / "absent", changed)

    def test_cli_rejects_unaligned_or_non_utc_windows_without_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root, _, protocol = self.make_tiny_public_fixture(folder)
            config = root / "protocol.json"
            cases = [
                {"development_start_utc": "2024-01-02T00:01:00Z", "end_exclusive_utc": "2024-01-04T00:01:00Z"},
                {"development_start_utc": "2024-01-02T06:00:00Z", "end_exclusive_utc": "2024-01-03T06:00:00Z"},
                {"development_start_utc": "2024-01-02T00:00:00"},
                {"development_start_utc": "2024-01-02T09:00:00+09:00"},
                {"prewarm_start_utc": "2024-01-01T00:00:00.000001Z"},
                {"prewarm_start_utc": "2024-01-01T01:00:00Z"},
                {"end_exclusive_utc": "2024-01-02T00:00:00Z"},
                {"holds_hours": [48]},
            ]
            for index, changes in enumerate(cases):
                with self.subTest(changes=changes):
                    config.write_text(json.dumps(dict(protocol, **changes)))
                    out = root / f"invalid-{index}.json"
                    run = subprocess.run([sys.executable, str(Path(MOD.__file__)), "--raw-dir", str(root),
                        "--protocol", str(config), "--output", str(out)], text=True, capture_output=True)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertIn("ValueError", run.stderr)
                    self.assertFalse(out.exists())
            config.write_text(json.dumps(protocol))
            out = root / "valid.json"
            run = subprocess.run([sys.executable, str(Path(MOD.__file__)), "--raw-dir", str(root),
                "--protocol", str(config), "--output", str(out)], text=True, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(out.read_text())["utc_day_buckets"], 2)

    def test_funding_one_millisecond_after_exit_belongs_to_next_holding(self):
        stamps = np.arange(6) * MOD.HOUR_MS
        events = [stamps[1], stamps[1] + 1, stamps[4], stamps[4] + 1]
        prefix = MOD.funding_prefix(stamps, events, [1., 2., 3., 5.])
        self.assertEqual(MOD.funding_between(prefix, 1, 4), 5.)
        self.assertEqual(MOD.funding_between(prefix, 4, 5), 5.)

    def test_daily_bucket_keeps_idle_days_and_places_pnl_at_exit(self):
        mask = np.zeros((40, 2), dtype=bool)
        mask[22, :] = True
        payoff = np.ones((40, 2))
        daily = MOD.daily_exit_pnl(mask, payoff, np.array([1, 2]), 48)
        np.testing.assert_array_equal(daily, [[1, 0], [0, 1]])

    def test_common_resampling_preserves_identical_candidate_paths(self):
        rng = np.random.default_rng(22)
        indices = MOD.common_block_indices(rng, 90, 40, 7)
        path = rng.normal(size=90)
        candidates = np.stack([path, path], axis=1)
        sampled = candidates[indices]
        np.testing.assert_array_equal(sampled[:, :, 0], sampled[:, :, 1])
        # Each seven-day run uses adjacent common UTC days, including wraparound.
        np.testing.assert_array_equal(np.diff(indices[:, :7], axis=1) % 90, np.ones((40, 6)))

    def test_plus_one_family_max_includes_ties_and_unknown(self):
        maxima = np.array([1.0, 2.0, 3.0, 4.0])
        p = MOD.adjusted_p(np.array([5.0, 4.0, np.nan]), maxima)
        np.testing.assert_allclose(p[:2], [0.2, 0.4])
        self.assertTrue(np.isnan(p[2]))

    def test_whole_family_max_not_pooled_candidate_quantile(self):
        stats = np.array([[5., -5.], [4., -4.], [3., -3.]])
        maxima = [MOD.family_max(row) for row in stats]
        np.testing.assert_allclose(MOD.adjusted_p(np.array([4.5, 0.]), maxima), [0.5, 1.0])

    def test_nonfinite_or_misaligned_panel_is_not_filled_with_zero(self):
        with self.assertRaises(ValueError):
            MOD.daily_exit_pnl(np.ones((2, 1)), np.array([[0.], [np.nan]]), np.array([1]), 24)
        with self.assertRaises(ValueError):
            MOD.daily_exit_pnl(np.ones((2, 1)), np.ones((3, 1)), np.array([1]), 24)

    def test_short_shift_window_rejected_and_zero_variance_unknown(self):
        with self.assertRaises(ValueError):
            MOD.compare(np.zeros((10, 1)), np.ones((10, 1)), np.array([1]), 24)
        self.assertTrue(np.isnan(MOD.t_statistic(np.zeros((90, 1)))[0]))


if __name__ == "__main__":
    unittest.main()
