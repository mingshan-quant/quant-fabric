"""Actual original recovery/inventory+new typed hold join on scratch.

Scope owner and actual physical/native inputs are explicit synthetic boundaries;
original CP methods and forward pure numerical interval validation run as-is.
No source-review result is an actual Windows allocation or claim qualification.
"""
import contextlib,copy,io,json,runpy,tempfile,types
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).absolute().parent
with contextlib.redirect_stdout(io.StringIO()) as out:e=runpy.run_path(str(HERE/'cp_writer_binding.py'))
from qf_typed_migration_r2 import pending_checkpoint as p,metadata_window as m
from qf_typed_migration_r2 import metadata_custody as custody_seam
# Explicit synthetic owner seam inherited by this test; actual source guard
# is independently replayed in verification/metadata_custody.py.
custody_seam.guard=lambda actual,task:actual.owner.metadata_guard(task)
real_module_qualifier=m.loaded.module
m.loaded.module=lambda actual:True if actual is custody_seam else real_module_qualifier(actual)
meta=e['meta'];c=e['consumer'];resource=e['resource'];cases=[]
e['cp'].uuid=__import__('uuid')
def passed(name):cases.append(dict(name=name,status='PASS'))
def reject(name,call):
 try:call()
 except (ValueError,KeyError,TypeError,AttributeError):passed(name)
 else:raise AssertionError(name+'_accepted')
@contextlib.contextmanager
def boundary(task):
 yield dict(task_id=task,claim_id='CLAIM',generation='GEN',source='EXPLICIT_SYNTHETIC_OWNER',
    scope_sha256=scope_sha,metadata_only=True,new_execution_permission=False,live_lease_issued=False)
with tempfile.TemporaryDirectory(prefix='typed-pending-original-') as directory:
 cp=meta.MetadataCheckpoint(Path(directory),e['scope'],lambda:boundary('TASK'));scope_sha=cp.scope_hash
 now='2026-10-14T08:00:00+00:00'
 before=dict(scope_sha256=scope_sha,business_day='2026-10-14',volume_id='SYNTHETIC_VOLUME',
  current_stock_lower_bytes=1000,current_stock_upper_bytes=1200,daily_net_growth_upper_bytes=200,
  observed_at=now,source_sample_sha256='a'*64)
 sample=dict(schema='typed_finite_project_pre_effect_sample_v3',scope_sha256=scope_sha,day_usage=before)
 sref=cp.immutable('sample',sample)
 request=dict(task_id='TASK',input_sha256='c'*64,persistent_growth_bound_bytes=107118592,peak_bound_bytes=134217728)
 decision=dict(schema='typed_finite_positive_storage_decision_r2',scope_sha256=scope_sha,
  request_growth_bound_bytes=request['persistent_growth_bound_bytes'],request_peak_bound_bytes=request['peak_bound_bytes'],
  admission_allowed=True,task_id='TASK',input_sha256=request['input_sha256'],
  original_sample_sha256=sref['sha256'],typed_metadata_effects=dict(schema=m.SCHEMA,max_effects=m.MAX_EFFECTS,
  max_record_bytes=m.MAX_RECORD,reservation_bytes=m.RESERVATION))
 dref=cp.immutable('decision',decision)
 state,head=cp.load();state['reservations']['TASK']=dict(request=request,decision=dref,status='STARTED',
  claim_id='CLAIM',generation='GEN',ack=None,settlement_custody=None)
 with boundary('TASK') as b:cp.commit(state,head,b,'SYNTHETIC_START')
 worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='d'*64)
 target=types.SimpleNamespace(worker=worker,checkpoint=cp,scope_hash=scope_sha,
  _task=None,active=None,_typed_first_failure=None,owner=types.SimpleNamespace(metadata_guard=boundary))
 owned=dict(relevant_compute_inventory_complete=True,worker_generation='GEN',worker_source_sha256='d'*64,
            active_compute_slot_upper_bound=0)
 state,head=cp.load();recovery=cp.recovery();saved=copy.deepcopy(recovery)
 original=resource.checkpoint_inventory(recovery)
 assert original['unknown_task_ids']==['TASK'] and original['checkpoint_growth_reservation_bytes'] is None
 passed('original_STARTED_recovery_unknown_null_G_P_CE_reproduced')
 value=p.inventory(target,state,recovery,before,owned,metadata_task_id='TASK')
 assert value['unknown_task_ids']==[] and value['checkpoint_growth_reservation_bytes']==107118592 and value['occupied_task_ids']==['TASK']
 assert recovery==saved and cp.load()==(state,head)
 passed('source_forward_same_metadata_custody_retains_full_G_P_without_CP_mutation')
 value=p.inventory(target,state,recovery,before,owned)
 assert value['unknown_task_ids']==['TASK'];passed('idle_unfinished_without_same_effect_custody_remains_UNKNOWN')
 bad=copy.deepcopy(before);bad['current_stock_upper_bytes']=1000+107118593
 assert p.inventory(target,state,recovery,bad,owned,metadata_task_id='TASK')['unknown_task_ids']==['TASK']
 passed('actual_interval_overshoot_not_reclassified_numeric')
 bad_owned=dict(owned,active_compute_slot_upper_bound=1)
 assert p.inventory(target,state,recovery,before,bad_owned,metadata_task_id='TASK')['unknown_task_ids']==['TASK']
 passed('active_child_cannot_become_metadata_idle')
 legacy=copy.deepcopy(state);legacy['reservations']['OLD']=dict(status='STARTED',request=dict(task_id='OLD',
  persistent_growth_bound_bytes=100,peak_bound_bytes=200),claim_id='OLD',generation='OLD')
 rr=copy.deepcopy(recovery);rr['reservations']['OLD']=dict(legacy['reservations']['OLD'],recovery_class='UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND')
 value=p.inventory(target,legacy,rr,before,owned,metadata_task_id='TASK')
 assert value['unknown_task_ids']==['OLD'] and value['checkpoint_growth_reservation_bytes'] is None
 passed('legacy_started_UNKNOWN_still_blocks_not_zero_or_refunded')
 pending=copy.deepcopy(recovery);pending['pending']={'synthetic':True}
 assert p.inventory(target,state,pending,before,owned,metadata_task_id='TASK')['unknown_task_ids']==['TASK']
 passed('original_pending_intent_retained_no_typed_recovery_replay')
 receipt=dict(original_hub_ack_verified=True,source='original_lifecycle.post_result',task_id='TASK',claim_id='CLAIM',
  worker_generation='GEN',input_sha256='c'*64,result_sha256='e'*64,result_status='success',finished_at=now)
 cp.save_original_success_ack('TASK',receipt,boundary)
 state,head=cp.load();r=state['reservations']['TASK']
 marker=dict(schema=p.SCHEMA,scope_sha256=scope_sha,task_id='TASK',claim_id='CLAIM',generation='GEN',
  request_sha256=c.digest(r['request']),decision=r['decision'],ack=r['ack'],settlement_custody=r['settlement_custody'],
  original_numeric_reservation_retained=True,new_execution_permission=False,refund=False)
 r['typed_terminal']=cp.immutable('typed-terminal-held',marker);r['status']=p.STATUS
 with boundary('TASK') as b:cp.commit(state,head,b,'SYNTHETIC_TERMINAL_HELD')
 state,head=cp.load();recovery=cp.recovery()
 assert resource.checkpoint_inventory(recovery)['checkpoint_growth_reservation_bytes']==107118592
 passed('original_inventory_forward_terminal_still_occupied_positive_not_skip')
 value=p.inventory(target,state,recovery,before,owned)
 assert value['unknown_task_ids']==[] and value['checkpoint_growth_reservation_bytes']==107118592
 passed('fresh_physical_terminal_recovery_without_new_CP_effect_or_refund')
 prior=copy.deepcopy(target._typed_terminal_observations)
 bad=copy.deepcopy(state['reservations']['TASK']);bad['claim_id']='OTHER'
 reject('terminal_lineage_changed_after_observation_refuses',lambda:p.terminal_observed(target,'TASK',bad,before))
 assert target._typed_terminal_observations==prior
 target._typed_terminal_observations={}
 bad=copy.deepcopy(before);bad['daily_net_growth_upper_bytes']=2000000001
 assert p.inventory(target,state,recovery,bad,owned)['unknown_task_ids']==['TASK']
 passed('uncached_terminal_actual_day_overshoot_requires_original_reconciliation')
 # The real resource arithmetic consumes the forward original inventory,
 # keeping net usage separate from positive held reservations.
 from qf_typed_migration_r2 import resources
 from datetime import timedelta
 e['day'].c=c;e['day'].timedelta=timedelta
 checked_at='2026-10-14T08:00:00+00:00'
 measured=copy.deepcopy(before);measured['schema']='typed_actual_day_usage_upper_r2'
 measured['observed_at']=checked_at;measured['old_charge_released']=False
 target._typed_terminal_observations={}
 target._typed_first_failure=None
 proof=p.inventory(target,state,recovery,measured,owned)
 canonical=dict(status='CANONICAL_READBACK_ONLY',node_id='NODE',generation='GEN',runtime_source_sha256='d'*64,
  checked_at=checked_at,canonical_rows=[],unknown_canonical_task_ids=[],
  canonical_unmatched_requested_growth_bytes=0,canonical_unmatched_requested_peak_bytes=0,
  original_checkpoint_inventory=proof)
 numeric=resources.project(worker,target,dict(ram_total_bytes=8*1024**3,ram_available_bytes=4*1024**3,
  d_free_bytes=30*1024**3),measured,dict(pending_charge_unknown=False,owned_day_reserved_bytes=100,
  business_day='2026-10-14'),canonical,dict(owned,status='MATCH'),
  dict(queue_path_interval_complete=True,noncanonical_pending_growth_bytes=30,noncanonical_pending_peak_bytes=60),
  at=checked_at)
 assert numeric['d_project_net_growth_bytes']==200 and numeric['d_retained_growth_reservation_bytes']==107118722
 passed('actual_resource_project_consumes_positive_held_CP_reserve_without_net_conflation')
 target._typed_first_failure={'actual_failed':True}
 reject('prior_failure_never_native_or_metadata_auto_retry',lambda:p.inventory(target,state,recovery,before,owned))
print(json.dumps(dict(schema='typed_pending_original_CP_forward_author_r7',tests=len(cases),cases=cases,
 original_CP_recovery_and_inventory_CodeTypes=True,old_recovery_unchanged=True,scratch_only=True,
 native=False,Provider=False,API=False,production=False,actual_resource_or_grant=False,
 seams=['source owner boundary synthetic','all11 physical and owned native Job evidence explicit inputs'],independent_review=False),indent=2))
