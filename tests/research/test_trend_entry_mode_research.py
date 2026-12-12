"""Rendered callbacks on synthetic frames; only IStrategy is stubbed, no engine."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_trend_direction_research as B

C, S, ROW = B.C, B.S, B.ROW
# Frozen generated-source fingerprints from both original C baselines.
# Keep historical source out of main; this checks the fixed fixture's byte contract.
STATE_SOURCE_SHA256 = {
    'LONG': '76fcb37e1bc6e3282458aa553847b431cb4dc8662cd94c676f5b52672ab5473b',
    'SHORT': 'cac29df972312d370793c15ca6e88e4d19d2db1c0950b636084e1323b2da13b0',
}


def configured(direction='LONG', mode='FIRST_CROSS'):
    return dict(B.configuration(), trend_direction=direction, trend_entry_mode=mode)


class TrendEntryMode(unittest.TestCase):
    def test_default_and_explicit_state_keep_exact_baseline_bytes(self):
        for direction in ('LONG', 'SHORT'):
            base = dict(B.configuration(), trend_direction=direction)
            for cfg in (base, dict(base, trend_entry_mode='STATE')):
                self.assertEqual(C.research_configuration(cfg), cfg)
                source = C.research_strategy(ROW, 'Direction', cfg)
                self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), STATE_SOURCE_SHA256[direction])

    def test_first_previous_equal_nan_volume_and_direction_exclusion(self):
        left = [11., 10., 11., 12., 10., 11., 9., 11., float('nan'), 11., 10., 11., 10., 11.]
        volume = [1.] * len(left)
        volume[11] = 0.
        expected = [0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1]
        for direction in ('LONG', 'SHORT'):
            frame = pd.DataFrame(dict(ema_fast=left if direction == 'LONG' else [10.] * len(left),
                ema_slow=left if direction == 'SHORT' else [10.] * len(left), volume=volume,
                enter_long=[0]*len(left), enter_short=[0]*len(left)))
            instance = B.strategy(configured(direction))
            result = instance.populate_entry_trend(frame, {})
            side = 'long' if direction == 'LONG' else 'short'
            other = 'short' if direction == 'LONG' else 'long'
            self.assertEqual(result['enter_'+side].fillna(0).tolist(), expected)
            self.assertFalse(result['enter_'+other].fillna(0).any())
            self.assertFalse((result['enter_long'].fillna(0) & result['enter_short'].fillna(0)).any())

    def test_closed_prefix_future_append_and_exit_behavior(self):
        frame = pd.DataFrame(dict(date=pd.date_range('2025-01-01', periods=80, freq='h', tz='UTC'),
            close=[100.+i for i in range(20)]+[120.-2*i for i in range(20)]
                +[80.+3*i for i in range(20)]+[140.-4*i for i in range(20)], volume=[1.]*80))
        def analyzed(instance, values):
            values = instance.populate_indicators(values.copy(), {})
            values = instance.populate_entry_trend(values, {})
            return instance.populate_exit_trend(values, {})
        for direction in ('LONG', 'SHORT'):
            cross = B.strategy(configured(direction))
            state = B.strategy(configured(direction, 'STATE'))
            complete = analyzed(cross, frame)
            side = 'long' if direction == 'LONG' else 'short'
            self.assertFalse((complete['enter_'+side].fillna(0).gt(0) &
                complete['exit_'+side].fillna(0).gt(0)).any())
            prefix = analyzed(cross, frame.iloc[:55])
            changed = frame.copy()
            changed.loc[55:, 'close'] = 100000.
            pd.testing.assert_frame_equal(complete.iloc[:55], prefix)
            pd.testing.assert_frame_equal(analyzed(cross, changed).iloc[:55], prefix)
            columns = ['ema_fast', 'ema_slow', 'exit_long']
            if direction == 'SHORT':
                columns.append('exit_short')
            pd.testing.assert_frame_equal(complete[columns], analyzed(state, frame)[columns])
            self.assertEqual((cross.minimal_roi, cross.stoploss, cross.startup_candle_count),
                (state.minimal_roi, state.stoploss, state.startup_candle_count))

    def test_actual_H_mechanism_hash_distinguishes_cross(self):
        for direction in ('LONG', 'SHORT'):
            state = C.research_strategy(ROW, 'Direction', configured(direction, 'STATE'))
            cross = C.research_strategy(ROW, 'Direction', configured(direction))
            self.assertNotEqual(C.H.mechanism_semantic_hash(state), C.H.mechanism_semantic_hash(cross))

    def test_special_and_nontrend_templates_keep_exact_source(self):
        cases = [(C.H.frozen_row(family), {}) for family in ('mean_reversion', 'breakout')]
        cases += [(dict(param_id=name, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss='-0.035'), extra)
            for name, fast, slow, roi, extra in (
                ('CSM1', 24, 24, '0', {'cross_sectional_momentum': {'lookback_hours': 24, 'rebalance_utc_hour': 0}}),
                ('CSMF1', 1, 8, '0', {'cross_sectional_funding': {'settlement_hours': 8, 'signal_delay_hours': 1}}),
                ('CSMLBTC', 0, 24, '0', {'leader_following': {'minimum_move': .01, 'holding_hours': 8}}),
                ('BOCR1', 3, 6, '0.02', {'crash_rebound_failure': {'drop_fraction': .03,
                    'reclaim_fraction': .01, 'weak_bars': 2, 'failure_bars': 12, 'renewed_drop_fraction': .003}}))]
        for row, extra in cases:
            for direction in ('LONG', 'SHORT'):
                value = dict(deepcopy(B.configuration()), trend_direction=direction, **extra)
                expected = C.research_strategy(row, 'Other', value)
                self.assertEqual(C.research_strategy(row, 'Other', dict(value, trend_entry_mode='FIRST_CROSS')), expected)

    def test_invalid_mode_and_unknown_field_rejected_by_original_entry(self):
        for mode in (None, 'first_cross', 'CROSS', '', True, 1, ['FIRST_CROSS'], {}):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'trend_entry_mode'):
                C.research_configuration(configured(mode=mode))
        value = dict(B.configuration(), trend_entry_modes='FIRST_CROSS')
        with self.assertRaisesRegex(ValueError, 'research_configuration_schema'):
            C.research_configuration(value)

    def test_changed_template_cannot_silently_keep_state(self):
        source = S.render(ROW, 'Direction').replace(
            '(dataframe["ema_fast"] > dataframe["ema_slow"])',
            '(dataframe["ema_fast"] >= dataframe["ema_slow"])')
        with patch.object(S, 'render', return_value=source), self.assertRaisesRegex(ValueError, 'trend.*template'):
            C.research_strategy(ROW, 'Direction', configured())


if __name__ == '__main__':
    unittest.main(verbosity=2)
