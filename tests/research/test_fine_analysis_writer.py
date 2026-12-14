"""Original writer on synthetic fixture; no live reservation or signed report."""
import copy,sys,unittest
from pathlib import Path
from unittest.mock import patch
# loop.prepare_fine imports research_item from the runner directory, which the
# production loop puts on sys.path. Run alone, this file must do the same.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core'/'runner'))
from tests.test_r55_native_fresh_catalogue import FreshCatalogue
from producer import fine_analysis_bridge as B, fine_analysis_plan_v1 as A, runtime_context_v1 as R
import loop as L, supply_core as S

class FineWriter(FreshCatalogue):
 def setUp(self):
  super().setUp();self.analysis={'experiment_id':'fixture','input_version':'i'*64,'pit_manifest_path':'/synthetic/manifest'}
  self.plan={'plan_id':'a'*64,'strategy_source':'class Synthetic: pass\n','identity':{'request_id':'b'*64,'terminal_record_id':'c'*64,'strategy_sha256':S.digest(b'class Synthetic: pass\n'),'timerange':'100-200'}}
  self.native={'plan_id':'e'*64};self.fields={'param_id':'NR123','strategy_sha256':self.plan['identity']['strategy_sha256'],'timerange':'20260115-20260228','local_plan_id':'e'*64,'continuing_plan_id':'e'*64,'candidate_hash':'native'}
  patcher=patch.object(L,'_fine_analysis_native',return_value=(self.native,self.fields.copy()));patcher.start();self.addCleanup(patcher.stop)
  for name,ret in [('prepare',self.plan),('verify_pit',{'plan_id':'a'*64,'pit_projection':'VERIFIED'})]:
   p=patch.object(A,name,return_value=ret);p.start();self.addCleanup(p.stop)
 def test_reserve_once_keeps_original_active_pointer(self):
  before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(job['status'],'FINE_ANALYSIS_RESERVED');self.assertEqual(job['item'],'10035')
  self.assertEqual(job,L._local_reserve(self.root,R,analysis=self.analysis));self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
 def test_original_binding_rejects_changed_attempt(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(L._local_job_binding(self.root,job),job)
  changed=copy.deepcopy(job);changed['attempt_id']='f'*64
  with self.assertRaisesRegex(ValueError,'fine_analysis_job_binding'):L._local_job_binding(self.root,changed)
 def test_new_reservation_requires_the_selected_terminal_and_policy(self):
  body=dict(schema='qf.fine-analysis-request.v1',terminal_record_id='c'*64,trades=51,
            fee_multiplier=2,economic_qualification='NOT_GRANTED')
  request=dict(body,request_id=B.F.digest(body),isolated_originals={})
  self.plan['request']=body;self.plan['identity']['request_id']=request['request_id']
  with patch.object(B,'request_for_terminal',return_value=request):
   receipt=B.persist_request(self.root,'fixture',minimum_trades=B.RESIDENT_MINIMUM_TRADES)
  spec=dict(self.analysis,selection_sha256=receipt['selection_sha256'])
  setup=[j for j in S.jobs(self.root) if j.get('stage')=='FINE_ANALYSIS']
  with self.assertRaisesRegex(ValueError,'fine_analysis_selection_changed'):
   L._local_reserve(self.root,R,analysis=dict(spec,selection_sha256='f'*64))
  self.assertEqual([j for j in S.jobs(self.root) if j.get('stage')=='FINE_ANALYSIS'],setup)
  job=L._local_reserve(self.root,R,analysis=spec)
  again=L._local_reserve(self.root,R,analysis=spec)
  self.assertEqual(again['attempt_id'],job['attempt_id'])
  self.assertEqual(L._local_job_binding(self.root,job),job)
 def _selected_default(self):
  body=dict(schema='qf.fine-analysis-request.v1',terminal_record_id='c'*64,trades=51,
            fee_multiplier=2,economic_qualification='NOT_GRANTED')
  request=dict(body,request_id=B.F.digest(body),isolated_originals={})
  self.plan['request']=body;self.plan['identity']['request_id']=request['request_id']
  with patch.object(B,'request_for_terminal',return_value=request):
   receipt=B.persist_request(self.root,'fixture',minimum_trades=B.RESIDENT_MINIMUM_TRADES)
  return dict(self.analysis,selection_sha256=receipt['selection_sha256'])

 def test_selected_default_preserves_selection_and_attempt(self):
  spec=self._selected_default()
  job=L._local_reserve(self.root,R,analysis=spec)
  self.assertEqual(L._fine_analysis_job_spec(job),spec)
  self.assertEqual(L._local_job_binding(self.root,job),job)
  self.assertEqual(A.prepare.call_args.kwargs['minimum_trades'],B.RESIDENT_MINIMUM_TRADES)
  self.assertEqual(L._local_reserve(self.root,R,analysis=spec),job)
  with self.assertRaisesRegex(ValueError,'local_committed_identity_changed'):
   L._local_reserve(self.root,R,analysis=self.analysis)
  self.assertEqual([j for j in S.jobs(self.root) if j.get('stage')=='FINE_ANALYSIS'],[job])

 def test_selected_default_rechecks_request_and_selection_on_reload(self):
  job=L._local_reserve(self.root,R,analysis=self._selected_default())
  for suffix in ('.30.selection','.json'):
   path=self.root/'freeze/fine-analysis-requests'/('c'*64+suffix)
   original=path.read_bytes()
   path.write_bytes(b'{}\n')
   with self.assertRaises(ValueError):L._local_job_binding(self.root,job)
   path.unlink()
   with self.assertRaises((OSError,ValueError)):L._local_job_binding(self.root,job)
   path.write_bytes(original)
   self.assertEqual(L._local_job_binding(self.root,job),job)

 def test_selected_default_cannot_be_downgraded_to_unselected(self):
  job=L._local_reserve(self.root,R,analysis=self._selected_default())
  state=S.state_locked(self.root)
  row=next(j for j in state['supply']['jobs'] if j.get('attempt_id')==job['attempt_id'])
  row.pop('analysis_selection_sha256',None)
  S.save_state(self.root,state)
  with self.assertRaisesRegex(ValueError,'fine_analysis_frozen_candidate_changed'):
   L._local_job_binding(self.root,row)

 def test_failed_commit_recovers_original_intent(self):
  save=S.save_state;calls=[]
  def fail(root,state):
   calls.append(True)
   if len(calls)==2:raise OSError('SYNTHETIC_CRASH')
   return save(root,state)
  with patch.object(S,'save_state',side_effect=fail):
   with self.assertRaises(OSError):L._local_reserve(self.root,R,analysis=self.analysis)
  state=S.state_locked(self.root);intent=copy.deepcopy(state['native_test']['fine_analysis']['reservation_intent'])
  with self.assertRaises(BlockingIOError):L._local_reserve(self.root,R)
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(job,intent['job']);self.assertEqual(len(S.jobs(self.root)),98)
 def test_unknown_analysis_operation_blocks_another(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);S.update_job(self.root,job['candidate_hash'],status='FINE_ANALYSIS_RECONCILE_REQUIRED')
  other=copy.deepcopy(self.plan);other['plan_id']='d'*64
  with patch.object(A,'prepare',return_value=other),patch.object(A,'verify_pit',return_value={'plan_id':'d'*64,'pit_projection':'VERIFIED'}):
   with self.assertRaisesRegex(BlockingIOError,'local_existing_child'):L._local_reserve(self.root,R,analysis=self.analysis)
 def test_unknown_status_cannot_restart_original_runner(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);job=S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED')
  with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(L.subprocess,'Popen') as launch:
   with self.assertRaisesRegex(ValueError,'fine_analysis_not_reserved_no_replay'):L.run_research(self.root,job,python='/python')
   launch.assert_not_called()
 def test_live_child_recovery_waits_and_dead_unknown_never_replays(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);job=S.update_job(self.root,job['candidate_hash'],status='RESEARCHING',pid=123,born=456.0)
  with patch.object(S,'process_alive',return_value=True),patch.object(L,'run_research') as run:
   self.assertEqual(L.recover(self.root,job),job);run.assert_not_called()
  with patch.object(S,'process_alive',return_value=False),patch.object(L,'run_research') as run:
   held=L.recover(self.root,job);self.assertEqual(held['status'],'RECONCILE_REQUIRED');run.assert_not_called()
 def test_pause_during_diagnostic_revalidation_preserves_reservation(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(R,'loaded_execution'),\
       patch.object(S,'control',return_value={'pause_new':True}),patch.object(L.subprocess,'Popen') as launch,\
       patch.object(R,'execution_guard',side_effect=AssertionError('paused before admission')):
   with self.assertRaisesRegex(BlockingIOError,'fine_analysis_paused'):L.run_research(self.root,job,python='/python')
   launch.assert_not_called()
  self.assertEqual(L._fine_analysis_pending(self.root),job)

 def test_original_active_reservation_blocks_analysis_launch(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);state=S.state_locked(self.root);pointer=state['native_test']['active_plan'];state['supply']['jobs'].append({'candidate_hash':'f'*64,'item':'10036','param_id':'P1','local_plan_id':pointer['plan_id'],'status':'RESERVED'});S.save_state(self.root,state)
  with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(L.subprocess,'Popen') as launch:
   with self.assertRaisesRegex(BlockingIOError,'fine_analysis_original_slot_busy'):L.run_research(self.root,job,python='/python')
   launch.assert_not_called()
 def test_cancel_unstarted_is_atomic_and_idempotent(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  with patch.object(S,'save_state',side_effect=OSError('synthetic_write_failure')):
   with self.assertRaises(OSError):L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])
  self.assertEqual(next(x for x in S.jobs(self.root) if x['item']==job['item'])['status'],'FINE_ANALYSIS_RESERVED')
  result=L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])
  self.assertEqual(result['status'],'FINE_ANALYSIS_CANCELLED')
  self.assertEqual(result,L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id']))
  self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
 def test_cancel_unstarted_rejects_execution_directory(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);(self.root/'items'/job['item']).mkdir(parents=True)
  with self.assertRaisesRegex(ValueError,'fine_analysis_cancel_execution_evidence'):
   L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])
 def test_cancel_unstarted_rejects_unknown_status_and_intent(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  state=S.state_locked(self.root);state['native_test']['fine_analysis']['reservation_intent']={'unknown':True};S.save_state(self.root,state)
  with self.assertRaisesRegex(ValueError,'fine_analysis_cancel_unknown_intent'):
   L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])
  state=S.state_locked(self.root);state['native_test']['fine_analysis']['reservation_intent']=None
  next(x for x in state['supply']['jobs'] if x['item']==job['item'])['status']='RECONCILE_REQUIRED';S.save_state(self.root,state)
  with self.assertRaisesRegex(ValueError,'fine_analysis_cancel_not_unstarted'):
   L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])

 def _setup_v4(self):
  from producer import fine_analysis_plan_v4_research as V4
  self.v4=copy.deepcopy(self.plan);self.v4['plan_id']='d'*64
  self.v4['identity'].update(schema='qf.fine-analysis-plan.v4-research',legacy_plan_id='a'*64)
  self.spec=dict(self.analysis,plan_schema='qf.fine-analysis-plan.v4-research')
  q=patch.dict('os.environ',{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'});q.start();self.addCleanup(q.stop)
  p=patch.object(V4,'prepare',return_value=self.v4);p.start();self.addCleanup(p.stop)
  p=patch.object(A,'verify_pit',return_value={'plan_id':'a'*64,'pit_projection':'PACKET_BOUND'});p.start();self.addCleanup(p.stop)
 def test_v4_original_writer_reserves_and_reloads_same_item(self):
  self._setup_v4()
  before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  job=L._local_reserve(self.root,R,analysis=self.spec)
  self.assertEqual(job['analysis_plan_schema'],self.spec['plan_schema']);self.assertEqual(job['analysis_plan_id'],'d'*64)
  self.assertEqual(L._local_reserve(self.root,R,analysis=self.spec),job)
  self.assertEqual(L._local_job_binding(self.root,job),job)
  self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
 def test_v4_wrong_version_and_nonisolated_reject_without_job(self):
  self._setup_v4()
  with self.assertRaisesRegex(ValueError,'fine_analysis_plan_schema'):L._local_reserve(self.root,R,analysis=dict(self.spec,plan_schema='forged'))
  with patch.dict('os.environ',{'QF_NATIVE_TEST_OFFLINE_ONCE':'0'}):
   with self.assertRaisesRegex(ValueError,'fine_analysis_v4_isolation_required'):L._local_reserve(self.root,R,analysis=self.spec)
  self.assertFalse([x for x in S.jobs(self.root) if x.get('stage')=='FINE_ANALYSIS'])
 def test_v4_intent_recovery_preserves_original_attempt(self):
  self._setup_v4()
  save=S.save_state;calls=[]
  def fail(root,state):
   calls.append(True)
   if len(calls)==2:raise OSError('SYNTHETIC_CRASH')
   return save(root,state)
  with patch.object(S,'save_state',side_effect=fail):
   with self.assertRaises(OSError):L._local_reserve(self.root,R,analysis=self.spec)
  intent=copy.deepcopy(S.state_locked(self.root)['native_test']['fine_analysis']['reservation_intent'])
  job=L._local_reserve(self.root,R,analysis=self.spec)
  self.assertEqual(job['attempt_id'],intent['job']['attempt_id']);self.assertEqual(L._local_reserve(self.root,R,analysis=self.spec),job)

 def _selected_v4(self):
  self._setup_v4()
  body=dict(schema='qf.fine-analysis-request.v1',terminal_record_id='c'*64,trades=52,
            fee_multiplier=2,economic_qualification='NOT_GRANTED')
  request=dict(body,request_id=B.F.digest(body),isolated_originals={})
  self.v4['identity']['request_id']=request['request_id']
  with patch.object(B,'request_for_terminal',return_value=request):
   receipt=B.persist_request(self.root,'fixture',minimum_trades=B.RESIDENT_MINIMUM_TRADES)
  return dict(self.spec,selection_sha256=receipt['selection_sha256'])

 def test_resident_finite_reload_requires_analysis_only_publication(self):
  spec=self._selected_v4()
  identity={'analysis_only':True,'analysis_publication_contract':'MULTIPARENT_FUNDING_V1'}
  context={'manifest':{'identity':identity}}
  before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  with patch.dict('os.environ',{'QF_NATIVE_TEST_OFFLINE_ONCE':'0'}),patch.object(R,'local_context',return_value=context):
   job=L._local_reserve(self.root,R,analysis=spec)
   self.assertEqual(L._local_reserve(self.root,R,analysis=spec),job)
   self.assertEqual(L._fine_analysis_job_spec(job),spec)
   for key,bad in [('analysis_only',False),('analysis_only',1),('analysis_publication_contract','other')]:
    with self.subTest(key=key,bad=bad),patch.dict(identity,{key:bad}):
     with self.assertRaisesRegex(ValueError,'isolation_required'):L._local_job_binding(self.root,job)
   self.assertEqual(L._local_job_binding(self.root,job),job)
   self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
 def test_resident_finite_rejects_forward_unselected_and_nonresearch(self):
  spec=self._selected_v4()
  context={'manifest':{'identity':{'analysis_only':True,'analysis_publication_contract':'MULTIPARENT_FUNDING_V1'}}}
  with patch.dict('os.environ',{'QF_NATIVE_TEST_OFFLINE_ONCE':'0'}),patch.object(R,'local_context',return_value=context):
   for bad in [self.spec,dict(self.spec,plan_schema='qf.fine-analysis-plan.v5-forward-research'),
               dict(spec,selection_sha256='0'*64)]:
    with self.assertRaises(ValueError):L._local_reserve(self.root,R,analysis=bad)
   for key in ('QF_NATIVE_TEST_RESIDENT','QF_LOCAL_RESEARCH_ONLY'):
    with patch.dict('os.environ',{key:'0'}):
     with self.assertRaises(ValueError):L._local_reserve(self.root,R,analysis=spec)
   self.assertFalse([x for x in S.jobs(self.root) if x.get('stage')=='FINE_ANALYSIS'])

 def test_selected_v4_rebuilds_original_receipt_at_reservation_and_reload(self):
  from producer import fine_analysis_plan_v4_research as V4
  spec=self._selected_v4()
  before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  job=L._local_reserve(self.root,R,analysis=spec)
  self.assertEqual(V4.prepare.call_args.kwargs['minimum_trades'],30)
  self.assertEqual(L._fine_analysis_job_spec(job),spec)
  self.assertEqual(L._local_reserve(self.root,R,analysis=spec),job)
  self.assertEqual(L._local_job_binding(self.root,job),job)
  self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
  with self.assertRaisesRegex(ValueError,'local_committed_identity_changed'):
   L._local_reserve(self.root,R,analysis=self.spec)
  directory=self.root/'freeze/fine-analysis-requests'
  for suffix in ('.json','.30.selection'):
   path=directory/('c'*64+suffix);original=path.read_bytes()
   path.write_bytes(b'{}\n')
   with self.assertRaises(ValueError):L._local_job_binding(self.root,job)
   path.unlink()
   with self.assertRaises((ValueError,OSError)):L._local_job_binding(self.root,job)
   path.write_bytes(original)
   self.assertEqual(L._local_job_binding(self.root,job),job)

  state=S.state_locked(self.root)
  altered=next(x for x in state['supply']['jobs'] if x.get('attempt_id')==job['attempt_id'])
  del altered['analysis_selection_sha256']
  S.save_state(self.root,state)
  with self.assertRaisesRegex(ValueError,'fine_analysis_frozen_candidate_changed'):
   L._local_job_binding(self.root,altered)

 def test_selected_v4_refuses_wrong_receipt_version_or_live_mode(self):
  spec=self._selected_v4()
  for change in (dict(selection_sha256='0'*64),dict(plan_schema='qf.fine-analysis-plan.v5-forward-research')):
   with self.assertRaises(ValueError):L._local_reserve(self.root,R,analysis=dict(spec,**change))
  with patch.dict('os.environ',{'QF_NATIVE_TEST_OFFLINE_ONCE':'0'}):
   with self.assertRaisesRegex(ValueError,'isolation_required'):L._local_reserve(self.root,R,analysis=spec)
  self.assertFalse([x for x in S.jobs(self.root) if x.get('stage')=='FINE_ANALYSIS'])

 def _snapshot(self):
  from producer import macos_backup_v1 as backup
  with S.snapshot_writes(self.root):
   pass  # Initialize the same pair of owner-created lock files as the resident.
  patcher=patch.object(backup,'core_modules',return_value=(S,None))
  patcher.start()
  self.addCleanup(patcher.stop)
  return backup

 def test_snapshot_blocks_new_fine_reservation_and_keeps_original_wait(self):
  backup=self._snapshot()
  state=self.root/'state/continuation.json'
  before=state.read_bytes()
  with backup.snapshot_boundary(self.root.resolve(),timeout=.2):
   backup.quiescent(self.root)
   with self.assertRaises(S.LockBusy):
    L._local_reserve(self.root,R,analysis=self.analysis)
   self.assertEqual(state.read_bytes(),before)
   with patch.dict('os.environ',{'QF_LOCAL_RESEARCH_ONLY':'1'}),patch.object(S,'control',return_value={'pause_new':False}),\
        patch.object(L,'guardrails',return_value={'ok':True}),patch.object(L,'_fine_analysis_discover',return_value=self.analysis),\
        patch.object(L,'run_research') as run:
    self.assertEqual(L._fine_when_waiting(self.root,'WAIT_RESOURCE'),'WAIT_RESOURCE')
    run.assert_not_called()
    self.assertEqual(state.read_bytes(),before)
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  self.assertEqual(job['status'],'FINE_ANALYSIS_RESERVED')
  self.assertEqual(L._fine_analysis_pending(self.root),job)

 def test_snapshot_defers_fine_start_and_cancel_even_after_discovery(self):
  backup=self._snapshot()
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  state=self.root/'state/continuation.json'
  before=state.read_bytes()
  with self.assertRaisesRegex(RuntimeError,'interrupted snapshot'):
   with backup.snapshot_boundary(self.root.resolve(),timeout=.2):
    backup.quiescent(self.root)
    with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(R,'loaded_execution'),\
         patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'execution_guard',return_value={'ok':True}),\
         patch('throughput.child_environment',return_value={}),patch.object(L.subprocess,'Popen',side_effect=AssertionError('launched during capture')):
     with self.assertRaises(S.LockBusy):
      L.run_research(self.root,job,python='/python')
    with self.assertRaises(S.LockBusy):
     L._fine_analysis_cancel_unstarted(self.root,job['item'],job['attempt_id'])
    self.assertEqual(state.read_bytes(),before)
    raise RuntimeError('interrupted snapshot')
  self.assertEqual(L._fine_analysis_pending(self.root),job)
  self.assertFalse((self.root/'items'/job['item']).exists())
  self.assertEqual(L._local_reserve(self.root,R,analysis=self.analysis),job)

 def test_snapshot_sees_busy_before_spawn_and_during_fine_child(self):
  backup=self._snapshot()
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  seen=[]
  def check():
   # The short STARTING fence must be gone. The durable job now refuses capture.
   with backup.snapshot_boundary(self.root.resolve(),timeout=.2):
    with self.assertRaises(backup.Refusal) as busy:
     backup.quiescent(self.root)
    self.assertEqual((busy.exception.code,busy.exception.diagnostic['condition']),('WAIT_BUSY','research_jobs'))
    seen.append(S.state_locked(self.root)['supply']['jobs'][-1]['status'])
  from unittest.mock import Mock
  child=Mock(pid=1234)
  def poll():
   check()
   return 0
  child.poll.side_effect=poll
  child.wait.return_value=0
  def spawn(*args,**kwargs):
   check()
   return child
  with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(R,'loaded_execution'),\
       patch.object(S,'control',return_value={'pause_new':False}),patch.object(R,'execution_guard',return_value={'ok':True}),\
       patch('throughput.child_environment',return_value={}),patch.object(L.subprocess,'Popen',side_effect=spawn),\
       patch('psutil.Process') as process,patch.object(L,'finish_research') as finish:
   process.return_value.create_time.return_value=456.0
   self.assertEqual(L.run_research(self.root,job,python='/python'),0)
   finish.assert_called_once()
  self.assertEqual(seen,['STARTING','RESEARCHING'])

 def test_fine_discovery_cannot_finish_an_intent_inside_capture(self):
  backup=self._snapshot()
  with backup.snapshot_boundary(self.root.resolve(),timeout=.2),patch.object(S,'jobs') as jobs:
   with self.assertRaises(S.LockBusy):
    L._fine_analysis_pending(self.root)
   jobs.assert_not_called()

 def test_stale_stage_cannot_bypass_the_fine_start_fence(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  with patch.object(L,'_local_runtime',return_value=(R,object())),patch.object(R,'loaded_execution',side_effect=AssertionError('revalidated a stale stage')) as validate:
   with self.assertRaisesRegex(ValueError,'local_launch_reservation_changed'):
    L.run_research(self.root,dict(job,stage='OTHER'),python='/python')
   validate.assert_not_called()
  self.assertEqual(L._fine_analysis_pending(self.root),job)

 def test_missing_plan_cannot_route_fine_work_to_the_legacy_launcher(self):
  backup=self._snapshot()
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  state=S.state_locked(self.root)
  row=state['supply']['jobs'][-1]
  self.assertEqual(row['attempt_id'],job['attempt_id'])
  del row['local_plan_id']
  S.save_state(self.root,state)
  pending=L._fine_analysis_pending(self.root)
  self.assertEqual(pending,row)
  ledger=self.root/'state/continuation.json'
  before=ledger.read_bytes()
  with backup.snapshot_boundary(self.root.resolve(),timeout=.2):
   backup.quiescent(self.root)
   with patch('throughput.child_environment',return_value={}),patch.object(L.subprocess,'Popen',side_effect=AssertionError('legacy launch')) as launch:
    for bad in (pending,dict(pending,local_plan_id=''),dict(pending,stage='OTHER')):
     with self.assertRaisesRegex(ValueError,'fine_analysis_missing_local_plan'):
      L.run_research(self.root,bad,python='/python')
    launch.assert_not_called()
   self.assertEqual(ledger.read_bytes(),before)
   self.assertFalse((self.root/'items'/job['item']).exists())

 def test_fine_gate_contention_preserves_published_wait_and_supports_reentry(self):
  import fcntl,os
  self._snapshot()
  job=L._local_reserve(self.root,R,analysis=self.analysis)
  root=self.root.resolve()
  (root/'freeze/fine-analysis-requests').mkdir(exist_ok=True)
  (root/'state/native_input_versions').mkdir(exist_ok=True)
  gate=root/'state/.core-snapshot-gate.lock'
  # A writer arriving after an outer reader has entered must not stall that reader.
  with S.snapshot_writes(root),gate.open('rb') as fd:
   fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   self.assertEqual(L._fine_analysis_pending(root),job)
   self.assertEqual(L._local_reserve(root,R,analysis=self.analysis),job)
  with gate.open('rb') as fd:
   fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   with self.assertRaises(S.LockBusy):
    L._fine_analysis_discover(root)
   with patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'1'}),patch.object(S,'control',return_value={'pause_new':False}),\
        patch.object(L,'guardrails',return_value={'ok':True}),patch.object(L,'_fine_publication',return_value=('v','r')),\
        patch.object(L,'run_research') as launch:
    self.assertEqual(L._fine_when_waiting(root,'WAIT_FINE_ANALYSIS',prepare_only=True),'WAIT_FINE_ANALYSIS')
    launch.assert_not_called()
  self.assertEqual(L._fine_analysis_pending(root),job)
  cancelled=L._fine_analysis_cancel_unstarted(root,job['item'],job['attempt_id'])
  self.assertEqual(cancelled['status'],'FINE_ANALYSIS_CANCELLED')
  self.assertEqual(cancelled['attempt_id'],job['attempt_id'])
