"""Actual original-owner finite control-file producer, separately versioned.

No eight-phase witness, engine authority, caller quota or all-writer fence.
The conservative native volume envelope can backpressure ordinary large D
volumes. It is a retained-allocation envelope, not native churn/quota proof.
"""
from copy import deepcopy
from datetime import datetime,timezone,timedelta
import ctypes,hashlib,os,stat,time
from pathlib import Path
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain
import qf_d_day_charge as d

MODE='original_owned_file_producer_v2'
SCHEMA='original_owned_file_budget_v2'
MAX_PAYLOAD=128*1024
MAX_MUTATING_CALLS=64
PHASES=('sampler','checkpoint','task_prepare','artifact','runtime','evidence','outbox','settlement')


def source_pin(path,limit=128*1024):
    path=Path(path);plain(path);before=path.stat();started=time.monotonic()
    c.require(type(limit) is int and 0<limit<=1024*1024,'owned_file_source_limit')
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    c.require(stat.S_ISREG(before.st_mode) and 0<before.st_size<=limit,'owned_file_source_bound')
    with path.open('rb') as stream:
        c.require(key(os.fstat(stream.fileno()))==key(before),'owned_file_source_open_changed')
        raw=stream.read(limit+1)
        c.require(key(os.fstat(stream.fileno()))==key(before),'owned_file_source_read_changed')
    elapsed=time.monotonic()-started
    plain(path)
    c.require(key(path.stat())==key(before) and len(raw)==before.st_size and 0<=elapsed<=1,
              'owned_file_source_stale_or_changed')
    return hashlib.sha256(raw).hexdigest()


def writer_inventory(io):
    from qf_research_d_io import input_identity
    c.scope_identity(io.scope)
    c.require(len(io.scope['persistent_roots'])==11,'owned_file_all11_scope_required')
    import qf_research_d_owner as owner_source
    inventory={'schema':'original_owner_writer_inventory_v2','scope_sha256':io.scope_hash,
        'roots':[{'path':root,'external_growth_bound_bytes':None,'coverage':'UNKNOWN'}
                 for root in io.scope['persistent_roots']],
        'owned_mode':MODE,'owned_source_sha256':source_pin(__file__),
        'owner_source_sha256':source_pin(owner_source.__file__),
        'fixed_limits':{'max_payload_bytes':MAX_PAYLOAD,'max_files':1,'max_writes':1,
            'max_seconds':30,'max_mutating_calls_envelope':MAX_MUTATING_CALLS},
        'owned_path':'exact existing original checkpoint directory; source-chosen exclusive leaf',
        'full_research_phases':{phase:{'physical_positive_bound_bytes':None,
            'qualification':'UNSUPPORTED_ACTUAL_WRITER_NOT_MEDIATED'} for phase in PHASES},
        'RAM_budget_bytes':None,'external_pending_complete':False,
        'native_quota_enforced':False,'execution_eligible':False}
    if 'owned_evidence_outbox_version' in io.binding:
        from qf_d_owned_evidence_outbox import VERSION,selected
        selected(io.worker)
        inventory['separate_owned_evidence_outbox']={'version':VERSION,
            'source':'qf_d_owned_evidence_outbox.py + actual LocalWorker evidence queue',
            'max_additional_files':2,'max_additional_writes':2,
            'max_file_bytes':MAX_PAYLOAD,'same_original_charge':True,
            'automatic_flush':False,'research_phase_qualification':False,
            'physical_positive_churn_bound_bytes':None,'execution_eligible':False}
    return inventory


def refuse_full_budget(owner,task,budget):
    from qf_research_d_io import input_identity
    c.require(type(task) is dict and type(budget) is dict and
        budget.get('input_sha256')==input_identity(task) and budget.get('scope_sha256')==owner.scope_hash,
        'owned_owner_full_budget_identity')
    # These sources contain no complete mediated research engine/outbox writer.
    # Adding a dictionary-returning qualifier would not change their behavior.
    raise ValueError('original_owner_full_writer_inventory_UNKNOWN_unmediated_sampler_engine_outbox')


def native_volume_envelope():
    """Read actual physical extent lengths, separate from caller quota capacity.

    Native Windows qualification remains required. No quota is installed, and
    this does not bound internal filesystem churn or future external writers.
    """
    c.require(os.name=='nt','owned_file_native_Windows_required')
    from ctypes import wintypes as w
    from qf_d_storage.sampler import WindowsHandles
    from qf_d_finite_control import native_allocation_unit
    fs=WindowsHandles();anchor=fs.open_volume('D:')
    try:volume=fs.volume(anchor)
    finally:fs.close(anchor)
    c.require(volume['filesystem']=='NTFS' and volume['drive_type']==3,'owned_file_fixed_NTFS_required')
    class Extent(ctypes.Structure):
        _fields_=[('disk',w.DWORD),('offset',ctypes.c_int64),('length',ctypes.c_int64)]
    class Extents(ctypes.Structure):
        _fields_=[('count',w.DWORD),('items',Extent*32)]
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    k.CreateFileW.restype=w.HANDLE
    k.DeviceIoControl.argtypes=[w.HANDLE,w.DWORD,ctypes.c_void_p,w.DWORD,
        ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
    k.DeviceIoControl.restype=w.BOOL;k.CloseHandle.argtypes=[w.HANDLE];k.CloseHandle.restype=w.BOOL
    handle=k.CreateFileW(volume['volume_id'].rstrip('\\'),0,3,None,3,0,None)
    c.require(handle not in (None,ctypes.c_void_p(-1).value),'owned_file_volume_extent_open')
    data=Extents();returned=w.DWORD()
    try:
        c.require(k.DeviceIoControl(handle,0x00560000,None,0,ctypes.byref(data),ctypes.sizeof(data),
            ctypes.byref(returned),None),'owned_file_volume_extent_query')
        c.require(1<=data.count<=32 and returned.value>=Extents.items.offset+data.count*ctypes.sizeof(Extent),
                  'owned_file_extent_shape')
        rows=[(x.disk,x.offset,x.length) for x in data.items[:data.count]]
        c.require(all(offset>=0 and length>0 for _,offset,length in rows) and len(set(rows))==len(rows),
                  'owned_file_extent_values')
        ceiling=sum(length for _,_,length in rows)
    finally:c.require(k.CloseHandle(handle),'owned_file_extent_close')
    return {'volume_id':volume['volume_id'],'drive':'D:','filesystem':'NTFS',
        'physical_extent_capacity_bytes':ceiling,'allocation_unit_bytes':native_allocation_unit(),
        'source':'native_volume_handle+IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS',
        'native_quota_enforced':False,'internal_allocation_churn_bound_bytes':None}


def produce(owner,io,task,payload):
    """One original read-only diagnostic's charged control file, no engine.

    Existing original diagnostic permission and original custody only. This
    mode never enters research execution and cannot qualify the full budget.
    """
    from qf_research_d_io import input_identity,within
    c.require(io.owner is owner and io.active is None and io._task is None and
        io.binding.get('positive_charge_version')==MODE and
        'positive_writer_budget_ref' not in io.binding,'owned_file_separate_mode_required')
    # This process retains the prior pair capability, including consumed or
    # uncertain outcomes. Refuse before another charge/control file is made;
    # installation's defensive check must never be the first such rejection.
    c.require(getattr(io,'_owned_evidence_outbox_token',None) is None,
              'owned_outbox_token_already_consumed')
    c.require(type(task) is dict and task.get('params',{}).get('D_storage_readonly')=='worker_D_local_facts_r2',
              'owned_file_original_diagnostic_permission_required')
    c.require(type(payload) is bytes and 0<len(payload)<=MAX_PAYLOAD,'owned_file_payload_bound')
    c.require(owner.fs.path(within(io.binding['checkpoint_root'],io.scope['persistent_roots']))==io.checkpoint.path,
              'owned_file_original_checkpoint_path_changed')
    saved_task=deepcopy(task);identity=input_identity(saved_task);io._task=saved_task
    try:
        with io._guard() as boundary:
            started=datetime.now(timezone.utc)
            from qf_d_owned_evidence_outbox import prepare_capability,install_token
            outbox_capability=prepare_capability(io)
            inventory=writer_inventory(io);native=native_volume_envelope()
            c.require(type(native) is dict and native.get('drive')=='D:' and native.get('filesystem')=='NTFS'
                and type(native.get('physical_extent_capacity_bytes')) is int and
                0<native['physical_extent_capacity_bytes']<2**63 and
                type(native.get('volume_id')) is str and bool(native['volume_id']) and
                type(native.get('allocation_unit_bytes')) is int and native['native_quota_enforced'] is False,
                'owned_file_native_envelope_unknown')
            # Deliberately pessimistic: each bounded source mutation may retain
            # a whole physical volume. This is not a logical payload/quota claim.
            bound=MAX_MUTATING_CALLS*native['physical_extent_capacity_bytes']
            c.require(bound<=d.CAP,'owned_file_volume_envelope_exceeds_cap')
            expires=min(c.instant(boundary['lease_expires_at']),started+timedelta(seconds=30))
            value={'schema':SCHEMA,'task_id':task['task_id'],'input_sha256':identity,
                'scope_sha256':io.scope_hash,'generation':boundary['generation'],
                'business_day':d.day(started),'expires_utc':expires.isoformat(),
                'source_sha256':inventory['owned_source_sha256'],'owner_source_sha256':inventory['owner_source_sha256'],
                'native':native,'bound_bytes':bound,'payload_sha256':hashlib.sha256(payload).hexdigest(),
                'payload_size_bytes':len(payload),'max_files':1,'max_writes':1,
                'authority':'ORIGINAL_DIAGNOSTIC_CONTROL_FILE_ONLY','execution_eligible':False}
            if outbox_capability is not None:value['owned_evidence_outbox']=outbox_capability
            ref={'sha256':c.digest(value),'contract':value}
            operation='owned-file-v2:'+c.digest({'input_sha256':identity,'contract_sha256':ref['sha256']})
            cp=io.checkpoint
            d.reserve(cp,operation,identity,bound,native['allocation_unit_bytes'],research_validity=ref)
            state,head=cp.load();row=state[d.FIELD]['operations'][operation]
            c.require(row['input_sha256']==identity and row['boundary']==boundary and row['bound_bytes']>=bound
                and not (cp.path/'pending.json').exists(),'owned_file_original_charge_unknown')
            c.require(source_pin(__file__)==value['source_sha256'],'owned_file_source_changed')
            leaf='owned-file-'+c.digest({'operation':operation,'payload_sha256':value['payload_sha256']})+'.bin'
            target=cp.path/leaf;plain(target);c.require(not target.exists(),'owned_file_output_consumed')
            flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
            open_file,write,sync,close=os.open,os.write,os.fsync,os.close
            with io._guard() as terminal:
                now=datetime.now(timezone.utc)
                c.require(terminal==boundary and 0<=(now-started).total_seconds()<=5,
                          'owned_file_final_native_age_or_custody')
                d.check_research_validity(ref,io.scope_hash,operation,identity,terminal)
                # No checkpoint/source/path preparation after terminal checks.
                fd=open_file(target,flags,0o600)
                try:
                    c.require(write(fd,payload)==len(payload),'owned_file_short_write_UNKNOWN')
                    sync(fd)
                finally:close(fd)
            plain(target);after=target.stat()
            c.require(stat.S_ISREG(after.st_mode) and after.st_nlink==1 and after.st_size==len(payload),
                      'owned_file_readback_UNKNOWN')
            result={'schema':'original_owned_control_file_result_v2','operation':operation,'leaf':leaf,
                'payload_bytes':len(payload),'retained_allocation_envelope_bytes':bound,
                'checkpoint_head_sha256':head,'native_volume':native,'writer_inventory':inventory,
                'physical_positive_churn_bound_bytes':None,'native_allocation_proven':False,
                'execution_eligible':False,'full_research_qualification':False,'refund':False,'automatic_retry':False}
        # Guard exit must also succeed before this phase consumer is installed.
        if outbox_capability is not None:
            install_token(io,saved_task,ref,operation,boundary,started,target)
        return result
    finally:io._task=None
