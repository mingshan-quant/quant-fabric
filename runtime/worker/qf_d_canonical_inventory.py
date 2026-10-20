"""Original node.post canonical readback and exact local checkpoint overlap.

Canonical coverage is not filesystem writer coverage. Returned original bounds
remain requested bounds, never physical enforcement or a complete external0.
No grant, claim, checkpoint write, refund, task-body mutation or automatic retry.
"""
from copy import deepcopy
from datetime import datetime,timezone
import re,time
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
import qf_d_day_charge as day
import qf_d_resource_producer as resources
from qf_d_owned_file_producer import source_pin

SCHEMA='original_worker_canonical_D_inventory_join_v1'
API_SCHEMA='canonical_D_task_inventory_readback_v1'
PATH='/api/task/D-canonical-inventory'
MODES={'original_project_bounded_owned_writer_v1','original_project_business_boundary_v1'}


def need(ok,reason):c.require(ok,'D_canonical_inventory:'+reason)


def join(reply,worker,io,state,recovery,*,at):
    """Only overlap proven by original exact custody/input/bounds is excluded.

    Terminal Hub rows never release local STARTED/UNKNOWN/control charges.
    No index/pending dictionary accepted by original owner_inputs is emitted.
    """
    need(type(reply) is dict and reply.get('schema_version')==API_SCHEMA and
        reply.get('complete') is True and reply.get('node_id')==worker.node_id and
        reply.get('worker_generation')==worker._runtime_instance_id and
        reply.get('runtime_source_hash')==worker._runtime_source_hash and
        reply.get('coverage')=='all_potential_node_nonterminal_tasks_plus_requested_retained_records' and
        reply.get('missing_or_foreign_retained_task_ids')==[] and
        reply.get('canonical_write') is False and reply.get('new_grant') is False and
        reply.get('new_claim') is False and reply.get('refund') is False and
        reply.get('execution_eligible') is False and reply.get('full_external_pending_coverage') is False,
        'original_complete_node_snapshot_required')
    need(type(reply.get('API_loaded_source_sha256')) is str and
        re.fullmatch('[0-9a-f]{64}',reply['API_loaded_source_sha256']) and
        type(reply.get('snapshot_sha256')) is str and re.fullmatch('[0-9a-f]{64}',reply['snapshot_sha256']),
        'source_or_snapshot_identity_unknown')
    need(0<=(c.instant(at)-c.instant(reply['checked_at'])).total_seconds()<=5,'canonical_reply_stale_or_future')
    need(state['scope_sha256']==io.scope_hash and len(io.scope['persistent_roots'])==11,
        'original_eleven_scope_changed')
    rows=reply.get('rows');need(type(rows) is list and len(rows)<=256,'complete_row_bound')
    need(len(c.encoded(reply))<=1024*1024,'reply_byte_bound')
    reservations=state['reservations'];need(type(reservations) is dict,'original_reservations_unknown')
    occupied=resources.checkpoint_inventory(recovery);unknown=[];matched=[];external=[];seen=set();growth=peak=0
    for row in rows:
        need(type(row) is dict and type(row.get('task_id')) is str and
            row['task_id'] not in seen and 0<len(row['task_id'])<=256,'task_identity_or_duplicate')
        seen.add(row['task_id']);task_id=row['task_id'];request=row.get('D_storage_request')
        need(type(row.get('D_input_sha256')) is str and re.fullmatch('[0-9a-f]{64}',row['D_input_sha256']) and
            type(row.get('params_sha256')) is str and re.fullmatch('[0-9a-f]{64}',row['params_sha256']) and
            row.get('local_started_or_UNKNOWN_released') is False and type(row.get('canonical_terminal')) is bool,
            'input_identity_or_release_unknown')
        local=reservations.get(task_id);local_request=(local or {}).get('request') or {}
        g=(request or {}).get('persistent_growth_bound_bytes') if type(request) is dict else None
        p=(request or {}).get('peak_bound_bytes') if type(request) is dict else None
        known=type(g) is int and type(p) is int and 0<=g<=p
        exact=(type(local) is dict and known and local_request.get('task_id')==task_id and
            local_request.get('input_sha256')==row['D_input_sha256'] and
            local_request.get('persistent_growth_bound_bytes')==g and local_request.get('peak_bound_bytes')==p and
            type(row.get('claim_id')) is str and bool(row['claim_id']) and
            local.get('claim_id')==row['claim_id'] and
            local.get('generation')==row.get('worker_generation')==worker._runtime_instance_id and
            row.get('claimed_by')==worker.node_id and local.get('status')!='TERMINAL')
        if exact:
            matched.append(task_id) # Local charge remains included, even UNKNOWN.
        else:
            external.append(deepcopy(row))
            if row['canonical_terminal'] or not known:unknown.append(task_id)
            else:growth+=g;peak+=p
    # Requested retained history must be present even when canonical terminal.
    retained=set(reservations)
    for operation in (state.get(day.FIELD) or {}).get('operations',{}).values():
        retained.add(operation['boundary']['task_id'])
    need(retained<=seen,'retained_history_missing')
    return {'schema':SCHEMA,'status':'CANONICAL_READBACK_ONLY','node_id':worker.node_id,
        'generation':worker._runtime_instance_id,'runtime_source_sha256':worker._runtime_source_hash,
        'scope_sha256':io.scope_hash,'root_count':11,'canonical_reply_sha256':c.digest(reply),
        'API_loaded_source_sha256':reply['API_loaded_source_sha256'],'canonical_snapshot_sha256':reply['snapshot_sha256'],
        'checked_at':reply['checked_at'],'assembled_at':at,'canonical_rows':deepcopy(rows),
        'exact_local_overlap_task_ids':matched,'unmatched_canonical_rows':external,'unknown_canonical_task_ids':unknown,
        'canonical_unmatched_requested_growth_bytes':None if unknown else growth,
        'canonical_unmatched_requested_peak_bytes':None if unknown else peak,
        'original_checkpoint_inventory':occupied,'retained_positive_charge':day.recovery_observation(io.checkpoint),
        'requested_bounds_are_physical_enforcement':False,'all_filesystem_writer_coverage':'UNKNOWN',
        'external_pending':None,'external_index':None,'full_external_pending_coverage':False,
        'all11_native_coverage_supplied':False,'RAM_supplied':False,'execution_eligible':False,
        'canonical_write':False,'checkpoint_written':False,'refund':False,'automatic_retry':False}


def read(worker,io,task):
    """Actual original client, original claim/owner guards, terminal source/CP.

    Legacy routes return UNKNOWN without a request. Endpoint absence/error also
    stays UNKNOWN; it never delays the independent unadopted paged observer.
    """
    unknown={'schema':SCHEMA,'status':'UNKNOWN','external_pending':None,'external_index':None,
        'full_external_pending_coverage':False,'execution_eligible':False,'checkpoint_written':False,'refund':False}
    version=io.binding.get('positive_charge_version')
    if type(version) is not str or version not in MODES:return dict(unknown,reason='VERSION_NOT_SELECTED')
    saved=deepcopy(task);tick=time.monotonic();initial_clock=datetime.now(timezone.utc);source=source_pin(__file__)
    try:
        need(io.worker is worker and io._task==saved,'original_active_task_required')
        with io.owner.guard(saved) as original:
            state,head=io.checkpoint.load();need(head is not None,'original_head_absent_not_zero')
            recovery=io.checkpoint.recovery();retained=set(state['reservations'])
            for operation in (state.get(day.FIELD) or {}).get('operations',{}).values():
                retained.add(operation['boundary']['task_id'])
            need(len(retained)<=256,'retained_history_bound')
            body={'node_id':worker.node_id,'worker_generation':worker._runtime_instance_id,
                'runtime_source_hash':worker._runtime_source_hash,'retained_task_ids':sorted(retained)}
            reply=worker.client.post(PATH,body) # Existing node-bound authenticated transport; no new session.
            need(io.checkpoint.load()==(state,head) and io.checkpoint.recovery()==recovery,
                'original_checkpoint_changed_during_canonical_read')
            plain(io.checkpoint.path/'pending.json')
            need(not (io.checkpoint.path/'pending.json').exists(),'original_pending_UNKNOWN_occupied')
            joined_clock=datetime.now(timezone.utc)
            value=join(reply,worker,io,state,recovery,at=joined_clock.isoformat())
            need(source_pin(__file__)==source,'inventory_consumer_source_changed')
            need(io.checkpoint.load()==(state,head) and io.checkpoint.recovery()==recovery,
                'terminal_original_checkpoint_changed')
            plain(io.checkpoint.path/'pending.json')
            need(not (io.checkpoint.path/'pending.json').exists(),'terminal_original_pending_UNKNOWN')
            with io.owner.guard(saved) as terminal:
                final=datetime.now(timezone.utc)
                need(terminal==original and io._task==saved and final>=initial_clock and final>=joined_clock and
                    0<=time.monotonic()-tick<=10 and
                    0<=(final-c.instant(reply['checked_at'])).total_seconds()<=5,
                    'terminal_custody_or_clock_or_reply_changed')
            value['consumer_source_sha256']=source;return value
    except (ValueError,OSError,KeyError,TypeError,AttributeError,RuntimeError):
        return dict(unknown,reason='ORIGINAL_CANONICAL_OR_CHECKPOINT_OR_CUSTODY_UNKNOWN')
