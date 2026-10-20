"""Original heartbeat/readonly diagnostic all11 native observer, no admission.

No checkpoint mutation, cleanup, grant, process launch permission or baseline0.
The existing bounded owned helper is read-only. Its real interval can span the
next Shanghai06:00 boundary; the original heartbeat thread handles alignment.
"""
from copy import deepcopy
from datetime import datetime,timezone,timedelta,time,date
import hashlib,os,time as monotonic_time
from pathlib import Path
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
import qf_d_project_allocation as project
import qf_d_resource_producer as resources
import qf_d_day_charge as day

MODE='original_all11_readonly_observer_v1'
SCHEMA='worker_all11_readonly_observation_v1'
CONFIG_KEY=MODE


def next_boundary(now):
    edge=datetime.combine(date.fromisoformat(day.day(now))+timedelta(days=1),time(6),
        timezone(timedelta(hours=8))).astimezone(timezone.utc)
    return edge


def heartbeat_delay(worker,ordinary_seconds):
    """Use the existing heartbeat loop; do not create a second scheduler."""
    if worker.config.get(CONFIG_KEY) is not True:return ordinary_seconds
    c.require(type(ordinary_seconds) in (int,float) and 0<ordinary_seconds<=3600,
        'project_observer_heartbeat_interval_unknown')
    now=datetime.now(timezone.utc)
    return min(ordinary_seconds,max(.05,(next_boundary(now)-now).total_seconds()-2))


def source_sha256():
    path=Path(__file__);plain(path);before=path.stat();tick=monotonic_time.monotonic()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    c.require(0<before.st_size<=65536,'project_observer_source_bound')
    with path.open('rb') as stream:
        c.require(key(os.fstat(stream.fileno()))==key(before),'project_observer_source_open_changed')
        raw=stream.read(65537)
        c.require(key(os.fstat(stream.fileno()))==key(before),'project_observer_source_read_changed')
    plain(path)
    c.require(key(path.stat())==key(before) and len(raw)==before.st_size and
        0<=monotonic_time.monotonic()-tick<=1,'project_observer_source_changed_or_stale')
    return hashlib.sha256(raw).hexdigest()


def boundary_candidate(sample):
    """A real interval lower bound; no installed daily ledger authority."""
    finished=c.instant(sample['coherent_interval_finished_at'])
    edge=next_boundary(finished-timedelta(microseconds=1))
    if edge>finished:edge-=timedelta(days=1)
    lower=sample.get('current_allocation_lower_bound_bytes');upper=sample.get('current_allocation_upper_bound_bytes')
    if not (sample.get('root_count')==11 and sample.get('USN_interval_complete') is True
        and sample.get('directory_DATA_streams_in_upper_bound') is True and
        type(lower) is int and type(upper) is int and 0<=lower<=upper and
        c.instant(sample['started_at'])<=c.instant(sample['coherent_interval_started_at'])<edge<finished<=
        c.instant(sample['observed_at']) and
        0<=(finished-c.instant(sample['coherent_interval_started_at'])).total_seconds()<=4):return None
    return {'business_day':day.day(edge),'boundary_utc':edge.isoformat(),
        'baseline_allocated_lower_bound_bytes':lower,'baseline_allocated_upper_bound_bytes':upper,
        'measured_baseline_bytes':None,'measurement':'coherent_interval_allocated_bounds',
        'daily_ledger_installed':False,'historical_usage':'UNKNOWN_NOT_RESET'}


def _read(worker,io):
    started=datetime.now(timezone.utc);generation=worker._runtime_instance_id;runtime=worker._runtime_source_hash
    c.require(io.worker is worker and io.owner.worker is worker and
        c.scope_identity(io.scope)==io.scope_hash and len(io.scope['persistent_roots'])==11,
        'project_observer_original_scope_required')
    io.owner._instance_owned()
    cp=io.checkpoint;state,head=cp.load();recovery=cp.recovery()
    inventory=resources.checkpoint_inventory(recovery);charge=day.recovery_observation(cp)
    pending_digest=c.digest(recovery['pending']) if recovery['pending'] is not None else None
    edge=next_boundary(datetime.now(timezone.utc))
    alignment=edge.isoformat() if 0<(edge-datetime.now(timezone.utc)).total_seconds()<=2 else None
    sample=project.bounded_native(io.scope,io.binding['temp_root'],boundary_utc=alignment)
    c.require(type(sample) is dict and sample.get('schema')==project.SCHEMA and sample.get('scope_sha256')==io.scope_hash
        and sample.get('root_count')==11 and sample.get('USN_interval_complete') is True,
        'project_observer_native_scope_unknown')
    source=source_sha256();latest=cp.recovery();latest_state,latest_head=cp.load()
    c.require((latest_state,latest_head)==(state,head) and
        (c.digest(latest['pending']) if latest['pending'] is not None else None)==pending_digest,
        'project_observer_checkpoint_changed')
    io.owner._instance_owned();now=datetime.now(timezone.utc)
    c.require(worker._runtime_instance_id==generation and worker._runtime_source_hash==runtime
        and now>=started and 0<=(now-c.instant(sample['started_at'])).total_seconds()<=5
        and c.instant(sample['started_at'])<=c.instant(sample['observed_at'])<=now,
        'project_observer_native_age_or_identity_unknown')
    # File-ID lists are retained inside the helper proof; heartbeat carries the
    # exact digest plus bounded aggregate/native interval facts, not a PID or
    # file inventory disguised as complete writer coverage.
    compact={k:deepcopy(v) for k,v in sample.items() if k not in ('protected_file_ids','controlled_directory_ids')}
    return {'schema':SCHEMA,'status':'SOURCE_NATIVE_INTERVAL_OBSERVATION',
        'node_id':worker.node_id,'generation':generation,'runtime_source_sha256':runtime,
        'observer_source_sha256':source,'scope_sha256':io.scope_hash,'assembled_at':now.isoformat(),
        'sample_sha256':c.digest(sample),'all11':compact,'boundary_candidate':boundary_candidate(sample),
        'original_checkpoint':inventory,'original_retained_charge':charge,
        'external_pending_complete':False,'external_pending_bytes':None,'external_input_index_complete':False,
        'all_external_writer_coverage':'UNKNOWN','native_compute_inventory':None,'RAM_budget_bytes':None,
        'measured_day_net_growth_bytes':None,'historical_usage':'UNKNOWN_NOT_RESET',
        'execution_eligible':False,'read_only':True,'checkpoint_written':False,
        'new_grant':False,'cleanup':False,'refund':False,'automatic_retry':False}


def observe_worker(worker):
    """Existing heartbeat thread, nonblocking original state-lock acquisition."""
    if getattr(worker,'_research_d_io',None) is None:
        from qf_d_project_readonly import cached_heartbeat
        return cached_heartbeat(worker)
    unknown={'schema':SCHEMA,'status':'UNKNOWN','generation':worker._runtime_instance_id,
        'runtime_source_sha256':worker._runtime_source_hash,'all11':None,'original_checkpoint':None,
        'external_pending_bytes':None,'boundary_candidate':None,'execution_eligible':False,
        'read_only':True,'checkpoint_written':False,'cleanup':False,'refund':False,'automatic_retry':False}
    lock=worker._research_d_state_lock
    if not lock.acquire(blocking=False):return dict(unknown,reason='ORIGINAL_STATE_LOCK_BUSY')
    try:
        io=getattr(worker,'_research_d_io',None)
        c.require(io is not None,'project_observer_original_D_unbound')
        return _read(worker,io)
    except (ValueError,OSError,KeyError,TypeError) as error:
        return dict(unknown,reason=type(error).__name__+':'+str(error))
    finally:lock.release()


def diagnostic_if_selected(io,task):
    params=task.get('params') or {}
    if 'D_project_observer' not in params:return None
    c.require(type(params['D_project_observer']) is str and params['D_project_observer']==MODE,
        'project_observer_selector_unknown')
    c.require(task.get('task_type')=='system_observability' and
        params.get('D_storage_readonly')=='worker_D_local_facts_r2' and io._task is None and io.active is None,
        'project_observer_original_readonly_permission')
    saved=deepcopy(task);io._task=saved
    try:
        with io._guard() as boundary:
            result=_read(io.worker,io)
            # A nested IO guard reuses its held boundary. The actual owner
            # must reread the original active task at this terminal boundary.
            with io.owner.guard(saved) as final:
                now=datetime.now(timezone.utc)
                c.require(final==boundary and 0<=(now-c.instant(result['all11']['started_at'])).total_seconds()<=5,
                    'project_observer_terminal_custody_or_age')
        return {'status':'success','summary':'readonly_all11_native_observation_not_D_qualification',
            'details':result,'evidence_count':0,'evidence_file':None}
    finally:io._task=None
