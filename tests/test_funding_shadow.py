"""Settled-rate timing, exact peer binding and unchanged shadow exclusion."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'core/producer'),str(ROOT/'producer')]
import continuing_plan as C
import analysis_gate_v1 as A
from test_cross_sectional_research import configuration as momentum,PAIRS

def configuration():
    cfg=deepcopy(momentum())
    cfg['feedback_only_coordinates']=deepcopy(cfg['coordinates'])
    cfg['coordinates'].append(['trend','CSMF1',1,8,'0','-0.035'])
    cfg['cross_sectional_funding']={'settlement_hours':8,'signal_delay_hours':1}
    return cfg

class Signals(unittest.TestCase):
    def setUp(self):
        import pandas as pd
        self.pd=pd;self.dates=pd.date_range('2026-01-01',periods=300,freq='h',tz='UTC')
        self.frames={p:pd.DataFrame({'date':self.dates[::8],
            'funding_rate':.001 if p==PAIRS[0] else -.002})for p in PAIRS}
        cfg=configuration();self.row=dict(param_id='CSMF1',ema_fast=1,ema_slow=8,minimal_roi='0',stoploss='-0.035')
        ns={};exec(C.research_strategy(self.row,'Funding',cfg),ns)
        self.strategy=ns['QFThinFunding']({})
        self.strategy.dp=SimpleNamespace(get_pair_dataframe=lambda pair,timeframe,candle_type:self.frames[pair].copy())
    def signals(self,pair=PAIRS[1],length=300,volume=1.):
        data=self.pd.DataFrame({'date':self.dates[:length],'close':100.,'volume':volume})
        return self.strategy.populate_exit_trend(self.strategy.populate_entry_trend(
            self.strategy.populate_indicators(data,{'pair':pair}),{}),{})
    def test_negative_extreme_longs_only_after_frozen_delay(self):
        out=self.signals();entered=out[out.enter_long.eq(1)]
        self.assertGreater(len(entered),0);self.assertTrue((entered.date.dt.hour%8==1).all())
        self.assertEqual(out.loc[0,'enter_long'],0);self.assertEqual(out.enter_short.sum(),0)
        self.assertEqual(self.signals(PAIRS[0]).enter_short.sum(),0)
        self.assertEqual(entered.exit_long.sum(),0)
    def test_positive_extreme_shorts_and_ties_are_symbol_ordered(self):
        self.frames[PAIRS[0]]['funding_rate']=.003
        self.assertGreater(self.signals(PAIRS[0]).enter_short.sum(),0)
        self.frames[PAIRS[1]]['funding_rate']=.003
        self.assertGreater(self.signals(PAIRS[0]).enter_short.sum(),0)
        self.assertEqual(self.signals(PAIRS[1]).enter_short.sum(),0)
        cfg=configuration();cfg['pairs'].reverse()
        self.assertEqual(C.research_strategy(self.row,'Funding',cfg),C.research_strategy(self.row,'Funding',configuration()))
    def test_later_funding_cannot_change_earlier_signals(self):
        before=self.signals(length=17)[['enter_long','enter_short']]
        self.frames[PAIRS[0]].loc[self.frames[PAIRS[0]].date>=self.dates[16],'funding_rate']=100.
        after=self.signals()[['enter_long','enter_short']].iloc[:17]
        self.pd.testing.assert_frame_equal(before,after)
    def test_missing_settlement_is_not_carried_across_the_interval(self):
        self.frames[PAIRS[0]]=self.frames[PAIRS[0]].drop(index=1)
        out=self.signals();self.assertEqual(out.loc[9,'enter_long'],0)
        self.assertEqual(out.loc[9,'exit_long'],1)
        self.assertEqual(out.loc[17,'enter_long'],1)
    def test_empty_peer_zero_rate_and_gap_bar_cannot_create_an_entry(self):
        self.frames[PAIRS[0]]=self.pd.DataFrame()
        self.assertEqual(self.signals().enter_long.sum(),0)
        self.setUp()
        for frame in self.frames.values():frame['funding_rate']=0.
        self.assertEqual(self.signals().enter_long.sum()+self.signals().enter_short.sum(),0)
        self.setUp();out=self.signals(volume=0.)
        self.assertEqual(out.enter_long.sum()+out.enter_short.sum()+out.exit_long.sum()+out.exit_short.sum(),0)
    def test_descriptor_requires_bounded_clock_and_unchanged_stop(self):
        for desc in ({'settlement_hours':8,'signal_delay_hours':0},{'settlement_hours':7,'signal_delay_hours':1}):
            cfg=configuration();cfg['cross_sectional_funding']=desc
            with self.assertRaises(ValueError):C.research_configuration(cfg)
        with self.assertRaisesRegex(ValueError,'funding_coordinate'):
            C.research_strategy(dict(self.row,stoploss='-0.0'),'Funding',configuration())

class QueueBinding(unittest.TestCase):
    def test_original_queue_binds_peer_funding_and_keeps_shadow_out_of_packages(self):
        import test_r55_node_research_config as T
        cfg=configuration();fixture=T.ConfiguredQueue('test_three_pairs_original_raw_funding_and_configuration_frozen_before_job')
        with patch.object(T,'configuration',return_value=cfg):fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        plan=T.R.preregister_fresh(fixture.root,fixture.version);job=T.L._local_reserve(fixture.root,T.R)
        self.assertTrue(job['research_panel']);self.assertEqual(job['research_panel_kind'],'funding_rate')
        pins=T.I.resolve(fixture.root,job)['data_sha256']
        other=next(p for p in PAIRS if p!=job['research_pair']).replace('/','_').replace(':','_')
        self.assertIn(other+'-1h-funding_rate.json',pins);self.assertNotIn(other+'-1h-futures.json',pins)
        self.assertEqual(len(pins),len(PAIRS)+2)
        self.assertEqual(T.L._local_reserve(fixture.root,T.R),job)
        record={'research_status':'LOCAL_UNSIGNED_COMPLETE','runs':[{'metrics':{'trades':30,'Absolute profit':1.}}for _ in range(7)]}
        fields=C.research_result_fields(record,job)
        self.assertEqual(fields['research_method'],'CROSS_SECTIONAL_FUNDING')
        self.assertIsNone(A.configured_pool_rank(dict(record,**fields)))
        policy={'profile':A.CONFIGURED_TEST_PROFILE,'pair':PAIRS[1],
            'selection':'FIRST_SAMPLE_SUFFICIENT_IN_FROZEN_ORDER','minimum_comparable_rounds':30,
            'mode':'TEST','live':False}
        self.assertFalse(A.select_configured_test('/unused',job,'trend',policy))
        context=T.R.local_context(fixture.root,fixture.version);catalogue=C.research_catalogue(fixture.root,context)
        old=next(m for m in catalogue['identity']['members']if m['legacy_param_id']=='CSM1')
        before=T.R._fresh_candidate(fixture.root,context,catalogue,old,T.S.state_locked(fixture.root),{})
        plain=deepcopy(context);plain['research_configuration'].pop('cross_sectional_funding')
        after=T.R._fresh_candidate(fixture.root,plain,catalogue,old,T.S.state_locked(fixture.root),{})
        self.assertEqual(before['research_question_sha256'],after['research_question_sha256'])
        self.assertEqual(before['strategy_sha256'],after['strategy_sha256'])
        fixture.original.preserved()

if __name__=='__main__':unittest.main()
