"""Join current dispatch readback to actual owned/native actor and retained CP.

Pure join is used only by the source-owned acquisition path. Returned numeric
P covers future dispatch/live execution in the observed current realm, not old
physical stock, retired storage, arbitrary binaries or permanent global P=0.
"""
from copy import deepcopy
from datetime import datetime
import hashlib,json
from qf_typed_engine_r1.source import need
from qf_current_eligible_p_r8 import API_SHA,SCHEMA,COVERAGE,NONRUNNING,encoded,instant
import qf_current_eligible_common_r8 as common


def join(reply,worker,io,state,recovery,owned,checkpoint,day_value,*,at):
    need(type(reply) is dict and reply.get('schema_version')==SCHEMA and reply.get('coverage')==COVERAGE and
         reply.get('complete') is True and reply.get('missing_or_foreign_retained_task_ids')==[] and
         reply.get('API_loaded_source_sha256')==API_SHA and
         reply.get('node_id')==worker.node_id and reply.get('worker_generation')==worker._runtime_instance_id and
         reply.get('runtime_source_hash')==worker._runtime_source_hash and
         0<=(instant(at)-instant(reply.get('checked_at'))).total_seconds()<=5,
         'eligible_worker_original_complete_same_node_source_snapshot_required')
    need(all(reply.get(k) is False for k in ('historical_charge_released','full_external_pending_coverage',
         'canonical_write','new_grant','new_claim','refund','execution_eligible','retirement_is_storage_release')),
         'eligible_worker_no_history_release_or_authority')
    need(owned.get('status')=='MATCH' and owned.get('relevant_compute_inventory_complete') is True and
         owned.get('native_actor_scope')=='CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST' and
         owned.get('worker_generation')==worker._runtime_instance_id and
         owned.get('worker_source_sha256')==worker._runtime_source_hash and
         type(owned.get('jobs')) is list and
         type(owned.get('active_compute_slot_upper_bound')) is int and
         0<=owned['active_compute_slot_upper_bound']<=1 and
         0<=(instant(at)-instant(owned.get('observed_utc'))).total_seconds()<=10,
         'eligible_worker_actual_current_actor_Job_join_required')
    rows=reply.get('rows');need(type(rows) is list and len(rows)<=256 and len(encoded(reply))<=1048576,
                              'eligible_worker_row_bound_no_truncation')
    reservations=state['reservations'];need(state['scope_sha256']==io.scope_hash and len(io.scope['persistent_roots'])==11,
                                          'eligible_worker_same_all11_CP_scope_required')
    retained=set(reservations)
    for operation in (state.get('owned_positive_allocation_day_charge_v1') or {}).get('operations',{}).values():
        retained.add(operation['boundary']['task_id'])
    cut=common.cut(reply,sorted(retained));inventory=common.inventory(cut)
    need(reply.get('current_dispatch_cut')==cut and
         reply.get('current_dispatch_cut_sha256')==common.digest(cut),
         'eligible_worker_exact_common_cut_required')
    seen=set();matched=[];unmatched=[];unknown=[];history=[];excluded=[];growth=peak=0;outstanding=[]
    for row in rows:
        need(type(row) is dict and type(row.get('task_id')) is str and row['task_id'] not in seen and
             type(row.get('canonical_terminal')) is bool and row.get('local_started_or_UNKNOWN_released') is False,
             'eligible_worker_identity_or_release_changed')
        task=row['task_id'];seen.add(task)
        eligibility=row.get('original_dispatch_eligibility')
        if eligibility=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':
            need(row.get('original_dispatch_selector',{}).get('status') not in ('pending','claimed','running'),
                 'eligible_worker_dispatch_status_proof_changed')
            need(not any((job.get('binding') or {}).get('task_id')==task for job in owned['jobs']),
                 'eligible_worker_historical_task_still_has_current_Job')
        if not row['canonical_terminal'] and row.get('status')!='pending' and row.get('task_type')=='freqtrade_min_backtest':
            outstanding.append(task) # preserve the original v1 issuer identity set
        request=row.get('D_storage_request');request=request if type(request) is dict else {}
        g,p=request.get('persistent_growth_bound_bytes'),request.get('peak_bound_bytes')
        numeric=type(g) is int and type(p) is int and 0<=g<=p
        local=reservations.get(task);lr=(local or {}).get('request') or {}
        exact=(type(local) is dict and row.get('command_fields_complete') is True and numeric and
            lr.get('task_id')==task and lr.get('input_sha256')==row.get('D_input_sha256') and
            lr.get('persistent_growth_bound_bytes')==g and lr.get('peak_bound_bytes')==p and
            type(row.get('claim_id')) is str and bool(row['claim_id']) and
            local.get('claim_id')==row['claim_id'] and local.get('generation')==row.get('worker_generation') and
            row.get('claimed_by')==worker.node_id and local.get('status')!='TERMINAL')
        if exact:matched.append(task);continue
        unmatched.append(deepcopy(row))
        if row.get('historical_storage_obligation')=='UNKNOWN_RETAINED':history.append(task)
        if eligibility=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':
            # A current registered root/prepared Job under any excluded task
            # invalidates this exclusion even if Hub status changed already.
            excluded.append(task)
        elif eligibility in ('MAY_CLAIM','MAY_RENEW_OR_ALREADY_RUNNING') and numeric and row.get('command_fields_complete') is True:
            growth+=g;peak+=p
        else:unknown.append(task)
    need(retained<=seen,'eligible_worker_retained_storage_history_missing')
    for job in owned['jobs']:
        binding=job.get('binding')
        need(type(binding) is dict and binding.get('task_id') in seen and
             binding['task_id'] not in excluded,'eligible_worker_Job_not_in_current_cut')
    return dict(schema='typed_current_dispatch_native_join_r8',status='CANONICAL_READBACK_ONLY',
        node_id=worker.node_id,generation=worker._runtime_instance_id,runtime_source_sha256=worker._runtime_source_hash,
        scope_sha256=io.scope_hash,checked_at=reply['checked_at'],canonical_rows=deepcopy(rows),
        exact_local_overlap_task_ids=matched,unmatched_canonical_rows=unmatched,unknown_canonical_task_ids=unknown,
        historical_unknown_storage_task_ids=history,current_non_dispatchable_task_ids=excluded,
        current_dispatch_cut=cut,current_dispatch_cut_sha256=common.digest(cut),current_dispatch_inventory=inventory,
        canonical_unmatched_requested_growth_bytes=None if unknown else growth,
        canonical_unmatched_requested_peak_bytes=None if unknown else peak,
        original_checkpoint_inventory=deepcopy(checkpoint),retained_positive_charge=deepcopy(day_value),
        API_loaded_source_sha256=reply['API_loaded_source_sha256'],canonical_snapshot_sha256=reply['snapshot_sha256'],
        reader_source_sha256=reply.get('reader_source_sha256'),
        future_P_scope='CURRENT_ORIGINAL_DISPATCH_AND_LIVE_LEASE_WITH_ACTUAL_NATIVE_ACTOR_JOIN',
        historical_storage_obligation_coverage=False,global_writer_absence=False,
        full_external_pending_coverage=False,old_charge_released=False,refund=False,execution_eligible=False)
