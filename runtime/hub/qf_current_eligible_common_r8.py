"""One finite dispatch cut for Worker and issuer, never a history refund.

The cut retains every potential current row and every requested local storage
ID. It uses a fixed projection, not the entire writer-specific task object;
therefore an issuer and API reader may differ in inert fields but must agree on
all dispatch, lease, request and retained-storage fields. A missing legacy row,
retirement control misfold, changed request or new task causes a refusal.
"""
from copy import deepcopy
import hashlib,json
from qf_typed_engine_r1.source import need

SCHEMA='same_current_dispatch_cut_r8_r2'
FIELDS=('task_id','task_type','status','target_node','claimed_by','claim_id',
    'worker_generation','lease_expires_at','params_sha256','D_input_sha256',
    'D_storage_request','deterministic_resource_reservation','canonical_terminal',
    'command_fields_complete','original_dispatch_eligibility',
    'historical_storage_obligation','current_requested_bounds_known','original_dispatch_selector')


def encoded(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode('ascii')


def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def cut(reply,retained):
    need(type(reply) is dict and reply.get('complete') is True and
         reply.get('missing_or_foreign_retained_task_ids')==[],
         'eligible_cut_complete_original_read_required')
    rows=reply.get('rows')
    need(type(rows) is list and len(rows)<=256 and type(retained) in (list,tuple,set) and
         len(retained)<=256 and len(set(retained))==len(retained),
         'eligible_cut_finite_domain_required')
    projected=[];seen=set()
    for row in rows:
        need(type(row) is dict and all(key in row for key in FIELDS) and
             type(row['task_id']) is str and row['task_id'] not in seen and
             row.get('local_started_or_UNKNOWN_released') is False,
             'eligible_cut_row_identity_or_retention_changed')
        seen.add(row['task_id'])
        projected.append({key:deepcopy(row[key]) for key in FIELDS})
    need(set(retained)<=seen,'eligible_cut_missing_retained_storage_ID')
    value=dict(schema=SCHEMA,node_id=reply['node_id'],generation=reply['worker_generation'],
        runtime_source_sha256=reply['runtime_source_hash'],API_source_sha256=reply['API_loaded_source_sha256'],
        dispatch_source_proof=deepcopy(reply['dispatch_source_proof']),
        retained_task_ids=sorted(retained),rows=sorted(projected,key=lambda row:row['task_id']))
    need(len(encoded(value))<=1048576,'eligible_cut_payload_bound_no_truncation')
    return value


def inventory(value):
    """Only presently claimable/renewable tasks occupy future execution slots.

    Original nonterminal inventory is separately retained and exported. An
    expired lease, unknown status or missing current command never clears P.
    No field here says an old physical or economic obligation was released.
    """
    need(type(value) is dict and value.get('schema')==SCHEMA and type(value.get('rows')) is list,
         'eligible_cut_schema_required')
    future=[];delivered=[];unknown=[];historical=[];original=[];reserved=0
    for row in value['rows']:
        task=row['task_id'];classification=row['original_dispatch_eligibility']
        if row['historical_storage_obligation']=='UNKNOWN_RETAINED':historical.append(task)
        if not row['canonical_terminal'] and row['status']!='pending' and row['task_type']=='freqtrade_min_backtest':
            original.append(task)
        reservation=row.get('deterministic_resource_reservation')
        if not row['canonical_terminal'] and type(reservation) is dict and 'output_bytes' in reservation:
            amount=reservation['output_bytes']
            need(type(amount) is int and amount>=0,'eligible_cut_original_Hub_reservation_UNKNOWN')
            reserved+=amount # stale numeric Hub commitments are not refunded
        if classification=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':continue
        if classification not in ('MAY_CLAIM','MAY_RENEW_OR_ALREADY_RUNNING') or \
                row['command_fields_complete'] is not True or row['current_requested_bounds_known'] is not True:
            unknown.append(task);continue
        future.append(task)
        if classification=='MAY_RENEW_OR_ALREADY_RUNNING':delivered.append(task)
    return dict(current_potential_task_ids=sorted(future),current_delivered_task_ids=sorted(delivered),
        current_unproven_task_ids=sorted(unknown),original_outstanding_task_ids=sorted(original),
        historical_unknown_storage_task_ids=sorted(historical),
        retained_numeric_Hub_output_reservation_bytes=reserved,
        historical_charge_released=False,storage_UNKNOWN_is_zero=False,refund=False)
