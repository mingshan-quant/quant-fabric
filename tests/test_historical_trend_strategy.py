"""Synthetic closed bars/independent EMA recurrence; no engine or alpha run.

Use the real SDK class whenever installed. Otherwise only IStrategy's
constructor and RunMode enum are substituted while compiling the actual file.
"""
import ast
from enum import Enum
import importlib.util
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SDK = importlib.util.find_spec("freqtrade") is not None
if SDK:
    from freqtrade.enums import RunMode as Mode
    from producer.historical_trend_strategy import QFHistoricalTrend as Strategy
else:
    class Mode(Enum):
        BACKTEST = "backtest"
        DRY_RUN = "dry_run"
        LIVE = "live"
    class StrategyBoundary:
        def __init__(self, config):
            self.config = config
    source = ROOT/"producer/historical_trend_strategy.py"
    tree = ast.parse(source.read_text())
    tree.body = [node for node in tree.body if not (
        isinstance(node, ast.ImportFrom) and node.module in ("freqtrade.enums", "freqtrade.strategy"))]
    namespace = dict(__name__="historical_trend_methods_test", IStrategy=StrategyBoundary, RunMode=Mode)
    exec(compile(tree, str(source), "exec"), namespace)
    Strategy = namespace["QFHistoricalTrend"]


def config(timeframe="4h", pair=(20, 80)):
    return dict(dry_run=True, runmode=Mode.BACKTEST, timeframe=timeframe,
        qf_trend_history=dict(fast=pair[0], slow=pair[1]))


def bars(timeframe="4h", values=None):
    values = list(values) if values is not None else [100+i*.1 for i in range(450)]+[144.9-i*.2 for i in range(450)]
    return pd.DataFrame(dict(date=pd.date_range("2024-01-01", periods=len(values),
        freq="4h" if timeframe=="4h" else "24h", tz="UTC"), close=values))


def recurrence(values, span):
    """Scalar recursive EMA, independent of Pandas ewm/strategy implementation."""
    alpha = 2/(span+1); state = None; result = []
    for i, value in enumerate(values):
        state = value if state is None else (1-alpha)*state+alpha*value
        result.append(state if i+1>=span else np.nan)
    return result


class HistoricalTrend(unittest.TestCase):
    def analyze(self, strategy, frame):
        return strategy.populate_exit_trend(strategy.populate_entry_trend(
            strategy.populate_indicators(frame.copy(), {}), {}), {})

    def test_four_settings_whole_frame_and_independent_ema_oracle(self):
        paths = {}
        for timeframe in ("4h", "1d"):
            for pair in ((20, 80), (50, 200)):
                with self.subTest(timeframe=timeframe, pair=pair):
                    strategy = Strategy(config(timeframe, pair))
                    frame = bars(timeframe, values=[100+i*.1 for i in range(1800)]
                        + [279.9-i*.1 for i in range(1800)])
                    result = self.analyze(strategy, frame)
                    self.assertEqual(strategy.timeframe, timeframe)
                    self.assertEqual((strategy.startup_candle_count, strategy.stoploss), (1500, -.10))
                    self.assertTrue(strategy.can_short); self.assertEqual(strategy.minimal_roi, {})
                    for column, span in zip(("ema_fast", "ema_slow"), pair):
                        np.testing.assert_allclose(result[column], recurrence(frame.close, span), rtol=1e-12, equal_nan=True)
                    self.assertGreater(result.enter_long.iloc[1500:-1].sum(), 0)
                    self.assertGreater(result.enter_short.iloc[1500:-1].sum(), 0)
                    self.assertTrue((result.enter_long+result.enter_short).le(1).all())
                    pd.testing.assert_series_equal(result.exit_long, result.enter_short, check_names=False)
                    pd.testing.assert_series_equal(result.exit_short, result.enter_long, check_names=False)
                    self.assertEqual(set(result.enter_tag.dropna()), {f"historical_trend_{pair[0]}_{pair[1]}"})
                    pd.testing.assert_frame_equal(result[frame.columns], frame)
                    paths[timeframe, pair] = result.enter_short
            self.assertTrue((paths[timeframe, (20, 80)] != paths[timeframe, (50, 200)]).any())

    def test_appending_or_changing_future_cannot_change_the_past(self):
        for timeframe in ("4h", "1d"):
            for pair in ((20, 80), (50, 200)):
                strategy = Strategy(config(timeframe, pair)); frame = bars(timeframe)
                prefix = self.analyze(strategy, frame.iloc[:500])
                extended = self.analyze(strategy, frame)
                pd.testing.assert_frame_equal(prefix, extended.iloc[:500])
                changed = frame.copy(); changed.loc[500:, "close"] = np.arange(400)*999+1
                pd.testing.assert_frame_equal(prefix, self.analyze(strategy, changed).iloc[:500])

    def test_equal_emas_small_samples_and_nan_warmup_do_not_signal(self):
        for pair in ((20, 80), (50, 200)):
            strategy = Strategy(config(pair=pair))
            for values in ([], range(1, pair[1]), [100.]*300,
                    [np.nan]*40+list(range(1, pair[1]))):
                result = self.analyze(strategy, bars(values=values))
                self.assertEqual(int(result[["enter_long", "enter_short", "exit_long", "exit_short"]].to_numpy().sum()), 0)
            values = list(range(1, 251))+[np.nan, np.inf, -np.inf]
            result = self.analyze(strategy, bars(values=values))
            self.assertTrue(result[["ema_fast", "ema_slow"]].tail(3).isna().all().all())
            self.assertEqual(int(result[["enter_long", "enter_short", "exit_long", "exit_short"]].tail(3).to_numpy().sum()), 0)

    def test_only_backtest_valid_timeframes_and_exact_frozen_parameter_pairs(self):
        for mode, dry in ((Mode.LIVE, True), (Mode.DRY_RUN, True), (Mode.BACKTEST, False), (None, True), ("backtest", True)):
            setting = config(); setting.update(runmode=mode, dry_run=dry)
            with self.subTest(mode=mode, dry_run=dry), self.assertRaisesRegex(ValueError, "historical_trend_backtest_only"):
                Strategy(setting)
        for timeframe, pair in (("1h", (20,80)), ("5m", (20,80)), ("4h", (20,200)),
                ("1d", (20.,80)), ("4h", (True,80))):
            with self.subTest(timeframe=timeframe, pair=pair), self.assertRaisesRegex(ValueError, "historical_trend_configuration"):
                Strategy(config(timeframe, pair))
        setting = config(); setting["qf_trend_history"]["unknown"] = 1
        with self.assertRaisesRegex(ValueError, "historical_trend_configuration"):
            Strategy(setting)

    def test_callbacks_reject_mode_changes_without_clock_or_network(self):
        strategy = Strategy(config()); frame = self.analyze(strategy, bars())
        strategy.config["runmode"] = Mode.LIVE
        for method in (strategy.populate_indicators, strategy.populate_entry_trend, strategy.populate_exit_trend):
            with self.assertRaisesRegex(ValueError, "historical_trend_backtest_only"):
                method(frame.copy(), {})


if __name__ == "__main__":
    unittest.main()
