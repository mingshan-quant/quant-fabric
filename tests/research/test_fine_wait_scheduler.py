"""The original owner may prepare a diagnostic request only on a safe wait."""
from contextlib import nullcontext
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE),str(HERE/'core/producer'),str(HERE/'producer')]
import loop as L
from producer import fine_analysis_bridge as B, runtime_context_v1 as R


class FineWaitSchedulerTest(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'1'})
        self.env.start();self.addCleanup(self.env.stop)
        self.pending=patch.object(L,'_fine_analysis_pending',return_value=None);self.pending.start();self.addCleanup(self.pending.stop)
        self.discovery=patch.object(L,'_fine_analysis_discover',return_value=None);self.discovery.start();self.addCleanup(self.discovery.stop)
    def test_reserved_analysis_uses_original_wait_slot(self):
        from producer import freqai_historical_run as history
        job={'stage':'FINE_ANALYSIS','status':'FINE_ANALYSIS_RESERVED','item':'12'}
        with patch.object(L,'_fine_analysis_pending',return_value=job),patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(L.S,'state_locked',return_value={}),patch.object(history,'history_compute_active',return_value=False),patch.object(L,'run_research',return_value=0) as run:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'FINE_ANALYSIS_PROGRESS|WAIT_RESOURCE');run.assert_called_once()
        with patch.object(L,'_fine_analysis_pending',return_value=job),patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(L.S,'state_locked',return_value={}),patch.object(history,'history_compute_active',return_value=True),patch.object(L,'run_research') as run:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE');run.assert_not_called()
    def test_ready_spec_uses_original_writer_then_runner(self):
        from producer import freqai_historical_run as history
        spec={'experiment_id':'synthetic','input_version':'a'*64,'pit_manifest_path':'/synthetic/pit'};job={'stage':'FINE_ANALYSIS','status':'FINE_ANALYSIS_RESERVED'}
        with patch.object(L,'_fine_analysis_discover',return_value=spec),patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(L.S,'state_locked',return_value={}),patch.object(history,'history_compute_active',return_value=False),patch.object(L,'_local_reserve',return_value=job) as reserve,patch.object(L,'run_research',return_value=0) as run:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'FINE_ANALYSIS_PROGRESS|WAIT_RESOURCE');self.assertEqual(reserve.call_args.kwargs['analysis'],spec);run.assert_called_once()
    def test_progress_and_nonwait_never_scan(self):
        with patch.object(B,'advance_one') as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','PROGRESS'),'PROGRESS')
            self.assertEqual(L._fine_when_waiting('/tmp','DOWNLOAD_RUNNING'),'DOWNLOAD_RUNNING')
        advance.assert_not_called()
    def test_pause_or_pressure_leave_original_wait(self):
        with patch.object(B,'advance_one') as advance,patch.object(L.S,'control',return_value={'pause_new':True}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_PAUSE'),'WAIT_PAUSE')
        advance.assert_not_called()
        with patch.object(B,'advance_one') as advance,patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':False}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        advance.assert_not_called()
    def test_one_creation_advances_but_failure_preserves_wait(self):
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'CREATED_OR_RECOVERED'}) as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_HOST_CHILD_CAPACITY'),'FINE_PROGRESS|WAIT_HOST_CHILD_CAPACITY')
            advance.assert_called_once_with('/tmp',minimum_trades=B.RESIDENT_MINIMUM_TRADES)
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',side_effect=ValueError('broken')):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'INSPECT'}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'NO_CANDIDATES'}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
    def test_other_resident_mode_never_scans(self):
        with patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'0'}),patch.object(B,'advance_one') as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        advance.assert_not_called()
    def test_retry_status_is_observable_without_replacing_wait(self):
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'WAIT_FINE_RETRY','candidates':2}),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L.S,'observe_changed') as observe:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        observe.assert_called_once_with('/tmp',fine_status='WAIT_FINE_RETRY',fine_candidates=2)

    def test_native_loop_prioritizes_original_and_invokes_on_wait(self):
        with patch.object(R,'native_policy'),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'_native_before_registered',return_value=('PROGRESS',None)),patch.object(L,'_fine_when_waiting') as fine:
            self.assertEqual(L.native_iteration('/tmp'),'PROGRESS')
            fine.assert_not_called()
        with patch.object(R,'native_policy'),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'_native_before_registered',return_value=(None,None)),patch.object(L,'_native_registered_evaluation',return_value=None),patch.object(L,'_native_after_registered',return_value='WAIT_RESOURCE'),patch.object(L,'_fine_when_waiting',return_value='PROGRESS') as fine:
            self.assertEqual(L.native_iteration('/tmp'), 'WAIT_RESOURCE')
            fine.assert_not_called()
            self.assertEqual(L.native_iteration('/tmp', research_only=True), 'PROGRESS')
            fine.assert_called_once_with(Path('/tmp'), 'WAIT_RESOURCE')
    def test_fine_progress_keeps_original_wait_and_error_fields(self):
        from producer import native_daily_summary as daily
        class Stop:
            def __init__(self):self.calls=0
            def is_set(self):
                self.calls+=1
                return self.calls>1
            def wait(self,_):raise AssertionError('fine progress should immediately continue')
        with patch.object(R,'native_mode',return_value=True),patch.object(R,'bootstrap_native'),patch.object(L.S,'lock',return_value=nullcontext()),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'native_iteration',return_value='FINE_PROGRESS|WAIT_RESOURCE'),patch.object(L.S,'observe') as observe,patch.object(daily,'write_operational_snapshot'):
            L.native_resident('/tmp',research_only=True,stop=Stop())
        args=observe.call_args.kwargs
        self.assertEqual(args['action'],'WAIT_RESOURCE')
        self.assertEqual(args['fine_preparation'],'PREPARED')
        self.assertEqual(args['next_check_seconds'],0)
        self.assertNotIn('native_error',args)
        self.assertNotIn('native_reason',args)

    def test_signed_resident_keeps_original_observation_fields(self):
        class Stop:
            calls = 0
            def is_set(self):
                self.calls += 1
                return self.calls > 1
        with patch.object(R, 'native_mode', return_value=True), patch.object(R, 'bootstrap_native'), \
             patch.object(R.C, 'research_queue', return_value=None), patch.object(L.S, 'lock', return_value=nullcontext()), \
             patch.object(L, 'snapshot_writes', return_value=nullcontext()), patch.object(L, 'SideWork'), \
             patch.object(L, 'native_iteration', return_value='PROGRESS') as iteration, patch.object(L.S, 'observe') as observe:
            L.native_resident('/tmp', signer=object(), opener=object(), stop=Stop())
        self.assertFalse(iteration.call_args.kwargs['research_only'])
        self.assertEqual(set(observe.call_args.kwargs),
                         {'action', 'native_error', 'native_reason', 'checked_at', 'next_check_seconds'})

    def test_signed_test_wait_prepares_without_reserving_or_starting_analysis(self):
        with patch.dict(os.environ, {'QF_NATIVE_TEST_RESIDENT': '1'}), \
             patch.object(R, 'native_policy'), patch.object(L, 'snapshot_writes', return_value=nullcontext()), \
             patch.object(L, '_native_before_registered', return_value=(None, None)), \
             patch.object(L, '_native_registered_evaluation', return_value=None), \
             patch.object(L, '_native_after_registered', return_value='WAIT_CONFIGURED_INPUT'), \
             patch.object(L.S, 'control', return_value={'pause_new': False}), \
             patch.object(L, 'guardrails', return_value={'ok': True}), patch.object(L.S, 'observe_changed'), \
             patch.object(L, '_fine_analysis_pending') as pending, patch.object(L, '_fine_analysis_discover') as discover, \
             patch.object(L, '_local_reserve') as reserve, patch.object(L, 'run_research') as run, \
             patch.object(B, 'advance_one', return_value={'state': 'CREATED_OR_RECOVERED'}) as advance:
            self.assertEqual(L.native_iteration('/tmp'), 'FINE_PROGRESS|WAIT_CONFIGURED_INPUT')
            advance.assert_called_once_with(Path('/tmp'), minimum_trades=B.RESIDENT_MINIMUM_TRADES)
            for operation in (pending, discover, reserve, run):
                operation.assert_not_called()

    def test_signed_resident_preserves_the_wait_when_a_request_is_prepared(self):
        class Stop:
            calls = 0
            def is_set(self):
                self.calls += 1
                return self.calls > 1
            def wait(self, seconds):
                raise AssertionError('preparing a request should immediately continue')

        with patch.object(R, 'native_mode', return_value=True), patch.object(R, 'bootstrap_native'), \
             patch.object(L.S, 'lock', return_value=nullcontext()), \
             patch.object(L, 'snapshot_writes', return_value=nullcontext()), patch.object(L, 'SideWork'), \
             patch.object(L, 'native_iteration', return_value='FINE_PROGRESS|WAIT_CONFIGURED_INPUT'), \
             patch.object(L.S, 'observe') as observe:
            L.native_resident('/tmp', signer=object(), opener=object(), stop=Stop())
        self.assertEqual(observe.call_args.kwargs['action'], 'WAIT_CONFIGURED_INPUT')
        self.assertEqual(observe.call_args.kwargs['next_check_seconds'], 0)
        self.assertNotIn('fine_preparation', observe.call_args.kwargs)


if __name__=='__main__':unittest.main()


class PublishedFineWaitTest(unittest.TestCase):
    def setUp(self):
        from contextlib import ExitStack
        from producer import freqai_historical_run as history
        stack=ExitStack()
        self.addCleanup(stack.close)
        def stub(obj,name,**kwargs):
            return stack.enter_context(patch.object(obj,name,**kwargs))
        stack.enter_context(patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1','QF_LOCAL_RESEARCH_ONLY':'1'}))
        plan,rid='a'*64,'c'*64
        self.wait='WAIT_FINE_ANALYSIS'
        data=dict(analysis_only=True,analysis_publication_contract='MULTIPARENT_FUNDING_V1',
                  expression_analysis_originals={'request_id':rid},funding_parent_bindings=['f'*64])
        version=L.S.digest(data)
        self.update=dict(state=self.wait,plan_id=plan,input_version=version,execution_id=plan+'-0001')
        self.manifest=dict(version=version,identity=data,download_receipt=dict(
            status='EXITED',plan_id=plan,execution_id=self.update['execution_id']))
        self.intent=dict(version=version,publication_mode='ANALYSIS_ONLY',
                         manifest_sha256=L.S.digest(L.S.canonical(self.manifest)+b'\n'),
                         funding_parent_bindings_sha256=L.S.digest(data['funding_parent_bindings']))
        self.spec=dict(plan_schema='qf.fine-analysis-plan.v4-research',input_version=version,selection_sha256='d'*64)
        self.job=dict(status='FINE_ANALYSIS_RESERVED',analysis_input_version=version,analysis_request_id=rid,
                      analysis_plan_schema=self.spec['plan_schema'],analysis_selection_sha256='d'*64,attempt_id='e'*64)
        stub(R,'native_policy')
        stub(L,'snapshot_writes',return_value=nullcontext())
        stub(L,'_native_before_registered',return_value=(None,None))
        stub(L,'_native_registered_evaluation',return_value=None)
        stub(L,'_native_after_registered',return_value=self.wait)
        self.control=stub(L.S,'control',return_value={'pause_new':False})
        stub(L,'guardrails',return_value={'ok':True})
        stub(L.S,'state_locked',return_value={'input_update':self.update})
        stub(L.S,'load',return_value=self.intent)
        stub(R,'local_context',return_value={'manifest':self.manifest})
        self.active=stub(history,'history_compute_active',return_value=False)
        self.pending=stub(L,'_fine_analysis_pending',return_value=None)
        self.discover=stub(L,'_fine_analysis_discover',return_value=self.spec)
        self.reserve=stub(L,'_local_reserve',return_value=self.job)
        self.launch=stub(L,'run_research')
        stub(B,'advance_one',return_value={'state':'NONE'})
        stub(L.S,'observe_changed')

    def test_original_owner_only_dispatches_a_matched_publication(self):
        self.assertEqual(L.native_iteration('/tmp'),'FINE_ANALYSIS_PROGRESS|'+self.wait)
        self.discover.assert_called_once_with(Path('/tmp'),publication=(L.S.digest(self.manifest['identity']),'c'*64))
        self.reserve.assert_called_once()
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[1],self.job)
        self.assertEqual(self.launch.call_args.kwargs,{})

    def assert_rejected_with_matching_receipt(self):
        # Rebind every reference so a stale digest cannot mask a missing semantic check.
        version=L.S.digest(self.manifest['identity'])
        self.manifest['version']=self.intent['version']=version
        self.update['input_version']=self.spec['input_version']=self.job['analysis_input_version']=version
        self.intent['manifest_sha256']=L.S.digest(L.S.canonical(self.manifest)+b'\n')
        self.assertIsNone(L._fine_publication(Path('/tmp')))
        self.assertEqual(L.native_iteration('/tmp'),self.wait)
        self.pending.assert_not_called()
        self.discover.assert_not_called()
        self.reserve.assert_not_called()
        self.launch.assert_not_called()

    def test_matching_receipt_requires_explicit_analysis_only(self):
        for value in (False, 1):
            with self.subTest(analysis_only=value):
                self.manifest['identity']['analysis_only']=value
                self.assert_rejected_with_matching_receipt()

    def test_matching_receipt_requires_exited_download(self):
        self.manifest['download_receipt']['status']='RUNNING'
        self.assert_rejected_with_matching_receipt()

    def test_wait_is_not_authority_when_evidence_changes(self):
        for record,key,value in [(self.intent,'publication_mode','ORDINARY'),(self.intent,'manifest_sha256','0'*64),
                                 (self.intent,'funding_parent_bindings_sha256','0'*64),
                                 (self.update,'execution_id','old'),(self.update,'input_version','9'*64),
                                 (self.update,'state','DOWNLOAD_RECONCILE_REQUIRED'),
                                 (self.spec,'plan_schema','qf.fine-analysis-plan.v5-forward-research'),
                                 (self.spec,'selection_sha256',None)]:
            with self.subTest(key=key),patch.dict(record,{key:value}):
                self.assertEqual(L.native_iteration('/tmp'),self.wait)
                self.launch.assert_not_called()
                self.reserve.assert_not_called()

    def test_busy_paused_or_unrelated_attempt_never_launches(self):
        self.pending.return_value=self.job
        self.active.return_value=True
        self.assertEqual(L.native_iteration('/tmp'),self.wait)
        self.active.return_value=False
        self.control.return_value={'pause_new':True}
        self.assertEqual(L.native_iteration('/tmp'),self.wait)
        self.control.return_value={'pause_new':False}
        with patch.dict(self.job,{'analysis_request_id':'f'*64}):
            self.assertEqual(L.native_iteration('/tmp'),self.wait)
        self.launch.assert_not_called()
        self.assertEqual(L.native_iteration('/tmp'),'FINE_ANALYSIS_PROGRESS|'+self.wait)
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.args[1]['attempt_id'],'e'*64)
        self.reserve.assert_not_called()

class FineInputDiscoveryTest(unittest.TestCase):
 def test_matches_only_original_packet_and_config(self):
  import json,tempfile
  from pathlib import Path
  from producer import fine_analysis_bridge as bridge
  from core.producer import supply_core
  from tests.test_fine_analysis_bridge import FineBridgeTest
  fixture=FineBridgeTest('test_stable_and_never_qualified');fixture.setUp();self.addCleanup(fixture.doCleanups)
  output=fixture.row['result']['result']['output'];output['coarse_replay']['packet_sha256']='b'*64;output['evidence']['execution_config_sha256']='c'*64
  fixture.row['latest']['record_id']='e'*64
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();(root/'state').mkdir();(root/'freeze').mkdir();originals=root/'freeze/expression-b-originals';originals.mkdir();(originals/'pit_manifest.json').write_text('{}')
   version='a'*64;folder=root/'state/native_input_versions'/version;folder.mkdir(parents=True)
   with patch.object(bridge.F,'_core_supply',return_value=supply_core):
    admitted=bridge.persist_request(root,'trial',minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
   path=root/'freeze/fine-analysis-requests'/('e'*64+'.json');request=json.loads(path.read_text())
   identity={'research_configuration':{'value':{'research_expression_b':True,'research_expression_variant':'F8_DECISION_ONLY_V1'}},'expression_originals':{'packet':{'sha256':'b'*64},'config':{'sha256':'c'*64}}};(folder/'MANIFEST.json').write_text(json.dumps({'identity':identity}))
   with patch.object(L.S,'jobs',return_value=[]),patch.object(L.S,'state_locked',return_value={'input_version_current':version}):
    expected={'experiment_id':'trial','input_version':version,'pit_manifest_path':str(originals/'pit_manifest.json'),
              'selection_sha256':admitted['selection_sha256']}
    self.assertEqual(L._fine_analysis_discover(root),expected)
    selection=path.with_suffix(f'.{bridge.RESIDENT_MINIMUM_TRADES}.selection')
    saved=selection.read_bytes();selection.unlink()
    self.assertIsNone(L._fine_analysis_discover(root));selection.write_bytes(saved)
    path.write_text(json.dumps(request,indent=2));self.assertEqual(L._fine_analysis_discover(root),expected)
    request['request_id']='f'*64;path.write_text(json.dumps(request));self.assertIsNone(L._fine_analysis_discover(root))
    request['request_id']=bridge.F.digest({k:v for k,v in request.items() if k!='request_id'});path.write_text(json.dumps(request))
    identity['expression_originals']['packet']['sha256']='d'*64;(folder/'MANIFEST.json').write_text(json.dumps({'identity':identity}));self.assertIsNone(L._fine_analysis_discover(root))

 def test_generic_original_request_and_source_matching(self):
  import json,tempfile
  from pathlib import Path
  from producer import fine_analysis_bridge as bridge
  from core.producer import supply_core
  from tests.test_fine_analysis_bridge import FineBridgeTest
  fixture=FineBridgeTest('test_stable_and_never_qualified');fixture.setUp();self.addCleanup(fixture.doCleanups)
  output=fixture.row['result']['result']['output'];output['coarse_replay']['packet_sha256']='b'*64;output['evidence']['execution_config_sha256']='c'*64
  fixture.row['latest']['record_id']='e'*64
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();(root/'state').mkdir();(root/'freeze').mkdir();(root/'freeze/index.json').write_text('{}')
   version='a'*64;folder=root/'state/native_input_versions'/version;folder.mkdir(parents=True)
   with patch.object(bridge.F,'_core_supply',return_value=supply_core):
    admitted=bridge.persist_request(root,'trial',minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
   path=root/'freeze/fine-analysis-requests'/('e'*64+'.json');request=json.loads(path.read_text())
   generic={'experiment_id':'trial','packet_sha256':'b'*64,'funding_index_path':'freeze/index.json'}
   orig={'request_id':request['request_id'],'packet_sha256':'b'*64,'original_config_sha256':'c'*64,'terminal_record_id':'e'*64}
   identity={'research_configuration':{'value':{'research_expression_generic':generic}},'expression_analysis_originals':orig}
   manifest=folder/'MANIFEST.json'
   def write():manifest.write_text(json.dumps({'identity':identity}))
   write()
   with patch.object(L.S,'jobs',return_value=[]),patch.object(L.S,'state_locked',return_value={'input_version_current':version}):
    expected={'experiment_id':'trial','input_version':version,'pit_manifest_path':str(root/'freeze/index.json'),
              'selection_sha256':admitted['selection_sha256']}
    self.assertEqual(L._fine_analysis_discover(root),expected)
    identity['analysis_only']=True;write()
    with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}):
     self.assertEqual(L._fine_analysis_discover(root),dict(expected,plan_schema='qf.fine-analysis-plan.v4-research'))
    with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'0'}):
     self.assertEqual(L._fine_analysis_discover(root),expected)
    with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'0','QF_NATIVE_TEST_RESIDENT':'1','QF_LOCAL_RESEARCH_ONLY':'1'}):
     self.assertEqual(L._fine_analysis_discover(root),expected)
     identity['analysis_publication_contract']='MULTIPARENT_FUNDING_V1';write()
     self.assertEqual(L._fine_analysis_discover(root),dict(expected,plan_schema='qf.fine-analysis-plan.v4-research'))
     with patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'0'}):
      self.assertEqual(L._fine_analysis_discover(root),expected)
     del identity['analysis_publication_contract'];write()
    for key,bad in [('request_id','f'*64),('packet_sha256','f'*64),('original_config_sha256','f'*64),('terminal_record_id','f'*64)]:
     old=orig[key];orig[key]=bad;write();self.assertIsNone(L._fine_analysis_discover(root));orig[key]=old
    generic['funding_index_path']='../outside';write();self.assertIsNone(L._fine_analysis_discover(root));generic['funding_index_path']='freeze/index.json'
    generic['experiment_id']='other';write();self.assertIsNone(L._fine_analysis_discover(root));generic['experiment_id']='trial';write()
    with patch.object(L.S,'jobs',return_value=[{'stage':'FINE_ANALYSIS','analysis_request_id':request['request_id'],'status':'RECONCILE_REQUIRED'}]):self.assertIsNone(L._fine_analysis_discover(root))

class FineReservationReentryTest(unittest.TestCase):
    def test_pending_publication_survives_the_next_planning_pass(self):
        import result_delivery as D
        import input_versions as I
        from producer import freqai_historical_run as history
        from contextlib import ExitStack
        state={'supply':{'jobs':[]},'input_update':{'state':'WAIT_FINE_ANALYSIS'}}
        job=dict(stage='FINE_ANALYSIS',status='FINE_ANALYSIS_RESERVED',
                 analysis_input_version='b'*64,analysis_request_id='c'*64,attempt_id='e'*64,
                 analysis_plan_schema='qf.fine-analysis-plan.v4-research',analysis_selection_sha256='d'*64)
        state['supply']['jobs'].append(job)
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            root=Path(tmp)
            (root/'state').mkdir()
            def stub(obj,name,**kwargs):
                return stack.enter_context(patch.object(obj,name,**kwargs))
            stack.enter_context(patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1','QF_LOCAL_RESEARCH_ONLY':'1'}))
            stub(R,'native_policy')
            stub(L,'snapshot_writes',return_value=nullcontext())
            stub(L,'_native_before_registered',return_value=(None,None))
            stub(L,'_native_registered_evaluation',return_value=None)
            stub(L.S,'lock',return_value=nullcontext())
            stub(L.S,'state_locked',return_value=state)
            stub(L.S,'jobs',return_value=state['supply']['jobs'])
            stub(L.S,'control',return_value={'pause_new':False})
            stub(L,'guardrails',return_value={'ok':True})
            stub(D,'_capacity',return_value={})
            stub(D,'_budget')
            stub(R.C,'node_research',return_value=None)
            stub(R,'preregister_fresh',return_value={'state':'WAIT_CATALOGUE'})
            stub(R,'local_context',return_value={'research_configuration':{}})
            advance=stub(I,'advance',return_value={'state':'WAIT_CONFIGURED_INPUT'})
            stub(B,'advance_one',return_value={'state':'NONE'})
            stub(L.S,'observe_changed')
            publication=stub(L,'_fine_publication',return_value=('b'*64,'c'*64))
            busy=stub(history,'history_compute_active',return_value=True)
            launch=stub(L,'run_research')
            reserve=stub(L,'_local_reserve')
            self.assertEqual(L.native_iteration(root),'WAIT_FINE_ANALYSIS')
            launch.assert_not_called()
            busy.return_value=False
            publication.return_value=None
            self.assertEqual(L.native_iteration(root),'WAIT_FINE_ANALYSIS')
            launch.assert_not_called()
            publication.return_value=('b'*64,'c'*64)
            self.assertEqual(L.native_iteration(root),'FINE_ANALYSIS_PROGRESS|WAIT_FINE_ANALYSIS')
            self.assertIs(launch.call_args.args[1],job)
            launch.assert_called_once()
            reserve.assert_not_called()
            advance.assert_not_called()
            job['status']='FINE_ANALYSIS_RESULT_READY'
            self.assertEqual(L.native_iteration(root),'WAIT_CONFIGURED_INPUT')
            advance.assert_called_once()
            launch.assert_called_once()
