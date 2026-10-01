import importlib.util
import itertools
import sys
import types
import unittest
from pathlib import Path

import pandas as pd

fake = types.ModuleType("freqtrade.strategy")
fake.IStrategy = object
sys.modules.setdefault("freqtrade", types.ModuleType("freqtrade"))
sys.modules.setdefault("freqtrade.strategy", fake)
path = Path(__file__).resolve().parents[1] / "research/FundingCarryTemplate.py"
spec = importlib.util.spec_from_file_location("strategy_candidate", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Provider:
    def __init__(self, funding):
        self.funding = funding

    def get_pair_dataframe(self, *args, **kwargs):
        return self.funding.copy()


class CausalityTests(unittest.TestCase):
    def setUp(self):
        dates = pd.date_range("2026-04-01", periods=720, freq="h", tz="UTC")
        self.price = pd.DataFrame({"date": dates, "open": 100.0, "high": 101.0,
                                   "low": 99.0, "close": 100.0, "volume": 1000.0})
        self.funding = pd.DataFrame({"date": dates[::8], "open": 0.0001})
        self.strategy = module.FundingCarryTemplate()
        self.strategy.dp = Provider(self.funding)

    def output(self, prices=None, funding=None):
        self.strategy.dp = Provider(self.funding if funding is None else funding)
        indicators = self.strategy.populate_indicators(self.price if prices is None else prices, {"pair": "BNB/USDT:USDT"})
        return self.strategy.populate_entry_trend(indicators, {"pair": "BNB/USDT:USDT"})

    def test_prefix_invariance(self):
        full = self.output()
        for cutoff in (55, 180, 350, 540):
            earlier = self.output(self.price.iloc[:cutoff].copy(), self.funding[self.funding.date <= self.price.iloc[cutoff-1].date])
            for key in ("carry_rate", "carry_budget", "trend_168h", "enter_short", "enter_long"):
                pd.testing.assert_series_equal(full[key].iloc[:cutoff], earlier[key], check_names=False)

    def test_future_rate_mutation_cannot_change_past(self):
        original = self.output()
        future = self.funding.copy()
        future.loc[future.date >= self.price.iloc[300].date, "open"] = -0.95
        changed = self.output(funding=future)
        pd.testing.assert_series_equal(original["carry_rate"].iloc[:300], changed["carry_rate"].iloc[:300])

    def test_settlement_not_same_bar_available(self):
        rate = self.funding.copy()
        rate.loc[4, "open"] = 0.02
        changed = self.output(funding=rate)
        self.assertAlmostEqual(changed.iloc[32].carry_rate, 0.0001)
        self.assertGreater(changed.iloc[33].carry_rate, 0.001)

    def test_missing_event_not_stale_carried(self):
        gap = self.funding.drop(index=10)
        output = self.output(funding=gap)
        self.assertTrue(pd.isna(output.iloc[81].carry_rate))
        self.assertTrue(output.iloc[81:105].carry_rate.isna().all())

    def test_duplicate_settlement_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_funding"):
            self.output(funding=pd.concat([self.funding, self.funding.iloc[[5]]]))

    def test_unordered_price_rejected(self):
        with self.assertRaisesRegex(ValueError, "time_identity"):
            self.output(prices=self.price.iloc[::-1])

    def test_price_gap_rejected(self):
        with self.assertRaisesRegex(ValueError, "cadence"):
            self.output(prices=self.price.drop(index=10))

    def test_explicit_timezone_conversion_equivalent(self):
        original = self.output()
        price = self.price.copy()
        price["date"] = price["date"].dt.tz_convert("Asia/Shanghai")
        funding = self.funding.copy()
        funding["date"] = funding["date"].dt.tz_convert("Asia/Shanghai")
        pd.testing.assert_frame_equal(original, self.output(price, funding))

    def test_known_budget_control_and_branch_differ(self):
        carry = self.output()
        self.strategy.MODE = "baseline"
        baseline = self.output()
        self.assertGreater(int(baseline.enter_short.sum()), 0)
        self.strategy.MODE = "carry"
        self.strategy.HOLD_HOURS = 336
        longer = self.output()
        self.assertTrue((longer.carry_budget.dropna() == carry.carry_budget.dropna() * 2).all())

    def test_all_native_date_units_are_lossless_and_equivalent(self):
        expected = self.output()
        for left, right in itertools.product(("ms", "us", "ns"), repeat=2):
            with self.subTest(price=left, funding=right):
                price, funding = self.price.copy(), self.funding.copy()
                price["date"] = price["date"].astype("datetime64[" + left + ", UTC]")
                funding["date"] = funding["date"].astype("datetime64[" + right + ", UTC]")
                actual = self.output(price, funding)
                self.assertEqual(str(actual.date.dtype), "datetime64[ns, UTC]")
                self.assertEqual(str(actual.available_at.dtype), "datetime64[ns, UTC]")
                pd.testing.assert_frame_equal(expected, actual)
                self.assertEqual(str(price.date.dtype), "datetime64[" + left + ", UTC]")
                self.assertEqual(str(funding.date.dtype), "datetime64[" + right + ", UTC]")

    def test_nanosecond_information_boundary_not_rounded(self):
        expected = self.output()
        price, funding = self.price.copy(), self.funding.copy()
        price["date"] = price["date"].astype("datetime64[ns, UTC]") + pd.Timedelta(1, unit="ns")
        funding["date"] = funding["date"].astype("datetime64[ns, UTC]") + pd.Timedelta(2, unit="ns")
        actual = self.output(price, funding)
        pd.testing.assert_series_equal(actual.date, price.date)
        self.assertTrue(pd.isna(actual.iloc[25].carry_rate))
        self.assertFalse(pd.isna(expected.iloc[25].carry_rate))
        self.assertEqual(actual.available_at.dropna().iloc[0].nanosecond, 2)

    def test_nat_is_rejected_not_filled_or_dropped(self):
        for column in ("price", "funding"):
            for unit in ("ms", "us", "ns"):
                with self.subTest(column=column, unit=unit):
                    price, funding = self.price.copy(), self.funding.copy()
                    frame = price if column == "price" else funding
                    frame["date"] = frame["date"].astype("datetime64[" + unit + ", UTC]")
                    frame.loc[5, "date"] = pd.NaT
                    with self.assertRaises(ValueError):
                        self.output(price, funding)

    def test_unordered_funding_sorts_without_changing_signals(self):
        funding = self.funding.iloc[::-1].copy()
        funding["date"] = funding["date"].astype("datetime64[us, UTC]")
        pd.testing.assert_frame_equal(self.output(), self.output(funding=funding))

    def test_mixed_units_prefix_invariance(self):
        price, funding = self.price.copy(), self.funding.copy()
        price["date"] = price["date"].astype("datetime64[ms, UTC]")
        funding["date"] = funding["date"].astype("datetime64[us, UTC]")
        full = self.output(price, funding)
        for cutoff in (55, 180, 350, 540):
            earlier = self.output(price.iloc[:cutoff], funding[funding.date <= price.iloc[cutoff - 1].date])
            pd.testing.assert_frame_equal(full.iloc[:cutoff], earlier)

    def test_ms_us_legacy_failure_reproduces(self):
        previous = path.parents[1] / "strategy-compat/preimage/FundingCarryTemplate.py"
        spec = importlib.util.spec_from_file_location("legacy_strategy", previous)
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        instance = legacy.FundingCarryTemplate()
        funding, price = self.funding.copy(), self.price.copy()
        funding["date"] = funding["date"].astype("datetime64[us, UTC]")
        price["date"] = price["date"].astype("datetime64[ms, UTC]")
        instance.dp = Provider(funding)
        with self.assertRaises(pd.errors.MergeError):
            instance.populate_indicators(price, {"pair": "BNB/USDT:USDT"})


if __name__ == "__main__":
    unittest.main()
