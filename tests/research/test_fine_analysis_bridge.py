import copy
import unittest
from unittest.mock import patch
from producer import fine_analysis_bridge as bridge

class FineBridgeTest(unittest.TestCase):
    def setUp(self):
        self.row = {'origin': {'record_id':'origin'}, 'result': {'record_id':'result', 'correction_of':'running', 'result': {'output': {
            'scope':'NATIVE_RULE_COST_SCENARIO', 'economic_qualification':'NOT_GRANTED',
            'coarse_replay': {'fee_multiplier':2, 'packet_sha256':'packet', 'selection_scope':'DEVELOPMENT_FINE_ONLY'},
            'metrics': {'trades':51, 'Absolute profit':13.6, 'Absolute drawdown':64.4},
            'evidence': {'artifact': {'path':'/original', 'bytes':1, 'sha256':'archive'}, 'report_sha256':'report', 'report_member':'original.json', 'invocation_binding':'invocation', 'execution_config_sha256':'config', 'strategy_sha256':'strategy', 'timerange':'window'}}}},
            'latest': {'record_id':'terminal', 'result': {'state':'DECIDED', 'recipe_key':'recipe',
                'decision': {'action':'CONTINUE_NEXT_READY', 'economic_qualification':'NOT_GRANTED'}}}}
        self.read = patch.object(bridge.F, '_offline_records', side_effect=lambda *a,**kw: ({'trial':copy.deepcopy(self.row)}, {'count':0,'examples':[]}))
        self.read.start(); self.addCleanup(self.read.stop)
        self.report=patch.object(bridge, '_verified_report'); self.report.start(); self.addCleanup(self.report.stop)
    def request(self): return bridge.request_for_terminal('/root','trial',minimum_trades=30)
    def test_stable_and_never_qualified(self):
        a=self.request(); self.assertEqual(a,self.request()); self.assertEqual(a['lookahead'],'NOT_EXECUTED');self.assertEqual(a['economic_qualification'],'NOT_GRANTED')
    def test_gate_fee_trades_profit_and_decision(self):
        out=self.row['result']['result']['output']
        for parent,key,value in ((out['coarse_replay'],'fee_multiplier',1),(out['metrics'],'trades',29),
                                  (out['metrics'],'Absolute profit',0),(self.row['latest']['result'],'state','RUNNING')):
            old=parent[key];parent[key]=value
            with self.assertRaises(ValueError):self.request()
            parent[key]=old
    def test_policy_threshold_does_not_duplicate_scientific_request(self):
        one=bridge.request_for_terminal('/root','trial',minimum_trades=30)
        two=bridge.request_for_terminal('/root','trial',minimum_trades=31)
        self.assertEqual(one['request_id'],two['request_id'])
        self.assertNotEqual(one['selection_minimum_trades'],two['selection_minimum_trades'])
    def test_scope_and_report_identity(self):
        output=self.row['result']['result']['output']
        del output['coarse_replay']['selection_scope']
        result=self.request(); self.assertNotIn('selection_scope',result)
        for invalid in (None,'OTHER'):
            output['coarse_replay']['selection_scope']=invalid
            with self.assertRaisesRegex(ValueError,'fine_bridge_selection_scope'): self.request()
        output['coarse_replay']['selection_scope']='DEVELOPMENT_FINE_ONLY'
        result=self.request()
        self.assertEqual(result['report_sha256'],'report')
        self.assertEqual(result['archive_sha256'],'archive')
        self.assertEqual(result['selection_scope'],'DEVELOPMENT_FINE_ONLY')
    def test_missing_or_changed_report_rejected(self):
        with patch.object(bridge,'_verified_report',side_effect=ValueError('historical_input_changed')):
            with self.assertRaisesRegex(ValueError,'historical_input_changed'):self.request()
    def test_one_trade_may_enter_diagnostics_but_zero_cannot(self):
        metrics=self.row['result']['result']['output']['metrics'];metrics['trades']=1
        one=bridge.request_for_terminal('/root','trial',minimum_trades=1)
        self.assertEqual(one['trades'],1);self.assertEqual(one['economic_qualification'],'NOT_GRANTED')
        metrics['trades']=0
        with self.assertRaisesRegex(ValueError,'fine_bridge_insufficient_trades'):
            bridge.request_for_terminal('/root','trial',minimum_trades=1)
    def test_original_chain_failure_propagates(self):
        with patch.object(bridge.F,'_offline_records',side_effect=ValueError('offline_recipe_already_registered')):
            with self.assertRaisesRegex(ValueError,'offline_recipe_already_registered'):self.request()

class FineBridgePersistenceTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        (self.root/'state').mkdir();(self.root/'freeze').mkdir()
        self.patcher=patch.object(bridge.F,'_core_supply',return_value=supply_core);self.patcher.start();self.addCleanup(self.patcher.stop)
        body={'schema':'qf.fine-analysis-request.v1','terminal_record_id':'a'*64,'economic_qualification':'NOT_GRANTED',
              'trades':51,'fee_multiplier':2}
        self.request=dict(request_id=bridge.F.digest(body),**body,isolated_originals={'count':0,'examples':[]})
        self.producer=patch.object(bridge,'request_for_terminal',side_effect=lambda *a,**kw:copy.deepcopy(self.request));self.producer.start();self.addCleanup(self.producer.stop)
    def test_repeated_request_does_not_rewrite_or_duplicate(self):
        first=bridge.persist_request(self.root,'trial',minimum_trades=30)
        path=self.root/'freeze/fine-analysis-requests'/('a'*64+'.json');before=path.stat().st_ino
        second=bridge.persist_request(self.root,'trial',minimum_trades=30)
        self.assertEqual((first['state'],second['state']),('CREATED_OR_RECOVERED','EXISTING'))
        self.assertEqual(before,path.stat().st_ino)
        self.assertEqual(len(list(path.parent.glob('*.json'))),1)
    def test_recovers_selection_and_keeps_existing_request_bytes(self):
        first=bridge.persist_request(self.root,'trial',minimum_trades=30)
        directory=self.root/'freeze/fine-analysis-requests'
        request_path=directory/('a'*64+'.json')
        snapshot=request_path.read_bytes(),request_path.stat().st_ino
        receipt=directory/('a'*64+'.30.selection')
        receipt.unlink()
        with self.assertRaises(FileNotFoundError):
            bridge.require_request_selection(self.root,self.request,minimum_trades=30)
        recovered=bridge.persist_request(self.root,'trial',minimum_trades=30)
        self.assertEqual(recovered['selection_sha256'],first['selection_sha256'])
        self.assertEqual(snapshot,(request_path.read_bytes(),request_path.stat().st_ino))
        other=bridge.persist_request(self.root,'trial',minimum_trades=31)
        self.assertEqual(first['request_id'],other['request_id'])
        self.assertNotEqual(first['selection_sha256'],other['selection_sha256'])
        receipt.write_bytes((directory/('a'*64+'.31.selection')).read_bytes())
        with self.assertRaisesRegex(ValueError,'fine_bridge_selection_changed'):
            bridge.require_request_selection(self.root,self.request,minimum_trades=30)
        with self.assertRaisesRegex(ValueError,'fine_bridge_selection_changed'):
            bridge.persist_request(self.root,'trial',minimum_trades=30)
    def test_conflicting_existing_request_is_not_overwritten(self):
        bridge.persist_request(self.root,'trial',minimum_trades=30)
        path=self.root/'freeze/fine-analysis-requests'/('a'*64+'.json');path.write_text('{"other":true}')
        with self.assertRaisesRegex(ValueError,'fine_bridge_existing_request_changed'):
            bridge.persist_request(self.root,'trial',minimum_trades=30)
        self.assertEqual(path.read_text(),'{"other":true}')
    def test_forged_identity_rejected_before_write(self):
        self.request['economic_qualification']='GRANTED'
        with self.assertRaisesRegex(ValueError,'fine_bridge_request_identity'):
            bridge.persist_request(self.root,'trial',minimum_trades=30)
        self.assertFalse((self.root/'freeze/fine-analysis-requests').exists())

class FineBridgeDiscoveryTest(unittest.TestCase):
    def test_discovery_is_a_prefilter_not_an_authority(self):
        from types import SimpleNamespace
        from producer import freqai_research as F
        kind=F.OFFLINE_BATCH_KIND
        def result(name,fee,net,trades,scope='DEVELOPMENT_FINE_ONLY'):
            return {'experiment_id':name,'record_id':'result-'+name,'result':{'kind':kind,'state':'RESULT','output':{
                'scope':'NATIVE_RULE_COST_SCENARIO','coarse_replay':{'fee_multiplier':fee,'selection_scope':scope},
                'metrics':{'Absolute profit':net,'trades':trades}}}}
        def decided(name,linked=None):
            return {'experiment_id':name,'result':{'kind':kind,'state':'DECIDED',
                'result_record_id':linked or 'result-'+name,'decision':{'action':'CONTINUE_NEXT_READY','economic_qualification':'NOT_GRANTED'}}}
        rows=[result('good',2,3,31),decided('good'),decided('good'),result('fee',1,3,31),decided('fee'),
              result('badprofit',2,-1,31),decided('badprofit'),result('few',2,3,29),decided('few'),
              result('wronglink',2,3,31),decided('wronglink','other'),result('wrongscope',2,3,31,'OTHER'),decided('wrongscope')]
        missing=result('legacy',2,3,31);del missing['result']['output']['coarse_replay']['selection_scope']
        rows.extend([missing,decided('legacy'),result('null',2,3,31,None),decided('null')])
        with patch.object(bridge.F,'_core_supply',return_value=SimpleNamespace(journal_rows=lambda _: iter(rows))):
            self.assertEqual(bridge.discover_candidates('/root',minimum_trades=30),['good','legacy'])

class FineBridgeBindingTest(unittest.TestCase):
    def setUp(self):
        self.binding={'experiment_id':'trial','registration_record_id':'registration',
                      'running_record_id':'running','recipe_key':'recipe',
                      'coarse_replay':{'fee_multiplier':2,'selection_scope':'DEVELOPMENT_FINE_ONLY'}}
        self.base=str(__import__('pathlib').Path('/tmp/qf').resolve())
        self.output={'coarse_replay':copy.deepcopy(self.binding['coarse_replay']), 'host_execution':{},
                     'evidence':{'artifact':{'path':self.base+'/records/trial/native_history/user_data/backtest_results/a.zip'},
                                 'input_binding':self.binding}}
    def check(self):
        return bridge._verified_report('/tmp/qf',self.output,experiment_id='trial',registration_id='registration',
                                       running_id='running',recipe_key='recipe')
    def test_foreign_experiment_stage_rejected(self):
        self.output['evidence']['artifact']['path']=self.base+'/records/other/native_history/user_data/backtest_results/a.zip'
        with self.assertRaisesRegex(ValueError,'fine_bridge_stage_identity'):self.check()
    def test_unbound_fee_copy_rejected(self):
        self.output['coarse_replay']['fee_multiplier']=1
        with self.assertRaisesRegex(ValueError,'fine_bridge_coarse_binding'):self.check()
    def test_wrong_running_identity_rejected(self):
        self.binding['running_record_id']='other'
        with self.assertRaisesRegex(ValueError,'fine_bridge_execution_identity'):self.check()

class FineBridgeReportTest(unittest.TestCase):
    def test_invocation_and_report_are_checked(self):
        import json
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core
        from qf.runtime.mini import node_runtime_v1 as node
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            stage = root/'records'/'trial'/'native_history'
            artifact = stage/'user_data'/'backtest_results'/'report.zip'
            request = stage/'REQUEST.json'
            stage.mkdir(parents=True)
            binding = dict(experiment_id='trial', registration_record_id='reg',
                           running_record_id='run', recipe_key='recipe',
                           coarse_replay=dict(fee_multiplier=2, selection_scope='DEVELOPMENT_FINE_ONLY'))
            invocation = dict(argv=['original'], input_binding=binding, execution_config_sha256='config')
            evidence = dict(artifact={'path':str(artifact)}, input_binding=binding,
                            execution_config_sha256='config', invocation_binding=supply_core.digest(invocation))
            output = dict(evidence=evidence, coarse_replay=copy.deepcopy(binding['coarse_replay']),
                          metrics={'trades':31}, runner={'artifacts':[]})

            def prepare(payload):
                raw = json.dumps(payload).encode()
                request.write_bytes(raw)
                exit_record = dict(request=dict(path=str(request), bytes=len(raw), sha256=sha256(raw).hexdigest()))
                output['host_execution'] = exit_record
                (stage/'HOST_EXIT.json').write_text(json.dumps(exit_record))

            def verify():
                bridge._verified_report(root, output, experiment_id='trial', registration_id='reg',
                                        running_id='run', recipe_key='recipe')

            prepare(dict(argv=['original'], binding=binding))
            with patch.object(bridge.F, '_core_supply', return_value=supply_core), \
                 patch.object(node, 'exact_backtest_metrics', return_value=(output['metrics'], evidence)):
                verify()
                (stage/'HOST_EXIT.json').write_text('{}')
                with self.assertRaisesRegex(ValueError, 'fine_bridge_host_exit_changed'):
                    verify()
                changed = copy.deepcopy(binding)
                changed['coarse_replay']['fee_multiplier'] = 1
                prepare(dict(argv=['original'], binding=changed))
                with self.assertRaisesRegex(ValueError, 'fine_bridge_invocation_changed'):
                    verify()


class FineBridgeRotationTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        (self.root/'state').mkdir();(self.root/'records').mkdir();(self.root/'freeze').mkdir()
        for item in (patch.object(bridge.F,'_core_supply',return_value=supply_core),
                     patch.object(bridge,'discover_candidates',return_value=['bad','good'])):
            item.start();self.addCleanup(item.stop)
    def test_failure_is_recorded_and_does_not_starve_next(self):
        def prepare(root,name,*,minimum_trades):
            if name=='bad': raise ValueError('missing_original')
            return {'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'persist_request',side_effect=prepare):
            a=bridge.advance_one(self.root,minimum_trades=30)
            b=bridge.advance_one(self.root,minimum_trades=30)
            with patch('time.time',return_value=__import__('time').time()+31):
                c=bridge.advance_one(self.root,minimum_trades=30)
        self.assertEqual([a['state'],b['state'],c['state']],['INSPECT','CREATED_OR_RECOVERED','INSPECT'])
        self.assertNotEqual(a['event_id'],c['event_id'])
        self.assertEqual(len(list((self.root/'records/fine-analysis-attempts').glob('*.json'))),6)
    def test_repeated_interrupt_does_not_starve_and_can_reconcile(self):
        clock=[1000.0];broken=[True];attempts=[]
        def prepare(root,name,*,minimum_trades):
            attempts.append(name)
            if name=='bad' and broken[0]:raise KeyboardInterrupt('simulated crash')
            return {'state':'EXISTING','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'persist_request',side_effect=prepare),patch('time.time',side_effect=lambda:clock[0]):
            for _ in range(3):
                with self.assertRaises(KeyboardInterrupt):
                    bridge.advance_one(self.root,minimum_trades=30)
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'good')
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'good')
            self.assertEqual(attempts,['bad','bad','bad','good','good'])
            clock[0]+=86400
            with self.assertRaises(KeyboardInterrupt):
                bridge.advance_one(self.root,minimum_trades=30)
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'good')
            broken[0]=False;clock[0]+=86400
            result=bridge.advance_one(self.root,minimum_trades=30)
        self.assertEqual((result['experiment_id'],result['state']),('bad','EXISTING'))
        self.assertEqual(len(list((self.root/'records/fine-analysis-attempts').glob('*.recovered.json'))),4)

    def test_original_change_after_interrupts_retries_immediately(self):
        broken=[True]
        def prepare(root,name,*,minimum_trades):
            if name=='bad' and broken[0]:raise KeyboardInterrupt('simulated crash')
            return {'state':'EXISTING','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'persist_request',side_effect=prepare):
            for _ in range(3):
                with self.assertRaises(KeyboardInterrupt):
                    bridge.advance_one(self.root,minimum_trades=30)
            (self.root/'records/bad/native_history').mkdir(parents=True)
            broken[0]=False
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'bad')
        self.assertEqual(len(list((self.root/'records/fine-analysis-attempts').glob('*.recovered.json'))),3)

    def test_interruption_before_cursor_retries_the_same_original(self):
        from core.producer import supply_core
        real_atomic=supply_core.atomic
        def broken(path,value):
            if path.name=='fine-analysis-cursor-30.json': raise OSError('simulated_crash')
            return real_atomic(path,value)
        item={'state':'EXISTING','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'persist_request',return_value=item) as prepare:
            with patch.object(supply_core,'atomic',side_effect=broken):
                with self.assertRaisesRegex(OSError,'simulated_crash'):
                    bridge.advance_one(self.root,minimum_trades=30)
            again=bridge.advance_one(self.root,minimum_trades=30)
        self.assertEqual(again['experiment_id'],'bad');self.assertEqual(prepare.call_count,2)
        self.assertEqual(len(list((self.root/'records/fine-analysis-attempts').glob('*.json'))),4)

    def test_prepared_successes_do_not_rewind_to_failed_prefix(self):
        names=['bad'+str(n) for n in range(10)]+['good'+str(n) for n in range(127)]
        prepared=set()
        def discover(root, *, minimum_trades, exclude_prepared=False):
            found=bridge._CandidateList()
            found.full_order.extend(names)
            found.extend(n for n in names if not exclude_prepared or n not in prepared)
            return found
        def persist(root,name,*,minimum_trades):
            if name.startswith('bad'):raise ValueError('missing_original')
            prepared.add(name)
            return {'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'discover_candidates',side_effect=discover),patch.object(bridge,'persist_request',side_effect=persist):
            seen=[bridge.advance_one(self.root,minimum_trades=30)['experiment_id'] for _ in range(137)]
        self.assertEqual(seen,names)
        self.assertEqual(len(prepared),127)

    def test_new_candidate_after_success_and_persisted_cursor(self):
        names=['bad','one','two'];prepared=set()
        def discover(root, *, minimum_trades, exclude_prepared=False):
            found=bridge._CandidateList();found.full_order.extend(names)
            found.extend(n for n in names if n not in prepared)
            return found
        def persist(root,name,*,minimum_trades):
            if name=='bad':raise ValueError('missing_original')
            prepared.add(name)
            return {'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
        with patch.object(bridge,'discover_candidates',side_effect=discover),patch.object(bridge,'persist_request',side_effect=persist):
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'bad')
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'one')
            names.append('new')
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'two')
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'new')

class FineBridgeRealDiscoveryRotationTest(unittest.TestCase):
    def test_prepared_and_failed_candidates_from_journal(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            names=['bad0','bad1','good0','good1','good2']
            rows=[]
            for i,name in enumerate(names):
                result={'experiment_id':name,'record_id':'result'+str(i),'result':{'kind':bridge.F.OFFLINE_BATCH_KIND,'state':'RESULT','output':{'scope':'NATIVE_RULE_COST_SCENARIO','coarse_replay':{'selection_scope':'DEVELOPMENT_FINE_ONLY','fee_multiplier':2},'metrics':{'Absolute profit':1,'trades':31}}}}
                terminal={'experiment_id':name,'record_id':'terminal'+str(i),'result':{'kind':bridge.F.OFFLINE_BATCH_KIND,'state':'DECIDED','result_record_id':result['record_id'],'decision':{'action':'CONTINUE_NEXT_READY','economic_qualification':'NOT_GRANTED'}}}
                rows.extend((result,terminal))
            (root/'records/qfthin_research.jsonl').write_bytes(b''.join(S.canonical(row)+b'\n' for row in rows))
            prepared=set()
            def persist(root,name,*,minimum_trades):
                if name.startswith('bad'):raise ValueError('missing_original')
                prepared.add(name)
                return {'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
            def already(root,name,*_,minimum_trades):return name in prepared
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'_already_prepared',side_effect=already),patch.object(bridge,'persist_request',side_effect=persist):
                self.assertEqual([bridge.advance_one(root,minimum_trades=30)['experiment_id'] for _ in names],names)
                found=bridge.discover_candidates(root,minimum_trades=30,exclude_prepared=True)
                self.assertEqual(found,['bad0','bad1'])
                self.assertEqual(found.full_order,names)
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                with patch('time.time',return_value=__import__('time').time()+31):
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'bad0')

class FineBridgeRetryHoldTest(unittest.TestCase):
    def test_unknown_candidate_read_error_never_resets_its_state(self):
        import errno
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        for number in (errno.EIO,errno.EACCES):
            with self.subTest(errno=number), TemporaryDirectory() as temp:
                root=Path(temp).resolve()
                for name in ('state','records','freeze'):(root/name).mkdir()
                directory=root/'state/fine-analysis-rolling-limits-30';directory.mkdir()
                target=directory/(bridge.F.digest('bad')+'.json')
                S.atomic(target,{'schema':'qf.fine-analysis-rolling-limit.v1','times':[1000]*6})
                original=target.read_bytes();real=bridge._small_regular_file
                def read(path,maximum):
                    if path==target:raise OSError(number,'simulated read failure')
                    return real(path,maximum)
                good={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
                with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad','good']),patch.object(bridge,'_small_regular_file',side_effect=read),patch.object(bridge,'persist_request',return_value=good),patch('time.time',return_value=1000.0):
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'good')
                self.assertEqual(target.read_bytes(),original)

    def test_false_exists_cannot_reset_existing_limit(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            directory=root/'state/fine-analysis-rolling-limits-30';directory.mkdir()
            target=directory/(bridge.F.digest('bad')+'.json')
            S.atomic(target,{'schema':'qf.fine-analysis-rolling-limit.v1','times':[1000]*6})
            original=target.read_bytes();real=Path.exists
            def exists(path):return False if path==target else real(path)
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'persist_request') as persist,patch.object(Path,'exists',exists),patch('time.time',return_value=1000.0):
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                persist.assert_not_called()
            self.assertEqual(target.read_bytes(),original)

    def test_candidate_migration_write_errors_are_not_suppressed(self):
        import errno
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        for which in ('limit','hold'):
            for number in (errno.ENOSPC,errno.EIO,errno.EACCES):
                with self.subTest(which=which,errno=number), TemporaryDirectory() as temp:
                    root=Path(temp).resolve()
                    for name in ('state','records','freeze'):(root/name).mkdir()
                    key=bridge.F.digest('bad')
                    if which=='limit':
                        S.atomic(root/'state/fine-analysis-limits-30.json',{'schema':'qf.fine-analysis-limits.v1','entries':{key:{'start':1,'attempts':1}}})
                        target='fine-analysis-rolling-limits-30'
                    else:
                        signature=bridge._failure_signature(root,'bad',None)
                        S.atomic(root/'state/fine-analysis-holds-30.json',{'schema':'qf.fine-analysis-holds.v1','entries':{key:{'signature':signature,'attempts':1,'retry_after':0}}})
                        target='fine-analysis-candidate-holds-30'
                    real=S.atomic
                    def broken(path,value):
                        if path.parent.name==target:raise OSError(number,'simulated write failure')
                        return real(path,value)
                    with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(S,'atomic',side_effect=broken):
                        with self.assertRaises(OSError) as failure:
                            bridge.advance_one(root,minimum_trades=30)
                        self.assertEqual(failure.exception.errno,number)
                    self.assertFalse((root/'records/fine-analysis-attempts').exists())

    def test_original_request_fifo_is_inspected_without_blocking_next(self):
        import os,signal,time
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            stage=root/'records/bad/native_history';stage.mkdir(parents=True)
            fifo=stage/'REQUEST.json';os.mkfifo(fifo)
            good={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
            def expired(*_):raise TimeoutError('original_fifo_blocked')
            previous=signal.signal(signal.SIGALRM,expired)
            signal.setitimer(signal.ITIMER_REAL,3);started=time.monotonic()
            try:
                with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad','good']),patch.object(bridge,'persist_request',return_value=good):
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'good')
            finally:
                signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,previous)
            self.assertLess(time.monotonic()-started,2)
            self.assertTrue(fifo.exists())

    def test_bridge_lock_rejects_links_without_touching_target(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve();victim=root/'victim';victim.write_bytes(b'')
            for name in ('.fine-analysis-scan.lock','.fine-analysis-requests.lock','.fine-source-relations.lock'):
                path=root/name;path.symlink_to(victim)
                with self.assertRaises(OSError):
                    with bridge._bridge_lock(path):pass
                self.assertEqual(victim.read_bytes(),b'')

    def test_bridge_lock_and_original_flock_are_mutually_exclusive(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            path=Path(temp)/'lock'
            with bridge._bridge_lock(path):
                with self.assertRaises(BlockingIOError):
                    with S.lock(path,wait=False):pass
            with S.lock(path,wait=False):pass

    def test_extreme_or_fifo_candidate_state_cannot_block_other_candidate(self):
        import os,signal,time
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        for mode in ('integer','deep','fifo'):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                root=Path(temp).resolve()
                for name in ('state','records','freeze'):(root/name).mkdir()
                directory=root/'state/fine-analysis-rolling-limits-30';directory.mkdir()
                target=directory/(bridge.F.digest('bad')+'.json')
                if mode=='fifo':os.mkfifo(target)
                elif mode=='deep':target.write_text('['*1100+'0'+']'*1100)
                else:target.write_text('{"schema":"qf.fine-analysis-rolling-limit.v1","times":['+'9'*400+']}')
                good={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
                def expired(*_):raise TimeoutError('candidate_state_blocked')
                previous=signal.signal(signal.SIGALRM,expired)
                signal.setitimer(signal.ITIMER_REAL,3)
                started=time.monotonic()
                try:
                    with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad','good']),patch.object(bridge,'persist_request',return_value=good):
                        self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'good')
                finally:
                    signal.setitimer(signal.ITIMER_REAL,0)
                    signal.signal(signal.SIGALRM,previous)
                self.assertLess(time.monotonic()-started,2)
                self.assertTrue(target.exists())

    def test_state_symlink_rejected_before_any_lock_or_write(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as temp:
            base=Path(temp).resolve();root=base/'root';outside=base/'outside'
            root.mkdir();outside.mkdir();(root/'state').symlink_to(outside,target_is_directory=True)
            (root/'records').mkdir();(root/'freeze').mkdir()
            with patch.object(bridge.F,'_core_supply') as core:
                with self.assertRaisesRegex(ValueError,'fine_bridge_scan_boundary'):
                    bridge.advance_one(root,minimum_trades=30)
                core.assert_not_called()
            self.assertEqual(list(outside.iterdir()),[])

    def test_missing_state_rejected_before_supply(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as temp:
            with patch.object(bridge.F,'_core_supply') as core:
                with self.assertRaisesRegex(ValueError,'fine_bridge_scan_boundary'):
                    bridge.advance_one(Path(temp),minimum_trades=30)
                core.assert_not_called()

    def test_legacy_fixed_window_migrates_without_resetting_quota(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            key=bridge.F.digest('bad')
            S.atomic(root/'state/fine-analysis-limits-30.json',{'schema':'qf.fine-analysis-limits.v1','entries':{key:{'start':1.0,'attempts':6}}})
            clock=[1000.0]
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'persist_request',side_effect=ValueError('broken')) as persist,patch('time.time',side_effect=lambda:clock[0]):
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                persist.assert_not_called()
                clock[0]+=86400
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,1)

    def test_rolling_window_does_not_double_spend_at_boundary(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            clock=[1000.0]
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'_failure_signature',side_effect=lambda *_:bridge.F.digest(clock[0])),patch.object(bridge,'persist_request',side_effect=ValueError('broken')) as persist,patch('time.time',side_effect=lambda:clock[0]):
                for _ in range(6):
                    bridge.advance_one(root,minimum_trades=30);clock[0]+=30
                clock[0]=1000+86400
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,7)
                clock[0]+=1
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                self.assertEqual(persist.call_count,7)
                clock[0]=1030+86400
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,8)

    def test_many_other_limit_files_do_not_fill_one_state_file(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            directory=root/'state/fine-analysis-rolling-limits-30';directory.mkdir()
            hold_dir=root/'state/fine-analysis-candidate-holds-30';hold_dir.mkdir()
            for i in range(4800):
                (directory/(format(i,'064x')+'.json')).write_text('{"schema":"qf.fine-analysis-rolling-limit.v1","times":[]}')
                (hold_dir/(format(i,'064x')+'.json')).write_text('{"schema":"qf.fine-analysis-candidate-hold.v1","hold":null}')
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['new']),patch.object(bridge,'persist_request',side_effect=ValueError('broken')):
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
            self.assertEqual(len(list(directory.glob('*.json'))),4801)
            self.assertEqual(len(list(hold_dir.glob('*.json'))),4801)

    def test_bad_candidate_limit_does_not_block_good_candidate(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            directory=root/'state/fine-analysis-rolling-limits-30';directory.mkdir()
            (directory/(bridge.F.digest('bad')+'.json')).write_text('{}')
            good={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad','good']),patch.object(bridge,'persist_request',return_value=good):
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'good')

    def test_old_unbounded_hold_migrates_to_daily_retry(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            key=bridge.F.digest('bad');signature=bridge._failure_signature(root,'bad',None)
            S.atomic(root/'state/fine-analysis-holds-30.json',{'schema':'qf.fine-analysis-holds.v1','entries':{key:{'signature':signature,'attempts':3,'retry_after':None}}})
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'persist_request',side_effect=ValueError('broken')) as persist,patch('time.time',return_value=1000.0):
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                self.assertEqual(persist.call_count,1)

    def test_corrupt_daily_limit_fails_without_attempting(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            (root/'state/fine-analysis-limits-30.json').write_text('{}')
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'persist_request') as persist:
                with self.assertRaisesRegex(ValueError,'fine_bridge_limits_changed'):
                    bridge.advance_one(root,minimum_trades=30)
                persist.assert_not_called()

    def test_signature_changes_cannot_bypass_daily_candidate_limit(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        for mode in ('alternating','changing'):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                root=Path(temp).resolve()
                for name in ('state','records','freeze'):(root/name).mkdir()
                clock=[1000.0]
                def sig(*_):
                    tick=int((clock[0]-1000)/30)
                    return bridge.F.digest(tick%2 if mode=='alternating' else tick)
                with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'_failure_signature',side_effect=sig),patch.object(bridge,'persist_request',side_effect=ValueError('fixed')) as persist,patch('time.time',side_effect=lambda:clock[0]):
                    for _ in range(100):
                        bridge.advance_one(root,minimum_trades=30);clock[0]+=30
                    self.assertEqual(persist.call_count,6)
                    clock[0]=500
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                    self.assertEqual(persist.call_count,6)
                    clock[0]+=86400
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                    self.assertEqual(persist.call_count,7)

    def test_code_change_changes_failure_signature(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            code=root/'fake_bridge.py';code.write_text('v1')
            with patch.object(bridge,'__file__',str(code)):
                before=bridge._failure_signature(root,'bad',None)
                code.write_text('version two')
                self.assertNotEqual(before,bridge._failure_signature(root,'bad',None))

    def test_daily_retry_and_destination_change_unpark(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            names=bridge._CandidateList();names.append('bad');names.full_order=['bad'];names.terminal_ids={'bad':'a'*64}
            clock=[1000.0]
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=names),patch.object(bridge,'persist_request',side_effect=ValueError('broken')) as persist,patch('time.time',side_effect=lambda:clock[0]):
                for delta in (0,30,60):
                    clock[0]+=delta;bridge.advance_one(root,minimum_trades=30)
                self.assertEqual(persist.call_count,3)
                clock[0]+=86399
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'WAIT_FINE_RETRY')
                clock[0]+=1
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,4)
                dest=root/'freeze/fine-analysis-requests';dest.mkdir()
                (dest/('a'*64+'.json')).write_text('{}')
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,5)

    def test_changing_watch_error_text_does_not_reset_limit(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            clock=[1000.0]
            def watch(*_):raise OSError('volatile detail '+str(clock[0]))
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'_failure_signature',side_effect=watch),patch('time.time',side_effect=lambda:clock[0]):
                for _ in range(100):
                    bridge.advance_one(root,minimum_trades=30)
                    clock[0]+=30
            self.assertEqual(len(list((root/'records/fine-analysis-attempts').glob('*.json'))),6)

    def test_watch_failure_is_isolated_and_recovers(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        for failure in (PermissionError('candidate_watch_denied'), ValueError('fine_bridge_watch_overflow')):
            with self.subTest(failure=type(failure).__name__), TemporaryDirectory() as temp:
                root=Path(temp).resolve()
                for name in ('state','records','freeze'):(root/name).mkdir()
                available=[False]
                def watch(root,name,terminal,minimum_trades):
                    if name=='bad' and not available[0]:raise failure
                    return bridge.F.digest(name)
                good={'state':'CREATED_OR_RECOVERED','request_id':'a'*64,'isolated_originals':{}}
                with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad','good']),patch.object(bridge,'_failure_signature',side_effect=watch),patch.object(bridge,'persist_request',return_value=good) as persist:
                    first=bridge.advance_one(root,minimum_trades=30)
                    self.assertEqual(first['state'],'INSPECT')
                    self.assertIn(str(failure),first['error'])
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'good')
                    available[0]=True
                    self.assertEqual(bridge.advance_one(root,minimum_trades=30)['experiment_id'],'bad')
                    self.assertEqual(persist.call_count,2)
                    self.assertEqual(len(list((root/'records/fine-analysis-attempts').glob('*.finished.json'))),3)

    def test_repeated_failure_is_bounded_until_original_changes(self):
        import json
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            clock=[1000.0]
            with patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge,'discover_candidates',return_value=['bad']),patch.object(bridge,'persist_request',side_effect=ValueError('original_changed')) as persist,patch('time.time',side_effect=lambda:clock[0]):
                for _ in range(100):
                    bridge.advance_one(root,minimum_trades=30)
                    clock[0]+=30
                self.assertEqual(persist.call_count,3)
                self.assertEqual(len(list((root/'records/fine-analysis-attempts').glob('*.json'))),6)
                stage=root/'records/bad/native_history';stage.mkdir(parents=True)
                (stage/'REQUEST.json').write_text(json.dumps({'plan':{'path':str(root/'freeze/plan.json')}}))
                self.assertEqual(bridge.advance_one(root,minimum_trades=30)['state'],'INSPECT')
                self.assertEqual(persist.call_count,4)

class FineSourceRelationTest(unittest.TestCase):
    def setUp(self):
        import hashlib, json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from core.producer import supply_core as S
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        for name in ('state','records','freeze'):(self.root/name).mkdir()
        packet=b'{"question":"alternate"}';receipt=b'{"receipt":"alternate"}'
        sha=lambda data:hashlib.sha256(data).hexdigest()
        directory=self.root/'freeze/coarse-books'/sha(packet);directory.mkdir(parents=True)
        self.packet={'path':str(directory/'PACKET.json'),'bytes':len(packet),'sha256':sha(packet)}
        self.receipt={'path':str(directory/'RECEIPT.json'),'bytes':len(receipt),'sha256':sha(receipt)}
        (directory/'PACKET.json').write_bytes(packet);(directory/'RECEIPT.json').write_bytes(receipt)
        raw=b'{"plan":"original"}';plan=self.root/'freeze/plan.json';plan.write_bytes(raw)
        pin={'path':str(plan),'bytes':len(raw),'sha256':sha(raw)}
        self.record={'origin':{'record_id':'registration','result':{'spec':{'inputs':{'plan':pin}}}},'result':{'record_id':'result','result':{'completed_at':'2026-01-02T00:00:00Z'}},'latest':{'record_id':'terminal'}}
        self.coarse={'packet_sha256':'b'*64,'fee_multiplier':2,'original_completed_at':'2026-01-01T00:00:00Z','recipe':{'selection_scope':'DEVELOPMENT_FINE_ONLY','fee':0.007},'data_files':{'x':{'sha256':'a'}},'settings':{'pairs':['A','B'],'frozen_book':{'question_id':'q','block_id':'b','points':[{'x':1}]}}}
        self.alternate=copy.deepcopy(self.coarse)
        self.alternate['settings']['frozen_book']['question_id']='other'
        request={'request_id':'c'*64,'registration_record_id':'registration','result_record_id':'result','terminal_record_id':'terminal','packet_sha256':'b'*64,'fee_multiplier':2}
        for item in (patch.object(bridge.F,'_core_supply',return_value=S),patch.object(bridge.F,'_offline_records',return_value=({'trial':self.record},{})),patch.object(bridge,'request_for_terminal',return_value=request),patch.object(bridge.H,'coarse_panel_replay',return_value=self.coarse)):
            item.start();self.addCleanup(item.stop)
    def test_idempotent_relation_without_qualification(self):
        with patch.object(bridge.H,'coarse_panel_inputs',return_value=copy.deepcopy(self.alternate)):
            one=bridge.persist_source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
            two=bridge.persist_source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
        self.assertEqual((one['state'],two['state']),('CREATED_OR_RECOVERED','EXISTING'))
        self.assertEqual(one['relation_id'],two['relation_id'])
        self.assertEqual(one['economic_qualification'],'NOT_GRANTED')
        self.assertEqual(one['source_causality'],'UNKNOWN')
        self.assertEqual(one['consumer_revalidation'],'REQUIRED')
        self.assertEqual(one['claimed_source_time_order'],'SOURCE_NOT_LATER')
    def test_reject_chain_mismatch_and_same_source(self):
        request={'request_id':'c'*64,'registration_record_id':'registration','result_record_id':'wrong','terminal_record_id':'terminal','packet_sha256':'b'*64,'fee_multiplier':2}
        with patch.object(bridge,'request_for_terminal',return_value=request):
            with self.assertRaisesRegex(ValueError,'fine_relation_original_chain_changed'):
                bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
        original=copy.deepcopy(self.coarse);original['packet_sha256']=self.packet['sha256']
        request.update(result_record_id='result',packet_sha256=self.packet['sha256'])
        with patch.object(bridge,'request_for_terminal',return_value=request),patch.object(bridge.H,'coarse_panel_replay',return_value=original):
            with self.assertRaisesRegex(ValueError,'fine_relation_same_source'):
                bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
    def test_reject_changed_execution_or_original(self):
        for field in ('recipe','data_files','points'):
            changed=copy.deepcopy(self.alternate)
            if field=='recipe':changed['recipe']['fee']=0.0035
            elif field=='data_files':changed['data_files']['x']['sha256']='changed'
            else:changed['settings']['frozen_book']['points'][0]['x']=2
            with patch.object(bridge.H,'coarse_panel_inputs',return_value=changed):
                with self.assertRaisesRegex(ValueError,'fine_relation_execution_mismatch'):
                    bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
        from pathlib import Path
        Path(self.receipt['path']).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
    def test_reject_semantically_same_question_and_handle_unknown_time(self):
        with patch.object(bridge.H,'coarse_panel_inputs',return_value=copy.deepcopy(self.coarse)):
            with self.assertRaisesRegex(ValueError,'fine_relation_same_source'):
                bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
        alt=copy.deepcopy(self.alternate);alt['original_completed_at']=None
        with patch.object(bridge.H,'coarse_panel_inputs',return_value=alt):
            result=bridge.source_relation(self.root,'trial',self.packet,self.receipt,minimum_trades=30)
        self.assertEqual(result['claimed_source_time_order'],'UNKNOWN')

class FineBridgeFailureIsolationTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        for name in ('state','records','freeze'):(self.root/name).mkdir()
        self.S=supply_core;self.core=patch.object(bridge.F,'_core_supply',return_value=supply_core);self.core.start();self.addCleanup(self.core.stop)
    @staticmethod
    def ok(root,name,*,minimum_trades):
        return {'state':'EXISTING','request_id':'a'*64,'isolated_originals':{'count':0,'examples':[]}}
    def test_bad_zip_does_not_block_next_candidate(self):
        from zipfile import BadZipFile
        def persist(root,name,*,minimum_trades):
            if name=='a':raise BadZipFile('bad archive')
            return self.ok(root,name,minimum_trades=minimum_trades)
        with patch.object(bridge,'discover_candidates',return_value=['a','b']),patch.object(bridge,'persist_request',side_effect=persist):
            first=bridge.advance_one(self.root,minimum_trades=30);second=bridge.advance_one(self.root,minimum_trades=30)
        self.assertEqual((first['state'],second['experiment_id']),('INSPECT','b'))
        self.assertIn('BadZipFile',first['error'])
    def test_alternating_thresholds_have_separate_cursors(self):
        def candidates(root,*,minimum_trades,exclude_prepared=False):return ['a','b','c'] if minimum_trades==10 else ['c']
        with patch.object(bridge,'discover_candidates',side_effect=candidates),patch.object(bridge,'persist_request',side_effect=self.ok):
            names=[bridge.advance_one(self.root,minimum_trades=n)['experiment_id'] for n in (10,50,10,50,10)]
        self.assertEqual(names,['a','c','b','c','c'])
    def test_failed_event_write_never_advances_cursor(self):
        with patch.object(bridge,'discover_candidates',return_value=['a','b']),patch.object(bridge,'persist_request',side_effect=self.ok):
            with patch.object(self.S,'exclusive',side_effect=OSError('no storage')):
                with self.assertRaisesRegex(OSError,'no storage'):bridge.advance_one(self.root,minimum_trades=30)
            self.assertFalse((self.root/'state/fine-analysis-cursor-30.json').exists())
            self.assertEqual(bridge.advance_one(self.root,minimum_trades=30)['experiment_id'],'a')
    def test_discovery_rejects_overflow_as_nonfinite(self):
        self.assertFalse(bridge._positive_finite(10**400))

class FineBridgeAttemptReceiptTest(unittest.TestCase):
    def test_process_interruption_leaves_started_without_cursor(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        with TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            for name in ('state','records','freeze'):(root/name).mkdir()
            with patch.object(bridge.F,'_core_supply',return_value=S), \
                 patch.object(bridge,'discover_candidates',return_value=['a']), \
                 patch.object(bridge,'persist_request',side_effect=SystemExit(71)):
                with self.assertRaises(SystemExit):bridge.advance_one(root,minimum_trades=30)
            originals=list((root/'records/fine-analysis-attempts').glob('*.json'))
            self.assertEqual(len(originals),1)
            self.assertEqual(__import__('json').loads(originals[0].read_text())['phase'],'STARTED')
            self.assertFalse((root/'state/fine-analysis-cursor-30.json').exists())

class FineBridgeTextSafetyTest(FineBridgeFailureIsolationTest):
    def test_surrogate_error_is_preserved_without_starving_next(self):
        def persist(root,name,*,minimum_trades):
            if name=='a':raise ValueError('bad\udcffvalue')
            return self.ok(root,name,minimum_trades=minimum_trades)
        with patch.object(bridge,'discover_candidates',return_value=['a','b']),patch.object(bridge,'persist_request',side_effect=persist):
            first=bridge.advance_one(self.root,minimum_trades=30);second=bridge.advance_one(self.root,minimum_trades=30)
        self.assertIn('\\udcff',first['error']);self.assertEqual(second['experiment_id'],'b')
    def test_surrogate_candidate_does_not_stall(self):
        with patch.object(bridge,'discover_candidates',return_value=['\udcff','b']),patch.object(bridge,'persist_request',side_effect=self.ok):
            first=bridge.advance_one(self.root,minimum_trades=30);second=bridge.advance_one(self.root,minimum_trades=30)
        self.assertEqual(first['state'],'INSPECT');self.assertEqual(second['experiment_id'],'b')
        self.assertEqual(first['experiment_id'],'\\udcff')

class FineBridgePreparedDiscoveryTest(unittest.TestCase):
    def test_intact_request_skipped_corruption_returns_to_inspection(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core.producer import supply_core as S
        import json
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve();(root/'records').mkdir();(root/'state').mkdir()
            directory=root/'freeze/fine-analysis-requests';directory.mkdir(parents=True)
            coarse={'fee_multiplier':2,'selection_scope':'DEVELOPMENT_FINE_ONLY','packet_sha256':'p'}
            metrics={'Absolute profit':5.0,'Absolute drawdown':2.0,'trades':31}
            evidence={'artifact':{'sha256':'archive'},'report_sha256':'report','report_member':'member',
                      'invocation_binding':'invocation','execution_config_sha256':'config','strategy_sha256':'strategy','timerange':'window'}
            result={'experiment_id':'a','result':{'kind':bridge.F.OFFLINE_BATCH_KIND,'state':'RESULT',
                'output':{'scope':'NATIVE_RULE_COST_SCENARIO','coarse_replay':coarse,'metrics':metrics,'evidence':evidence}}}
            result['record_id']=bridge.F.digest(result)
            terminal={'experiment_id':'a','result':{'kind':bridge.F.OFFLINE_BATCH_KIND,'state':'DECIDED',
                'result_record_id':result['record_id'],'registration_record_id':'origin','recipe_key':'recipe',
                'decision':{'action':'CONTINUE_NEXT_READY','economic_qualification':'NOT_GRANTED'}}}
            terminal['record_id']=bridge.F.digest(terminal)
            body=dict(schema='qf.fine-analysis-request.v1',experiment_id='a',terminal_record_id=terminal['record_id'],
                result_record_id=result['record_id'],registration_record_id='origin',recipe_key='recipe',packet_sha256='p',
                archive_sha256='archive',report_sha256='report',report_member='member',selection_scope='DEVELOPMENT_FINE_ONLY',
                invocation_binding='invocation',execution_config_sha256='config',strategy_sha256='strategy',timerange='window',
                fee_multiplier=2,historical_profit=5.0,historical_drawdown=2.0,trades=31,lookahead='NOT_EXECUTED',
                recursive='NOT_EXECUTED',economic_qualification='NOT_GRANTED')
            path=directory/(terminal['record_id']+'.json');path.write_bytes(S.canonical(dict(request_id=bridge.F.digest(body),**body))+b'\n')
            journal=root/'records/qfthin_research.jsonl';journal.write_bytes(S.canonical(result)+b'\n'+S.canonical(terminal)+b'\n')
            with patch.object(bridge.F,'_core_supply',return_value=S):
                self.assertEqual(bridge.discover_candidates(root,minimum_trades=30,exclude_prepared=True),['a'])
                request=dict(request_id=bridge.F.digest(body),**body,isolated_originals={})
                with patch.object(bridge,'request_for_terminal',return_value=request):
                    bridge.persist_request(root,'a',minimum_trades=30)
                found=bridge.discover_candidates(root,minimum_trades=30,exclude_prepared=True)
                self.assertEqual(found,[])
                self.assertEqual(found.full_order,['a'])
                path.write_text('{"bad":true}')
                self.assertEqual(bridge.discover_candidates(root,minimum_trades=30,exclude_prepared=True),['a'])

class FineDirectOriginalTest(unittest.TestCase):
 def setUp(self):
  import tempfile
  from pathlib import Path
  from core.producer import supply_core as S
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.stage=self.root/'records'/'trial'/'native_history';self.stage.mkdir(parents=True)
  self.S=S;self.binding={'experiment_id':'trial','recipe_key':'recipe','coarse_replay':{'fee_multiplier':2},'execution_config_sha256':'config'};self.request={'argv':['backtest'],'binding':self.binding,'engine':{}}
  self.invocation={'argv':self.request['argv'],'python':'/python','input_binding':self.binding};self.runner={'exit_code':0,'timed_out':False,'resource_stop':None,'artifacts':[],'stdout_path':str(self.stage/'main.stdout.txt'),'stderr_path':str(self.stage/'main.stderr.txt')}
  self.receipt={'status':'EXITED','invocation':self.invocation,'binding':S.digest(self.invocation),'result':self.runner};self.evidence={'artifact':{'path':str(self.stage/'user_data/backtest_results/a.zip')},'input_binding':self.binding,'execution_config_sha256':'config','invocation_binding':S.digest({'argv':self.request['argv'],'input_binding':self.binding,'execution_config_sha256':'config'})}
  self.output={'coarse_replay':self.binding['coarse_replay'],'evidence':self.evidence,'runner':self.runner,'metrics':{'trades':1}}
  self.write();(self.stage/'main.stdout.txt').write_text('out');(self.stage/'main.stderr.txt').write_text('')
  from producer import node_runtime_v1 as Node
  self.patch=patch.object(Node,'exact_backtest_metrics',side_effect=lambda *a:(self.output['metrics'],self.evidence));self.patch.start();self.addCleanup(self.patch.stop)
 def write(self):
  import json
  (self.stage/'REQUEST.json').write_text(json.dumps(self.request));(self.stage/'main.execution.json').write_text(json.dumps(self.receipt))
 def check(self):return bridge._verified_report(self.root,self.output,experiment_id='trial',registration_id='reg',running_id='run',recipe_key='recipe')
 def test_direct_original_and_no_synthetic_host(self):self.assertEqual(self.check(),'DIRECT_ORIGINAL')
 def test_reject_changed_receipt_or_process(self):
  for key,value in [('status','RUNNING'),('binding','f'*64),('result',{})]:
   old=self.receipt[key];self.receipt[key]=value;self.write()
   with self.assertRaisesRegex(ValueError,'fine_bridge_direct_execution_changed'):self.check()
   self.receipt[key]=old
  self.write();self.runner['exit_code']=1;self.write()
  with self.assertRaisesRegex(ValueError,'fine_bridge_direct_execution_changed'):self.check()
 def test_reject_foreign_request_and_host_claim(self):
  self.request['argv']=['other'];self.write()
  with self.assertRaisesRegex(ValueError,'fine_bridge_direct_execution_changed'):self.check()
  self.request['argv']=['backtest'];self.write();self.binding['registration_record_id']='reg'
  with self.assertRaisesRegex(ValueError,'fine_bridge_direct_host_fields'):self.check()
 def test_reject_wrong_experiment_recipe_and_missing_log(self):
  old=self.binding['experiment_id'];self.binding['experiment_id']='other'
  with self.assertRaisesRegex(ValueError,'fine_bridge_execution_identity'):self.check()
  self.binding['experiment_id']=old;self.binding['recipe_key']='other'
  with self.assertRaisesRegex(ValueError,'fine_bridge_execution_identity'):self.check()
  self.binding['recipe_key']='recipe';(self.stage/'main.stderr.txt').unlink()
  with self.assertRaises(OSError):self.check()
 def test_reject_changed_original_report(self):
  from producer import node_runtime_v1 as Node
  with patch.object(Node,'exact_backtest_metrics',return_value=({'trades':2},self.evidence)):
   with self.assertRaisesRegex(ValueError,'fine_bridge_report_changed'):self.check()
