"""Causal signal counterexamples on real pandas/Freqtrade in the ARM64 engine."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'core/producer'), str(ROOT/'producer'), str(ROOT)]
import continuing_plan as C


def configuration():
    value = json.loads((ROOT/'producer/node_research_v1.json').read_text())
    value['crash_rebound_failure'] = dict(drop_fraction=.06, reclaim_fraction=.02,
        weak_bars=2, failure_bars=12, renewed_drop_fraction=.005)
    value['coordinates'].append(['breakout','BOCR1',3,24,'0.020','-0.035'])
    return value


class CrashRebound(unittest.TestCase):
    def strategy(self, config=None):
        cfg = configuration() if config is None else config
        row = dict(param_id='BOCR1',ema_fast=3,ema_slow=24,minimal_roi='0.020',stoploss='-0.035')
        source = C.research_strategy(row, 'FrozenIdentity', cfg)
        namespace = {};exec(compile(source, '<frozen-strategy>', 'exec'), namespace)
        return namespace['QFThinFrozenIdentity']({}), source

    def signals(self, prices, config=None):
        strategy, _ = self.strategy(config)
        df = pd.DataFrame(dict(close=prices,high=[x+.1 for x in prices],
            low=[x-.1 for x in prices],volume=[10.]*len(prices)))
        return strategy.populate_entry_trend(strategy.populate_indicators(df, {}), {})

    def test_four_ordered_phases_produce_one_short_no_long(self):
        prices = [100.]*8+[90.,91.,94.,94.5,94.3,94.,91.5,91.,92.]
        out = self.signals(prices)
        self.assertEqual(list(out.index[out.enter_short == 1]), [14])
        self.assertEqual(int(out.enter_long.sum()), 0)
        strategy, _ = self.strategy()
        self.assertTrue(strategy.can_short)
        self.assertEqual(strategy.startup_candle_count, 240)

    def test_no_crash_no_reclaim_and_expired_reclaim_do_not_enter(self):
        for prices in ([100.]*8+[99.,100.,99.,98.,99.],
                       [100.]*8+[90.,89.,88.,87.,86.,85.,84.]):
            self.assertEqual(int(self.signals(prices).enter_short.sum()), 0)
        cfg = configuration();cfg['crash_rebound_failure']['failure_bars'] = 3
        prices = [100.]*8+[90.,91.,94.,94.5,94.3,94.,91.5]
        self.assertEqual(int(self.signals(prices,cfg).enter_short.sum()), 0)

    def test_future_candles_cannot_change_prior_signals_or_indicators(self):
        prices = [100.]*8+[90.,91.,94.,94.5,94.3,94.,91.5,91.,92.]
        original = self.signals(prices)
        extended = self.signals(prices+[140.,10.,200.,1.]).iloc[:len(prices)]
        for col in ('ema_fast','prior_low','prior_high','enter_short','enter_long'):
            pd.testing.assert_series_equal(original[col], extended[col])

    def test_parameters_are_frozen_and_legacy_templates_unchanged(self):
        cfg = configuration();C.research_configuration(cfg)
        row = C.H.frozen_row('trend');old = deepcopy(cfg);old.pop('crash_rebound_failure')
        self.assertEqual(C.research_strategy(row,'SameIdentity',cfg),C.research_strategy(row,'SameIdentity',old))
        _, before = self.strategy(cfg)
        cfg['crash_rebound_failure']['drop_fraction'] = .07
        _, after = self.strategy(cfg)
        self.assertNotEqual(C.H.mechanism_semantic_hash(before),C.H.mechanism_semantic_hash(after))
        self.assertNotEqual(C.H.mechanism_semantic_hash(before),C.H.mechanism_semantic_hash(C.S.render(
            dict(param_id='BO1',ema_fast=3,ema_slow=24,minimal_roi='0.020',stoploss='-0.035'),'FrozenIdentity')))

    def test_unknown_or_nonliteral_configuration_does_not_execute(self):
        cfg = configuration();cfg.pop('crash_rebound_failure')
        with self.assertRaisesRegex(ValueError,'not_declared'):C.research_configuration(cfg)
        for key, value in (('weak_bars',True),('drop_fraction',float('nan')),('failure_bars',1)):
            cfg = configuration();cfg['crash_rebound_failure'][key] = value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'parameters'):C.research_configuration(cfg)
        cfg = configuration();cfg['coordinates'][-1][4] = "__import__('os').getcwd()"
        with self.assertRaisesRegex(ValueError,'frozen_coordinate'):C.research_configuration(cfg)

    def test_real_queue_freezes_new_source_and_reentry_keeps_the_attempt(self):
        from tests.research import test_node_research_config as T
        cfg = configuration()
        cfg['coordinates'] = [cfg['coordinates'][-1]] + [
            next(r for r in cfg['coordinates'] if r[0] == family)
            for family in ('trend', 'mean_reversion')]
        cfg['family_priority'] = ['breakout', 'trend', 'mean_reversion']
        cfg['pairs'] = ['ETH/USDT:USDT']
        fixture = T.ConfiguredQueue('test_three_pairs_original_raw_funding_and_configuration_frozen_before_job')
        with patch.object(T, 'configuration', return_value=cfg):
            fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        first = T.R.preregister_fresh(fixture.root, fixture.version)
        job = T.L._local_reserve(fixture.root, T.R)
        plan = T.R.native_active_plan(fixture.root, T.S.state_locked(fixture.root))
        self.assertIn('can_short = True', plan['strategy_source'])
        self.assertEqual(job['research_pair'], 'ETH/USDT:USDT')
        self.assertEqual(len(T.Node._local_stages(job, None)), 7)
        self.assertEqual(T.R.preregister_fresh(fixture.root, fixture.version)['plan_id'], first['plan_id'])
        self.assertEqual(T.L._local_reserve(fixture.root, T.R), job)
        fixture.original.preserved()
