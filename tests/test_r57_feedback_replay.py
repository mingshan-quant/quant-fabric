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
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.key=Ed25519PrivateKey.generate()

    def receive(self,n=1):
        h=Hub(self.key,events(n));cycle(self.root,self.key,h);return h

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
        def invoke(args,tag,item,*,execution_context):
            calls.append((tag,args,copy.deepcopy(execution_context['input_binding'])))
            if tag=='download':
                data=Path(args[args.index('--datadir')+1]);S.atomic(data/'futures/BTC_USDT_USDT-1h-funding_rate.json',[[1,0]])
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
        with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine']),'research_item':core}),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}):
            result=F._perform_bar_replay(self.root,reception,r,work,'inert-python')
        self.assertEqual(result['status'],'MATCH');self.assertEqual([x[0]for x in calls],['download','replay'])
        self.assertIn('data_files',calls[-1][2]);self.assertEqual(core.ROOT,'original')
        self.assertEqual(core.INPUT_BINDING,{'original':True})
        replay_cfg=S.load(work/'backtest.config.json');self.assertNotIn('futures_funding_rate',replay_cfg)
        self.assertNotIn('available_capital',replay_cfg);self.assertEqual(replay_cfg['fee'],.0005)
        # A backtest retry keeps the already-frozen market snapshot. No new
        # download, altered input window, or old result-directory reuse.
        S.atomic(work/'download.execution.json',{'result':{'exit_code':0,'timed_out':False}})
        retry=work/'retries/1';retry.mkdir(parents=True)
        with patch.dict(sys.modules,{'freqtrade':types.SimpleNamespace(__version__=r['engine']),'research_item':core}),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':r['engine_image']}):
            again=F._perform_bar_replay(self.root,reception,r,retry,'inert-python',recovery_from=work)
        self.assertEqual(again['status'],'MATCH')
        self.assertEqual([x[0]for x in calls],['download','replay','replay'])
        self.assertEqual(S.load(retry/'downloaded_inputs.json'),S.load(work/'downloaded_inputs.json'))
        self.assertEqual(S.load(retry/'backtest.config.json')['datadir'],str(work/'data'))
        self.assertEqual(core.INPUT_BINDING,{'original':True})


    def test_changed_rule_cannot_authorize_a_saved_parent(self):
        rule(self.root);self.receive();F.advance_bar_replay(self.root,python='inert',run=lambda *a:{'status':'MATCH'})
        r=S.load(F._bar_rule_path(self.root,'a'*64));r['profit_stake_tolerance']='0.5';S.atomic(F._bar_rule_path(self.root,'a'*64),r)
        with self.assertRaisesRegex(ValueError,'original_rule_changed'):F.native_followup_requests(self.root)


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
        result=core.run_freqtrade([str(script),str(self.root/'calls'),mode],'download',str(work),
            execution_context={'root':str(work),'python':sys.executable,'input_binding':{'parent':'frozen'}})
        self.assertEqual(tuple(getattr(core,k,None)for k in ('ROOT','PY','INPUT_BINDING','HISTORICAL_JOB')),before)
        return {'status':'INCOMPLETE','reason':'PUBLIC_DOWNLOAD_NOT_COMPLETE','original':result}if result['exit_code']else{'status':'MATCH'}

    def prepare(self):
        rule(self.root);hub=self.receive()
        before=copy.deepcopy(S.load(self.root/'state/feedback_consumed.json'))
        return hub,before

    def run_stage(self, **options):
        return lambda root,reception,r,work,python:self.stage(work,**options)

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

    def test_changed_original_log_cannot_authorize_retry(self):
        self.prepare();now=1793808000
        F.advance_bar_replay(self.root,python='inert',run=self.run_stage(always_fail=True),clock=now)
        work=next((self.root/'state/feedback_replays').iterdir())
        with(work/'download.stderr.txt').open('a')as f:f.write('altered')
        self.assertIsNone(F.advance_bar_replay(self.root,python='inert',
            run=lambda *a:self.fail('changed evidence'),clock=now+61))

if __name__=='__main__':unittest.main()
