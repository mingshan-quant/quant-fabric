"""Hand-derived synthetic path oracles; no market data or economic qualification.

The permitted input window is outside this API: a future timestamp jump below
tests a broken fixed grid, not proof that an entire future window is rejected.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
import math
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import research_evaluation as evaluation


def text(value):
    with localcontext() as context:
        context.prec = 80
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def path(returns, *, step=3600, capital=Fraction(1000)):
    """Exact rational mark-to-market path; cash includes the idle allocation."""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    equity = capital
    rows = []
    for index, rate in enumerate([None, *returns]):
        if rate is not None:
            equity *= 1 + rate
        rows.append(dict(at=(start + timedelta(seconds=index * step)).isoformat().replace("+00:00", "Z"),
            basis="PRE_INITIAL_EVENTS_FLAT_CAPITAL" if index == 0 else "POST_ALL_EVENTS_AT_GRID_TIME",
            equity_usdt=text(equity), recorded_cash_usdt=text(capital),
            return_on_previous_equity="UNKNOWN" if rate is None else text(rate), missing=[]))
    return rows


def stats(rows, *, step=3600, block=2, samples=64, seed=20261118, **kwargs):
    return evaluation.path_statistics(rows, grid_step_seconds=step, block_periods=block,
                                      bootstrap_samples=samples, seed=seed, **kwargs)


class ResearchSharpe(unittest.TestCase):
    def assert_unknown(self, result, reason=None):
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertFalse(result["ranking_allowed"])
        self.assertTrue(result["reason"])
        self.assertEqual(result["sharpe_lower_5pct"], "UNKNOWN")
        if reason is not None:
            self.assertEqual(result["reason"], reason)

    def test_alternating_blocks_have_the_hand_derived_point_and_identical_lower_bound(self):
        # Eight returns: mean=+/-1/40, sample variance=9/1400, S^2=7/72.
        # Any contiguous L=2 block has one of each return, including odd starts.
        cases = (([Fraction(1, 10), Fraction(-1, 20)] * 4, 1, Fraction(1, 20)),
                 ([Fraction(1, 20), Fraction(-1, 10)] * 4, -1,
                  1 - Fraction(189, 200) ** 4 / Fraction(21, 20)))
        for returns, sign, drawdown in cases:
            with self.subTest(sign=sign):
                rows = path(returns); original = deepcopy(rows)
                result = stats(rows)
                expected = sign * math.sqrt(float(Fraction(7, 72)) * 365 * 24)
                self.assertEqual(result["status"], "SUPPLIED_PATH_STATISTICS_ONLY")
                self.assertFalse(result["ranking_allowed"])
                self.assertEqual((result["observations"], result["undefined_bootstrap_samples"]), (8, 0))
                self.assertAlmostEqual(float(result["point_sharpe"]), expected, places=10)
                self.assertAlmostEqual(float(result["sharpe_lower_5pct"]), expected, places=10)
                self.assertAlmostEqual(float(result["max_drawdown_on_grid"]), float(drawdown), places=12)
                self.assertEqual(rows, original)

    def test_type7_interpolates_the_entire_seeded_sample_without_using_global_random(self):
        # Seed 0 starts: [1,1, 0,1, 2,1, 1,1]. The four unannualized
        # scores are [sqrt(3)/2, 0, sqrt(3/2), sqrt(3)/2]. Type7's
        # 5% index is .15, hence q=.15*sqrt(3)/2=3*sqrt(3)/40.
        rows = path([Fraction(-1, 10), Fraction(0), Fraction(1, 10), Fraction(1, 5)])
        global_state = random.getstate()
        result = stats(rows, samples=4, seed=0)
        self.assertEqual(random.getstate(), global_state)
        self.assertEqual(result["status"], "SUPPLIED_PATH_STATISTICS_ONLY")
        self.assertEqual(result["undefined_bootstrap_samples"], 0)
        expected = 3 * math.sqrt(3 * 365 * 24) / 40
        self.assertAlmostEqual(float(result["sharpe_lower_5pct"]), expected, places=10)
        self.assertEqual(stats(rows, samples=4, seed=0), result)

    def test_annualization_uses_the_grid_and_full_capital_scaling_preserves_statistics(self):
        returns = [Fraction(1, 10), Fraction(-1, 20)] * 4
        hourly = stats(path(returns))
        daily = stats(path(returns, step=86400), step=86400)
        scaled = stats(path(returns, capital=Fraction(7000)))
        for key in ("point_sharpe", "sharpe_lower_5pct"):
            self.assertAlmostEqual(float(hourly[key]), float(daily[key]) * math.sqrt(24), places=10)
            self.assertAlmostEqual(float(hourly[key]), float(scaled[key]), places=10)
        self.assertAlmostEqual(float(hourly["max_drawdown_on_grid"]), float(scaled["max_drawdown_on_grid"]), places=12)

    def test_returns_are_recomputed_from_total_equity_not_cash_or_supplied_return(self):
        rows = path([Fraction(1, 10), Fraction(-1, 20)] * 4)
        original = stats(rows)
        for row in rows[1:]:
            row["recorded_cash_usdt"] = "1"  # A margin/cash subtotal cannot replace total equity.
            row["return_on_previous_equity"] = "99999"  # Derived input is not the oracle.
        result = stats(rows)
        self.assertEqual(result["status"], "SUPPLIED_PATH_STATISTICS_ONLY")
        for key in ("point_sharpe", "sharpe_lower_5pct", "max_drawdown_on_grid"):
            self.assertAlmostEqual(float(result[key]), float(original[key]), places=12)

    def test_unknown_missing_or_nonpositive_points_and_grid_breaks_are_not_dropped(self):
        original = path([Fraction(1, 10), Fraction(-1, 20)] * 4)
        variants = {}
        rows = deepcopy(original); del rows[2]; variants["missing_grid_point"] = rows
        rows = deepcopy(original); del rows[2]["at"]; variants["missing_time"] = rows
        rows = deepcopy(original); rows[2]["equity_usdt"] = "UNKNOWN"; variants["unknown_equity"] = rows
        rows = deepcopy(original); rows[2]["missing"] = ["MARK_ORIGINAL_MISSING"]; variants["missing_evidence"] = rows
        rows = deepcopy(original); rows[2]["gaps"] = ["COMMON_TIME_OPEN_PRICE_MISSING"]; variants["native_gap"] = rows
        rows = deepcopy(original); rows[-1]["at"] = "2099-01-01T00:08:00Z"; variants["future_grid_jump"] = rows
        rows = deepcopy(original); rows[0]["basis"] = "POST_ALL_EVENTS_AT_GRID_TIME"; variants["missing_initial_basis"] = rows
        for value in ("0", "-1"):
            rows = deepcopy(original); rows[2]["equity_usdt"] = value; variants["nonpositive_"+value] = rows
        for name, rows in variants.items():
            with self.subTest(case=name):
                self.assert_unknown(stats(rows))

    def test_cash_baseline_and_nonzero_constant_returns_have_no_finite_sharpe(self):
        self.assert_unknown(stats(path([Fraction(0)] * 8)), "FLAT_CASH_BASELINE_EXCLUDED")
        self.assert_unknown(stats(path([Fraction(1, 10)] * 8)), "ZERO_SAMPLE_VARIANCE")

    def test_any_undefined_bootstrap_keeps_the_result_unknown_instead_of_dropping_samples(self):
        # Starts 1,1 are the first seed-0 draw. Each selects [0,0], so that
        # resample has zero variance although the original path is nonconstant.
        result = stats(path([Fraction(0), Fraction(0), Fraction(0), Fraction(1, 10)]), seed=0)
        self.assert_unknown(result, "BOOTSTRAP_UNDEFINED_SAMPLES")
        self.assertGreater(result["undefined_bootstrap_samples"], 0)
        self.assertLessEqual(result["undefined_bootstrap_samples"], 64)

    def test_insufficient_coverage_does_not_silently_shorten_blocks(self):
        result = stats(path([Fraction(1, 10), Fraction(-1, 20), Fraction(1, 10)]))
        self.assert_unknown(result, "INSUFFICIENT_BLOCK_COVERAGE")

    def test_is_scale_uses_committed_equity_sample_volatility_and_only_plans_quantity(self):
        # Sample variance=9/1400; hourly annual variance=(9/1400)*8760=1971/35.
        # The multiplier plans a NEW engine execution, never a scaled realized PnL.
        with localcontext() as context:
            context.prec = 60
            volatility = (Decimal(1971)/Decimal(35)).sqrt()
            multiplier = Decimal("0.2")/volatility
        for capital, use in ((Fraction(1000), "IS_ENGINEERING"), (Fraction(7000), "PREREGISTERED_IS")):
            with self.subTest(capital=capital, data_use=use):
                rows = path([Fraction(1, 10), Fraction(-1, 20)]*4, capital=capital)
                original = deepcopy(rows)
                result = evaluation.is_risk_scale(rows, grid_step_seconds=3600,
                    target_annual_volatility="0.2", data_use=use)
                self.assertEqual(result["status"], "IS_SCALE_PLAN_ONLY")
                self.assertAlmostEqual(float(result["observed_annualized_volatility"]), float(volatility), places=10)
                self.assertEqual(Decimal(str(result["target_annualized_volatility"])), Decimal("0.2"))
                self.assertAlmostEqual(float(result["planned_multiplier"]), float(multiplier), places=12)
                self.assertFalse(result["applied"]); self.assertFalse(result["ranking_allowed"])
                self.assertEqual(rows, original)

    def test_native_prebar_and_terminal_force_exit_require_their_explicit_convention(self):
        convention = "NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT"
        rows = path([Fraction(1, 10), Fraction(-1, 20)]*4)
        for row in rows[1:-1]:
            row["basis"] = "PRE_CURRENT_TIME_EVENTS_AT_OPEN"
        rows[-1]["basis"] = "POST_NATIVE_FORCE_EXIT_AT_END"
        self.assert_unknown(stats(rows))  # Default POST_ALL_GRID_EVENTS cannot relabel these points.
        native = stats(rows, valuation_convention=convention)
        self.assertEqual(native["status"], "SUPPLIED_PATH_STATISTICS_ONLY")
        self.assertEqual(native["valuation_convention"], convention)
        self.assertAlmostEqual(float(native["point_sharpe"]), math.sqrt(float(Fraction(7, 72))*8760), places=10)
        options = dict(grid_step_seconds=3600, target_annual_volatility="0.2", valuation_convention=convention)
        planned = evaluation.is_risk_scale(rows, **options)
        self.assertEqual(planned["status"], "IS_SCALE_PLAN_ONLY")
        self.assertEqual(planned["valuation_convention"], convention)
        rows[-1]["basis"] = "POST_ALL_EVENTS_AT_GRID_TIME"
        self.assert_unknown(stats(rows, valuation_convention=convention))
        self.assertEqual(evaluation.is_risk_scale(rows, **options)["status"], "UNKNOWN")

    def test_is_scale_rejects_oos_cash_gaps_and_invalid_target_without_a_multiplier(self):
        good = path([Fraction(1, 10), Fraction(-1, 20)]*4)
        gap = deepcopy(good); del gap[2]
        unknown = deepcopy(good); unknown[2]["equity_usdt"] = "UNKNOWN"
        missing = deepcopy(good); missing[2]["missing"] = ["OBSERVATION_MISSING"]
        native_gap = deepcopy(good); native_gap[2]["gaps"] = ["COMMON_TIME_OPEN_PRICE_MISSING"]
        cases = [(good, {"data_use": use}) for use in ("OOS", "SHADOW")]
        cases += [(rows, {}) for rows in (path([Fraction(0)]*8), path([Fraction(1, 10)]*8),
                                          gap, unknown, missing, native_gap)]
        cases += [(good, {"target_annual_volatility": target}) for target in ("0", "NaN")]
        for index, (rows, options) in enumerate(cases):
            with self.subTest(case=index):
                parameters = dict(grid_step_seconds=3600, target_annual_volatility="0.2")
                parameters.update(options)
                result = evaluation.is_risk_scale(rows, **parameters)
                self.assertEqual(result["status"], "UNKNOWN")
                self.assertTrue(result["reason"])
                self.assertEqual(result["planned_multiplier"], "UNKNOWN")
                self.assertFalse(result["applied"]); self.assertFalse(result["ranking_allowed"])


if __name__ == "__main__":
    unittest.main()
