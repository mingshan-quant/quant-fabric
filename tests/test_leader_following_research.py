"""Closed-hour signal counterexamples and the existing research queue identity."""
import ast
from copy import deepcopy
from datetime import timedelta
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tests'), str(ROOT/'core/producer'), str(ROOT/'producer')]
import continuing_plan as C
from test_r55_node_research_config import configuration as baseline

BTC, ETH = 'BTC/USDT:USDT', 'ETH/USDT:USDT'


def configuration():
    value = baseline()
    value['leader_following'] = {'minimum_move': .005, 'holding_hours': 1}
    value['coordinates'].extend([
        ['trend', leader, lag, 24, '0', '-0.035']
        for leader in ('CSMLBTC', 'CSMLETH') for lag in (0, 1)])
    return value


def row(leader='CSMLBTC', lag=0):
    return dict(param_id=leader, ema_fast=lag, ema_slow=24, minimal_roi='0', stoploss='-0.035')


def strategy(lag=0):
    source = C.research_strategy(row(lag=lag), 'Leader', configuration())
    namespace = {}
    if importlib.util.find_spec('freqtrade') is None:
        # Pure pandas test: remove only the unavailable engine import/base.
        tree = ast.parse(source)
        tree.body = [n for n in tree.body if not isinstance(n, ast.ImportFrom)
                     or n.module != 'freqtrade.strategy']
        next(n for n in tree.body if isinstance(n, ast.ClassDef)).bases = []
        exec(compile(tree, '<leader-signal-methods>', 'exec'), namespace)
        return namespace['QFThinLeader']()
    exec(source, namespace)
    return namespace['QFThinLeader']({})


class Signals(unittest.TestCase):
    def setUp(self):
        self.dates = pd.date_range('2026-01-01', periods=80, freq='h', tz='UTC')
        self.target = pd.DataFrame({'date': self.dates, 'close': 100., 'volume': 1.})
        self.leader = self.target.copy()
        self.leader.loc[40:59, 'close'] = 101.
        self.leader.loc[60:, 'close'] = 99.

    def signals(self, lag=0, pair=ETH, length=80):
        subject = strategy(lag)
        subject.dp = SimpleNamespace(get_pair_dataframe=lambda **kw: self.leader.copy())
        return subject.populate_entry_trend(subject.populate_indicators(
            self.target.iloc[:length].copy(), {'pair': pair}), {})

    def test_sync_and_one_hour_lag_directions_and_visible_regime(self):
        for lag in (0, 1):
            out = self.signals(lag)
            self.assertEqual(out.index[out.enter_long.eq(1)].tolist(), [40+lag])
            self.assertEqual(out.index[out.enter_short.eq(1)].tolist(), [60+lag])
            self.assertEqual(out.loc[40+lag, 'enter_tag'], 'leader_market_up')
            self.assertEqual(out.loc[60+lag, 'enter_tag'], 'leader_market_down')
        # The state labels the same shock without filtering the entry.
        self.leader.loc[:38, 'close'] = 104.
        out = self.signals()
        self.assertEqual(out.loc[40, 'enter_long'], 1)
        self.assertEqual(out.loc[40, 'enter_tag'], 'leader_market_down')

    def test_future_rows_and_missing_or_zero_volume_hours(self):
        before = self.signals(length=50)[['enter_long', 'enter_short']]
        self.leader.loc[50:, 'close'] = 1e9
        pd.testing.assert_frame_equal(before, self.signals()[before.columns].iloc[:50])
        for missing in ('absent', 'zero_volume'):
            self.setUp()
            if missing == 'absent':
                self.leader = self.leader.drop(index=39)
            else:
                self.leader.loc[39, 'volume'] = 0.
            self.assertEqual(self.signals().loc[40, 'enter_long'], 0)
        self.setUp()
        self.target.loc[39, 'volume'] = 0.
        self.assertEqual(self.signals().loc[40, 'enter_long'], 0)

    def test_self_leader_already_followed_and_fixed_exit(self):
        self.assertEqual(self.signals(pair=BTC).enter_long.sum(), 0)
        self.target.loc[40:, 'close'] = 102.
        self.assertEqual(self.signals().loc[40, 'enter_long'], 0)
        subject = strategy()
        opened = self.dates[41].to_pydatetime()
        trade = SimpleNamespace(open_date_utc=opened)
        self.assertIsNone(subject.custom_exit(ETH, trade, opened+timedelta(minutes=59), 100., 0.))
        self.assertEqual(subject.custom_exit(ETH, trade, opened+timedelta(hours=1), 100., 0.),
                         'leader_fixed_horizon')

    def test_new_mechanisms_are_distinct_and_aliases_stay_neutral(self):
        cfg = configuration()
        C.research_configuration(cfg)
        sources = [C.research_strategy(row(leader, lag), 'Identity', cfg)
                   for leader in ('CSMLBTC', 'CSMLETH') for lag in (0, 1)]
        hashes = {C.H.mechanism_semantic_hash(source) for source in sources}
        self.assertEqual(len(hashes), 4)
        self.assertEqual(C.H.mechanism_semantic_hash(sources[0]), C.H.mechanism_semantic_hash(
            C.research_strategy(row(), 'Renamed', cfg)))
        for bad in (dict(row(), ema_fast=2), dict(row(), param_id='CSMLSOL')):
            with self.assertRaisesRegex(ValueError, 'leader_coordinate'):
                C.research_strategy(bad, 'Rejected', cfg)


class QueueIdentity(unittest.TestCase):
    def test_original_reservation_and_old_question_identity_survive_extension(self):
        import test_r55_node_research_config as T
        cfg = configuration()
        cfg['feedback_only_coordinates'] = deepcopy(baseline()['coordinates'])
        fixture = T.ConfiguredQueue('test_three_pairs_original_raw_funding_and_configuration_frozen_before_job')
        with patch.object(T, 'configuration', return_value=cfg):
            fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        context = T.R.local_context(fixture.root, fixture.version)
        catalogue = C.research_catalogue(fixture.root, context)
        state = T.S.state_locked(fixture.root)
        plain = deepcopy(context)
        plain['research_configuration'].pop('leader_following')
        plain['research_configuration']['coordinates'] = baseline()['coordinates']
        for member in catalogue['identity']['members']:
            if member['legacy_param_id'].startswith('CSML'):
                continue
            before = T.R._fresh_candidate(fixture.root, plain, catalogue, member, state, {})
            after = T.R._fresh_candidate(fixture.root, context, catalogue, member, state, {})
            for key in ('plan_id', 'research_question_sha256', 'strategy_sha256', 'history_queries'):
                self.assertEqual(before[key], after[key], key)
        first = T.R.preregister_fresh(fixture.root, fixture.version)
        job = T.L._local_reserve(fixture.root, T.R)
        self.assertEqual(job['research_panel_kind'], 'leader_following')
        self.assertEqual(job['research_pair'], ETH)
        self.assertEqual(len(T.I.resolve(fixture.root, job)['data_sha256']), len(cfg['pairs'])+2)
        self.assertEqual(T.L._local_reserve(fixture.root, T.R), job)
        self.assertEqual(T.R.preregister_fresh(fixture.root, fixture.version)['plan_id'], first['plan_id'])
        record = {'research_status': 'LOCAL_UNSIGNED_COMPLETE', 'runs': [
            {'metrics': {'trades': 30, 'Absolute profit': 1.}} for _ in range(7)]}
        self.assertEqual(C.research_result_fields(record, job)['research_method'], 'LEADER_FOLLOWING')
        fixture.original.preserved()

    def test_fixed_clock_normal_entry_cannot_extend_the_declared_window(self):
        import test_r55_node_research_config as T
        cfg = configuration()
        cfg.update(schema_version=2, training_clock='FIXED_CLOSED_UTC_WINDOW',
                   training_interval='20251101-20261111', reserved_intervals=['20261110-20261124'])
        fixture = T.ConfiguredQueue('test_three_pairs_original_raw_funding_and_configuration_frozen_before_job')
        with patch.object(T, 'configuration', return_value=cfg):
            fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        first = C.node_research(fixture.root)
        self.assertEqual(first['value']['reserved_intervals'], cfg['reserved_intervals'])
        self.assertIsNone(C.next_node_research(fixture.root, first))
        with self.assertRaisesRegex(ValueError, 'undeclared_window'):
            C.node_research(fixture.root, interval='20251101-20261112')
        exhausted = T.I.make_native_plan(fixture.root, fixture.original.at)
        self.assertEqual(exhausted['reason'], 'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
        self.assertFalse(exhausted['ready'])


if __name__ == '__main__':
    unittest.main()
