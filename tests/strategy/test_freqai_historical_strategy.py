"""Real strategy methods/Pandas; synthetic forecasts, no training or engine run.

When SDK is absent only its IStrategy constructor and RunMode enum are stubs.
AST loading removes imports for those boundaries, not strategy method bodies.
The optional test imports the actual class against an installed official SDK.
"""
import ast
from copy import deepcopy
from datetime import timedelta
from enum import Enum
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qf.research import freqai_research as F


SDK = importlib.util.find_spec("freqtrade") is not None
if SDK:
    from freqtrade.enums import RunMode as Mode
else:
    class Mode(Enum):
        BACKTEST = "backtest"
        DRY_RUN = "dry_run"
        LIVE = "live"


def method_classes():
    if SDK:
        from producer.freqai_historical_strategy import QFMinuteHistorical
        from producer.freqai_multi_target_strategy import QFMinuteMultiTarget
        return QFMinuteHistorical, QFMinuteMultiTarget
    class StrategyBoundary:
        def __init__(self, config):
            self.config = config
    ns = dict(__name__="historical_methods_test", IStrategy=StrategyBoundary, RunMode=Mode)
    for name, omit in (("freqai_multi_target_strategy.py", {"freqtrade.strategy"}),
            ("freqai_historical_strategy.py", {"freqtrade.enums", "producer.freqai_multi_target_strategy"})):
        tree = ast.parse((ROOT/"producer"/name).read_text())
        tree.body = [node for node in tree.body if not (
            isinstance(node, ast.ImportFrom) and node.module in omit)]
        exec(compile(tree, str(ROOT/"producer"/name), "exec"), ns)
    return ns["QFMinuteHistorical"], ns["QFMinuteMultiTarget"]


def configuration(**changes):
    value = dict(dry_run=True, runmode=Mode.BACKTEST, qf_freqai={}, freqai={},
        qf_freqai_historical=dict(horizon=60, cost_floor_rate="0.0014",
            threshold_multiple=1, holding_mode="fixed"))
    value["qf_freqai_historical"].update(changes)
    return value


class HistoricalMethods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.Historical, cls.Parent = method_classes()

    def frame(self, values=(.003, -.003, .0014, -.0014, float("nan"))):
        dates = pd.date_range("2025-01-01", periods=len(values), freq="min", tz="UTC")
        return pd.DataFrame(dict(date=dates, do_predict=1, qf_model_version="cb_btc_1735689600",
            qf_trained_timestamp=1735689600, qf_recorded_at=0,
            **{"&-return_60m": values}))

    def test_all_rows_both_directions_strict_cost_threshold_and_four_recipes(self):
        original = self.frame(); before = original.copy(deep=True)
        for multiple in (1, 2):
            for holding in ("fixed", "opposite_or_time"):
                with self.subTest(multiple=multiple, holding=holding):
                    config = configuration(threshold_multiple=multiple, holding_mode=holding)
                    strategy = self.Historical(config)
                    result = strategy.populate_entry_trend(original.copy(), {})
                    self.assertEqual(result.enter_long.tolist(), [1, 0, 0, 0, 0])
                    self.assertEqual(result.enter_short.tolist(), [0, 1, 0, 0, 0])
                    self.assertEqual(result.enter_tag.iloc[:2].tolist(), ["freqai_60m"]*2)
                    pd.testing.assert_frame_equal(result[before.columns], before)
        pd.testing.assert_frame_equal(original, before)
        # The second threshold must change signals rather than only identity.
        frame = self.frame((.002, -.002))
        for multiple, flags in ((1, [1, 0]), (2, [0, 0])):
            result = self.Historical(configuration(threshold_multiple=multiple)).populate_entry_trend(frame.copy(), {})
            self.assertEqual(result.enter_long.tolist(), flags)

    def test_available_future_missing_or_unbound_model_rejected_even_below_threshold(self):
        strategy = self.Historical(configuration())
        for column, value in (("qf_trained_timestamp", 1735689661),
                ("qf_trained_timestamp", 0), ("qf_trained_timestamp", float("nan")),
                ("qf_model_version", "UNKNOWN"), ("qf_model_version", None)):
            with self.subTest(column=column, value=value):
                frame = self.frame((.00001,)); frame.loc[0, column] = value
                with self.assertRaisesRegex(ValueError, "historical_prediction_model_time_binding"):
                    strategy.populate_entry_trend(frame, {})
        frame = self.frame((.003,)); frame["qf_trained_timestamp"] = 1735689660
        self.assertEqual(strategy.populate_entry_trend(frame, {}).enter_long.tolist(), [1])

    def test_warmup_and_nonfinite_forecasts_are_not_prediction_or_binding_failures(self):
        strategy = self.Historical(configuration())
        frame = self.frame((.01, float("nan"), float("inf"), float("-inf")))
        frame["qf_model_version"] = "UNKNOWN"; frame["qf_trained_timestamp"] = float("nan")
        frame.loc[0, "do_predict"] = 0
        result = strategy.populate_entry_trend(frame, {})
        self.assertEqual(result.enter_long.tolist(), [0]*4)
        self.assertEqual(result.enter_short.tolist(), [0]*4)
        empty = strategy.populate_entry_trend(self.frame().iloc[:0], {})
        self.assertTrue(empty.empty)

    def test_prefix_causality_no_current_commission_or_funding_reader(self):
        strategy = self.Historical(configuration())
        strategy._paper_signal_costs = lambda *a: self.fail("current costs must not enter historical signals")
        strategy.dp = SimpleNamespace(funding_rate=lambda *a: self.fail("current funding must not be read"))
        frame = self.frame((.003, -.003)); prefix = strategy.populate_entry_trend(frame.copy(), {})
        future = self.frame((.003, -.003, .9, -.9))
        extended = strategy.populate_entry_trend(future, {})
        pd.testing.assert_frame_equal(prefix, extended.iloc[:2])

    def test_residual_correction_waits_for_mature_labels_and_keeps_prefix(self):
        settings=dict(method='MATURED_ERROR_MEAN',lookback_minutes=240,min_completed=3)
        strategy=self.Historical(configuration(residual_calibration=settings))
        frame=self.frame((.003,)*300);frame['close']=100.
        prefix=strategy.populate_entry_trend(frame.iloc[:150].copy(),{})
        # 60m targets become observable at the closing clock of row 60;
        # three completed origins first exist at row 62, never before it.
        self.assertTrue(prefix.qf_forecast_correction.iloc[:62].isna().all())
        self.assertAlmostEqual(prefix.qf_forecast_correction.iloc[62],-.003)
        self.assertEqual(prefix.qf_residual_completed.iloc[62],3)
        self.assertEqual(prefix.enter_long.sum()+prefix.enter_short.sum(),0)
        changed=frame.copy();changed.loc[150:,'close']=10000.
        changed.loc[150:,'&-return_60m']=-.9
        extended=strategy.populate_entry_trend(changed,{})
        pd.testing.assert_frame_equal(prefix,extended.iloc[:150])
        baseline=self.Historical(configuration()).populate_entry_trend(frame.copy(),{})
        self.assertEqual(baseline.enter_long.sum(),len(frame))

    def test_residual_maturity_uses_elapsed_time_and_excludes_missing_predictions(self):
        strategy=self.Historical(configuration(residual_calibration=dict(
            method='MATURED_ERROR_MEAN',lookback_minutes=240,min_completed=1)))
        frame=self.frame((.003,)*125);frame['close']=100.
        frame.loc[1,'do_predict']=0
        frame=frame.drop(index=2)
        result=strategy.populate_entry_trend(frame.copy(),{})
        self.assertEqual(result.loc[60,'qf_residual_completed'],1)
        self.assertEqual(result.loc[61,'qf_residual_completed'],1)
        self.assertEqual(result.loc[62,'qf_residual_completed'],1)
        self.assertEqual(result.loc[63,'qf_residual_completed'],2)
        for change in (dict(method='OTHER',lookback_minutes=10,min_completed=1),
                dict(method='MATURED_ERROR_MEAN',lookback_minutes=10,min_completed=11),
                dict(method='MATURED_ERROR_MEAN',lookback_minutes=True,min_completed=1)):
            with self.assertRaisesRegex(ValueError,'historical_residual_calibration'):
                self.Historical(configuration(residual_calibration=change))

    def snr_settings(self, **changes):
        value = dict(method='MATURED_ERROR_SNR', lookback_minutes=240,
            min_completed=3, snr_threshold=1)
        return dict(value, **changes)

    def snr_frame(self):
        frame = self.frame((.003,)*180); frame['close'] = 100.
        frame.loc[60:64, 'close'] = [101., 103., 102., 99., 101.]
        return frame

    def test_snr_population_scale_and_configured_threshold_gate_both_directions(self):
        for prediction, side in ((.003, 'enter_long'), (-.04, 'enter_short')):
            frame = self.snr_frame(); frame.loc[62, '&-return_60m'] = prediction
            result = self.Historical(configuration(
                residual_calibration=self.snr_settings())).populate_entry_trend(frame.copy(), {})
            # Mature errors .007, .027, .017: mean .017, population sigma sqrt(2*.01**2/3).
            self.assertAlmostEqual(result.qf_forecast_correction.loc[62], .017)
            self.assertAlmostEqual(result.qf_forecast_error_sigma.loc[62], (2*.01**2/3)**.5)
            self.assertTrue(result.qf_forecast_error_sigma.iloc[:62].isna().all())
            self.assertEqual(result.loc[62, side], 1)
            stricter = self.Historical(configuration(residual_calibration=
                self.snr_settings(snr_threshold=3))).populate_entry_trend(frame.copy(), {})
            self.assertEqual(stricter.loc[62, side], 0)
            mean = self.Historical(configuration(residual_calibration=dict(
                method='MATURED_ERROR_MEAN', lookback_minutes=240, min_completed=3)))
            baseline = mean.populate_entry_trend(frame.copy(), {})
            pd.testing.assert_series_equal(baseline.qf_forecast_correction, result.qf_forecast_correction)
            self.assertNotIn('qf_forecast_error_sigma', baseline)
            self.assertEqual(baseline.loc[62, side], 1)

    def test_snr_zero_or_missing_scale_skips_entry_and_does_not_hide_opposite_exit(self):
        frame = self.frame((0.,)*65); frame['close'] = 100.
        frame.loc[60:, '&-return_60m'] = .01
        result = self.Historical(configuration(residual_calibration=self.snr_settings()))
        flat = result.populate_entry_trend(frame.copy(), {})
        self.assertEqual(flat.qf_forecast_error_sigma.loc[62], 0)
        self.assertEqual(flat.enter_long.sum()+flat.enter_short.sum(), 0)
        invalid = frame.copy(); invalid.loc[60:, 'close'] = float('inf')
        invalid = result.populate_entry_trend(invalid, {})
        self.assertTrue(invalid.qf_forecast_error_sigma.isna().all())
        self.assertEqual(invalid.enter_long.sum()+invalid.enter_short.sum(), 0)
        baseline = self.Historical(configuration()).populate_entry_trend(frame.copy(), {})
        self.assertEqual(baseline.enter_long.loc[62], 1)
        strategy = self.Historical(configuration(holding_mode='opposite_or_time',
            residual_calibration=self.snr_settings()))
        source = self.snr_frame()
        entry = strategy.populate_entry_trend(source.copy(), {})
        exits = strategy.populate_exit_trend(source.copy(), {})
        self.assertEqual(entry.enter_long.loc[63], 0)
        self.assertEqual(exits.exit_short.loc[63], 1)

    def test_snr_maturity_uses_time_and_available_original_prediction(self):
        frame = self.frame((.003,)*125); frame['close'] = 100.
        frame.loc[1, 'do_predict'] = 0; frame = frame.drop(index=2)
        frame.loc[60, 'close'] = 101.; frame.loc[63, 'close'] = 102.
        result = self.Historical(configuration(residual_calibration=
            self.snr_settings(min_completed=2))).populate_entry_trend(frame, {})
        self.assertEqual(result.loc[60:63, 'qf_residual_completed'].tolist(), [1, 1, 1, 2])
        self.assertTrue(result.qf_forecast_error_sigma.loc[:62].isna().all())
        self.assertAlmostEqual(result.qf_forecast_error_sigma.loc[63], .005)

    def test_snr_future_suffix_cannot_change_past_statistics_or_entry_flags(self):
        frame = self.snr_frame()
        strategy = self.Historical(configuration(residual_calibration=self.snr_settings()))
        prefix = strategy.populate_entry_trend(frame.iloc[:150].copy(), {})
        frame.loc[150:, 'close'] = 10000.; frame.loc[150:, '&-return_60m'] = -.9
        extended = strategy.populate_entry_trend(frame, {})
        pd.testing.assert_frame_equal(prefix, extended.iloc[:150])

    def test_snr_requires_explicit_finite_positive_numeric_threshold(self):
        for threshold in (0, -1, True, '1', None, float('nan'), float('inf'), 10**400):
            with self.subTest(threshold=threshold), self.assertRaisesRegex(ValueError, 'historical_residual_snr'):
                self.Historical(configuration(residual_calibration=self.snr_settings(snr_threshold=threshold)))
        absent = self.snr_settings(); absent.pop('snr_threshold')
        extra = dict(self.snr_settings(), method='MATURED_ERROR_MEAN')
        for setting in (absent, extra):
            with self.assertRaisesRegex(ValueError, 'historical_residual_calibration'):
                self.Historical(configuration(residual_calibration=setting))

    def test_sdk_model_can_be_constructed_before_start_sets_live(self):
        strategy = self.Historical(configuration())
        class StartingModel:
            def start(self, frame, metadata, owner):
                self.live = False
                return frame
        strategy.freqai = StartingModel()
        frame = self.frame((.003,))
        self.assertIs(strategy.populate_indicators(frame, {'pair':'BTC/USDT:USDT'}),frame)

    def test_fixed_parent_time_exit_and_opposite_available_prediction(self):
        for mode in ("fixed", "opposite_or_time"):
            strategy = self.Historical(configuration(holding_mode=mode))
            # Opposite valid predictions may close below the entry threshold.
            result = strategy.populate_exit_trend(self.frame((-.0001, .0001, 0)), {})
            self.assertEqual(result.exit_long.tolist(), [1, 0, 0] if mode!="fixed" else [0]*3)
            self.assertEqual(result.exit_short.tolist(), [0, 1, 0] if mode!="fixed" else [0]*3)
            opened = pd.Timestamp("2025-01-01T00:01Z").to_pydatetime()
            trade = SimpleNamespace(enter_tag="freqai_60m", open_date_utc=opened)
            self.assertIsNone(strategy.custom_exit("BTC/USDT:USDT", trade,
                opened+timedelta(minutes=60,microseconds=-1), 1, 0))
            self.assertEqual(strategy.custom_exit("BTC/USDT:USDT", trade,
                opened+timedelta(minutes=60), 1, 0), "freqai_horizon_due")

    def test_mode_costs_recipe_and_baseline_rejections(self):
        for mode, dry_run in ((Mode.DRY_RUN, True), (Mode.LIVE, True), (Mode.BACKTEST, False),
                (None, True), ("backtest", True)):
            config = configuration(); config.update(runmode=mode, dry_run=dry_run)
            with self.subTest(mode=mode, dry_run=dry_run), self.assertRaisesRegex(ValueError, "historical_backtest_only"):
                self.Historical(config)
        for changes in (dict(cost_floor_rate=None), dict(cost_floor_rate="UNKNOWN"), dict(cost_floor_rate=0),
                dict(cost_floor_rate="-0.01"), dict(cost_floor_rate="NaN"), dict(cost_floor_rate="Infinity"),
                dict(threshold_multiple=1.5), dict(threshold_multiple=True), dict(horizon=240),
                dict(holding_mode="adaptive")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.Historical(configuration(**changes))
        config = configuration(); config["qf_freqai"]["rule_baseline"] = True
        with self.assertRaisesRegex(ValueError, "historical_configuration"):
            self.Historical(config)

    def test_parent_pipeline_features_targets_and_stop_are_reused(self):
        strategy = self.Historical(configuration())
        self.assertIs(self.Historical.feature_engineering_standard, self.Parent.feature_engineering_standard)
        self.assertIs(self.Historical.set_freqai_targets, self.Parent.set_freqai_targets)
        self.assertEqual(strategy.stoploss, self.Parent.stoploss)
        frame = self.frame(); calls = []
        strategy.freqai = SimpleNamespace(live=False, start=lambda *args: calls.append(args) or frame)
        with patch.object(F, "paper_commission_costs", side_effect=AssertionError("no current cost API")):
            self.assertIs(strategy.populate_indicators(frame, {"pair":"BTC/USDT:USDT"}), frame)
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0][2], strategy)
        strategy.freqai.live = True
        with self.assertRaisesRegex(ValueError, "historical_backtest_only"):
            strategy.populate_indicators(frame, {})
        bars = pd.DataFrame(dict(date=pd.date_range("2024-12-17", periods=400, freq="min", tz="UTC"),
            open=100., high=101., low=99., close=100., volume=1.))
        features = strategy.feature_engineering_standard(bars.copy(), {})
        targets = strategy.set_freqai_targets(bars.copy(), {})
        self.assertEqual(set(F.AFFINE_FEATURES), {c for c in features if c.startswith("%-")})
        self.assertEqual(set(F.AFFINE_LABELS), {c for c in targets if c.startswith("&-")})


@unittest.skipUnless(SDK, "official SDK absent; actual SDK constructor not tested")
class OfficialSDKContract(unittest.TestCase):
    def test_cache_reader_cannot_fit_train_or_predict_on_a_miss(self):
        from producer.freqai.QFCachedPredictionReader import QFCachedPredictionReader
        reader=QFCachedPredictionReader.__new__(QFCachedPredictionReader)
        for method in ('fit','train','predict'):
            with self.subTest(method=method),self.assertRaisesRegex(ValueError,'prediction_cache_miss'):
                getattr(reader,method)()

    def test_actual_import_constructor_and_parent_pipeline(self):
        from freqtrade.enums import RunMode
        from producer.freqai_historical_strategy import QFMinuteHistorical
        from producer.freqai_multi_target_strategy import QFMinuteMultiTarget
        config = configuration(); config["runmode"] = RunMode.BACKTEST
        strategy = QFMinuteHistorical(config)
        self.assertIs(QFMinuteHistorical.feature_engineering_standard, QFMinuteMultiTarget.feature_engineering_standard)
        self.assertIsInstance(strategy, QFMinuteMultiTarget)
        config = deepcopy(config); config["runmode"] = RunMode.DRY_RUN
        with self.assertRaisesRegex(ValueError, "historical_backtest_only"):
            QFMinuteHistorical(config)


if __name__ == "__main__":
    unittest.main()
