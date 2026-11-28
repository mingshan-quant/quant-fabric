from datetime import datetime, timezone
import unittest

import numpy as np

from tools import native_coarse_shadow as shadow


class NativeCoarseShadowTest(unittest.TestCase):
    def test_next_entry_starts_after_exit_candle(self):
        signal = np.array([True] * 7)
        self.assertEqual(shadow._entries(signal, hold=2).tolist(), [0, 3, 6])

    def test_signed_settlement_only_after_open_including_exit(self):
        stamps = np.arange(7, dtype=np.int64) * shadow.HOUR_MS
        candles = np.full((7, 5), 100.0)
        candles[2, 3] = 101
        candles[5, 0] = 101
        settings = dict(lookback_hours=1, hold_hours=1, threshold=0.005,
                        end=datetime.fromtimestamp(6 * 3600, timezone.utc).isoformat())
        binding = {'backtest_valuation_grid': {'start': '1970-01-01T03:00:00Z'}}
        config = dict(stake_amount=100, fee=.001, dry_run_wallet=2500, available_capital=2500)
        market = dict(contractSize=1, precision={'amount': .01, 'price': .01},
                      limits={'cost': {'min': 1, 'max': None}, 'amount': {'min': .01, 'max': None}})
        for exit_funding, expected_pnl, expected_state in ((7, '-6.201', 'REJECT'), (-7, '7.799', 'ADVANCE')):
            with self.subTest(exit_funding=exit_funding):
                funding = shadow.funding_prefix(stamps, stamps[[4, 5]], [3, exit_funding])
                ticks = np.full(len(stamps), np.nan)
                result = shadow._calculate(config, settings, binding, (stamps, candles, funding, market, ticks), 1)
                net, state, trades = result
                self.assertEqual(str(net), expected_pnl)
                self.assertEqual(state, expected_state)
                self.assertEqual(trades, [(stamps[4], stamps[5], 1)])

    def test_falls_back_when_native_would_round_an_entry_or_exit(self):
        stamps = np.arange(7, dtype=np.int64) * shadow.HOUR_MS
        candles = np.full((7, 5), 100.01)
        candles[2, 3] = 101.0
        settings = dict(lookback_hours=1, hold_hours=1, threshold=.005, end='1970-01-01T06:00:00Z')
        binding = {'backtest_valuation_grid': {'start': '1970-01-01T03:00:00Z'}}
        config = dict(stake_amount=100, fee=.001, dry_run_wallet=2500, available_capital=2500)
        market = dict(contractSize=1, precision={'amount': .01, 'price': .001},
                      limits={'cost': {'min': 1, 'max': None}, 'amount': {'min': .01, 'max': None}})
        ticks = np.array([.01] * 5 + [.001] * 2)
        funding = np.zeros(len(stamps) + 1)
        for bar, reason in ((4, 'native_entry_price_precision'), (5, 'native_exit_price_precision')):
            with self.subTest(bar=bar):
                changed = candles.copy()
                changed[bar, 0] = 100.006
                with self.assertRaisesRegex(shadow.Unsupported, reason):
                    shadow._calculate(config, settings, binding, (stamps, changed, funding, market, ticks), 1)

    def test_rounded_long_stop_at_entry_tick_only_falls_back_when_touched(self):
        stamps = np.arange(7, dtype=np.int64) * shadow.HOUR_MS
        candles = np.tile([100.01, 100.02, 100., 100.01, 1000.], (7, 1))
        candles[2, 1:4:2] = [101.01, 101.0]
        settings = dict(lookback_hours=1, hold_hours=1, threshold=.005, end='1970-01-01T06:00:00Z')
        binding = {'backtest_valuation_grid': {'start': '1970-01-01T03:00:00Z'}}
        config = dict(stake_amount=100, fee=.001, dry_run_wallet=2500, available_capital=2500)
        market = dict(contractSize=1, precision={'amount': .01, 'price': .001},
                      limits={'cost': {'min': 1, 'max': None}, 'amount': {'min': .01, 'max': None}})
        ticks = np.full(len(stamps), .001)
        funding = np.zeros(len(stamps) + 1)
        candles[4, 2] = 1.001
        with self.assertRaisesRegex(shadow.Unsupported, 'intrabar_stop_scope'):
            shadow._calculate(config, settings, binding, (stamps, candles, funding, market, ticks), 1)
        candles[4, 2] = 1.002
        _, state, trades = shadow._calculate(config, settings, binding, (stamps, candles, funding, market, ticks), 1)
        self.assertEqual(state, 'REJECT')
        self.assertEqual(len(trades), 1)

    def test_missing_contract_never_gets_a_fast_result(self):
        with self.assertRaisesRegex(shadow.Unsupported, 'signal_or_detail_timeframe'):
            shadow._calculate({}, {'signal_kind': 'volume_mean_ratio'}, {}, None, 1)

    def test_truncated_price_window_never_produces_a_fast_result(self):
        stamps = np.arange(7, dtype=np.int64) * shadow.HOUR_MS
        candles = np.full((7, 5), 100.0)
        candles[2, 3] = 101.0
        settings = dict(lookback_hours=1, hold_hours=3, threshold=.005, end='1970-01-01T09:00:00Z')
        binding = {'backtest_valuation_grid': {'start': '1970-01-01T03:00:00Z'}}
        config = dict(stake_amount=100, fee=.001, dry_run_wallet=2500, available_capital=2500)
        market = dict(contractSize=1, precision={'amount': .01, 'price': .01},
                      limits={'cost': {'min': 1, 'max': None}, 'amount': {'min': .01, 'max': None}})
        market_data = (stamps, candles, np.zeros(len(stamps) + 1), market, np.full(len(stamps), .01))
        with self.assertRaisesRegex(shadow.Unsupported, 'incomplete_price_window'):
            shadow._calculate(config, settings, binding, market_data, 1)
