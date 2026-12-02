"""Actual SDK strategy on known causal peers, not profitability evidence."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from freqtrade.data.dataprovider import DataProvider
from freqtrade.enums import CandleType, RunMode, TradingMode
from freqtrade.optimize.backtesting import Backtesting
from freqtrade.persistence import Trade
from freqtrade.wallets import Wallets
from producer.historical_panel_strategy import QFHistoricalPanel

PAIRS = ['BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT']


def config(lookback=168, rebalance=24):
    return dict(dry_run=True, runmode=RunMode.BACKTEST, timeframe='1h',
        exchange=dict(pair_whitelist=PAIRS.copy()),
        qf_panel_history=dict(pairs=PAIRS.copy(), lookback_hours=lookback, rebalance_hours=rebalance))


class Panel(unittest.TestCase):
    def setUp(self):
        self.dates = pd.date_range('2024-01-01', periods=2000, freq='h', tz='UTC')
        self.frames = {p:pd.DataFrame(dict(date=self.dates,
            close=100*np.exp(rate*np.arange(2000)), volume=1.))
            for p, rate in zip(PAIRS, (.0001, .0005, -.0003))}

    def strategy(self, setting=None):
        s = QFHistoricalPanel(setting or config())
        s.dp = SimpleNamespace(get_pair_dataframe=lambda pair,timeframe:self.frames[pair].copy())
        return s

    def signals(self, strategy, pair, length=2000):
        f = self.frames[pair].iloc[:length].copy()
        return strategy.populate_exit_trend(strategy.populate_entry_trend(
            strategy.populate_indicators(f, dict(pair=pair)), {}), {})

    def test_all_four_recipes_choose_known_relative_winners_on_closed_clock(self):
        for lookback in (168,720):
            for rebalance in (24,168):
                s = self.strategy(config(lookback,rebalance))
                values = {p:self.signals(s,p) for p in PAIRS}
                self.assertGreater(values[PAIRS[1]].enter_long.sum(),0)
                self.assertGreater(values[PAIRS[2]].enter_short.sum(),0)
                self.assertEqual(values[PAIRS[0]][['enter_long','enter_short']].to_numpy().sum(),0)
                for p,f in values.items():
                    self.assertEqual(f.loc[:lookback-1,['enter_long','enter_short']].to_numpy().sum(),0)
                    entered=f.loc[f.enter_long.eq(1)|f.enter_short.eq(1),'date']
                    self.assertTrue(entered.dt.hour.eq(0).all())
                    if rebalance==168:self.assertTrue(entered.dt.dayofweek.eq(0).all())
                    pd.testing.assert_frame_equal(f[self.frames[p].columns],self.frames[p])
                self.assertEqual((s.startup_candle_count,s.stoploss),(721,-.10))

    def test_future_peer_prices_and_appended_rows_do_not_change_old_decisions(self):
        s = self.strategy(config(720,24))
        before={p:self.signals(s,p,900) for p in PAIRS}
        for p in PAIRS:
            self.frames[p].loc[900:,'close']=np.arange(1100)*987+1
        for p in PAIRS:
            pd.testing.assert_frame_equal(before[p],self.signals(s,p).iloc[:900])

    def test_stake_cap_uses_exact_previous_closed_bar_and_never_increases_stake(self):
        setting = config()
        setting["qf_panel_history"]["volatility_stake_cap"] = True
        steps = np.where(np.arange(len(self.dates)) % 2, 1, -1)
        for pair, volatility in zip(PAIRS, (.01, .02, .04)):
            self.frames[pair]["close"] = 100 * np.exp(np.cumsum(steps * volatility))
        strategy = self.strategy(setting)
        noisy = PAIRS[-1]
        entry = self.dates[745]

        def stake(pair, frame, *, minimum=10, maximum=100):
            strategy.dp.get_analyzed_dataframe = lambda pair, timeframe: (frame, None)
            return strategy.custom_stake_amount(pair, entry, 100, 100, minimum, maximum, 1, None, "long")

        frame = self.signals(strategy, noisy)
        self.assertAlmostEqual(stake(noisy, frame.iloc[:745]), 50)
        self.assertAlmostEqual(stake(noisy, frame.iloc[:746]), 50)
        self.assertEqual(stake(noisy, frame.iloc[:745], minimum=55), 0)
        self.assertEqual(stake(noisy, frame.iloc[:745], maximum=30), 30)
        self.assertEqual(stake(noisy, frame.iloc[:744]), 0)
        self.assertEqual(stake(noisy, frame.iloc[:745].drop(columns="panel_stake_fraction")), 0)
        self.assertEqual(stake(PAIRS[0], self.signals(strategy, PAIRS[0]).iloc[:745]), 100)

        self.frames[noisy].loc[745:, "close"] = np.arange(len(self.dates)-745) + 2
        revised = self.signals(strategy, noisy)
        self.assertAlmostEqual(stake(noisy, revised.iloc[:746]), 50)

        # A peer with an intervening missing hour cannot silently count 168 rows
        # as 168 contiguous hours, even when the rank endpoints are valid.
        self.frames[PAIRS[0]] = self.frames[PAIRS[0]].drop(index=700)
        self.assertEqual(stake(noisy, self.signals(strategy, noisy).iloc[:746]), 0)

    def test_fixed_notional_ignores_volatility_inputs(self):
        strategy = self.strategy()
        self.assertEqual(strategy.custom_stake_amount(PAIRS[0], self.dates[745], 100, 100,
                                                      10, 100, 1, None, "long"), 100)

    def test_receipt_bound_book_keeps_position_direction_and_closes_on_original_clock(self):
        setting = config()
        points = [
            dict(decision_candle_open_ms=int(self.dates[idx].timestamp() * 1000), long=longs, short=shorts)
            for idx, longs, shorts in ((2, PAIRS[:2], PAIRS[2:]), (4, PAIRS[1:2], PAIRS[:1]), (6, [], []))
        ]
        book = dict(question_id='1'*64,block_id='2'*64,receipt_sha256='3'*64,points=points)
        setting['qf_panel_history'] = dict(pairs=PAIRS.copy(),frozen_book=book)
        strategy = self.strategy(setting)
        frame = self.signals(strategy, PAIRS[0], 8)
        self.assertEqual(frame.index[frame['enter_long'].eq(1)].tolist(), [2])
        self.assertEqual(frame.index[frame['enter_short'].eq(1)].tolist(), [4])
        self.assertEqual(frame.index[frame['exit_long'].eq(1)].tolist(), [4, 6])
        self.assertEqual(frame.index[frame['exit_short'].eq(1)].tolist(), [2, 6])
        self.assertEqual(strategy.custom_stake_amount(PAIRS[0],self.dates[2],100,3,4,10,1,None,'long'),4)
        self.assertEqual(strategy.custom_stake_amount(PAIRS[0],self.dates[2],100,3,4,3,1,None,'long'),0)
        for key,value in (('long', [PAIRS[2]]), ('decision_candle_open_ms', points[1]['decision_candle_open_ms']+1)):
            invalid = deepcopy(setting)
            invalid['qf_panel_history']['frozen_book']['points'][0][key] = value
            with self.assertRaisesRegex(ValueError,'historical_panel_frozen_book_point'):
                self.strategy(invalid)
        points[-1]['short'] = [PAIRS[0]]
        with self.assertRaisesRegex(ValueError,'historical_panel_frozen_book_terminal'):
            self.strategy(setting)

    def test_sdk_entry_and_wallet_do_not_fall_back_to_full_stake(self):
        setting = dict(config(), stake_currency="USDT", stake_amount=100, dry_run_wallet=1000,
                       tradable_balance_ratio=1.0, amend_last_stake_amount=False,
                       trading_mode=TradingMode.FUTURES, candle_type_def=CandleType.FUTURES)
        setting["qf_panel_history"]["volatility_stake_cap"] = True
        strategy = self.strategy(setting)
        strategy.max_open_trades = 3
        strategy.order_types = {"entry": "market"}
        minimum = 10
        exchange = SimpleNamespace(get_proxy_coin=lambda: "USDT", get_max_leverage=lambda *_: 1,
            get_min_pair_stake_amount=lambda *args, **kwargs: minimum,
            get_max_pair_stake_amount=lambda *args, **kwargs: 1000)
        case = Backtesting.__new__(Backtesting)
        case.strategy = strategy
        case.exchange = exchange
        case.trading_mode = TradingMode.FUTURES
        case.get_pair_precision = lambda *args: (.01, 4)
        at = self.dates[745]
        row = (at, 100, 102, 98)
        pair = PAIRS[-1]
        strategy.dp = DataProvider(setting, exchange)
        with patch.object(Trade, "use_db", False):
            case.wallets = Wallets(setting, exchange, is_backtest=True)
            strategy.dp._set_cached_df(pair, "1h", pd.DataFrame({
                "date": [self.dates[744], at], "panel_stake_fraction": [.5, 1.0]}),
                CandleType.FUTURES)
            strategy.dp._set_dataframe_max_index(pair, 2)
            _, stake, _, _ = case.get_valid_entry_price_and_stake(
                pair, row, 100, 0, "long", at.to_pydatetime(), None, None, "market", .01, 4)
            self.assertEqual(stake, 50)

            minimum = 55
            self.assertIsNone(case._enter_trade(pair, row, "long"))
            minimum = 10
            strategy.dp._set_dataframe_max_index(pair, 0)
            self.assertIsNone(case._enter_trade(pair, row, "long"))

            with patch.object(strategy.dp, "get_analyzed_dataframe", side_effect=RuntimeError), \
                    self.assertLogs("producer.historical_panel_strategy", level="WARNING"):
                self.assertIsNone(case._enter_trade(pair, row, "long"))

    def test_thirteen_peers_are_consumed_by_actual_sdk_strategy_without_eight_coin_cap(self):
        pairs = [f'P{i:02d}/USDT:USDT' for i in range(13)]
        self.frames = {p:pd.DataFrame(dict(date=self.dates,
            close=100*np.exp((i-6)*.0001*np.arange(len(self.dates))),volume=1.))
            for i,p in enumerate(pairs)}
        c=config();c['exchange']['pair_whitelist']=pairs;c['qf_panel_history']['pairs']=pairs
        s=self.strategy(c);calls=[]
        def read(pair,timeframe):
            calls.append((pair,timeframe));return self.frames[pair].copy()
        s.dp=SimpleNamespace(get_pair_dataframe=read)
        outputs={p:self.signals(s,p) for p in pairs}
        self.assertEqual(len(calls),13*13)
        self.assertEqual({p for p,_ in calls},set(pairs))
        self.assertGreater(outputs[pairs[-1]].enter_long.sum(),0)
        self.assertGreater(outputs[pairs[0]].enter_short.sum(),0)
        self.assertEqual(sum(outputs[p].enter_long.sum()+outputs[p].enter_short.sum() for p in pairs[1:-1]),0)

    def test_missing_peer_and_nonpositive_or_unknown_current_bar_never_become_zero_score(self):
        for bad in ('missing',0,np.nan,np.inf):
            with self.subTest(bad=bad):
                self.setUp();s=self.strategy();at=self.dates[744]
                if bad=='missing':self.frames[PAIRS[0]]=self.frames[PAIRS[0]].drop(index=744)
                else:self.frames[PAIRS[0]].loc[744,'close']=bad
                for pair in PAIRS[1:]:
                    row=self.signals(s,pair).loc[lambda x:x.date.eq(at)].iloc[0]
                    self.assertEqual(row.enter_long+row.enter_short,0)
                    self.assertEqual(row.exit_long+row.exit_short,2)
        self.setUp();self.frames[PAIRS[0]].loc[744,'volume']=0
        self.assertEqual(self.signals(self.strategy(),PAIRS[1]).loc[744,'enter_long'],0)

    def test_exact_lookback_timestamp_and_tie_order_not_row_offset_or_whitelist_order(self):
        self.frames[PAIRS[0]]['close']=self.frames[PAIRS[1]].close
        s=self.strategy()
        self.assertGreater(self.signals(s,PAIRS[0]).enter_long.sum(),0)
        self.assertEqual(self.signals(s,PAIRS[1]).enter_long.sum(),0)
        self.frames[PAIRS[0]]=self.frames[PAIRS[0]].drop(index=744-168)
        self.assertEqual(self.signals(s,PAIRS[1]).loc[744,'enter_long'],0)
        for frame in self.frames.values():frame['close']=100.
        self.assertEqual(self.signals(s,PAIRS[1])[['enter_long','enter_short']].to_numpy().sum(),0)

    def test_only_offline_frozen_shared_pair_contract_can_run(self):
        variants=[]
        for key,value in [('dry_run',False),('runmode',RunMode.LIVE),('timeframe','5m')]:
            c=config();c[key]=value;variants.append(c)
        for k,v in [('lookback_hours',168.),('rebalance_hours',1),('pairs',PAIRS[::-1]),
                    ('volatility_stake_cap',False),('volatility_stake_cap',1)]:
            c=config();c['qf_panel_history'][k]=v;variants.append(c)
        c=config();c['exchange']['pair_whitelist']=[PAIRS[0]];variants.append(c)
        for c in variants:
            with self.subTest(config=c),self.assertRaises(ValueError):self.strategy(c)
        self.frames[PAIRS[0]]=pd.concat([self.frames[PAIRS[0]],self.frames[PAIRS[0]].iloc[-1:]])
        with self.assertRaisesRegex(ValueError,'peer_clock'):self.signals(self.strategy(),PAIRS[1])
        s=self.strategy();s.config['runmode']=RunMode.LIVE
        with self.assertRaisesRegex(ValueError,'backtest_only'):s.populate_entry_trend(pd.DataFrame(),{})


if __name__ == '__main__':unittest.main()
