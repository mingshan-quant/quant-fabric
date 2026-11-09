"""Causal global ranking and original-queue binding; no orders or network."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tests'), str(ROOT/'core/producer'), str(ROOT/'producer')]
import continuing_plan as C
import analysis_gate_v1 as A
from test_r55_node_research_config import configuration as baseline

PAIRS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']

def configuration():
    value = baseline()
    value['pairs'] = PAIRS
    value['feedback_only_coordinates'] = deepcopy(value['coordinates'])
    value['coordinates'].append(['trend','CSM1',168,24,'0','-0.035'])
    value['cross_sectional_momentum'] = {'lookback_hours':168,'rebalance_utc_hour':0}
    return value


class Signals(unittest.TestCase):
    def setUp(self):
        import pandas as pd
        import numpy as np
        self.pd, self.np = pd, np
        self.dates = pd.date_range('2026-01-01', periods=300, freq='h', tz='UTC')
        self.frames = {pair:pd.DataFrame({'date':self.dates, 'close':100.*1.001**np.arange(300)})
                       for pair in PAIRS}
        self.frames[PAIRS[1]]['close'] = 100.
        cfg = configuration()
        namespace = {}
        exec(C.research_strategy(dict(param_id='CSM1',ema_fast=168,ema_slow=24,
            minimal_roi='0',stoploss='-0.035'),'Test',cfg), namespace)
        self.strategy = namespace['QFThinTest']({})
        self.strategy.dp = SimpleNamespace(get_pair_dataframe=lambda pair,timeframe:self.frames[pair].copy())

    def signals(self, pair=PAIRS[0], length=300):
        frame=self.frames[pair].iloc[:length].copy()
        return self.strategy.populate_entry_trend(self.strategy.populate_indicators(frame,{'pair':pair}),{})

    def test_only_closed_daily_bar_can_choose_positive_winner(self):
        result=self.signals()
        selected=result[result.enter_long==1]
        self.assertTrue(len(selected)>0)
        self.assertTrue((selected.date.dt.hour==23).all())
        self.assertTrue((selected.index>=168).all())
        self.assertEqual(result.enter_short.sum(),0)
        self.assertEqual(self.signals(PAIRS[1]).enter_long.sum(),0)

    def test_negative_loser_short_and_symbol_tie_break(self):
        self.frames[PAIRS[0]]['close']=100.
        self.frames[PAIRS[1]]['close']=100.*.998**self.np.arange(300)
        self.assertGreater(self.signals(PAIRS[1]).enter_short.sum(),0)
        self.frames[PAIRS[0]]['close']=self.frames[PAIRS[1]]['close']
        self.assertGreater(self.signals().enter_short.sum(),0)
        self.assertEqual(self.signals(PAIRS[1]).enter_short.sum(),0)

    def test_future_peer_rows_cannot_change_prior_signals(self):
        before=self.signals(length=264)[['enter_long','enter_short']]
        self.frames[PAIRS[1]].loc[264:,'close']=1e12
        after=self.signals()[['enter_long','enter_short']].iloc[:264]
        self.pd.testing.assert_frame_equal(before,after)

    def test_missing_peer_or_hour_never_fills_forward(self):
        self.frames[PAIRS[1]]=self.frames[PAIRS[1]].drop(index=200)
        self.assertEqual(int(self.signals().loc[263,'enter_long']),0)
        self.frames[PAIRS[1]]=self.pd.DataFrame()
        self.assertEqual(self.signals().enter_long.sum(),0)

    def test_exit_boundary_does_not_suppress_new_entry_or_close_immediately(self):
        trade=SimpleNamespace(open_date_utc=datetime(2026,1,10,tzinfo=timezone.utc))
        call=lambda at:self.strategy.custom_exit(PAIRS[0],trade,at,100.,0.)
        self.assertIsNone(call(datetime(2026,1,10,0,1,tzinfo=timezone.utc)))
        self.assertEqual(call(datetime(2026,1,11,tzinfo=timezone.utc)),'daily_rebalance')
        result=self.strategy.populate_exit_trend(self.signals(),{})
        self.assertEqual(result.exit_long.sum()+result.exit_short.sum(),0)
        self.assertEqual(self.strategy.minimal_roi,{})


class QueueBinding(unittest.TestCase):
    def test_panel_uses_original_reservation_full_peer_inputs_and_shadow_result(self):
        import test_r55_node_research_config as T
        cfg=configuration()
        fixture=T.ConfiguredQueue('test_three_pairs_original_raw_funding_and_configuration_frozen_before_job')
        with patch.object(T,'configuration',return_value=cfg):fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        first=T.R.preregister_fresh(fixture.root,fixture.version)
        job=T.L._local_reserve(fixture.root,T.R)
        self.assertTrue(job['research_panel'])
        self.assertEqual(job['research_panel_pairs'],PAIRS)
        self.assertEqual(len(T.I.resolve(fixture.root,job)['data_sha256']),4)
        self.assertEqual(T.L._local_reserve(fixture.root,T.R),job)
        self.assertEqual(T.R.preregister_fresh(fixture.root,fixture.version)['plan_id'],first['plan_id'])
        record={'research_status':'LOCAL_UNSIGNED_COMPLETE',
                'runs':[{'metrics':{'trades':30,'Absolute profit':1.}} for _ in range(7)]}
        fields=C.research_result_fields(record,job)
        self.assertTrue(fields['counts_as_effective_research'])
        self.assertEqual(fields['research_scope'],'SINGLE_TARGET_CROSS_SECTION_SHADOW')
        self.assertIsNone(A.configured_pool_rank(dict(record,**fields)))
        context=T.R.local_context(fixture.root,fixture.version)
        catalogue=C.research_catalogue(fixture.root,context)
        old=next(m for m in catalogue['identity']['members'] if not m.get('research_panel'))
        before=T.R._fresh_candidate(fixture.root,context,catalogue,old,T.S.state_locked(fixture.root),{})
        plain=deepcopy(context);plain['research_configuration'].pop('cross_sectional_momentum')
        after=T.R._fresh_candidate(fixture.root,plain,catalogue,old,T.S.state_locked(fixture.root),{})
        self.assertEqual(before['plan_id'],after['plan_id'])
        self.assertEqual(before['history_queries'],after['history_queries'])
        frozen=T.R.native_active_plan(fixture.root,T.S.state_locked(fixture.root))
        old_config=deepcopy(cfg)
        old_config.pop('cross_sectional_momentum')
        old_config['coordinates']=[r for r in old_config['coordinates'] if r[1]!='CSM1']
        T.S.atomic(fixture.root/C.NODE_RESEARCH_PATH,old_config)
        self.assertEqual(T.R.native_active_plan(fixture.root,T.S.state_locked(fixture.root)),frozen)
        fixture.original.preserved()


if __name__=='__main__':unittest.main()
