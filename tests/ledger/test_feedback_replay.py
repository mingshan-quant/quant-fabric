"""Frozen bar replay reception and causal continuation; all execution below is inert."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT),str(ROOT/'core/producer'),str(ROOT/'producer')]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import supply_core as S
from test_r55_frozen_feedback_decision import events,cycle,details
from test_r55_feedback_native_mini import Hub


def rule(root,after=0):
    r={'schema_version':1,'rule':'FROZEN_BAR_REPLAY_V1','package_sha256':'a'*64,
       'producer_id':'research-01','family':'trend','pair':'BTC/USDT:USDT',
       'strategy_class':'QFFrozenTest','engine':'2026.10','timeframe_minutes':60,'direction':'LONG',
       'qualification':'NOT_GRANTED','family_elimination':False,'Hub_action':False,
       'entry_bar_tolerance':1,'profit_stake_tolerance':'0.005','minimum_replays_before_pause':3,
       'declared_at':'2026-10-30T00:00:00Z','after_cursor':after,
       'base_row':{'param_id':'T1','ema_fast':16,'ema_slow':48,'minimal_roi':'0.02','stoploss':'-0.03'}}
    S.exclusive(F._bar_rule_path(root,'a'*64),S.canonical(r)+b'\n');return r


class Replay(unittest.TestCase):
    def test_joint_round_matches_its_pair_but_has_no_comparable_portfolio_state(self):
        r=rule(self.root);pairs=['ETH/USDT:USDT','SOL/USDT:USDT']
        cfg=dict(dry_run_wallet=500,available_capital=500,stake_amount=20,max_open_trades=-1,
            exchange={'pair_whitelist':pairs})
        r.update(pair=pairs[0],execution_pairs=pairs,execution_config=cfg,execution_config_sha256=S.digest(cfg))
        S.atomic(F._bar_rule_path(self.root,'a'*64),r)
        payload=events(1,pair=pairs[1])[0]['payload']
        decision=F._bar_replay_disposition(self.root,payload,1)
        self.assertEqual((decision['status'],decision['pair'],decision['joint_state']),('NO_CHANGE',pairs[1],'UNKNOWN'))
        self.assertEqual(decision['comparable_rounds'],0)
        self.assertEqual(F.compare_bar_replay(r,payload['round_execution'],[])['status'],'INCOMPLETE')
        with patch.object(F,'_replay_runner',side_effect=AssertionError('no single-pair replay')):
            self.assertEqual(F._perform_bar_replay(self.root,{'payload':payload},r,self.root,'unused')['status'],'INCOMPLETE')
        original=events(1,pair=pairs[1]);cycle(self.root,self.key,Hub(self.key,original))
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64)['completed'],0)
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],original[-1]['sequence'])
        payload['event']['pair']='ZEC/USDT:USDT'
        self.assertEqual(F._bar_replay_disposition(self.root,payload,1)['reason'],'BEFORE_PROSPECTIVE_REPLAY_REGISTRATION')

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.key=Ed25519PrivateKey.generate()

    def receive(self,n=1):
        h=Hub(self.key,events(n));cycle(self.root,self.key,h);return h

    def broken_replay(self,package='b'*64):
        original=S.load(F._bar_rule_path(self.root,'a'*64))or rule(self.root)
        if not F._bar_rule_path(self.root,package).exists():
            S.atomic(F._bar_rule_path(self.root,package),dict(original,package_sha256=package))
        sequence=F.transport_cursor(self.root)['remote_ack_cursor']+1
        event=events(sequence)[-1];event['payload']['event']['package_sha256']=package
        event['payload']['round_execution']['package_sha256']=package
        cycle(self.root,self.key,Hub(self.key,[event]))
        work=self.root/'state/feedback_replays'/F._replay_key(event['payload'])
        scope=['research-01',event['payload']['source'],event['payload']['event']['run_id'],event['payload']['event']['event_id']]
        S.atomic(work/'intent.json',{'package_sha256':package,'feedback_key':'signed-cursor-'+S.digest(scope)})
        S.atomic(work/'decision.json',{'package_sha256':package,'feedback_key':'changed','status':'MATCH'})
        return work

    def test_bad_foreign_replay_preserves_healthy_parent_and_sample(self):
        rule(self.root);self.receive()
        F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'})
        work=self.broken_replay();bad=(work/'decision.json').read_bytes()
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':1,'matched':1,'paused':False})
        parents=F.native_followup_requests(self.root)
        self.assertEqual(len(parents),1)
        self.assertEqual(F.validate_native_parent(self.root,parents[0],'trend','BTC/USDT:USDT'),parents[0])
        errors=[];self.assertEqual(F.native_followup_requests(self.root,errors=errors),parents)
        self.assertEqual(errors[0]['path'],str(work.relative_to(self.root)))
        self.assertIn('replay_decision_parent_changed',errors[0]['reason'])
        self.assertEqual((work/'decision.json').read_bytes(),bad)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),before)

    def test_bad_feedback_record_does_not_discard_healthy_replay_parent(self):
        rule(self.root);self.receive()
        F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'})
        path=self.root/'state/feedback_records_v1'/('key-'+S.digest(b'broken')+'.json')
        path.write_bytes(b'{')
        parents=F.native_followup_requests(self.root)
        self.assertEqual(len(parents),1)
        errors=[];self.assertEqual(F.native_followup_requests(self.root,errors=errors),parents)
        self.assertEqual(errors[0]['file'],path.name)
        self.assertEqual(path.read_bytes(),b'{')

    def test_same_package_corruption_keeps_sample_unknown(self):
        self.broken_replay('a'*64)
        with self.assertRaisesRegex(ValueError,'replay_decision_parent_changed'):
            F.replay_sample_counts(self.root,'a'*64)
        errors=[];self.assertFalse(F.native_followup_requests(self.root,errors=errors))
        self.assertEqual(len(errors),1)

    def test_unknown_owner_and_malformed_sample_fail_closed_without_type_crash(self):
        work=self.broken_replay('a'*64)
        for intent,decision in [([],{}),({'package_sha256':'a'*64},[]),
                ({'package_sha256':'a'*64},{'package_sha256':'a'*64,'status':'MATCH','completed_at':0})]:
            with self.subTest(intent=intent,decision=decision):
                S.atomic(work/'intent.json',intent);S.atomic(work/'decision.json',decision)
                with self.assertRaises(ValueError):F.replay_sample_counts(self.root,'a'*64)

    def test_parent_durability_failure_propagates_without_authorization(self):
        rule(self.root);self.receive()
        F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'})
        with patch.object(S,'sync_file',side_effect=OSError('disk_sync_failed')):
            with self.assertRaisesRegex(OSError,'disk_sync_failed'):
                F.native_followup_requests(self.root)

    def test_each_new_round_queues_before_ACK_then_one_durable_neighbor_parent(self):
        rule(self.root);hub=self.receive()
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        self.assertEqual(F.transport_cursor(self.root)['remote_ack_cursor'],hub.events[0]['sequence'])
        self.assertEqual(next(iter(before['successor_followups'].values()))['status'],'REPLAY_PENDING')
        calls=[]
        def execute(*args):calls.append(args[1]['payload']['event']['event_id']);return {'status':'MATCH'}
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=execute),'PROGRESS')
        parents=F.native_followup_requests(self.root);self.assertEqual(len(parents),1)
        self.assertEqual(parents[0]['kind'],'BAR_REPLAY_NEIGHBOR')
        self.assertEqual(F.validate_native_parent(self.root,parents[0],'trend','BTC/USDT:USDT'),parents[0])
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=execute))
        self.assertEqual(len(calls),1)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),before)

    def test_no_retroactive_decision_or_old_ACK_change(self):
        hub=self.receive();old=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        rule(self.root,after=1);hub.events=events(2);cycle(self.root,self.key,hub)
        new=S.load(self.root/'state/feedback_consumed.json')
        for k,d in old['successor_followups'].items():self.assertEqual(new['successor_followups'][k],d)
        replay=[v for v in new['successor_followups'].values()if v['status']=='REPLAY_PENDING']
        self.assertEqual(len(replay),1)

    def test_failed_replay_is_not_a_match_denominator_and_supply_can_continue(self):
        rule(self.root);self.receive()
        F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE'})
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':0,'matched':0,'paused':False})
        self.assertFalse(F.native_followup_requests(self.root))
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=lambda *a:self.fail('failure must not rerun')))

    def test_three_comparisons_below_two_matches_pause_only_new_candidate_children(self):
        rule(self.root);hub=self.receive(3);outcomes=iter(['MATCH','MISMATCH','MISMATCH'])
        for _ in range(3):F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':next(outcomes)})
        counts=F.replay_sample_counts(self.root,'a'*64);self.assertEqual(counts,{'completed':3,'matched':1,'paused':True})
        p=F.native_followup_requests(self.root)[0];self.assertFalse(F.followup_allowed(self.root,p))
        # Existing frozen parent remains valid even when further derivation stops.
        self.assertEqual(F.validate_native_parent(self.root,p,'trend','BTC/USDT:USDT'),p)
        self.assertEqual(len(hub.events),3)
        self.assertFalse(F.candidate_downgraded(self.root,'1','f'*64))

    def test_changed_intent_owner_cannot_release_existing_package_pause(self):
        rule(self.root);self.receive(3);outcomes=iter(['MATCH','MISMATCH','MISMATCH'])
        for _ in range(3):F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':next(outcomes)})
        parent=F.native_followup_requests(self.root)[0]
        self.assertTrue(F.replay_sample_counts(self.root,'a'*64)['paused'])
        self.assertFalse(F.followup_allowed(self.root,parent))
        work=next(p for p in F._replay_directories(self.root)if S.load(p/'decision.json')['status']=='MISMATCH')
        decision=(work/'decision.json').read_bytes()
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        intent=S.load(work/'intent.json');intent['package_sha256']='b'*64;S.atomic(work/'intent.json',intent)
        with self.assertRaises(ValueError):F.replay_sample_counts(self.root,'a'*64)
        with self.assertRaises(ValueError):F.followup_allowed(self.root,parent)
        self.assertEqual((work/'decision.json').read_bytes(),decision)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),before)

    def test_changing_intent_and_decision_owner_cannot_hide_original_sample(self):
        rule(self.root);self.receive(3);outcomes=iter(['MATCH','MISMATCH','MISMATCH'])
        for _ in range(3):F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':next(outcomes)})
        work=next(p for p in F._replay_directories(self.root)if S.load(p/'decision.json')['status']=='MISMATCH')
        for name in ('intent.json','decision.json'):
            value=S.load(work/name);value['package_sha256']='b'*64;S.atomic(work/name,value)
        with self.assertRaisesRegex(ValueError,'replay_sample_owner_not_bound'):
            F.replay_sample_counts(self.root,'a'*64)

    def test_unbound_foreign_sample_is_not_excluded_on_its_own_claim(self):
        work=self.root/'state/feedback_replays'/('f'*64)
        intent={'package_sha256':'b'*64}
        S.atomic(work/'intent.json',intent)
        S.atomic(work/'decision.json',dict(intent,status='MATCH',completed_at=S.now(),transport_sequence=1,feedback_key='unknown'))
        with self.assertRaisesRegex(ValueError,'replay_sample_owner_not_bound'):
            F.replay_sample_counts(self.root,'a'*64)

    def test_trade_details_cannot_create_a_second_replay(self):
        rule(self.root);hub=self.receive();hub.events.append(details(hub.events[0],2));cycle(self.root,self.key,hub)
        called=[]
        def execute(*a):called.append(1);return {'status':'MATCH'}
        F.advance_bar_replay(self.root,python='inert',run=execute)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=execute))
        self.assertEqual(called,[1]);self.assertEqual(len(F.native_followup_requests(self.root)),1)

    def test_live_or_unknown_replay_child_does_not_send_again(self):
        rule(self.root);self.receive()
        def live(*a):raise BlockingIOError('existing Core receipt identifies live child')
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=live),'WAIT_FEEDBACK_REPLAY_CHILD')
        self.assertFalse(list((self.root/'state/feedback_replays').glob('*/decision.json')))

    def test_matching_negative_net_is_model_agreement_not_economic_pass(self):
        r=rule(self.root);x=events(1,net='-0.1')[0]['payload']['round_execution'];stake=float(x['stake_amount'])
        t={'pair':r['pair'],'open_date':x['opened_at'],'is_short':False,'exit_reason':'exit_signal',
           'profit_abs':-.1,'stake_amount':stake,'funding_fees':0.0}
        d=F.compare_bar_replay(r,x,[t]);self.assertEqual(d['status'],'MATCH')
        self.assertEqual(d['economic_qualification'],'NOT_GRANTED');self.assertFalse(d['counts_as_OOS'])
        t['open_date']='2026-10-31T02:00:01Z'
        self.assertEqual(F.compare_bar_replay(r,x,[t])['status'],'MISMATCH')
        x['funding_fees']='UNKNOWN';self.assertEqual(F.compare_bar_replay(r,x,[t])['status'],'INCOMPLETE')

    def test_force_exit_and_wrong_direction_are_not_a_reproduced_round(self):
        r=rule(self.root);x=events(1)[0]['payload']['round_execution']
        t={'pair':r['pair'],'open_date':x['opened_at'],'is_short':True,'exit_reason':'roi',
           'profit_abs':.23,'stake_amount':20.0,'funding_fees':0.0}
        self.assertEqual(F.compare_bar_replay(r,x,[t])['status'],'MISMATCH')
        t.update(is_short=False,exit_reason='force_exit')
        self.assertEqual(F.compare_bar_replay(r,x,[t])['status'],'MISMATCH')

    def test_neighbor_changes_one_numeric_period_and_preserves_exit_economics(self):
        r=rule(self.root);parent={'kind':'BAR_REPLAY_NEIGHBOR','family':'trend','pair':r['pair'],'base_row':r['base_row']}
        def member(id,**changes):return {'member_id':id,'family':'trend','pair':r['pair'],'row':dict(r['base_row'],**changes)}
        good=member('a',ema_fast=8);far=member('b',ema_fast=32);bad=member('c',ema_fast=8,ema_slow=64);exit_change=member('d',stoploss='-0.05')
        self.assertEqual(F.feedback_members(parent,[bad,exit_change,far,good]),[good,far])

    def test_core_adapter_uses_public_downloader_private_results_and_parameter_export(self):
        import types,zipfile,os
        r=rule(self.root);r.update(engine_image='official-test-image',timeframe='1h',warmup_candles=240,
            fee_per_side='0.0005',item='1',strategy_sha256=S.digest(b'class QFFrozenTest: pass\n'))
        S.atomic(F._bar_rule_path(self.root,'a'*64),r)
        package=self.root/'packages/frozen';package.mkdir(parents=True)
        (package/'strategy.py').write_bytes(b'class QFFrozenTest: pass\n')
        S.atomic(package/'manifest.json',{'strategy_class':r['strategy_class']})
        cfg=self.root/'items/1/execution/config.json'
        S.atomic(cfg,{'dry_run':True,'fee':.0005,'available_capital':1000,
            'futures_funding_rate':0,'exchange':{'name':'binance','pair_whitelist':[r['pair']],
            'key':'','secret':'','ccxt_config':{'urls':{'api':'frozen-metadata'}}}})
        reception={'payload':events(1)[0]['payload'],'scope_identity':['research-01','native_round_v1','run','event']}
        x=reception['payload']['round_execution'];work=self.root/'state/feedback_replays'/F._replay_key(reception['payload']);work.mkdir(parents=True)
        calls=[];core=types.SimpleNamespace(ROOT='original',PY='original-python',INPUT_BINDING={'original':True})
        def invoke(args,tag,item):
            calls.append((tag,args,copy.deepcopy(core.INPUT_BINDING)))
            if tag=='diagnostic':
                return {'exit_code':0,'timed_out':False,'resource_stop':None,'artifacts':[]}
            if tag=='download':
                data=Path(args[args.index('--datadir')+1])
                from datetime import datetime
                import math
                seconds=3600;opened=datetime.fromisoformat(x['opened_at'].replace('Z','+00:00')).timestamp()
                closed=datetime.fromisoformat(x['closed_at'].replace('Z','+00:00')).timestamp()
                left=int(opened//seconds*seconds-seconds-240*seconds)*1000
                right=int(math.ceil(closed/seconds)*seconds+seconds)*1000
                for kind in ('futures','mark','funding_rate'):
                    step=8*3600000 if kind=='funding_rate'else 3600000
                    rows=[[ts,0]if kind=='funding_rate'else[ts,100,101,99,100,1]for ts in range(math.ceil(left/step)*step,right,step)]
                    S.atomic(data/('futures/BTC_USDT_USDT-1h-'+kind+'.json'),rows)
                self.assertIn('--no-parallel-download',args)
                downloaded=S.load(Path(args[args.index('--config')+1]))
                self.assertNotIn('urls',downloaded['exchange']['ccxt_config'])
                return {'exit_code':0,'timed_out':False,'resource_stop':None,'artifacts':[]}
            directory=Path(args[args.index('--backtest-directory')+1]);z=directory/'original.zip'
            t={'pair':r['pair'],'open_date':x['opened_at'],'is_short':False,'exit_reason':'roi',
               'profit_abs':float(x['net_profit']),'stake_amount':float(x['stake_amount']),'funding_fees':0.0}
            with zipfile.ZipFile(z,'w')as archive:
                archive.writestr('result.json',json.dumps({'strategy':{r['strategy_class']:{'trades':[t]}}}))
                archive.writestr('result_QFFrozenTest.json',json.dumps({'strategy_name':r['strategy_class'],'params':{}}))
                archive.writestr('result_config.json','{}')
            return {'exit_code':0,'timed_out':False,'resource_stop':None,
                    'artifacts':[{'path':str(z),'sha256':S.file_hash(z),'bytes':z.stat().st_size}]}
        core.run_freqtrade=invoke
        with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine'])}),patch.object(F,'_replay_runner',return_value=core),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}):
            result=F._perform_bar_replay(self.root,reception,r,work,'inert-python')
        self.assertEqual(result['status'],'MATCH');self.assertEqual([x[0]for x in calls],['download','replay'])
        self.assertIn('data_files',calls[-1][2]);self.assertEqual(core.ROOT,str(work))
        self.assertIn('replay_rule_sha256',core.INPUT_BINDING)
        replay_cfg=S.load(work/'backtest.config.json');self.assertNotIn('futures_funding_rate',replay_cfg)
        self.assertNotIn('available_capital',replay_cfg);self.assertEqual(replay_cfg['fee'],.0005)
        # A backtest retry keeps the already-frozen market snapshot. No new
        # download, altered input window, or old result-directory reuse.
        S.atomic(work/'download.execution.json',{'result':{'exit_code':0,'timed_out':False}})
        retry=work/'retries/1';retry.mkdir(parents=True)
        with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine'])}),patch.object(F,'_replay_runner',return_value=core),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}):
            again=F._perform_bar_replay(self.root,reception,r,retry,'inert-python',recovery_from=work)
        self.assertEqual(again['status'],'MATCH')
        self.assertEqual([x[0]for x in calls],['download','replay','replay'])
        self.assertEqual(S.load(retry/'downloaded_inputs.json'),S.load(work/'downloaded_inputs.json'))
        self.assertEqual(S.load(retry/'backtest.config.json')['datadir'],str(work/'data'))
        self.assertIn('replay_rule_sha256',core.INPUT_BINDING)
        mismatch=work/'retries/2';mismatch.mkdir(parents=True)
        self.broken_replay()
        with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine'])}),patch.object(F,'_replay_runner',return_value=core),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}),patch.object(F,'compare_bar_replay',return_value={'status':'MISMATCH','reason':'CONTROLLED_REAL_COMPARISON'}):
            comparison=F._perform_bar_replay(self.root,reception,r,mismatch,'inert-python',recovery_from=work)
        self.assertEqual(comparison['status'],'MISMATCH')
        self.assertEqual(comparison['diagnostic_child']['exit_code'],0)
        self.assertEqual(calls[-1][0],'diagnostic')
        self.assertEqual(comparison['diagnostic_parent_feedback_id'],reception['payload']['event']['event_id'])


    def test_changed_rule_cannot_authorize_a_saved_parent(self):
        rule(self.root);self.receive();F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'})
        parent=F.native_followup_requests(self.root)[0]
        r=S.load(F._bar_rule_path(self.root,'a'*64));r['profit_stake_tolerance']='0.5';S.atomic(F._bar_rule_path(self.root,'a'*64),r)
        errors=[];self.assertFalse(F.native_followup_requests(self.root,errors=errors))
        self.assertIn('original_rule_changed',errors[0]['reason'])
        with self.assertRaisesRegex(ValueError,'feedback_native_parent_binding'):
            F.validate_native_parent(self.root,parent,'trend','BTC/USDT:USDT')


class Recovery(unittest.TestCase):
    """Exercise real Core processes and journals, not a fabricated EXITED result."""
    setUp=Replay.setUp
    receive=Replay.receive
    def stage(self, work, *, always_fail=False, config_error=False):
        sys.path.insert(0,str(ROOT/'core/runner'))
        import research_item as core
        script=self.root/'controlled_stage.py'
        if not script.exists():
            script.write_text(
                "import sys\nfrom pathlib import Path\n"
                "p=Path(sys.argv[1]);n=int(p.read_text())+1 if p.exists() else 1;p.write_text(str(n))\n"
                "failed=sys.argv[2]=='always' or n==1\n"
                "print(('ConfigurationError' if sys.argv[2]=='config' else 'NetworkError')+': controlled temporary outage' if failed else 'stage completed',file=sys.stderr)\n"
                "sys.exit(1 if failed else 0)\n")
        work.mkdir(parents=True,exist_ok=True)
        (work/'user_data/backtest_results').mkdir(parents=True,exist_ok=True)
        mode='config'if config_error else'always'if always_fail else'once'
        before=tuple(getattr(core,k,None)for k in ('ROOT','PY','INPUT_BINDING','HISTORICAL_JOB'))
        private=F._replay_runner()
        base=work.parents[1]if work.parent.name=='retries'else work
        intent=S.load(base/'intent.json')
        payload=S.load(self.root/'state/feedback_consumed.json')['receptions'][intent['feedback_key']]['payload']
        result=F._replay_run(private,[str(script),str(self.root/'calls'),mode],'download',work,
            binding={'feedback_key':intent['scope_identity'],'replay_rule_sha256':intent['replay_rule_sha256']},
            python=sys.executable,payload_sha256=S.digest(payload))
        self.assertEqual(tuple(getattr(core,k,None)for k in ('ROOT','PY','INPUT_BINDING','HISTORICAL_JOB')),before)
        return {'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE','original':result,'original_evidence':F._replay_failure_evidence(work,'download')}if result['exit_code']else{'status':'MATCH'}

    def prepare(self):
        rule(self.root);hub=self.receive()
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        return hub,before

    def run_stage(self, **options):
        return lambda root,reception,r,work,python:self.stage(work,**options)

    def test_unknown_exit_yields_to_supply_then_reuses_late_known_exit_once(self):
        from test_r55_node_research_config import ConfiguredQueue
        import loop as L
        import result_delivery as D
        ConfiguredQueue.setUp(self)
        _,before=self.prepare();now=1793808000
        # Seed past the helper's deliberate first failure to obtain a real,
        # successful inert Core execution before losing its exit checkpoint.
        (self.root/'calls').write_text('1')
        execute=lambda root,reception,r,work,python,**kw:self.stage(work)
        self.assertEqual(F.advance_bar_replay(self.root,python=sys.executable,run=execute,clock=now),'PROGRESS')
        work=next((self.root/'state/feedback_replays').iterdir())
        receipt=work/'download.execution.json';known_raw=receipt.read_bytes();known=S.load(receipt)
        self.assertEqual(known['status'],'EXITED');self.assertEqual(known['result']['exit_code'],0)
        invocation=(work/'download.invocation.json').read_bytes()
        # Model the actual pre-PID STARTING write; the invocation is already
        # durable. All files are this test's private fixture, never live state.
        (work/'decision.json').unlink()
        S.atomic(receipt,{k:known[k]for k in ('binding','started_at')}|{'status':'STARTING'})
        unknown_raw=receipt.read_bytes();core=F._replay_runner()
        with patch.object(core.subprocess,'Popen',side_effect=AssertionError('unknown or known stage must not respawn')):
            with self.assertRaisesRegex(RuntimeError,'prior_stage_exit_unknown_requires_reconciliation'):
                F.advance_bar_replay(self.root,python=sys.executable,run=execute,clock=now+1)
            self.assertFalse((work/'decision.json').exists())
            self.assertEqual(receipt.read_bytes(),unknown_raw)
            self.assertEqual((work/'download.invocation.json').read_bytes(),invocation)
            # ConfiguredQueue's completed result is an unsigned stub. Observe
            # entry into its independent delivery boundary, not Hub intake.
            with patch.object(F,'_perform_bar_replay',side_effect=execute),patch.object(D,'queue',return_value={'state':'QUEUED'})as delivery:
                self.assertEqual(L.native_iteration(self.root,python=sys.executable,
                    run=lambda *a:self.fail('ready result precedes new research')),'PROGRESS')
            delivery.assert_called_once()
            self.assertTrue(S.load(self.root/'state/continuation.json')['feedback_replay']['independent_supply_continues'])
            self.assertFalse((work/'decision.json').exists())
            self.assertEqual(receipt.read_bytes(),unknown_raw)
            # A later verified exit can resume the same journal and identity;
            # reuse the actual completed receipt, not a fabricated success.
            S.atomic(receipt,known)
            self.assertEqual(F.advance_bar_replay(self.root,python=sys.executable,run=execute,clock=now+61),'PROGRESS')
            self.assertIsNone(F.advance_bar_replay(self.root,python=sys.executable,
                run=lambda *a:self.fail('committed decision must not rerun'),clock=now+62))
        self.assertEqual(receipt.read_bytes(),known_raw)
        self.assertEqual((self.root/'calls').read_text(),'2')
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json'),before)
        self.assertEqual(len(F.native_followup_requests(self.root)),1)
        self.original.preserved()

    def test_transient_failure_recovers_with_new_receipt_one_parent_and_unchanged_ACK(self):
        hub,before=self.prepare();now=1793808000
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now),'PROGRESS')
        work=next((self.root/'state/feedback_replays').iterdir())
        old=(work/'decision.json').read_bytes();receipt=(work/'download.execution.json').read_bytes()
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now+59))
        self.assertEqual((self.root/'calls').read_text(),'1')
        # The Core journal deliberately reuses the same exact failed stage.
        self.stage(work);self.assertEqual((self.root/'calls').read_text(),'1')
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now+61),'PROGRESS')
        self.assertEqual((self.root/'calls').read_text(),'2')
        self.assertEqual((work/'decision.json').read_bytes(),old)
        self.assertEqual((work/'download.execution.json').read_bytes(),receipt)
        self.assertEqual(S.load(work/'retries/1/download.execution.json')['status'],'EXITED')
        self.assertEqual(len(F.native_followup_requests(self.root)),1)
        parent=F.native_followup_requests(self.root)[0]
        self.assertTrue(parent['replay_decision_ref'].endswith('retries/1/decision.json'))
        self.assertEqual(F.validate_native_parent(self.root,parent,'trend','BTC/USDT:USDT'),parent)
        # Repeated reception, restart (all decisions read from disk), and a
        # same-trade detail event cannot create another successor parent.
        hub.events.append(details(hub.events[0],2));cycle(self.root,self.key,hub)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now+400))
        self.assertEqual((self.root/'calls').read_text(),'2')
        self.assertEqual(len(F.native_followup_requests(self.root)),1)
        self.assertEqual(S.load(self.root/'state/feedback_consumed.json')['receptions'][parent['feedback_key']],
            before['receptions'][parent['feedback_key']])
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':1,'matched':1,'paused':False})

    def test_finite_attempts_backoff_and_expiry_yield_to_unrelated_research(self):
        self.prepare();now=1793808000;calls=self.run_stage(always_fail=True)
        for stamp in (now,now+61,now+362):
            self.assertEqual(F.advance_bar_replay(self.root,python='inert',run=calls,clock=stamp),'PROGRESS')
        self.assertEqual((self.root/'calls').read_text(),'3')
        for stamp in (now+700,now+7*3600):
            self.assertIsNone(F.advance_bar_replay(self.root,python='inert',run=calls,clock=stamp))
        self.assertEqual((self.root/'calls').read_text(),'3')
        # None is the existing native_iteration contract that lets L1 run.
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':0,'matched':0,'paused':False})

    def test_old_transient_failure_past_deadline_is_not_reopened(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(always_fail=True),clock=now)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('expired replay must yield'),clock=now+6*3600))
        self.assertEqual((self.root/'calls').read_text(),'1')

    def test_missing_data_config_and_mismatch_are_not_retry_to_pass(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(config_error=True),clock=now)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('configuration error is terminal'),clock=now+61))
        work=next((self.root/'state/feedback_replays').iterdir())
        self.assertIsNone(F._replay_transient_failure(work,{'status':'INCOMPLETE','reason':'ORIGINAL_FUNDING_DATA_MISSING'}))
        self.assertIsNone(F._replay_transient_failure(work,{'status':'MISMATCH','reason':'NO_SAME_DIRECTION_ENTRY_WITHIN_ONE_BAR'}))

    def test_live_and_unknown_receipts_never_spawn_a_second_process(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(always_fail=True),clock=now)
        work=next((self.root/'state/feedback_replays').iterdir())
        original=S.load(work/'download.execution.json')
        for state in ('STARTING','RUNNING'):
            changed=dict(original,status=state)
            S.atomic(work/'download.execution.json',changed)
            self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
                run=lambda *a:self.fail('unknown child must not be rerun'),clock=now+61))
        S.atomic(work/'download.execution.json',original)
        with patch.object(S,'process_alive',return_value=True):
            self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
                run=lambda *a:self.fail('live child must not be rerun'),clock=now+61))
        self.assertEqual((self.root/'calls').read_text(),'1')

    def test_unknown_decision_commit_is_reconciled_without_new_execution(self):
        self.prepare();now=1793808000;exclusive=S.exclusive
        def lose_after_commit(path,raw):
            exclusive(path,raw)
            if Path(path).name=='decision.json':raise OSError('controlled ACK lost after durable publish')
        with patch.object(S,'exclusive',side_effect=lose_after_commit):
            with self.assertRaises(OSError):
                F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'},clock=now)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('committed decision must not run again'),clock=now+61))
        self.assertEqual(len(F.native_followup_requests(self.root)),1)

    def test_recovery_decision_commit_ack_loss_does_not_spawn_again(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now)
        exclusive=S.exclusive
        def lose(path,raw):
            exclusive(path,raw)
            if 'retries'in Path(path).parts and Path(path).name=='decision.json':
                raise OSError('controlled retry decision ACK loss')
        with patch.object(S,'exclusive',side_effect=lose):
            with self.assertRaises(OSError):
                F.advance_bar_replay(self.root,python='inert',run=self.run_stage(),clock=now+61)
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('recovery decision already committed'),clock=now+400))
        self.assertEqual((self.root/'calls').read_text(),'2')
        self.assertEqual(len(F.native_followup_requests(self.root)),1)

    def test_core_live_or_unknown_spawn_receipt_is_not_reexecuted(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(always_fail=True),clock=now)
        work=next((self.root/'state/feedback_replays').iterdir())
        import research_item as core
        receipt=S.load(work/'download.execution.json')
        for state in ('STARTING','RUNNING'):
            changed=dict(receipt,status=state)
            S.atomic(work/'download.execution.json',changed)
            with patch.object(core.subprocess,'Popen',side_effect=AssertionError('must not spawn')):
                if state=='RUNNING':
                    with patch.object(S,'process_alive',return_value=True),self.assertRaises(BlockingIOError):
                        self.stage(work,always_fail=True)
                else:
                    with self.assertRaises(RuntimeError):
                        self.stage(work,always_fail=True)
        self.assertEqual((self.root/'calls').read_text(),'1')


    def test_terminal_backoff_expired_replays_do_not_contend_for_child_lock(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now)
        with S.lock(self.root/'state/.core-research.lock',wait=False):
            self.assertIsNone(F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now+59))
            self.assertIsNone(F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now+21600))
            self.assertEqual(F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now+61),'WAIT_FEEDBACK_REPLAY_CHILD')
        F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now+61)
        with S.lock(self.root/'state/.core-research.lock',wait=False):
            self.assertIsNone(F.advance_bar_replay(self.root,python=sys.executable,
                run=lambda *a:self.fail('terminal'),clock=now+62))

    def test_late_recovery_cannot_replace_first_three_completed_samples(self):
        rule(self.root);self.receive(4);now=1793808000
        F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now)
        for stamp,status in zip((now+1,now+2,now+3),('MATCH','MISMATCH','MISMATCH')):
            F.advance_bar_replay(self.root,python=sys.executable,run=lambda *a:{'status':status},clock=stamp)
        before=F.replay_sample_counts(self.root,'a'*64)
        self.assertEqual(before,{'completed':3,'matched':1,'paused':True})
        F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now+61)
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),before)


    def test_real_perform_path_recovers_download_and_backtest_with_original_core(self):
        for failing_stage in ('download','replay','download_rc0_network','download_rc0_empty','download_rc0_truncated'):
            with self.subTest(failing_stage=failing_stage),tempfile.TemporaryDirectory()as tmp:
                root=Path(tmp);r=rule(root);key=Ed25519PrivateKey.generate()
                import types,os
                r.update(engine_image='controlled-image',timeframe='1h',warmup_candles=240,
                    fee_per_side='0.0005',item='1',strategy_sha256=S.digest(b'class QFFrozenTest: pass\n'))
                S.atomic(F._bar_rule_path(root,'a'*64),r)
                package=root/'packages/frozen';package.mkdir(parents=True)
                (package/'strategy.py').write_bytes(b'class QFFrozenTest: pass\n')
                S.atomic(package/'manifest.json',{'strategy_class':r['strategy_class']})
                S.atomic(root/'items/1/execution/config.json',{'dry_run':True,'exchange':{'name':'binance','pair_whitelist':[r['pair']]}})
                hub=Hub(key,events(1));cycle(root,key,hub)
                script=root/'controlled_freqtrade_stages.py'
                script.write_text(r"""
import json,sys,zipfile,math
from pathlib import Path
phase,counter_dir,fail,data,left,right,directory,strategy,trade=sys.argv[1:]
count=Path(counter_dir)/(phase+'.count')
number=int(count.read_text())+1 if count.exists()else 1;count.write_text(str(number))
if phase=='download' and number==1 and fail in ('download_rc0_network','download_rc0_empty'):
 if fail=='download_rc0_network':print('RateLimitExceeded: HTTP 429 controlled incomplete download',file=sys.stderr)
 sys.exit(0)
if phase==fail and number==1:
 print('NetworkError: controlled stage transport failure',file=sys.stderr);sys.exit(1)
if phase=='download':
 for kind in ('futures','mark','funding_rate'):
  step=8*3600000 if kind=='funding_rate'else 3600000
  rows=[[ts,0]if kind=='funding_rate'else[ts,100,101,99,100,1]for ts in range(math.ceil(int(left)*1000/step)*step,int(right)*1000,step)]
  if fail=='download_rc0_truncated' and number==1 and rows:rows.pop(len(rows)//2)
  p=Path(data)/('futures/BTC_USDT_USDT-1h-'+kind+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(rows))
else:
 p=Path(directory)/'controlled.zip';p.parent.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(p,'w')as z:z.writestr('result.json',json.dumps({'strategy':{strategy:{'trades':[json.loads(trade)]}}}))
""")
                execution=hub.events[0]['payload']['round_execution']
                trade={'pair':r['pair'],'open_date':execution['opened_at'],'is_short':False,'exit_reason':'roi',
                    'profit_abs':float(execution['net_profit']),'stake_amount':float(execution['stake_amount']),'funding_fees':0.0}
                def command(phase,data,left,right,directory):
                    return [str(script),phase,str(root),failing_stage,str(data),str(left),str(right),str(directory),
                        r['strategy_class'],json.dumps(trade)]
                import input_versions as I
                original=F._replay_run
                def run(core,args,tag,work,**kwargs):
                    if tag=='replay':
                        args=command(tag,args[args.index('--datadir')+1],0,0,args[args.index('--backtest-directory')+1])
                    return original(core,args,tag,work,**kwargs)
                def download(python,config,data,user,pairs,tf,timerange):
                    left,right=timerange.split('-');return [python]+command('download',data,left,right,user/'backtest_results')
                with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine'])}),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}),patch.object(I,'public_download_argv',side_effect=download),patch.object(F,'_replay_run',side_effect=run):
                    self.assertEqual(F.advance_bar_replay(root,python=sys.executable,clock=1793808000),'PROGRESS')
                    work=next((root/'state/feedback_replays').iterdir());old=(work/'decision.json').read_bytes()
                    self.assertEqual(S.load(work/'decision.json')['status'],'INCOMPLETE')
                    if failing_stage in ('download_rc0_empty','download_rc0_truncated'):
                        self.assertIsNone(F.advance_bar_replay(root,python=sys.executable,clock=1793808061))
                        self.assertEqual(F.replay_sample_counts(root,'a'*64),{'completed':0,'matched':0,'paused':False})
                        self.assertEqual((work/'decision.json').read_bytes(),old)
                        self.assertFalse(F.native_followup_requests(root));continue
                    if failing_stage=='download_rc0_network':
                        self.assertEqual(S.load(work/'decision.json')['original']['exit_code'],0)
                        self.assertTrue(S.load(work/'decision.json')['download_coverage_incomplete'])
                    self.assertEqual(F.advance_bar_replay(root,python=sys.executable,clock=1793808061),'PROGRESS')
                    self.assertEqual(F._replay_decision(work)[1]['status'],'MATCH')
                self.assertEqual((work/'decision.json').read_bytes(),old)
                self.assertEqual((root/'download.count').read_text(),'2'if failing_stage in ('download','download_rc0_network')else'1')
                self.assertEqual((root/'replay.count').read_text(),'1'if failing_stage in ('download','download_rc0_network')else'2')
                self.assertEqual(len(F.native_followup_requests(root)),1)
                self.assertEqual(F.transport_cursor(root)['remote_ack_cursor'],hub.events[-1]['sequence'])

    def test_prospective_profile_registers_one_nearest_coordinate_without_old_strategy_drift(self):
        import continuing_plan as C
        profile=C.research_configuration(json.loads((ROOT/'producer/research_profiles/development_feedback_v1.json').read_text()))
        new=['breakout','BO1',31,10,'0.020','-0.035']
        self.assertEqual(profile['coordinates'].count(new),1)
        old=copy.deepcopy(profile);old['coordinates'].remove(new)
        def members(cfg):
            context={'research_configuration':cfg,'manifest':{'identity':{'research_configuration':{'value':cfg,'sha256':S.digest(cfg)}}},'input_version':'a'*64}
            return C.research_catalogue(self.root,context)['identity']['members']
        old_members=members(old);new_members=members(profile)
        identity=lambda m:(m['family'],m['pair'],tuple(m['coordinate']),m['mechanism_semantic_sha256'])
        old_set={identity(m)for m in old_members};new_set={identity(m)for m in new_members}
        self.assertTrue(old_set<=new_set);self.assertEqual(len(new_set-old_set),len(profile['pairs']))
        parent={'kind':'BAR_REPLAY_NEIGHBOR','family':'breakout','pair':'ETH/USDT:USDT',
            'base_row':{'ema_fast':32,'ema_slow':10,'minimal_roi':'0.020','stoploss':'-0.035','param_id':'BO1'}}
        nearest=F.feedback_members(parent,new_members)[0]
        self.assertEqual(nearest['row']['ema_fast'],31);self.assertEqual(nearest['row']['ema_slow'],10)
        self.assertEqual(profile['training_interval'],'20240115-20260228')
        self.assertEqual(profile['reserved_intervals'],['20260301-20260731'])
        self.assertEqual(profile['fee_per_side'],.0005)

    def test_current18_have_frozen_feedback_neighbors_without_drifting_original_members(self):
        import continuing_plan as C
        profile=C.research_configuration(json.loads((ROOT/'producer/research_profiles/current_closed_day_feedback_v2.json').read_text()))
        base=copy.deepcopy(profile);reserved=base.pop('feedback_only_coordinates')
        base['coordinates']=[row for row in base['coordinates']if row not in reserved]
        def members(cfg):
            context={'research_configuration':cfg,'manifest':{'identity':{'research_configuration':{'value':cfg,'sha256':S.digest(cfg)}}},'input_version':'a'*64}
            return C.research_catalogue(self.root,context)['identity']['members']
        old,new=members(base),members(profile)
        self.assertEqual(len(old),36);self.assertEqual(len(new),72)
        self.assertEqual([m for m in new if not m.get('feedback_only')],old)
        for m in old:
            parent={'kind':'BAR_REPLAY_NEIGHBOR','family':m['family'],'pair':m['pair'],'base_row':m['row']}
            self.assertEqual(F.feedback_members(parent,old),[])
            self.assertTrue(F.feedback_members(parent,new)[0]['feedback_only'])
        legacy={'kind':'BAR_REPLAY_NEIGHBOR','family':'trend','pair':'ETH/USDT:USDT',
            'base_row':{'param_id':'P1','ema_fast':48,'ema_slow':168,'minimal_roi':'0.030','stoploss':'-0.035'}}
        self.assertEqual(F.feedback_members(legacy,new)[0]['row']['ema_fast'],49)
        legacy['base_row']['minimal_roi']='0.0301'
        self.assertEqual(F.feedback_members(legacy,new),[])
        invalid=copy.deepcopy(profile);invalid['feedback_only_coordinates'].append(['trend','P1',999,1000,'0.01','-0.02'])
        with self.assertRaisesRegex(ValueError,'research_configuration_feedback_reserve'):
            C.research_configuration(invalid)


    def test_corrupted_payload_cannot_authorize_recovery(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python=sys.executable,run=self.run_stage(),clock=now)
        real=S.load;calls=[]
        def changed(path,default=None):
            value=real(path,default)
            if Path(path).name=='feedback_consumed.json':
                next(iter(value['receptions'].values()))['payload']['round_execution']['net_profit']='9'
            return value
        with patch.object(S,'load',side_effect=changed):
            self.assertIsNone(F.advance_bar_replay(self.root,python=sys.executable,
                run=lambda *a:calls.append(1)or{'status':'MATCH'},clock=now+61))
        self.assertEqual(calls,[])
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':0,'matched':0,'paused':False})

    def test_old_no_invocation_receipt_requires_exact_reconstructed_binding(self):
        self.prepare();now=1793808000
        work=self.root/'state/feedback_replays'/F._replay_key(events(1)[0]['payload'])
        def legacy(root,reception,r,work,python):
            # An old Core invocation has precisely these two parent fields.
            core=F._replay_runner();core.ROOT=str(work);core.PY=sys.executable
            core.INPUT_BINDING={'feedback_key':reception['scope_identity'],'replay_rule_sha256':S.file_hash(F._bar_rule_path(root,'a'*64))}
            core.HISTORICAL_JOB=None;(work/'user_data/backtest_results').mkdir(parents=True,exist_ok=True)
            script=root/'legacy_exit.py';script.write_text("import sys\nprint('NetworkError: controlled legacy failure',file=sys.stderr)\nsys.exit(1)\n")
            result=core.run_freqtrade([str(script)],'download',str(work))
            return {'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE','original':result}
        F.advance_bar_replay(self.root,python=sys.executable,run=legacy,clock=now)
        decision=S.load(work/'decision.json')
        self.assertFalse((work/'download.invocation.json').exists())
        self.assertIsNotNone(F._replay_transient_failure(work,decision,sys.executable))
        self.assertIsNone(F._replay_transient_failure(work,decision,'different-python'))
        changed=dict(decision,scope_identity=['unrelated'])
        self.assertIsNone(F._replay_transient_failure(work,changed,sys.executable))


    def test_coordinate_only_input_update_reuses_exact_verified_bytes(self):
        import input_versions as I
        current=json.loads((ROOT/'producer/research_profiles/development_feedback_v1.json').read_text())
        old=copy.deepcopy(current);old['coordinates'].remove(['breakout','BO1',31,10,'0.020','-0.035'])
        source=self.root/'prior';(source/'futures').mkdir(parents=True)
        names=('ETH_USDT_USDT-1h-futures.json','ETH_USDT_USDT-1h-mark.json','ETH_USDT_USDT-1h-funding_rate.json')
        pins={}
        for name in names:
            raw=b'[[1790000000000,0]]\n';(source/'futures'/name).write_bytes(raw)
            pins[name]={'bytes':len(raw),'sha256':S.digest(raw)}
        plan={'identity':{'research_configuration':{'value':current,'sha256':'a'*64},
            'previous_input_version':'b'*64},'execution_id':'c'*64+'-0001','attempt':1}
        prior={'manifest':{'identity':{'research_configuration':{'value':old,'sha256':'d'*64},'files':pins}},
            'config_path':source/'config.json'}
        with patch.object(I,'native_plan',return_value=True),patch.object(I,'input_names',return_value=names),patch.object(I,'resolve',return_value=prior):
            result=I.seed_stage(self.root,plan)
            self.assertEqual(result['state'],'REUSED_VERIFIED_COORDINATE_ONLY_NATIVE_SNAPSHOT')
            self.assertEqual(result['phases'],[])
            for name in names:self.assertEqual((I.stage_path(self.root,plan)/'futures'/name).read_bytes(),(source/'futures'/name).read_bytes())
            shadow=copy.deepcopy(plan);shadow['execution_id']='e'*64+'-0001'
            shadow['identity']['research_configuration']['value']['cross_sectional_momentum']={
                'lookback_hours':168,'rebalance_utc_hour':0}
            seeded=I.seed_stage(self.root,shadow)
            self.assertEqual(seeded['phases'],[])
            self.assertEqual(seeded['files'],pins)
            for name in names:self.assertEqual((I.stage_path(self.root,shadow)/'futures'/name).read_bytes(),
                (source/'futures'/name).read_bytes())
            leader=copy.deepcopy(shadow);leader['execution_id']='f'*64+'-0001'
            value=leader['identity']['research_configuration']['value']
            value.update(leader_following={'minimum_move':.005,'holding_hours':1},
                         training_clock='FIXED_CLOSED_UTC_WINDOW',reserved_intervals=['20261110-20261124'])
            seeded=I.seed_stage(self.root,leader)
            self.assertEqual(seeded['phases'],[])
            self.assertEqual(seeded['files'],pins)
            changed=copy.deepcopy(plan);changed['identity']['research_configuration']['value']['training_interval']='20230101-20240101'
            self.assertEqual(I.seed_stage(self.root,changed)['phases'],['append'])
            changed=copy.deepcopy(plan);changed['identity']['research_configuration']['value']['fee_per_side']=.001
            self.assertEqual(I.seed_stage(self.root,changed)['phases'],['append'])
            (source/'futures'/names[0]).write_text('altered')
            with self.assertRaisesRegex(ValueError,'input_data_changed'):I.seed_stage(self.root,plan)

    def test_changed_original_log_cannot_authorize_retry(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(always_fail=True),clock=now)
        work=next((self.root/'state/feedback_replays').iterdir())
        with(work/'download.stderr.txt').open('a')as f:f.write('altered')
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('changed evidence'),clock=now+61))

    def test_corrupt_sibling_sample_preserves_advance_progress_and_mismatch(self):
        self.prepare();bad=self.root/'state/feedback_replays'/('f'*64)
        S.exclusive(bad/'intent.json',S.canonical({'feedback_key':'original'})+b'\n')
        S.exclusive(bad/'decision.json',S.canonical({'feedback_key':'changed','status':'MATCH'})+b'\n')
        self.assertEqual(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:{'status':'MISMATCH'},clock=1793808000),'PROGRESS')
        own=[w for w in F._replay_directories(self.root)if w!=bad][0]
        self.assertEqual(S.load(own/'decision.json')['status'],'MISMATCH')
        self.assertEqual(S.load(self.root/'state/continuation.json')['feedback_replay']['sample'],
            {'error':'replay_sample_unreadable','paused':True})

    def test_unreadable_original_page_isolates_one_reception_and_continues(self):
        rule(self.root);self.receive(2);cursor=F.transport_cursor(self.root);read=F._transport_read;calls=[];observed=[];observe=S.observe
        def original(*args):
            calls.append(1)
            if len(calls)==1:raise FileNotFoundError('controlled missing page')
            return read(*args)
        def record(*args,**kw):
            observed.append(kw.get('feedback_replay',{}));return observe(*args,**kw)
        with patch.object(F,'_transport_read',side_effect=original),patch.object(S,'observe',side_effect=record):
            self.assertEqual(F.advance_bar_replay(self.root,python='inert',
                run=lambda *a:{'status':'MATCH'},clock=1793808000),'PROGRESS')
        self.assertTrue(any(v.get('status')=='QUARANTINED'and v.get('reason')=='replay_original_page_unreadable'for v in observed))
        self.assertEqual(F.transport_cursor(self.root),cursor)
        self.assertEqual(F.replay_sample_counts(self.root,'a'*64),{'completed':1,'matched':1,'paused':False})

if __name__=='__main__':unittest.main()
