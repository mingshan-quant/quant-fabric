"""Finite positive-growth arithmetic over actual acquired original facts.

No wire object is an authority. This pure function supplies the source-owned
consumer decision; callers must enforce writer scope and original durable
reserve/STARTED before effects. It does not issue grants or clear old charges.
"""
from qf_typed_engine_r1.source import need
from . import contract, resources

CAP=2_000_000_000

def project(worker,io,task,request,acquired):
    c=resources.typed_io.original_io.c
    need(acquired.get('schema')=='typed_original_resource_acquisition_r3' and
         acquired.get('stage')=='COMPLETE','finite_actual_acquisition_required')
    need(request['task_id']==task['task_id'] and
         request['input_sha256']==resources.typed_io.original_io.input_identity(task) and
         request.get('bounds_basis')=='allocated_bytes_upper_bound', 'finite_original_request_identity')
    g=request.get('persistent_growth_bound_bytes');p=request.get('peak_bound_bytes')
    need(type(g) is int and type(p) is int and contract.RESERVATION_BYTES<=g<=p,
         'finite_source_numeric_positive_reservation')
    wire=resources.project(worker,io,acquired['native'],acquired['usage'],acquired['day'],
        acquired['canonical'],acquired['owned'],acquired['queues'],at=acquired['at'])
    need(wire['active_compute_processes']==0,'finite_single_compute_slot_occupied')
    state=acquired['state'];need(task['task_id'] not in state['reservations'], 'finite_old_task_no_reexecution')
    need(not any(row['request']['input_sha256']==request['input_sha256']
        for row in state['reservations'].values()),'finite_duplicate_input_no_reexecution')
    canon=acquired['canonical'];queues=acquired['queues'];day=acquired['day']
    retained=day['owned_day_reserved_bytes']
    # Requested bounds and permanent same-day positive charges are both
    # conservative occupancy. Exact CP/canonical overlap was joined upstream;
    # no old terminal/unknown amount is silently refunded here.
    total=wire['d_project_net_growth_bytes']+wire['d_retained_growth_reservation_bytes']+g
    peak=wire['temporary_peak_bytes']+p
    need(total<=CAP,'finite_day_reservation_cap')
    need(wire['d_free_bytes']>=max(20*1024**3,2*peak),'finite_peak_recovery_headroom')
    usage=acquired['usage']
    return dict(schema='typed_finite_positive_storage_decision_r2',task_id=task['task_id'],
        input_sha256=request['input_sha256'],scope_sha256=io.scope_hash,business_day=wire['business_day'],
        daily_projected_upper_bytes=total,retained_owned_day_charge_bytes=retained,
        request_growth_bound_bytes=g,request_peak_bound_bytes=p,
        measured_daily_net_upper_bytes=wire['d_project_net_growth_bytes'],
        acquired_at=acquired['at'],source_sample_sha256=usage['source_sample_sha256'],
        numeric_conditions_met=True,admission_allowed=False,execution_eligible=False,
        new_grant=False,old_charge_released=False,refund=False,automatic_retry=False,
        next_consumer_action='SOURCE_ENFORCED_WRITER_AND_ORIGINAL_RESERVE_STARTED_REQUIRED')
