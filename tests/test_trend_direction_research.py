"""Generated strategy callbacks only; no engine, orders or research execution."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'core/producer'), str(ROOT/'producer')]
import continuing_plan as C
import supply_core as S


def configuration():
    return json.loads((ROOT/'producer/node_research_v1.json').read_bytes())


ROW = dict(param_id='P1', ema_fast=8, ema_slow=24, minimal_roi='0.015', stoploss='-0.03')


def strategy(value):
    # Stub only the engine base class; execute the actual rendered callbacks.
    package = types.ModuleType('freqtrade')
    module = types.ModuleType('freqtrade.strategy')
    module.IStrategy = type('IStrategy', (), {})
    namespace = {}
    with patch.dict(sys.modules, {'freqtrade': package, 'freqtrade.strategy': module}):
        exec(C.research_strategy(ROW, 'Direction', value), namespace)
    return namespace['QFThinDirection']()


class TrendDirection(unittest.TestCase):
    def test_missing_and_explicit_long_keep_original_source_and_semantics(self):
        value = configuration()
        original = S.render(ROW, 'Direction').replace(
            'startup_candle_count = 30', 'startup_candle_count = '+str(value['preheat_hours']))
        for changes in ({}, {'trend_direction': 'LONG'}):
            cfg = dict(value, **changes)
            self.assertEqual(C.research_configuration(cfg), cfg)
            self.assertEqual(C.research_strategy(ROW, 'Direction', cfg), original)
        self.assertEqual(C.H.mechanism_semantic_hash(original),
            C.H.mechanism_semantic_hash(C.research_strategy(ROW, 'Direction', cfg)))

    def test_invalid_direction_never_falls_back(self):
        for direction in (None, 'short', 'BOTH', '', True, 1, ['SHORT'], {}):
            value = dict(configuration(), trend_direction=direction)
            with self.subTest(direction=direction), self.assertRaisesRegex(ValueError, 'trend_direction'):
                C.research_configuration(value)

    def test_short_callback_direction_equal_boundary_volume_and_long_exclusion(self):
        value = dict(configuration(), trend_direction='SHORT')
        self.assertEqual(C.research_configuration(value), value)
        instance = strategy(value)
        self.assertTrue(instance.can_short)
        self.assertEqual((instance.minimal_roi, instance.stoploss, instance.startup_candle_count),
            ({'0': .015}, -.03, value['preheat_hours']))
        frame = pd.DataFrame(dict(ema_fast=[9., 11., 10., 9., 11.], ema_slow=[10.]*5,
            volume=[1., 1., 1., 0., 0.], enter_long=[1]*5, exit_long=[1]*5))
        frame = instance.populate_entry_trend(frame, {})
        frame = instance.populate_exit_trend(frame, {})
        self.assertEqual(frame['enter_short'].tolist(), [1, 0, 0, 0, 0])
        self.assertEqual(frame['exit_short'].tolist(), [0, 1, 0, 0, 0])
        self.assertFalse(frame[['enter_long', 'exit_long']].to_numpy().any())
        self.assertFalse((frame['enter_short'] & frame['exit_short']).any())

    def test_short_never_silently_uses_changed_long_template(self):
        original = S.render(ROW, 'Direction')
        with patch.object(S, 'render', return_value=original.replace('can_short = False', 'can_short=False')):
            with self.assertRaisesRegex(ValueError, 'research_trend_template'):
                C.research_strategy(ROW, 'Direction', dict(configuration(), trend_direction='SHORT'))

    def test_closed_prefix_is_causal_and_indicators_are_unchanged(self):
        frame = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=60, freq='h', tz='UTC'),
            close=[100.+i for i in range(30)]+[130.-2*i for i in range(30)], volume=[1.]*60))
        short = strategy(dict(configuration(), trend_direction='SHORT'))
        long = strategy(configuration())
        def signals(instance, data):
            data = instance.populate_indicators(data.copy(), {})
            data = instance.populate_entry_trend(data, {})
            return instance.populate_exit_trend(data, {})
        complete = signals(short, frame)
        prefix = signals(short, frame.iloc[:45])
        changed = frame.copy(); changed.loc[45:, 'close'] = 100000.
        pd.testing.assert_frame_equal(complete.iloc[:45], prefix)
        pd.testing.assert_frame_equal(signals(short, changed).iloc[:45], prefix)
        pd.testing.assert_frame_equal(complete[['ema_fast', 'ema_slow']],
            signals(long, frame)[['ema_fast', 'ema_slow']])
        self.assertNotEqual(C.H.mechanism_semantic_hash(C.research_strategy(ROW, 'Direction', configuration())),
            C.H.mechanism_semantic_hash(C.research_strategy(ROW, 'Direction', dict(configuration(), trend_direction='SHORT'))))

    def test_special_and_nontrend_templates_ignore_legal_direction(self):
        value = configuration()
        cases = [(C.H.frozen_row(family), {}) for family in ('mean_reversion', 'breakout')]
        cases += [(dict(param_id=name, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss='-0.035'), extra)
            for name, fast, slow, roi, extra in (
                ('CSM1', 24, 24, '0', {'cross_sectional_momentum': {'lookback_hours': 24, 'rebalance_utc_hour': 0}}),
                ('CSMF1', 1, 8, '0', {'cross_sectional_funding': {'settlement_hours': 8, 'signal_delay_hours': 1}}),
                ('CSMLBTC', 0, 24, '0', {'leader_following': {'minimum_move': .01, 'holding_hours': 8}}),
                ('BOCR1', 3, 6, '0.02', {'crash_rebound_failure': {'drop_fraction': .03,
                    'reclaim_fraction': .01, 'weak_bars': 2, 'failure_bars': 12, 'renewed_drop_fraction': .003}}))]
        for row, extra in cases:
            cfg = dict(deepcopy(value), **extra)
            original = C.research_strategy(row, 'Other', cfg)
            for direction in ('LONG', 'SHORT'):
                with self.subTest(row=row['param_id'], direction=direction):
                    self.assertEqual(C.research_strategy(row, 'Other', dict(cfg, trend_direction=direction)), original)


if __name__ == '__main__':
    unittest.main(verbosity=2)
