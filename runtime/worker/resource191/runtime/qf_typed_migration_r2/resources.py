"""Actual original IO/CP/day/native/canonical producer for a forward v3 consumer.

The v3 projection is emitted only when actual all11/day allocation, retained
charge, canonical inventory and native Job facts are all known. No partial-v2 null, globalP, stale ticket or free space becomes zero.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import importlib
import json
from pathlib import Path
import time
import types
import sys
from qf_typed_engine_r1 import process_scope as jobs, binding
from qf_typed_engine_r1.source import need, read_source, checked_function, checked_class, checked_method
from . import current as typed_io

RESOURCE_SHA = 'a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c'
DAY_SHA = 'fa6b04a2cd8942a34e0cd860bd324a189165431cb645b98e01ec519000bc42b8'
CHECKPOINT_SHA='7b41abdef3b4a6681b06dcc5199a691e4654074fdd6963233f59fa3f86696000'
METADATA_SHA='224bb8b266cd4b703db3180c33f532b1a8a4720e2eb4f8c9def7c59c1a7bf616'
INVENTORY_SHA = 'fc973fea38572d6c65416b4617178524dc5358962f4f9aebb28ab9faa67f8719'

def project_v3(worker, io, native, usage, day_observation,
            canonical, owned, queues, *, at):
    """Pure validation after real acquisition; explicit v3 retained-growth field.

    This is not a settlement or new authority. Terminal Hub state does not
    release CP charges. All original coherence/boundary semantics are retained.
    """
    c = typed_io.original_io.c
    need(type(native) is dict and type(day_observation) is dict and type(canonical) is dict,
         'resource_original_sources')
    need(type(usage) is dict and usage.get('schema') == 'typed_actual_day_usage_upper_r2' and
         usage.get('scope_sha256') == io.scope_hash and type(usage.get('daily_net_growth_upper_bytes')) is int and
         usage['daily_net_growth_upper_bytes'] >= 0 and usage.get('old_charge_released') is False,
         'resource_native_day_measurement_UNKNOWN')
    need(0 <= (c.instant(at)-c.instant(usage['observed_at'])).total_seconds() <= 90,
         'resource_native_sample_stale')
    day = importlib.import_module('qf_d_day_charge')
    need(day_observation.get('pending_charge_unknown') is False and
         type(day_observation.get('owned_day_reserved_bytes')) is int and
         day_observation['owned_day_reserved_bytes']>=0 and
         day_observation.get('business_day') == usage['business_day'] == day.day(c.instant(at)),
         'resource_retained_day_charge_UNKNOWN')
    checkpoint = canonical.get('original_checkpoint_inventory') or {}
    need(type(checkpoint.get('checkpoint_growth_reservation_bytes')) is int and
         type(checkpoint.get('checkpoint_peak_reservation_bytes')) is int and
         checkpoint['checkpoint_growth_reservation_bytes']>=0 and checkpoint['checkpoint_peak_reservation_bytes']>=0 and
         checkpoint.get('unknown_task_ids') == [], 'resource_old_CP_charge_UNKNOWN')
    need(canonical.get('status') == 'CANONICAL_READBACK_ONLY' and
         canonical.get('node_id') == worker.node_id and canonical.get('generation') == worker._runtime_instance_id and
         canonical.get('runtime_source_sha256') == worker._runtime_source_hash and
         0 <= (c.instant(at)-c.instant(canonical['checked_at'])).total_seconds() <= 5,
         'resource_exact_canonical_snapshot_required')
    rows = canonical['canonical_rows']
    need(type(rows) is list and len(rows) <= 256, 'resource_canonical_bound')
    ids = []
    for row in rows:
        # This precisely preserves the original v1 issuer's outstanding set.
        # Stale/legacy statuses are not silently declared terminal here.
        if (row.get('canonical_terminal') is False and row.get('status') != 'pending' and
                row.get('task_type') == 'freqtrade_min_backtest'):
            ids.append(row['task_id'])
    need(len(ids) == len(set(ids)), 'resource_outstanding_duplicate')
    need(owned.get('status') == 'MATCH' and owned.get('worker_generation') == worker._runtime_instance_id and
         owned.get('worker_source_sha256') == worker._runtime_source_hash and
         type(owned.get('active_compute_slot_upper_bound')) is int and
         0 <= owned['active_compute_slot_upper_bound'] <= 1,
         'resource_actual_private_Job_UNKNOWN')
    # Owned-only registry is a source observation, not a foreign absence proof.
    # The original issuer currently needs a relevant-compute count. An unjoined
    # native actor family observation cannot be relabeled that count.
    need(owned.get('relevant_compute_inventory_complete') is True,
         'resource_relevant_native_actor_join_UNKNOWN')
    need(canonical.get('unknown_canonical_task_ids') == [] and
         all(type(canonical.get(k)) is int and canonical[k] >= 0 for k in
             ('canonical_unmatched_requested_growth_bytes','canonical_unmatched_requested_peak_bytes')),
         'resource_canonical_pending_bound_UNKNOWN')
    need(queues.get('queue_path_interval_complete') is True and
         all(type(queues.get(k)) is int and queues[k]>=0 for k in
             ('noncanonical_pending_growth_bytes','noncanonical_pending_peak_bytes')),
         'resource_current_durable_queue_bound_UNKNOWN')
    peak = checkpoint['checkpoint_peak_reservation_bytes'] + canonical['canonical_unmatched_requested_peak_bytes'] + queues['noncanonical_pending_peak_bytes']
    values = {k:native.get(k) for k in ('ram_total_bytes','ram_available_bytes','d_free_bytes')}
    values.update(d_project_net_growth_bytes=usage['daily_net_growth_upper_bytes'],
        active_compute_processes=owned['active_compute_slot_upper_bound'],temporary_peak_bytes=peak)
    need(all(type(value) is int and value >= 0 for value in values.values()) and values['ram_total_bytes'] > 0,
         'resource_six_integer_fields_required')
    need(values['ram_available_bytes'] >= (values['ram_total_bytes']+3)//4 and
         values['d_free_bytes'] >= max(20*1024**3,2*peak), 'resource_RAM25_D20GiB2peak')
    retained = (day_observation['owned_day_reserved_bytes'] + checkpoint['checkpoint_growth_reservation_bytes'] +
                canonical['canonical_unmatched_requested_growth_bytes'] + queues['noncanonical_pending_growth_bytes'])
    need(values['d_project_net_growth_bytes'] + retained <= 2_000_000_000,
         'resource_actual_day_plus_retained_charge_cap')
    return dict(schema_version='worker_deterministic_resources_v3', generation=worker._runtime_instance_id,
        observed_utc=at, business_day=day.day(c.instant(at)), source_identity=worker._runtime_source_hash,
        outstanding_task_ids=sorted(ids), d_retained_growth_reservation_bytes=retained, **values)

def project(worker,io,native,usage,day_observation,canonical,owned,queues,*,at):
    """Full current-realm v4; preserved CP/day/queue and historical evidence.

    The old v3 numerical checks still run. A historical Hub row can be excluded
    from future demand only by the exact dispatcher cut plus current native Job
    join. Local CP UNKNOWN or pending-day-charge UNKNOWN still prevents a full
    numerical projection. Numeric Hub reservations remain counted even when
    their status cannot currently be claimed or renewed.
    """
    from . import namespace
    if namespace.selected(io):
        return namespace.project(worker,io,native,usage,day_observation,canonical,owned,queues,at=at)
    import qf_current_eligible_common_r8 as common
    import qf_current_eligible_worker_r8 as worker_join
    import qf_current_eligible_p_r8 as dispatch
    from . import loaded
    for module in (sys.modules[__name__],common,worker_join,dispatch):loaded.module(module)
    need(dispatch.READER_SHA is not None and canonical.get('reader_source_sha256')==dispatch.READER_SHA,
         'resource_actual_current_dispatch_reader_binding_required')
    cut=canonical.get('current_dispatch_cut');inventory=common.inventory(cut)
    need(canonical.get('current_dispatch_cut_sha256')==common.digest(cut) and
         canonical.get('current_dispatch_inventory')==inventory and
         inventory['current_unproven_task_ids']==[], 'resource_same_current_cut_required')
    value=project_v3(worker,io,native,usage,day_observation,canonical,owned,queues,at=at)
    value['schema_version']='worker_deterministic_resources_v5'
    value['outstanding_task_ids']=inventory['current_delivered_task_ids']
    value['d_retained_growth_reservation_bytes']+=inventory['retained_numeric_Hub_output_reservation_bytes']
    need(value['d_project_net_growth_bytes']+value['d_retained_growth_reservation_bytes']<=2_000_000_000,
         'resource_current_day_plus_all_numeric_retained_Hub_cap')
    value['current_dispatch_cut']=dict(cut)
    value['current_dispatch_cut_sha256']=common.digest(cut)
    # Reader and actual dispatcher qualification are proven by the original
    # authenticated API read, not by a literal schema name in a heartbeat.
    value['current_dispatch_reader_source_sha256']=canonical['reader_source_sha256']
    return value

def original_reads(io, resources, day):
    cp=importlib.import_module('qf_d_storage.checkpoint')
    read_source(cp.__file__,CHECKPOINT_SHA)
    metadata=importlib.import_module('qf_d_terminal_metadata')
    read_source(metadata.__file__,METADATA_SHA)
    typed_io.qualified_checkpoint(io.worker,io)
    need(typed_io.live.MetadataCheckpoint is metadata.MetadataCheckpoint and metadata.Checkpoint is cp.Checkpoint and
         metadata.c is typed_io.original_io.c and metadata.decode is cp.decode and metadata.plain is cp.plain,
         'resource_original_metadata_CP_binding_required')
    for name in ('plain','decode'):checked_function(cp,CHECKPOINT_SHA,name)
    for name in ('read','load','recovery'):
        expected=checked_method(cp,CHECKPOINT_SHA,'Checkpoint',name)
        bound=getattr(io.checkpoint,name,None)
        need(type(bound) is types.MethodType and bound.__self__ is io.checkpoint and
             bound.__func__ is expected,'resource_original_CP_bound_method_changed')
    checked_function(resources,RESOURCE_SHA,'native_memory_and_D')
    checked_function(resources,RESOURCE_SHA,'checkpoint_inventory')
    checked_function(day,DAY_SHA,'recovery_observation')

def _acquire(worker,transport,*,metadata_task_id=None):
    """Actual read-only bundle for idle heartbeat or this original live claim.

    Current task custody uses original owner.guard; it does not invoke the
    idle-only observation guard while a claim is running. No caller supplies
    acquisition facts or an invented complete flag.
    """
    start=time.monotonic();stage='IO';io=getattr(worker,'_research_d_io',None)
    try:
        from . import loaded
        loaded.module(sys.modules[__name__])
        from qf_resource_observer_custody_r6 import current
        if not current(transport):raise ValueError('resource_transport_generation_changed')
        if transport.worker is not worker:raise ValueError('resource_transport_worker_changed')
        typed_io.sources()
        kind=typed_io.qualified_io(worker,io)
        if kind == 'TypedResearchDIO':
            from . import loaded,io as typed_module
            loaded.instance(io,typed_module,'TypedResearchDIO')
            io.validate_current()
        resources=importlib.import_module('qf_d_resource_producer')
        day=importlib.import_module('qf_d_day_charge')
        import qf_current_eligible_p_r8 as inventory
        import qf_current_eligible_worker_r8 as worker_join
        import qf_current_eligible_common_r8 as common
        from . import loaded
        for module in (inventory,worker_join,common):loaded.module(module)
        original_reads(io,resources,day)
        lock=worker._research_d_state_lock
        need(lock.acquire(blocking=False),'resource_state_lock_busy')
        try:
            saved=deepcopy(io._task)
            if metadata_task_id is not None:
                need(saved is None and type(metadata_task_id) is str and metadata_task_id,
                     'resource_metadata_original_task_required')
                if kind != 'TypedResearchDIO':
                    custody=io.owner.metadata_guard(metadata_task_id)
                else:
                    from . import metadata_custody
                    loaded.module(metadata_custody)
                    custody=metadata_custody.guard(io,metadata_task_id)
            else:
                custody=io.owner.observation_guard() if saved is None else io.owner.guard(saved)
            with custody:
                stage='CHECKPOINT';state,head=io.checkpoint.load();recovery=io.checkpoint.recovery()
                need(head is not None,'resource_actual_CP_head_required_not_empty')
                typed_io.lineage(worker,io,state,head)
                retained=set(state['reservations'])
                for operation in (state.get(day.FIELD) or {}).get('operations',{}).values():
                    retained.add(operation['boundary']['task_id'])
                need(len(retained)<=256,'resource_retained_inventory_bound')
                day_value=day.recovery_observation(io.checkpoint)
                from .day_usage import capture
                from . import namespace
                stage='NATIVE_DAY';usage=namespace.capture(worker,io) if namespace.selected(io) else capture(worker,io)
                from .owned_domain import capture as read_queues
                stage='DURABLE_QUEUES';queues=read_queues(worker,io,state)
                stage='JOB';read_source(jobs.__file__,binding.PROCESS_SHA)
                checked_class(jobs,binding.PROCESS_SHA,'ProcessScope')
                from .compute import observe
                owned=observe(worker)
                # Native RAM/free and canonical snapshot are acquired last,
                # keeping their actual age inside original 90s/5s contracts.
                stage='NATIVE';original_reads(io,resources,day);native=resources.native_memory_and_D()
                stage='CANONICAL';reply=transport.client.post(inventory.PATH,dict(node_id=worker.node_id,
                    worker_generation=worker._runtime_instance_id,runtime_source_hash=worker._runtime_source_hash,
                    retained_task_ids=sorted(retained)))
                at=datetime.now(timezone.utc).isoformat()
                checkpoint=resources.checkpoint_inventory(recovery)
                if kind == 'TypedResearchDIO':
                    from . import pending_checkpoint
                    loaded.module(pending_checkpoint)
                    checkpoint=pending_checkpoint.inventory(
                        io,state,recovery,usage,owned,metadata_task_id=metadata_task_id)
                canonical=worker_join.join(reply,worker,io,state,recovery,owned,checkpoint,day_value,at=at)
                need(io._task==saved and io.checkpoint.load()==(state,head) and io.checkpoint.recovery()==recovery,
                     'resource_CP_or_task_changed_during_acquisition')
                typed_io.sources();original_reads(io,resources,day)
                for module in (sys.modules[__name__],inventory,worker_join,common):loaded.module(module)
                if not current(transport):raise ValueError('resource_transport_generation_changed')
                need(0<=time.monotonic()-start<=85,'resource_whole_read_bound')
                return dict(schema='typed_original_resource_acquisition_r3',at=at,state=state,head=head,
                    native=native,usage=usage,day=day_value,canonical=canonical,owned=owned,queues=queues,
                    stage='COMPLETE',execution_eligible=False)
        finally:lock.release()
    except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
        from .diagnostics import predicate
        return {'schema':'typed_original_resource_acquisition_r3','stage':stage,
            'predicate':predicate(error),'exception_class':type(error).__name__,
            'first_failure_preserved':True,'status':'UNKNOWN','execution_eligible':False,
            'old_charge_released':False,'automatic_retry':False,'raw_error_exported':False}


def _produce(worker,transport):
    """Forward full-v3 heartbeat schema or explicit partial; never a grant."""
    original_io=getattr(worker,'_research_d_io',None)
    original_task=deepcopy(None if original_io is None else original_io._task)
    value=_acquire(worker,transport)
    try:
        need(value.get('stage')=='COMPLETE','resource_actual_acquisition_incomplete')
        io=worker._research_d_io
        if io is not original_io or io._task!=original_task:raise ValueError('resource_transport_task_changed')
        result=project(worker,io,value['native'],value['usage'],value['day'],
                       value['canonical'],value['owned'],value['queues'],at=value['at'])
        from qf_resource_observer_custody_r6 import current
        if not current(transport):raise ValueError('resource_transport_generation_changed')
        if transport.worker is not worker:raise ValueError('resource_transport_worker_changed')
        if worker._research_d_io is not io or io._task!=original_task:raise ValueError('resource_transport_generation_changed')
        return result
    except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
        from .diagnostics import predicate
        return {'schema_version':'worker_deterministic_resource_partial_v2','generation':worker._runtime_instance_id,
            'stage':value.get('stage') if value.get('stage')!='COMPLETE' else 'PROJECT',
            'predicate':value.get('predicate',predicate(error)),
            'exception_class':value.get('exception_class',type(error).__name__),
            'first_failure_preserved':True,'execution_eligible':False,
            'd_project_net_growth_bytes':None,'active_compute_processes':None,'temporary_peak_bytes':None,
            'old_charge_released':False,'external_pending_complete':False,'automatic_retry':False,
            'raw_error_exported':False}



TRANSPORT_CODES=frozenset(('CALLBACK_AFTER_RELEASE', 'CALLBACK_ACCOUNTING', 'RELEASE_NOT_DRAINED', 'CLIENT_CLASS', 'CLIENT_LOADED_METHOD', 'CLIENT_PUBLICATION_CHANGED', 'CLIENT_SHAPE', 'CLIENT_SOURCE', 'CLIENT_TRANSPORT_GLOBALS', 'GENERATION_UNAVAILABLE', 'INSTANCE_CUSTODY', 'READER_ACCOUNTING', 'RETIRING', 'SNAPSHOT_IDENTITY', 'STATE_IDENTITY', 'WORKER_CLASS', 'WORKER_PHYSICAL_SOURCE', 'WORKER_SOURCE_BOUND', 'WORKER_SOURCE_CHANGED'))

def _transport_predicate(error):
    if type(error) is ValueError and len(error.args)==1 and type(error.args[0]) is str:
        value=error.args[0]
        if value=='resource_transport_generation_changed':return 'TRANSPORT_GENERATION_CHANGED'
        if value=='resource_transport_task_changed':return 'TRANSPORT_TASK_CHANGED'
        if value=='resource_transport_worker_changed':return 'TRANSPORT_WORKER_CHANGED'
        if value.startswith('resource_observer_r6:') and value.split(':',1)[1] in TRANSPORT_CODES:return 'TRANSPORT_'+value.split(':',1)[1]
    return 'TRANSPORT_SOURCE_UNPROVEN'

def acquire(worker,transport=None,*,metadata_task_id=None):
    """Same v5 current-cut semantics; immutable transport through every read."""
    owned=None;stage='SOURCE_CUSTODY';value=None
    try:
        from qf_typed_resource_heartbeat_r1 import custody
        c=custody()
        if transport is None:owned=c.begin(worker);transport=owned
        if not c.current(transport):raise ValueError('resource_transport_generation_changed')
        if transport.worker is not worker:raise ValueError('resource_transport_worker_changed')
        value=_acquire(worker,transport,metadata_task_id=metadata_task_id)
    except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
        value=dict(schema='typed_original_resource_acquisition_r3',stage=stage,
            predicate=_transport_predicate(error),exception_class=type(error).__name__,
            first_failure_preserved=True,status='UNKNOWN',execution_eligible=False,
            old_charge_released=False,automatic_retry=False,raw_error_exported=False)
    finally:
        if owned is not None:
            try:c.close(owned)
            except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
                if value is None or value.get('stage')=='COMPLETE':
                    value=dict(schema='typed_original_resource_acquisition_r3',stage='SOURCE_CUSTODY_CLOSE',
                        predicate='RESOURCE_TRANSPORT_CLOSE_UNPROVEN',exception_class=type(error).__name__,
                        first_failure_preserved=True,status='UNKNOWN',execution_eligible=False,
                        old_charge_released=False,automatic_retry=False,raw_error_exported=False)
                else:value=dict(value,transport_close_unproven=True)
    return value


def produce(worker,transport=None):
    """One-argument original API preserved; bridge may lend its exact token."""
    owned=None;value=None
    try:
        from qf_typed_resource_heartbeat_r1 import custody
        c=custody()
        if transport is None:owned=c.begin(worker);transport=owned
        if not c.current(transport):raise ValueError('resource_transport_generation_changed')
        if transport.worker is not worker:raise ValueError('resource_transport_worker_changed')
        value=_produce(worker,transport)
    except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
        value=dict(schema_version='worker_deterministic_resource_partial_v2',generation=worker._runtime_instance_id,
            stage='SOURCE_CUSTODY',predicate=_transport_predicate(error),exception_class=type(error).__name__,
            first_failure_preserved=True,execution_eligible=False,d_project_net_growth_bytes=None,
            active_compute_processes=None,temporary_peak_bytes=None,old_charge_released=False,
            external_pending_complete=False,automatic_retry=False,raw_error_exported=False)
    finally:
        if owned is not None:
            try:c.close(owned)
            except (ValueError,OSError,KeyError,TypeError,ImportError,AttributeError) as error:
                if value is None or value.get('schema_version') in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5','worker_deterministic_resources_v6_finite_namespace'):
                    value=dict(schema_version='worker_deterministic_resource_partial_v2',generation=worker._runtime_instance_id,
                        stage='SOURCE_CUSTODY_CLOSE',predicate='RESOURCE_TRANSPORT_CLOSE_UNPROVEN',exception_class=type(error).__name__,
                        first_failure_preserved=True,execution_eligible=False,d_project_net_growth_bytes=None,
                        active_compute_processes=None,temporary_peak_bytes=None,old_charge_released=False,
                        external_pending_complete=False,automatic_retry=False,raw_error_exported=False)
                else:value=dict(value,transport_close_unproven=True)
    return value
