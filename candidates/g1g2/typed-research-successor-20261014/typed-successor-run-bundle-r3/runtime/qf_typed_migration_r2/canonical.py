"""Versioned exact accepted-lifecycle v4 join; no legacy tag relabelling.

Consumes the original node-bound endpoint. Unknown commands/retirement controls
stay recorded; CP terminality, quarantine and Hub status never clear local
storage charges. This schema is accepted command evidence, not physical P proof.
"""
from copy import deepcopy
import importlib
import re
from qf_typed_engine_r1.source import need, checked_function

PATH='/api/task/D-canonical-inventory'
SCHEMA='canonical_D_lifecycle_task_inventory_readback_v4'
RESOURCE_SHA='a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c'
DAY_SHA='fa6b04a2cd8942a34e0cd860bd324a189165431cb645b98e01ec519000bc42b8'
COVERAGE='all_accepted_potential_node_nonterminal_tasks_plus_requested_retained_records'

def sha(value):return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None

def join(reply,worker,io,state,recovery,*,at):
    c=importlib.import_module('qf_d_storage.consumer')
    day=importlib.import_module('qf_d_day_charge')
    resources=importlib.import_module('qf_d_resource_producer')
    checked_function(resources,RESOURCE_SHA,'checkpoint_inventory')
    checked_function(day,DAY_SHA,'recovery_observation')
    need(type(reply) is dict and reply.get('schema_version')==SCHEMA and reply.get('complete') is True and
         reply.get('coverage')==COVERAGE and reply.get('accepted_projection_complete_eof') is True and
         reply.get('snapshot_representation')=='fixed_Hub_D_lifecycle_commitment_fields_v2',
         'canonical_v4_complete_accepted_projection_required')
    need(reply.get('node_id')==worker.node_id and reply.get('worker_generation')==worker._runtime_instance_id and
         reply.get('runtime_source_hash')==worker._runtime_source_hash and
         sha(reply.get('API_loaded_source_sha256')) and sha(reply.get('snapshot_sha256')) and
         sha(reply.get('task_evidence_sha256')) and
         0<=(c.instant(at)-c.instant(reply['checked_at'])).total_seconds()<=5,
         'canonical_v4_same_node_source_generation_fresh')
    need(all(reply.get(k) is False for k in ('canonical_write','new_grant','new_claim','refund',
         'execution_eligible','full_external_pending_coverage','retirement_is_storage_release',
         'skipped_terminal_records_are_storage_release','physical_storage_obligation_coverage',
         'historical_charge_released','quarantine_evidence_is_resource_authority')) and
         reply.get('missing_or_foreign_retained_task_ids')==[], 'canonical_v4_no_release_or_authority')
    need(state['scope_sha256']==io.scope_hash and len(io.scope['persistent_roots'])==11,
         'canonical_v4_original_eleven_scope')
    rows=reply.get('rows');need(type(rows) is list and len(rows)<=256 and len(c.encoded(reply))<=1024**2,
                              'canonical_v4_reply_rows_bytes_bound')
    reservations=state['reservations'];seen=set();matched=[];external=[];unknown=[];missing=[];growth=peak=0
    for row in rows:
        need(type(row) is dict and type(row.get('task_id')) is str and 0<len(row['task_id'])<=256 and
             row['task_id'] not in seen and type(row.get('canonical_terminal')) is bool and
             row.get('local_started_or_UNKNOWN_released') is False and
             type(row.get('command_fields_complete')) is bool, 'canonical_v4_row_identity_or_release')
        task=row['task_id'];seen.add(task);complete=row['command_fields_complete']
        if not complete:
            need(row.get('D_input_sha256') is None and row.get('params_sha256') is None and
                 row.get('D_storage_request') is None and row.get('storage_obligation')=='UNKNOWN_RETAINED',
                 'canonical_v4_legacy_component_not_command')
            missing.append(task)
        else:
            need(sha(row.get('D_input_sha256')) and sha(row.get('params_sha256')) and
                 type(row.get('task_type')) is str, 'canonical_v4_command_identity')
        request=row.get('D_storage_request');request=request if type(request) is dict else {}
        g=request.get('persistent_growth_bound_bytes');p=request.get('peak_bound_bytes')
        known=type(g) is int and type(p) is int and 0<=g<=p
        local=reservations.get(task);lr=(local or {}).get('request') or {}
        exact=complete and type(local) is dict and known and lr.get('task_id')==task
        # The following conjunction binds bounds, intent and actual claim.
        exact=(exact and lr.get('input_sha256')==row['D_input_sha256'] and
            lr.get('persistent_growth_bound_bytes')==g and lr.get('peak_bound_bytes')==p and
            type(row.get('claim_id')) is str and bool(row['claim_id']) and
            local.get('claim_id')==row['claim_id'] and
            local.get('generation')==row.get('worker_generation')==worker._runtime_instance_id and
            row.get('claimed_by')==worker.node_id and local.get('status')!='TERMINAL')
        if exact:matched.append(task)
        else:
            external.append(deepcopy(row))
            if row['canonical_terminal'] or not known:unknown.append(task)
            else:growth+=g;peak+=p
    retained=set(reservations)
    for operation in (state.get(day.FIELD) or {}).get('operations',{}).values():
        retained.add(operation['boundary']['task_id'])
    need(retained<=seen,'canonical_v4_retained_history_missing')
    need(type(reply.get('quarantined_artifact_count')) is int and reply['quarantined_artifact_count']>=0,
         'canonical_v4_quarantine_evidence_type')
    return dict(schema='typed_canonical_accepted_lifecycle_join_r2',status='CANONICAL_READBACK_ONLY',
        node_id=worker.node_id,generation=worker._runtime_instance_id,runtime_source_sha256=worker._runtime_source_hash,
        scope_sha256=io.scope_hash,root_count=11,checked_at=reply['checked_at'],assembled_at=at,
        canonical_rows=deepcopy(rows),exact_local_overlap_task_ids=matched,unmatched_canonical_rows=external,
        unknown_canonical_task_ids=unknown,missing_command_task_ids=missing,
        canonical_unmatched_requested_growth_bytes=None if unknown else growth,
        canonical_unmatched_requested_peak_bytes=None if unknown else peak,
        original_checkpoint_inventory=resources.checkpoint_inventory(recovery),
        retained_positive_charge=day.recovery_observation(io.checkpoint),
        API_loaded_source_sha256=reply['API_loaded_source_sha256'],canonical_snapshot_sha256=reply['snapshot_sha256'],
        task_evidence_sha256=reply['task_evidence_sha256'],quarantined_artifact_count=reply['quarantined_artifact_count'],
        physical_storage_obligation_coverage=False,accepted_task_component_complete=True,
        full_external_pending_coverage=False,old_charge_released=False,execution_eligible=False)
