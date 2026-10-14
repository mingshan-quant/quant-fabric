"""Real original e824 metadata guard + private held-terminal owner on scratch.

All original owner/Live class method CodeTypes and source qualifiers run. The
held Worker instance lock is an explicit inert handle object, not native proof.
No live task claim, permission, native window, API or application constructor.
"""
import builtins,contextlib,copy,io,json,runpy,tempfile,types
from pathlib import Path
HERE=Path(__file__).absolute().parent
with contextlib.redirect_stdout(io.StringIO()) as out:e=runpy.run_path(str(HERE/'cp_writer_binding.py'))
from qf_typed_engine_r1.source import nested
from qf_typed_migration_r2 import current,pending_checkpoint as p,metadata_custody as custody,metadata_window as m
owner=e['owner'];live=e['live'];meta=e['meta'];c=e['consumer'];cp_module=e['cp'];cp_module.uuid=__import__('uuid')
owner.c=c;live.c=c
owner.LocalStorageOwner=builtins.__build_class__(types.FunctionType(nested(e['codes'][owner.__name__],'LocalStorageOwner'),vars(owner)),'LocalStorageOwner')
live.LocalStorageOwner=owner.LocalStorageOwner
live.OnDemandStorageOwner=builtins.__build_class__(types.FunctionType(nested(e['codes'][live.__name__],'OnDemandStorageOwner'),vars(live)),'OnDemandStorageOwner',owner.LocalStorageOwner)
cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def reject(name,call):
 try:call()
 except (ValueError,TypeError,KeyError,AttributeError):passed(name)
 else:raise AssertionError(name+'_accepted')
def enter(factory):
 with factory() as b:return b
with tempfile.TemporaryDirectory(prefix='typed-original-metadata-owner-') as directory:
 cp=meta.MetadataCheckpoint(Path(directory),e['scope'],lambda:None)
 state,head=cp.load();scope_sha=cp.scope_hash
 before=dict(scope_sha256=scope_sha,business_day='2026-10-14',volume_id='SYNTHETIC_VOLUME',
  current_stock_lower_bytes=1000,current_stock_upper_bytes=1200,daily_net_growth_upper_bytes=200,
  observed_at='2026-10-14T08:00:00+00:00',source_sample_sha256='a'*64)
 sample=dict(schema='typed_finite_project_pre_effect_sample_v3',scope_sha256=scope_sha,day_usage=before)
 sref=cp.immutable('sample',sample)
 request=dict(task_id='TASK',input_sha256='c'*64,persistent_growth_bound_bytes=107118592,peak_bound_bytes=134217728)
 decision=dict(schema='typed_finite_positive_storage_decision_r2',scope_sha256=scope_sha,
  request_growth_bound_bytes=request['persistent_growth_bound_bytes'],request_peak_bound_bytes=request['peak_bound_bytes'],
  admission_allowed=True,task_id='TASK',input_sha256='c'*64,original_sample_sha256=sref['sha256'],
  typed_metadata_effects=dict(schema=m.SCHEMA,max_effects=m.MAX_EFFECTS,max_record_bytes=m.MAX_RECORD,reservation_bytes=m.RESERVATION))
 dref=cp.immutable('decision',decision)
 state['reservations']['TASK']=dict(status='STARTED',request=request,decision=dref,claim_id='CLAIM',generation='ORIGINAL_GEN',
  ack=None,settlement_custody=None)
 cp.commit(state,head,{'EXPLICIT_SYNTHETIC_INIT':True},'SYNTHETIC_START')
 worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='CURRENT_GEN',_runtime_source_hash='d'*64,
  _instance_lock_handle=types.SimpleNamespace(closed=False))
 actual_owner=live.OnDemandStorageOwner.__new__(live.OnDemandStorageOwner)
 target=types.SimpleNamespace(worker=worker,checkpoint=cp,scope_hash=scope_sha,_task=None,active=None,_typed_first_failure=None)
 actual_owner.worker=worker;actual_owner.io=target;actual_owner.scope_hash=scope_sha
 target.owner=actual_owner;worker._research_d_io=target
 original=enter(lambda:actual_owner.metadata_guard('TASK'))
 forward=enter(lambda:custody.guard(target,'TASK'))
 assert forward==original and forward['generation']=='ORIGINAL_GEN'
 passed('actual_original_STARTED_guard_delegated_unchanged')
 receipt=dict(original_hub_ack_verified=True,source='original_lifecycle.post_result',task_id='TASK',claim_id='CLAIM',
  worker_generation='ORIGINAL_GEN',input_sha256='c'*64,result_sha256='e'*64,result_status='success',finished_at=before['observed_at'])
 cp.save_original_success_ack('TASK',receipt,actual_owner.metadata_guard)
 state,head=cp.load();record=state['reservations']['TASK']
 marker=dict(schema=p.SCHEMA,scope_sha256=scope_sha,task_id='TASK',claim_id='CLAIM',generation='ORIGINAL_GEN',
  request_sha256=c.digest(request),decision=record['decision'],ack=record['ack'],settlement_custody=record['settlement_custody'],
  original_numeric_reservation_retained=True,new_execution_permission=False,refund=False)
 record['typed_terminal']=cp.immutable('typed-terminal-held',marker);record['status']=p.STATUS
 cp.commit(state,head,original,'SYNTHETIC_HELD_TERMINAL')
 reject('actual_e824_guard_held_status_CE_preserved',lambda:enter(lambda:actual_owner.metadata_guard('TASK')))
 b=enter(lambda:custody.guard(target,'TASK'))
 assert b['claim_id']=='CLAIM' and b['generation']=='ORIGINAL_GEN' and b['consumer_generation']=='CURRENT_GEN'
 assert b['metadata_only'] is True and b['new_execution_permission'] is False and b['live_lease_issued'] is False
 passed('exact_held_ACK_custody_original_instance_owner_forward_without_new_lease')
 old=worker._instance_lock_handle;old.closed=True
 reject('real_original_instance_owner_closed_lock_refuses',lambda:enter(lambda:custody.guard(target,'TASK')));old.closed=False
 actual_owner._instance_owned=lambda:None
 reject('original_instance_owner_method_shadow_refuses',lambda:enter(lambda:custody.guard(target,'TASK')));del actual_owner._instance_owned
 actual_owner.metadata_guard=lambda task:None
 reject('original_metadata_guard_shadow_refuses',lambda:enter(lambda:custody.guard(target,'TASK')));del actual_owner.metadata_guard
 target.active={'task_id':'OTHER'}
 reject('held_guard_no_new_live_execution_or_active_task',lambda:enter(lambda:custody.guard(target,'TASK')));target.active=None
 target._typed_first_failure={'real_failure':True}
 reject('held_guard_first_failure_no_automatic_recovery',lambda:enter(lambda:custody.guard(target,'TASK')));target._typed_first_failure=None
 def changed_generation():
  with custody.guard(target,'TASK'):worker._runtime_instance_id='CHANGED'
 reject('guard_exit_worker_generation_change_refuses',changed_generation);worker._runtime_instance_id='CURRENT_GEN'
 def changed_handle():
  with custody.guard(target,'TASK'):worker._instance_lock_handle=types.SimpleNamespace(closed=False)
 reject('guard_exit_original_instance_handle_replaced_refuses',changed_handle);worker._instance_lock_handle=old
 for field,value in (('_task',{'task_id':'OTHER'}),('active',{'task_id':'OTHER'}),('_typed_first_failure',{'first_failure':True})):
  def mutate():
   with custody.guard(target,'TASK'):setattr(target,field,value)
  reject('held_guard_exit_reentry_'+field+'_refuses',mutate)
  setattr(target,field,None)
 original_record=copy.deepcopy(cp.load()[0]['reservations']['TASK'])
 state,head=cp.load();state['reservations']['TASK']['typed_terminal']['sha256']='0'*64
 cp.commit(state,head,original,'SYNTHETIC_WRONG_HELD_MARKER')
 reject('held_marker_hash_changed_not_owner_authority',lambda:enter(lambda:custody.guard(target,'TASK')))
 state,head=cp.load();state['reservations']['TASK']=copy.deepcopy(original_record)
 cp.commit(state,head,original,'SYNTHETIC_RESTORE_PRIOR_FOR_DISTINCT_CASE')
 state,head=cp.load();state['reservations']['TASK']['status']='UNKNOWN_UNLISTED'
 cp.commit(state,head,original,'SYNTHETIC_UNKNOWN_STATUS')
 reject('unknown_status_still_delegates_original_refusal',lambda:enter(lambda:custody.guard(target,'TASK')))
 state,head=cp.load();state['reservations']['TASK']=copy.deepcopy(original_record)
 cp.commit(state,head,original,'SYNTHETIC_RESTORE_HELD_FOR_POST_CHECK')
 # Actual MetadataWindow.check with actual original owner guard. Only its
 # native C and typed IO-class source qualification are explicit seams.
 import time
 from datetime import datetime,timezone
 real_loaded=m.loaded
 class Gate:
  def module(self,module):
   if module is m:return True # typed Window/resource constructor source seam
   return real_loaded.module(module)
  def instance(self,value,*a):return value # physical typed Window/IO seam
 m.loaded=Gate()
 class NativeBoundary:
  def check(self):return True
  def close(self):return None
 window=m.MetadataWindow.__new__(m.MetadataWindow);window.io=target;window.worker=worker;window.task_id='TASK'
 window.closed=False;window.failed=None;window.identity=('NODE','CURRENT_GEN','d'*64)
 window.started=datetime.now(timezone.utc);window.tick=time.monotonic();window.request=request
 window.record=original_record;window.hooks={};window.C=NativeBoundary();window.C_module=types.SimpleNamespace(Window=NativeBoundary)
 assert window.check() is True
 passed('actual_MetadataWindow_check_after_held_commit_real_original_owner_forward_composes')
 # Pure CP typed inventory invokes the same new held metadata custody path;
 # genuine public guard status is unchanged. No new permission or ACK source.
 owned=dict(relevant_compute_inventory_complete=True,worker_generation='CURRENT_GEN',worker_source_sha256='d'*64,
  active_compute_slot_upper_bound=0)
 state,head=cp.load();r=p.inventory(target,state,cp.recovery(),before,owned,metadata_task_id='TASK')
 assert r['unknown_task_ids']==[] and r['checkpoint_growth_reservation_bytes']==107118592
 passed('held_checkpoint_inventory_keeps_full_positive_reservation_with_real_owner_qualification')
 # Full actual settle function now crosses the original STARTED guard,
 # commits held marker, and reaches post/check through the private held guard.
 # Only the native/resource Window setup and sample acquisition are seams;
 # current.sources / private owner body / original writers remain genuine.
 state,head=cp.load();state['reservations']['TASK']=copy.deepcopy(original_record)
 state['reservations']['TASK']['status']='STARTED';state['reservations']['TASK'].pop('typed_terminal',None)
 cp.commit(state,head,original,'SYNTHETIC_DISTINCT_FULL_SETTLE_SOURCE_CASE')
 target._typed_terminal_observations={}
 original_window=m.MetadataWindow
 class NativeResourceBoundary(original_window):
  def __init__(self,actual,task_id):
   self.io=actual;self.worker=actual.worker;self.task_id=task_id
   self.count=10;self.bytes=0;self.closed=False;self.failed=None;self.hooks={};self.original={}
   self.identity=(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
   self.started=datetime.now(timezone.utc);self.tick=time.monotonic();self.request=request
   self.record=copy.deepcopy(cp.load()[0]['reservations']['TASK'])
   self.C=NativeBoundary();self.C_module=types.SimpleNamespace(Window=NativeBoundary)
   self.locked=False;self.bind();self.check()
  def post(self):
   self.check();after,_=cp.load()
   interval=p.physical(target,'TASK',after['reservations']['TASK'],before)
   self.check();return copy.deepcopy(before),interval
 m.MetadataWindow=NativeResourceBoundary;m.qualify_metadata=lambda *a:True
 outcome=m.settle(target,'TASK')
 assert outcome['storage_settled'] is True and outcome['reservation_retained'] is True
 assert cp.load()[0]['reservations']['TASK']['status']==p.STATUS
 assert 'immutable' not in vars(cp) and 'commit' not in vars(cp)
 passed('full_settle_original_CP_writers_and_real_original_private_owner_crosses_held_post_check')
 m.MetadataWindow=original_window
print(json.dumps(dict(schema='typed_held_terminal_metadata_owner_author_r7_r3',tests=len(cases),cases=cases,
 actual_original_e824_guard_and_instance_owner_CodeTypes=True,actual_private_source_qualifier=True,
 original_public_guard_unchanged=True,original_CP_on_scratch=True,native=False,API=False,Provider=False,production=False,
 scope_seams=['inert instance-lock handle, not native custody','native C and typed Window/IO source qualification in Window.check only'],
 old_charge_released=False,actual_resource_or_grant=False,independent_review=False),indent=2))
