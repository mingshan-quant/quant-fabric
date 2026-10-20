"""Native resource facts for the original authenticated Worker heartbeat.

No day baseline, external-writer inventory or engine count is inferred. Unknown
facts are explicit nulls. This partial schema cannot authorize R1 execution.
"""
from datetime import datetime, timezone, timedelta
import ctypes
import hashlib
import os
import stat
import time
from pathlib import Path
from copy import deepcopy


def require(ok, reason):
    if not ok:
        raise ValueError('D_resource:' + reason)


def native_memory_and_D():
    require(os.name == 'nt', 'Windows_native_required')
    from ctypes import wintypes as w
    class Memory(ctypes.Structure):
        _fields_ = [('length', w.DWORD), ('load', w.DWORD)] + [
            (name, ctypes.c_uint64) for name in ('total', 'available', 'page_total',
            'page_available', 'virtual_total', 'virtual_available', 'extended')]
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    k.GlobalMemoryStatusEx.restype = w.BOOL
    m = Memory(); m.length = ctypes.sizeof(m)
    require(k.GlobalMemoryStatusEx(ctypes.byref(m)), 'native_RAM_query')
    k.GetDiskFreeSpaceExW.argtypes = [w.LPCWSTR, *([ctypes.POINTER(ctypes.c_uint64)] * 3)]
    k.GetDiskFreeSpaceExW.restype = w.BOOL
    available, total, free = (ctypes.c_uint64() for _ in range(3))
    require(k.GetDiskFreeSpaceExW('D:\\', ctypes.byref(available), ctypes.byref(total),
            ctypes.byref(free)), 'native_D_query')
    require(0 <= m.available <= m.total and m.total > 0
            and 0 <= available.value <= free.value <= total.value and total.value > 0,
            'native_resource_inconsistent')
    # Caller-available bytes conservatively respect Windows quota restrictions.
    return {'ram_total_bytes': int(m.total), 'ram_available_bytes': int(m.available),
            'd_free_bytes': int(available.value), 'd_volume_free_bytes': int(free.value),
            'd_capacity_bytes': int(total.value), 'drive': 'D:',
            'source': 'GlobalMemoryStatusEx+GetDiskFreeSpaceExW(D:\\)'}


def checkpoint_inventory(recovery):
    require(type(recovery) is dict and type(recovery.get('reservations')) is dict,
            'original_checkpoint_recovery_required')
    rows = recovery['reservations']; require(len(rows) <= 256, 'checkpoint_inventory_bound')
    occupied, unknown, growth, peak = [], [], 0, 0
    for task, record in sorted(rows.items()):
        require(type(task) is str and type(record) is dict, 'checkpoint_record_shape')
        if record.get('status') == 'TERMINAL':
            continue
        occupied.append(task)
        request = record.get('request') or {}
        g, p = request.get('persistent_growth_bound_bytes'), request.get('peak_bound_bytes')
        if type(g) is not int or type(p) is not int or not 0 <= g <= p:
            unknown.append(task)
        else:
            growth += g; peak += p
        if record.get('recovery_class') == 'UNKNOWN_OCCUPIED_NO_RETRY_OR_REFUND':
            unknown.append(task)
    return {'checkpoint_head_sha256': recovery.get('head_sha256'),
            'checkpoint_status': recovery.get('status'), 'occupied_task_ids': occupied,
            'unknown_task_ids': sorted(set(unknown)),
            'checkpoint_growth_reservation_bytes': None if unknown else growth,
            'checkpoint_peak_reservation_bytes': None if unknown else peak,
            'pending_intent_present': recovery.get('pending') is not None,
            'external_pending_complete': False, 'automatic_replay': False,
            'refund_issued': False}


MAX_SOURCE_BYTES=128*1024
MAX_SOURCE_READ_SECONDS=1.0


def stable_source_sha256():
    """Bounded regular-file read with path/handle identity before and after.

    The elapsed check rejects slow reads; it is not a native I/O timeout.
    Final observation age is checked independently after this function returns.
    """
    started=time.monotonic();path=Path(__file__)
    before=path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
        not getattr(before,'st_file_attributes',0)&0x400 and 0<before.st_size<=MAX_SOURCE_BYTES,
        'producer_source_shape_or_bound')
    identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    with path.open('rb') as stream:
        current=os.fstat(stream.fileno())
        require(identity(current)==identity(before),'producer_source_open_changed')
        raw=stream.read(MAX_SOURCE_BYTES+1)
        require(identity(os.fstat(stream.fileno()))==identity(before),'producer_source_read_changed')
    require(identity(path.lstat())==identity(before) and len(raw)==before.st_size,
            'producer_source_path_or_size_changed')
    fingerprint=hashlib.sha256(raw).hexdigest()
    elapsed=time.monotonic()-started
    require(0<=elapsed<=MAX_SOURCE_READ_SECONDS,'producer_source_elapsed')
    return fingerprint


def owned_job_readback(worker):
    """Consume the actual current-worker registry; never infer global idle."""
    value={'status':'UNKNOWN','snapshot':None,'current_owned_compute_slot_upper_bound':None,
        'global_compute_inventory_complete':False,'global_compute_slot_upper_bound':None,
        'physical_RAM_usage_supplied':False}
    try:
        import qf_process_scope as process
        require(Path(process.__file__).resolve()==Path(__file__).with_name('qf_process_scope.py').resolve(),
            'owned_registry_actual_helper_path')
        snapshot=process.read_live_job_snapshot(worker_generation=worker._runtime_instance_id,
            worker_source_sha256=worker._runtime_source_hash)
        require(type(snapshot) is dict and
            snapshot.get('schema_version')=='process_scope_live_job_snapshot_v1' and
            snapshot.get('worker_generation')==worker._runtime_instance_id and
            snapshot.get('worker_source_sha256')==worker._runtime_source_hash and
            snapshot.get('coverage')=='current_process_owned_jobs_only' and
            snapshot.get('source_sha256')==process._IMPORTED_SOURCE_SHA256 and
            snapshot.get('global_compute_inventory_complete') is False and
            snapshot.get('global_compute_slot_upper_bound') is None,
            'owned_registry_scope_or_identity')
        value['snapshot']=deepcopy(snapshot)
        if snapshot.get('status')=='MATCH':
            require((snapshot.get('current_worker') or {}).get('pid')==os.getpid(),
                'owned_registry_actual_current_PID')
            upper=snapshot.get('active_compute_slot_upper_bound')
            require(type(upper) is int and 0<=upper<=1 and
                snapshot.get('single_compute_slot_limit')==1,'owned_registry_slot_limit')
            value.update(status='MATCH_CURRENT_OWNED_ONLY',current_owned_compute_slot_upper_bound=upper)
    except (ValueError,OSError,KeyError,TypeError,AttributeError,ImportError):
        pass
    return value


def produce(worker):
    """One local read, under the original state lock; no HTTP or checkpoint write.

    The source is this producer plus the running Worker source. This separate
    partial observation intentionally does not masquerade as the complete R1
    worker_deterministic_resources_v1 contract.
    """
    facts, inventory, blockers = None, None, []
    native_started = datetime.now(timezone.utc)
    native_finished = None
    try:
        facts = native_memory_and_D()
        native_finished = datetime.now(timezone.utc)
    except (ValueError, OSError):
        blockers.append('NATIVE_RAM_OR_D_UNAVAILABLE')
    # Native registered Jobs carry real reserved prepared slots and unconfirmed
    # exits. Their limits are caps, not physical RAM usage or global coverage.
    jobs=owned_job_readback(worker)
    lock = worker._research_d_state_lock
    if not lock.acquire(blocking=False):
        blockers.append('ORIGINAL_STATE_LOCK_BUSY')
    else:
        try:
            io = getattr(worker, '_research_d_io', None)
            if io is None:
                blockers.append('ORIGINAL_D_CONSUMER_NOT_BOUND')
            else:
                # Recovery merges an uncommitted original pending intent.
                inventory = checkpoint_inventory(io.checkpoint.recovery())
        except (ValueError, OSError, KeyError, TypeError):
            blockers.append('ORIGINAL_CHECKPOINT_UNKNOWN')
        finally:
            lock.release()
    checkpoint_finished = datetime.now(timezone.utc)
    checkpoint_observed = checkpoint_finished if inventory is not None else None
    producer_sha = None
    try:
        producer_sha = stable_source_sha256()
    except (OSError,ValueError):
        blockers.append('PRODUCER_SOURCE_READ_UNAVAILABLE')
    # Source read/hash is fallible and may be slow; final age follows it.
    now = datetime.now(timezone.utc)
    job_snapshot=jobs['snapshot']
    if job_snapshot is not None:
        try:
            job_start=datetime.fromisoformat(job_snapshot['started_utc'])
            job_end=datetime.fromisoformat(job_snapshot['observed_utc'])
            require(native_started<=job_start<=job_end<=now and
                0<=(now-job_start).total_seconds()<=5,'owned_registry_final_age_or_rollback')
        except (ValueError,KeyError,TypeError):
            jobs.update(status='UNKNOWN',current_owned_compute_slot_upper_bound=None)
            blockers.append('OWNED_JOB_SNAPSHOT_STALE_OR_ROLLBACK')
    if jobs['status']=='UNKNOWN':blockers.append('OWNED_JOB_REGISTRY_UNKNOWN')
    if native_finished is not None and (now-native_started).total_seconds() > 5:
        blockers.append('NATIVE_SAMPLE_STALE_AFTER_CHECKPOINT_READ')
    # The native read keeps its own source time even when checkpoint I/O is late.
    # Start is the conservative timestamp for the paired RAM/D query interval.
    observed = native_started
    if native_finished is not None and (native_finished < native_started or
        now < native_finished or now < checkpoint_finished):
        blockers.append('NATIVE_SAMPLE_CLOCK_ROLLBACK')
    return {'schema_version': 'worker_deterministic_resource_partial_v2',
            'generation': worker._runtime_instance_id,
            'observed_utc': observed.isoformat(),
            'assembled_utc': now.isoformat(),
            'checkpoint_observed_utc': checkpoint_observed.isoformat() if checkpoint_observed else None,
            'business_day': (observed.astimezone(timezone(timedelta(hours=8)))
                             - timedelta(hours=6)).date().isoformat(),
            'source_identity': worker._runtime_source_hash,
            'producer_sha256': producer_sha,
            'native': facts, 'native_started_utc':native_started.isoformat(),
            'native_finished_utc':native_finished.isoformat() if native_finished else None,
            'original_checkpoint': inventory,
            'original_owned_job_registry':jobs,
            'd_project_net_growth_bytes': None, 'active_compute_processes': None,
            'temporary_peak_bytes': None, 'external_writer_coverage': 'UNKNOWN',
            'execution_eligible': False, 'blockers': blockers + [
                'PROJECT_DAY_BASELINE_OR_UPPER_BOUND_UNPROVEN',
                'EXTERNAL_PENDING_AND_WRITER_COVERAGE_UNPROVEN',
                'NATIVE_COMPUTE_TREE_COUNT_UNPROVEN'],
            'new_grant': False, 'checkpoint_written': False}
