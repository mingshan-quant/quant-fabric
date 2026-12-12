"""Causal global ranking and original-queue binding; no orders or network."""
from copy import deepcopy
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
        self.frames = {pair:pd.DataFrame({'date':self.dates, 'close':100.*1.001**np.arange(300), 'volume':1.})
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

    def test_daily_exit_keeps_reselected_direction_and_exits_loser(self):
        result=self.strategy.populate_exit_trend(self.signals(),{})
        self.assertEqual(result.loc[result.enter_long.eq(1),'exit_long'].sum(),0)
        self.assertTrue((result.loc[result.exit_long.eq(1),'date'].dt.hour==23).all())
        loser=self.strategy.populate_exit_trend(self.signals(PAIRS[1]),{})
        self.assertTrue((loser.loc[loser.date.dt.hour.eq(23),'exit_long']==1).all())
        self.assertEqual(self.strategy.minimal_roi,{})

    def test_official_gap_filler_zero_volume_cannot_create_a_rank(self):
        from freqtrade.data.converter.converter import ohlcv_fill_up_missing_data
        peer=self.frames[PAIRS[1]].drop(index=200).copy()
        for key in ('open','high','low'):peer[key]=peer['close']
        filled=ohlcv_fill_up_missing_data(peer,'1h',PAIRS[1])
        self.assertEqual(filled.loc[200,'volume'],0)
        self.frames[PAIRS[1]]=filled
        self.assertEqual(self.signals().loc[263,'enter_long'],0)

    def test_pair_order_does_not_rekey_mechanism_and_zero_stop_refused(self):
        row=dict(param_id='CSM1',ema_fast=168,ema_slow=24,minimal_roi='0',stoploss='-0.035')
        first=C.research_strategy(row,'Test',configuration())
        cfg=configuration();cfg['pairs']=list(reversed(PAIRS))
        self.assertEqual(C.research_strategy(row,'Test',cfg),first)
        with self.assertRaisesRegex(ValueError,'cross_sectional_coordinate'):
            C.research_strategy(dict(row,stoploss='-0.0'),'Test',cfg)

    def test_pinned_engine_loop_does_not_leave_persistent_winner_flat(self):
        # Execute FT's real entry-before-exit loop with synthetic order fills.
        # This is an engine-loop regression, not a market backtest or return.
        import freqtrade.optimize.backtesting as B
        result=self.strategy.populate_exit_trend(self.signals(),{})
        pair=PAIRS[0];opened=[];live={pair:[]}
        engine=SimpleNamespace(_position_stacking=False,wallets=SimpleNamespace(update=lambda:None),
            manage_open_orders=lambda *a:False,trade_slot_available=lambda n:True,
            _try_close_open_order=lambda *a:False)
        def enter(pair,row,direction):
            trade=SimpleNamespace(is_short=False,entry_side='buy',exit_side='sell',has_open_position=True,
                open_date_utc=row[B.DATE_IDX],select_order=lambda *a,**kw:None)
            live[pair].append(trade);opened.append(trade);return trade
        def exit_trade(trade,row,at):
            custom=self.strategy.custom_exit(pair,trade,at,100.,0.)
            if row[-1] or custom:live[pair].remove(trade)
        engine._enter_trade=enter;engine._check_trade_exit=exit_trade
        with patch.object(B,'LocalTrade',SimpleNamespace(bt_trades_open_pp=live,bt_open_open_trade_count=0)), \
             patch.object(B.PairLocks,'is_pair_locked',return_value=False):
            for _,bar in result.iloc[168:].iterrows():
                row=[None]*(B.DATE_IDX+1)+[int(bar.exit_long)]
                row[B.DATE_IDX]=bar.date.to_pydatetime()+self.pd.Timedelta(hours=1)
                B.Backtesting.backtest_loop(engine,tuple(row),pair,row[B.DATE_IDX],
                    'long' if bar.enter_long else None,True)
        self.assertEqual(len(opened),1)
        self.assertEqual(live[pair],opened)


class ShadowExclusion(unittest.TestCase):
    def test_manual_declaration_and_packaging_cannot_promote_shadow(self):
        import tempfile
        import supply_core as S
        policy={'profile':A.CONFIGURED_TEST_PROFILE,'pair':PAIRS[1],
            'selection':'FIRST_SAMPLE_SUFFICIENT_IN_FROZEN_ORDER','minimum_comparable_rounds':30,
            'mode':'TEST','live':False}
        self.assertFalse(A.select_configured_test('/unused',{'research_pair':PAIRS[1],
            'research_panel':True},'trend',policy))
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);target=root/'items/10000/result.json';target.parent.mkdir(parents=True)
            target.write_text(json.dumps({'research_scope':'SINGLE_TARGET_CROSS_SECTION_SHADOW'}))
            with patch.object(A.S,'jobs',return_value=[]), \
                 self.assertRaisesRegex(ValueError,'shadow_not_deployable'):
                A.configured_original(root,{'item':'10000'})
            target.write_text('{}')
            with patch.object(A.S,'jobs',return_value=[{'item':'10000','research_panel':True}]), \
                 self.assertRaisesRegex(ValueError,'shadow_not_deployable'):
                A.configured_original(root,{'item':'10000'})
        from consume_feedback import feedback_members
        self.assertEqual(feedback_members({'family':'trend','pair':PAIRS[0]},[
            {'family':'trend','pair':PAIRS[0],'research_panel':True}]),[])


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
