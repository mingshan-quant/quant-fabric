"""Forward typed CP holds: measured owned progress, never old-charge release.

Original recovery is preserved byte-for-byte. A current typed STARTED hold may
be numerically consumed only inside its existing execution/metadata custody,
with current physical all11 and current owned/native actor evidence. A forward
terminal remains occupied in the original inventory; its G/P is not refunded.
Unknown legacy/pending intents and unverified terminal writes remain UNKNOWN.
"""
from copy import deepcopy
import importlib,sys
from qf_typed_engine_r1.source import need,checked_function
from . import current,finite_execution,loaded

SCHEMA='typed_terminal_held_checkpoint_r7'
STATUS='TYPED_TERMINAL_HELD_R7'

def read_value(cp,ref):
    c=current.original_io.c
    need(type(ref) is dict and type(ref.get('path')) is str and type(ref.get('sha256')) is str,
         'typed_pending_immutable_reference_required')
    module=importlib.import_module('qf_d_storage.checkpoint')
    value=module.decode(cp.read(ref['path']))
    need(c.digest(value)==ref['sha256'],'typed_pending_immutable_identity_changed')
    return value

def plan(io,task,record):
    from .metadata_window import SCHEMA as META,MAX_EFFECTS,MAX_RECORD,RESERVATION
    c=current.original_io.c
    request=record.get('request')
    need(type(request) is dict and request.get('task_id')==task and
         type(request.get('persistent_growth_bound_bytes')) is int and
         type(request.get('peak_bound_bytes')) is int and
         RESERVATION<request['persistent_growth_bound_bytes']<=128*1024**2 and
         request['persistent_growth_bound_bytes']<=request['peak_bound_bytes'],
         'typed_pending_original_numeric_request_required')
    decision=read_value(io.checkpoint,record.get('decision'))
    need(decision.get('typed_metadata_effects')==dict(schema=META,max_effects=MAX_EFFECTS,
         max_record_bytes=MAX_RECORD,reservation_bytes=RESERVATION) and
         decision.get('schema')==('r19_finite_namespace_storage_decision_v1' if __import__('qf_typed_migration_r2.namespace',fromlist=['selected']).selected(io) else 'typed_finite_positive_storage_decision_r2') and
         decision.get('scope_sha256')==io.scope_hash and
         decision.get('request_growth_bound_bytes')==request['persistent_growth_bound_bytes'] and
         decision.get('request_peak_bound_bytes')==request['peak_bound_bytes'] and
         decision.get('admission_allowed') is True and decision.get('task_id')==task and
         decision.get('input_sha256')==request.get('input_sha256'),
         'typed_pending_owned_forward_decision_required')
    sample=read_value(io.checkpoint,dict(path='sample-'+decision['original_sample_sha256']+'.json',
                                       sha256=decision['original_sample_sha256']))
    need(sample.get('schema')==('r19_finite_namespace_pre_effect_sample_v1' if __import__('qf_typed_migration_r2.namespace',fromlist=['selected']).selected(io) else 'typed_finite_project_pre_effect_sample_v3') and
         sample.get('scope_sha256')==io.scope_hash,'typed_pending_original_forward_sample_required')
    return sample['day_usage'],request

def physical(io,task,record,usage):
    before,request=plan(io,task,record)
    return finite_execution.post_effect(before,usage,io.scope_hash,before['business_day'],
                                        request['persistent_growth_bound_bytes'])

def terminal_identity(io,task,record):
    need(record.get('status')==STATUS,'typed_pending_forward_terminal_status_required')
    marker=read_value(io.checkpoint,record.get('typed_terminal'))
    ack=io.checkpoint.ack(record)
    custody=read_value(io.checkpoint,record.get('settlement_custody'))
    c=current.original_io.c
    need(marker==dict(schema=SCHEMA,scope_sha256=io.scope_hash,task_id=task,
        claim_id=record['claim_id'],generation=record['generation'],request_sha256=c.digest(record['request']),
        decision=record['decision'],ack=record['ack'],settlement_custody=record['settlement_custody'],
        original_numeric_reservation_retained=True,new_execution_permission=False,refund=False) and
        ack.get('task_id')==task and custody.get('ack')==record['ack'] and
        custody.get('request_sha256')==c.digest(record['request']) and
        custody.get('metadata_only') is True and custody.get('new_execution_permission') is False,
        'typed_pending_terminal_lineage_or_custody_changed')
    return c.digest(record)

def terminal_observed(io,task,record,usage):
    """Read-only recovery before any next effect; overshoot never becomes PASS.

    A successful current-process final observation is retained in memory under
    the exact immutable record, node/generation/source and scope. After restart,
    an uncached record requires another actual physical observation. If later
    project growth makes that conservative interval unprovable, retain UNKNOWN
    for original reconciliation; do not subtract other writes or refund it.
    """
    fingerprint=terminal_identity(io,task,record)
    identity=(io.worker.node_id,io.worker._runtime_instance_id,io.worker._runtime_source_hash,io.scope_hash)
    cached=getattr(io,'_typed_terminal_observations',{}).get(task)
    if cached is not None:
        need(cached['record_sha256']==fingerprint and cached['identity']==identity and
             cached['interval']['old_charge_released'] is False and
             cached['interval_sha256']==current.original_io.c.digest(cached['interval']),
             'typed_pending_terminal_observation_identity_changed')
        return deepcopy(cached['interval'])
    interval=physical(io,task,record,usage)
    cache=getattr(io,'_typed_terminal_observations',None)
    if cache is None:io._typed_terminal_observations={};cache=io._typed_terminal_observations
    cache[task]=dict(record_sha256=fingerprint,identity=identity,interval=deepcopy(interval),
                     interval_sha256=current.original_io.c.digest(interval))
    return interval

def inventory(io,state,recovery,usage,owned,*,metadata_task_id=None):
    """Bounded actual original CP readback; no changed checkpoint/recovery object."""
    loaded.module(sys.modules[__name__])
    module=importlib.import_module('qf_d_resource_producer')
    from .resources import RESOURCE_SHA
    checked_function(module,RESOURCE_SHA,'checkpoint_inventory')
    original=module.checkpoint_inventory(recovery)
    need(type(state) is dict and state['scope_sha256']==io.scope_hash and
         type(recovery) is dict and type(recovery.get('reservations')) is dict,
         'typed_pending_original_recovery_required')
    selected=deepcopy(recovery);qualified=[];failures={}
    if recovery.get('pending') is not None:return dict(original,typed_qualified_task_ids=[],
        typed_failures={},old_charge_released=False,source_protocol=SCHEMA)
    need(getattr(io,'_typed_first_failure',None) is None,'typed_pending_prior_failure_no_automatic_recovery')
    rows=selected['reservations']
    need(len(rows)<=256,'typed_pending_original_inventory_bound')
    for task,record in rows.items():
        if record.get('status') not in ('STARTED',STATUS):continue
        if not (state.get('reservations') or {}).get(task)=={k:v for k,v in record.items() if k!='recovery_class'}:
            continue
        try:
            if record.get('status')==STATUS:
                terminal_observed(io,task,record,usage)
            else:
                current_task=io._task
                need(metadata_task_id==task or (type(current_task) is dict and current_task.get('task_id')==task),
                     'typed_pending_started_requires_same_active_effect_custody')
                need(owned.get('relevant_compute_inventory_complete') is True and
                     owned.get('worker_generation')==io.worker._runtime_instance_id and
                     owned.get('worker_source_sha256')==io.worker._runtime_source_hash and
                     type(owned.get('active_compute_slot_upper_bound')) is int and
                     0<=owned['active_compute_slot_upper_bound']<=1,
                     'typed_pending_current_native_actor_Job_required')
                if metadata_task_id is not None:
                    need(io._task is None and io.active is None and owned['active_compute_slot_upper_bound']==0,
                         'typed_pending_metadata_requires_no_active_child')
                    from . import metadata_custody
                    loaded.module(metadata_custody)
                    with metadata_custody.guard(io,task) as boundary:
                        need(boundary['metadata_only'] is True and boundary['new_execution_permission'] is False and
                             boundary['live_lease_issued'] is False,'typed_pending_metadata_custody_changed')
                else:
                    with io.owner.guard(current_task) as boundary:
                        need(boundary['task_id']==task and boundary['claim_id']==record['claim_id'] and
                             boundary['generation']==record['generation'],
                             'typed_pending_execution_claim_changed')
                physical(io,task,record,usage)
            # This private copy still occupies the full original numerical hold.
            # It changes neither original status nor original UNKNOWN evidence.
            record.pop('recovery_class',None);record['status']='TYPED_BOUNDED_HELD_R7'
            qualified.append(task)
        except (ValueError,KeyError,TypeError,OSError,AttributeError) as error:
            record['recovery_class']='UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND'
            failures[task]=type(error).__name__
    result=module.checkpoint_inventory(selected)
    return dict(result,typed_qualified_task_ids=sorted(qualified),typed_failures=failures,
        original_unknown_task_ids=original['unknown_task_ids'],old_charge_released=False,
        source_protocol=SCHEMA)
