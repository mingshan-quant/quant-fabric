"""The generated return subset keeps the requested clock and cost assumptions."""

from copy import deepcopy
from datetime import datetime, timezone
from gzip import compress
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from freqtrade.enums import RunMode
import numpy as np
import pandas as pd

from producer.backtest_observation import precise_sdk_json_candles
from producer.historical_return_strategy import QFHistoricalReturn, cost_breakdown, from_candidate
from qf.research.generated_history_supply import _configured_member, _screen_milliseconds, _screen_signal


def fixture_candidate():
    return dict(grammar_version="typed_expression/v1", cross_sectional=False, baseline="flat",
                observation_clock_seconds=3600, decision_delay_seconds=3600,
                data_visibility_policy="closed_and_available_at_decision_no_future_revisions",
                expression=dict(op="gt", args=[
                    dict(op="past_return", duration_seconds=3600, args=[dict(op="field", name="close")]),
                    dict(op="const", type="ratio", value=0.2)]),
                holding_rule=dict(kind="elapsed_duration", duration_seconds=3600, label_window_seconds=3600,
                                  expiry_policy="censor", unfilled_exit_policy="unresolved"))


def test_point_in_time_entry_restriction_agrees_in_fine_and_coarse_paths():
    dates = pd.date_range("2025-01-06T00:00:00Z", periods=16, freq="h")
    stamps = dates.as_unit("ms").asi8
    symbol = "FTMUSDT"
    candidate = dict(fixture_candidate(), symbol=symbol)
    start, end = "2025-01-06T02:00:00Z", "2025-01-06T15:00:00Z"
    cutoff = "2025-01-06T08:30:00Z"
    intervals = [dict(symbol=symbol, start="2025-01-05T00:00:00Z", end=cutoff)]
    wire = json.dumps(dict(membership_intervals=intervals, coverage="UNKNOWN"),
                      sort_keys=True, separators=(",", ":")).encode()
    candidate["dependency_membership_intervals"] = intervals
    candidate["frozen_context"] = dict(split={"windows": [dict(start=start, end=end)]},
                                       universe_content_sha256=sha256(wire).hexdigest())
    settings = dict(from_candidate(candidate), end=end)
    price = 100 * 1.4**np.arange(len(stamps))
    frame = pd.DataFrame(dict(date=dates, open=price, high=price, low=price, close=price, volume=1))
    data = frame[["open", "high", "low", "close"]].to_numpy()
    strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST, timeframe="1h",
                                        qf_return_history=settings))
    native = strategy.populate_entry_trend(strategy.populate_indicators(frame, {}), {})
    native_open = native["enter_long"].shift(1, fill_value=0).astype(bool).to_numpy(copy=True)
    native_open &= stamps >= _screen_milliseconds(start) + 3_600_000
    coarse_open = _screen_signal(stamps, data, settings, _screen_milliseconds(start), _screen_milliseconds(end))
    assert np.array_equal(native_open, coarse_open)
    assert coarse_open[8] and not coarse_open[9:].any()
    assert strategy.custom_exit("FTM/USDT:USDT", SimpleNamespace(open_date_utc=dates[8]), dates[9],
                                1.0, 0.0) == "historical_return_duration"


def near_high_candidate(hours=2):
    candidate = fixture_candidate()
    candidate['expression'] = dict(op='gte', args=[
        dict(op='safe_div', zero_policy='unresolved', args=[dict(op='field', name='close'),
             dict(op='rolling_max', duration_seconds=hours * 3600,
                  args=[dict(op='field', name='high')])]),
        dict(op='const', type='ratio', value=.95)])
    return candidate


def volume_candidate(hours=3, threshold=2):
    candidate = fixture_candidate()
    candidate['expression'] = dict(op='gt', args=[
        dict(op='safe_div', zero_policy='unresolved', args=[dict(op='field', name='volume'),
             dict(op='rolling_mean', duration_seconds=hours * 3600,
                  args=[dict(op='field', name='volume')])]),
        dict(op='const', type='ratio', value=threshold)])
    return candidate


class GeneratedReturnTests(unittest.TestCase):
    def test_sdk_loader_uses_exact_candle_boundaries_and_restores_original_reader(self):
        from freqtrade.data.history.datahandlers import jsondatahandler as data
        from freqtrade.enums import CandleType
        from freqtrade.optimize.backtesting import Backtesting, HIGH_IDX, LOW_IDX

        pair, timeframe, kind = 'DOGE/USDT:USDT', '1h', CandleType.FUTURES
        original = data.read_json
        with TemporaryDirectory() as temp:
            root = Path(temp)
            handler = data.JsonGzDataHandler(root)
            path = handler._pair_data_filename(root, pair, timeframe, kind)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(compress(b'[[1751443200000,0.160770,0.161880,0.160770,0.161400,189389174]]'))
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                with precise_sdk_json_candles():
                    price = handler._ohlcv_load(pair, timeframe, None, kind).iloc[0]
                    self.assertEqual(price['open'], 0.16077)
                    values = [None] * (max(HIGH_IDX, LOW_IDX) + 1)
                    values[LOW_IDX], values[HIGH_IDX] = price['low'], price['high']
                    self.assertTrue(Backtesting._get_order_filled(None, 0.16077, tuple(values)))
                    self.assertFalse(Backtesting._get_order_filled(None, 0.16076, tuple(values)))
                    raise RuntimeError('interrupted')
        self.assertIs(data.read_json, original)

    def test_coarse_block_identity_keeps_economic_inputs_and_ignores_only_compatible_coords(self):
        config = dict(dry_run=True, trading_mode="futures", margin_mode="isolated",
                      strategy="QFHistoricalReturn", timeframe="1h", max_open_trades=1,
                      exchange=dict(pair_whitelist=["BNB/USDT:USDT"]), fee=.0015,
                      qf_return_history=dict(lookback_hours=12, hold_hours=36, threshold=.009,
                                             end="2025-12-29T00:00:00Z"))
        with TemporaryDirectory() as temp:
            def prepare(name, value, **binding_change):
                path = Path(temp).resolve() / name
                raw = json.dumps(dict(value, user_data_dir=str(path), db_url="sqlite:///" + str(path))).encode()
                path.write_bytes(raw)
                binding = dict(experiment_id="rg1_" + name * 64,
                               execution_config_sha256=sha256(raw).hexdigest(), data_sha256="data",
                               strategy_sha256="strategy", research_funding_clock="funding",
                               generated_return_costs="costs", backtest_valuation_grid="grid")
                return dict(argv=["-m", "freqtrade", "backtesting", "--config", str(path), "--userdir",
                                  str(path), "--backtest-directory", str(path), "--timerange", "20250101-20251229"],
                            binding=dict(binding, **binding_change), engine="2026.10")

            original = _configured_member(prepare("a", config))
            changed = dict(config, qf_return_history=dict(config["qf_return_history"], hold_hours=18, threshold=.018))
            self.assertEqual(original[2], _configured_member(prepare("b", changed))[2])
            self.assertNotEqual(original[2], _configured_member(prepare("c", dict(config, fee=.0016)))[2])
            self.assertNotEqual(original[2], _configured_member(prepare("d", config,
                                                                       research_funding_clock="different"))[2])
            self.assertNotEqual(original[2], _configured_member(prepare("e", dict(config,
                qf_return_history=dict(config["qf_return_history"], lookback_hours=6))))[2])
            invalid = prepare("f", dict(config, dry_run=False))
            with self.assertRaisesRegex(ValueError, "coarse_supported_recipe"):
                _configured_member(invalid)
            with self.assertRaisesRegex(ValueError, "coarse_config_pin"):
                _configured_member(prepare("0", config, execution_config_sha256="changed"))

            high_rule = dict(config, qf_return_history=dict(config['qf_return_history'],
                            signal_kind='near_high_ratio', threshold=.95))
            high = _configured_member(prepare('1', high_rule))
            self.assertNotEqual(original[2], high[2])
            self.assertEqual(high[2], _configured_member(prepare('2', dict(high_rule,
                qf_return_history=dict(high_rule['qf_return_history'], threshold=.96, hold_hours=18))))[2])
            with self.assertRaisesRegex(ValueError, 'coarse_member_coordinates'):
                _configured_member(prepare('3', dict(high_rule,
                    qf_return_history=dict(high_rule['qf_return_history'], signal_kind='unreviewed'))))

            volume_rule = dict(config, qf_return_history=dict(config['qf_return_history'],
                              signal_kind='volume_mean_ratio', threshold=2))
            volume = _configured_member(prepare('4', volume_rule))
            self.assertNotEqual(original[2], volume[2])
            self.assertNotEqual(high[2], volume[2])
            self.assertEqual(volume[2], _configured_member(prepare('5', dict(volume_rule,
                qf_return_history=dict(volume_rule['qf_return_history'], threshold=3, hold_hours=18))))[2])

    def test_volume_translates_only_the_exact_frozen_expression(self):
        candidate = volume_candidate(168)
        self.assertEqual(from_candidate(candidate), dict(lookback_hours=168, hold_hours=1,
                         threshold=2, signal_kind='volume_mean_ratio'))
        self.assertEqual(from_candidate(volume_candidate(threshold=0))['threshold'], 0)
        for mutate in (
            lambda c: c['expression']['args'][0].update(zero_policy='zero'),
            lambda c: c['expression']['args'][0]['args'][0].update(name='close'),
            lambda c: c['expression']['args'][0]['args'][1].update(op='rolling_max'),
            lambda c: c['expression']['args'][0]['args'][1]['args'][0].update(name='close'),
            lambda c: c['expression']['args'][1].update(value=-.1),
            lambda c: c['expression']['args'][1].update(value=float('nan')),
            lambda c: c['expression']['args'][1].update(value=True),
            lambda c: c['expression'].update(op='gte'),
        ):
            changed = deepcopy(candidate)
            mutate(changed)
            with self.subTest(expression=changed['expression']):
                with self.assertRaisesRegex(ValueError, 'historical_return_candidate_expression'):
                    from_candidate(changed)

    def test_volume_matches_closed_dsl_mean_and_ignores_future_bars(self):
        settings = dict(from_candidate(volume_candidate()), end='2025-01-02T00:00:00Z')
        strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                           timeframe='1h', qf_return_history=settings))
        volumes = [1., 1., 10., 0., 3., 6., 2., 1., 1.]
        bars = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=len(volumes), freq='h', tz='UTC'),
                                 close=100., volume=volumes))
        before = strategy.populate_entry_trend(strategy.populate_indicators(bars.copy(), {}), {})
        for row in range(3, len(volumes)):
            # Direct DSL arithmetic at the last available bar, independently
            # of the strategy's vectorized rolling implementation.
            expected = volumes[row - 1] / (sum(volumes[row - 3:row]) / 3)
            self.assertAlmostEqual(before['volume_mean_ratio'].iloc[row], expected)
            self.assertEqual(before['enter_long'].iloc[row], int(expected > 2))
        self.assertAlmostEqual(before['volume_mean_ratio'].iloc[3], 2.5)
        self.assertEqual(before['volume_mean_ratio'].iloc[4], 0)
        changed = bars.copy()
        changed.loc[4:, 'volume'] = [1000., 5., 1., 10., 2.]
        after = strategy.populate_entry_trend(strategy.populate_indicators(changed, {}), {})
        pd.testing.assert_series_equal(before['volume_mean_ratio'].iloc[:5], after['volume_mean_ratio'].iloc[:5])
        pd.testing.assert_series_equal(before['enter_long'].iloc[:5], after['enter_long'].iloc[:5])
        self.assertNotEqual(before['volume_mean_ratio'].iloc[5], after['volume_mean_ratio'].iloc[5])
        strategy.end = datetime(2025, 1, 1, 5, tzinfo=timezone.utc)
        censored = strategy.populate_entry_trend(before.copy(), {})
        self.assertEqual(censored['enter_long'].iloc[3], 0)  # next-open + holding reaches the cutoff

    def test_volume_zero_mean_invalid_values_and_missing_bars_stay_unresolved(self):
        settings = dict(from_candidate(volume_candidate()), end='2025-01-02T00:00:00Z')
        strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                           timeframe='1h', qf_return_history=settings))
        bars = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=9, freq='h', tz='UTC'),
                                 close=100., volume=1.))
        zeros = bars.copy()
        zeros.loc[:2, 'volume'] = 0.
        result = strategy.populate_entry_trend(strategy.populate_indicators(zeros, {}), {})
        self.assertTrue(pd.isna(result['volume_mean_ratio'].iloc[3]))
        self.assertEqual(result['enter_long'].iloc[3], 0)
        self.assertAlmostEqual(result['volume_mean_ratio'].iloc[4], 3.)
        for value in (float('nan'), float('inf'), -1):
            changed = bars.copy()
            changed.loc[3, 'volume'] = value
            result = strategy.populate_indicators(changed, {})
            self.assertTrue(result['volume_mean_ratio'].iloc[4:7].isna().all())
            self.assertAlmostEqual(result['volume_mean_ratio'].iloc[7], 1.)
        missing = bars.drop(index=3).reset_index(drop=True)
        result = strategy.populate_indicators(missing, {})
        self.assertTrue(result['volume_mean_ratio'].iloc[3:6].isna().all())
        self.assertAlmostEqual(result['volume_mean_ratio'].iloc[6], 1.)

    def test_near_high_translates_only_exact_frozen_expression(self):
        candidate = near_high_candidate(168)
        self.assertEqual(from_candidate(candidate), dict(lookback_hours=168, hold_hours=1,
                         threshold=.95, signal_kind='near_high_ratio'))
        for mutate in (
            lambda c: c['expression']['args'][0].update(zero_policy='zero'),
            lambda c: c['expression']['args'][0]['args'][1]['args'][0].update(name='close'),
            lambda c: c['expression']['args'][1].update(value=0),
            lambda c: c['expression']['args'][1].update(value=1.01),
            lambda c: c['expression'].update(op='gt'),
        ):
            changed = deepcopy(candidate)
            mutate(changed)
            with self.assertRaisesRegex(ValueError, 'historical_return_candidate_expression'):
                from_candidate(changed)

    def test_near_high_waits_a_closed_bar_and_ignores_future_highs(self):
        settings = dict(from_candidate(near_high_candidate()), end='2025-01-02T00:00:00Z')
        strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                           timeframe='1h', qf_return_history=settings))
        bars = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=7, freq='h', tz='UTC'),
                                 close=[90, 95, 99, 102, 104, 105, 106],
                                 high=[100, 100, 100, 110, 110, 110, 110], volume=1))
        before = strategy.populate_entry_trend(strategy.populate_indicators(bars.copy(), {}), {})
        self.assertEqual(before['enter_long'].tolist()[:5], [0, 0, 1, 1, 0])
        self.assertAlmostEqual(before['near_high_ratio'].iloc[2], .95)
        altered = bars.copy()
        altered.loc[3:, ['high', 'close']] = 10000
        after = strategy.populate_entry_trend(strategy.populate_indicators(altered, {}), {})
        pd.testing.assert_series_equal(before['enter_long'].iloc[:4], after['enter_long'].iloc[:4])
        self.assertNotEqual(before['near_high_ratio'].iloc[4], after['near_high_ratio'].iloc[4])
        # The endpoint return stays identical; an interior high can change only
        # the new path-dependent mechanism, not turn into the old return rule.
        changed = bars.copy()
        changed.loc[0, 'high'] = 200
        result = strategy.populate_entry_trend(strategy.populate_indicators(changed, {}), {})
        self.assertEqual(result['enter_long'].iloc[2], 0)

    def test_near_high_does_not_bridge_missing_or_invalid_high_bars(self):
        settings = dict(from_candidate(near_high_candidate(3)), end='2025-01-02T00:00:00Z')
        strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                           timeframe='1h', qf_return_history=settings))
        bars = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=9, freq='h', tz='UTC'),
                                 close=99., high=100., volume=1))
        for value in (float('nan'), float('inf'), 0, -1):
            changed = bars.copy()
            changed.loc[3, 'high'] = value
            result = strategy.populate_indicators(changed, {})
            self.assertTrue(result['near_high_ratio'].iloc[4:7].isna().all())
            self.assertAlmostEqual(result['near_high_ratio'].iloc[7], .99)
        missing = bars.drop(index=3).reset_index(drop=True)
        result = strategy.populate_indicators(missing, {})
        self.assertTrue(result['near_high_ratio'].iloc[3:6].isna().all())
        self.assertAlmostEqual(result['near_high_ratio'].iloc[6], .99)

    def test_exact_expression_rejects_an_unsupported_exit_or_clock(self):
        original = fixture_candidate()
        self.assertEqual(from_candidate(original), dict(lookback_hours=1, hold_hours=1, threshold=0.2))
        changed = deepcopy(original)
        changed["holding_rule"]["duration_seconds"] = 7200
        with self.assertRaisesRegex(ValueError, "historical_return_candidate_holding"):
            from_candidate(changed)
        original["decision_delay_seconds"] = 0
        with self.assertRaisesRegex(ValueError, "historical_return_candidate_clock"):
            from_candidate(original)

    def test_uses_only_closed_input_and_censors_an_exit_outside_the_window(self):
        clocks = pd.date_range("2025-01-01", periods=5, freq="h", tz="UTC")
        settings = dict(from_candidate(fixture_candidate()), end="2025-01-01T05:00:00Z")
        config = dict(dry_run=True, runmode=RunMode.BACKTEST, timeframe="1h", qf_return_history=settings)
        strategy = QFHistoricalReturn(config)
        bars = pd.DataFrame(dict(date=clocks, close=[100, 150, 210, 420, 840], volume=1))
        observed = strategy.populate_indicators(bars, {})
        result = strategy.populate_entry_trend(observed, {})
        self.assertEqual(result["enter_long"].tolist(), [0, 0, 1, 0, 0])
        self.assertAlmostEqual(result["closed_return"].iloc[2], 0.5)
        with self.assertRaisesRegex(ValueError, "historical_return_backtest_only"):
            QFHistoricalReturn(dict(config, dry_run=False))

    def test_zero_volume_on_a_closed_endpoint_does_not_change_a_price_expression(self):
        candidate = fixture_candidate()
        candidate["expression"]["args"][0]["duration_seconds"] = 7200
        candidate["expression"]["args"][1]["value"] = 0.05
        settings = dict(from_candidate(candidate), end="2025-01-02T00:00:00Z")
        strategy = QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                           timeframe="1h", qf_return_history=settings))
        clocks = pd.date_range("2025-01-01", periods=6, freq="h", tz="UTC")
        for endpoint_volume in (1, 0):
            with self.subTest(endpoint_volume=endpoint_volume):
                bars = pd.DataFrame(dict(date=clocks, close=[100, 110, 110, 109, 111, 112],
                                         volume=[1, 1, endpoint_volume, 1, 1, 1]))
                signals = strategy.populate_entry_trend(strategy.populate_indicators(bars, {}), {})
                self.assertAlmostEqual(signals["closed_return"].iloc[3], 0.1)
                self.assertEqual(signals["enter_long"].iloc[3], 1)

    def test_sdk_analysis_can_load_the_strategy_but_trading_cannot(self):
        settings = dict(from_candidate(fixture_candidate()), end="2025-01-02T00:00:00Z")
        config = dict(dry_run=True, runmode=RunMode.UTIL_NO_EXCHANGE, timeframe="1h",
                      qf_return_history=settings)
        self.assertEqual(QFHistoricalReturn(config).startup_candle_count, 3)
        for mode in (RunMode.DRY_RUN, RunMode.LIVE, RunMode.UTIL_EXCHANGE, "util_no_exchange"):
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(ValueError, "historical_return_backtest_only"):
                    QFHistoricalReturn(dict(config, runmode=mode))
        with self.assertRaisesRegex(ValueError, "historical_return_backtest_only"):
            QFHistoricalReturn(dict(config, dry_run=False))

    def test_separates_exchange_fee_assumption_from_slippage_and_funding(self):
        start = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
        original = dict(is_open=False, is_short=False, leverage=1, exit_reason="historical_return_duration",
                        open_timestamp=start, close_timestamp=start+3_600_000, amount=1,
                        open_rate=100, close_rate=110, fee_open=.0015, fee_close=.0015, funding_fees=-.1,
                        orders=[dict(ft_is_entry=True, amount=1, safe_price=100),
                                dict(ft_is_entry=False, amount=1, safe_price=110)])
        costs = dict(commission_bps="14", slippage_bps="1",
                     fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST")
        cfg = dict(hold_hours=1, end="2025-01-02T00:00:00Z")
        observed = cost_breakdown([original], "9.585", costs, cfg)
        self.assertEqual(observed["commission_usdt"], "0.2940")
        self.assertEqual(observed["slippage_cost_usdt"], "0.0210")
        self.assertEqual(observed["signed_funding_usdt"], "-0.1")
        adjacent = deepcopy(original)
        adjacent["orders"][0]["safe_price"] = math.nextafter(100, math.inf)
        adjacent["orders"][1]["safe_price"] = math.nextafter(110, -math.inf)
        self.assertEqual(cost_breakdown([adjacent], "9.585", costs, cfg), observed)
        for wrong_price in (math.nextafter(adjacent["orders"][0]["safe_price"], math.inf), 100.01):
            with self.subTest(wrong_price=wrong_price):
                adjacent["orders"][0]["safe_price"] = wrong_price
                with self.assertRaisesRegex(ValueError, "historical_return_unmodelled_trade"):
                    cost_breakdown([adjacent], "9.585", costs, cfg)
        boolean_price = dict(original, open_rate=1, close_rate=2, funding_fees=0,
                             orders=[dict(ft_is_entry=True, amount=1, safe_price=True),
                                     dict(ft_is_entry=False, amount=1, safe_price=2)])
        with self.assertRaisesRegex(ValueError, "historical_return_unmodelled_trade"):
            cost_breakdown([boolean_price], "0.9955", costs, cfg)
        with self.assertRaisesRegex(ValueError, "historical_return_net_reconciliation"):
            cost_breakdown([original], "10", costs, cfg)
        forced = dict(original, exit_reason="force_exit")
        with self.assertRaisesRegex(ValueError, "historical_return_unmodelled_trade"):
            cost_breakdown([forced], "9.585", costs, cfg)
