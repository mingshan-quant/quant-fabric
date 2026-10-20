"""Actual all11 admission and one native allocation-limited owned control file.

This version replaces the whole-volume envelope only for this finite writer.
It never authorizes research, result/flush writers, a quota, or external writers.
Unknown original pending/index/native facts refuse before a new charge. Native
data allocation is enforced; internal filesystem churn remains UNKNOWN.
"""
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
import ctypes,hashlib,os
from pathlib import Path
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain,MAX_RECORD
import qf_d_day_charge as day
import qf_d_project_allocation as project
from qf_d_owned_file_producer import source_pin,MAX_PAYLOAD

MODE='original_project_bounded_owned_writer_v1'
_RESOURCE_DIAGNOSTIC=object()


def diagnostic(owner,io,task):
    """Fixed native resource consumer; no caller-provided inventory authority."""
    return owner.produce_owned_file(io,task,_RESOURCE_DIAGNOSTIC)


def dispatch(worker,task):
    """Explicit original task consumer, separate from unadopted observation.

    Uses an already installed actual Live owner; it neither adopts a binding
    nor enables research. Absence of this selector retains old dispatch.
    """
    from qf_research_d_live import LiveResearchDIO
    params=task.get('params',{})
    c.require(type(params.get('D_owned_control_writer')) is str and
        params['D_owned_control_writer']==MODE and
        params.get('D_storage_readonly')=='worker_D_local_facts_r2' and
        not any(k in params for k in ('D_first_adopt','D_forward_maintenance',
            'D_project_observer','D_pending_result_phase')),
        'project_writer_explicit_separate_consumer')
    io=getattr(worker,'_research_d_io',None)
    c.require(selected(worker) and io.worker is worker and
        getattr(getattr(io,'run_local_readonly_diagnostic',None),'__func__',None)
            is LiveResearchDIO.run_local_readonly_diagnostic,
        'project_writer_original_Live_binding_required')
    return io.run_local_readonly_diagnostic(task)


def selected(worker):
    io=getattr(worker,'_research_d_io',None)
    return io is not None and io.binding.get('positive_charge_version')==MODE


@contextmanager
def checkpoint_custody(io,saved):
    """Source-selected original custody reread at reserve's write boundaries.

    A held IO guard alone skips its owner's active-task reread. This finite
    branch couples the existing checkpoint to both actual original guards,
    under the original Worker state lock. No caller callback is authority.
    """
    lock=io.worker._research_d_state_lock
    c.require(lock.acquire(blocking=False),'project_writer_original_state_busy')
    cp=io.checkpoint;original=cp.guard
    try:
        c.require(original==io._guard and io._task==saved and io.owner.worker is io.worker,
            'project_writer_original_checkpoint_guard_required')
        @contextmanager
        def fresh():
            with io._guard() as held:
                with io.owner.guard(saved) as actual:
                    c.require(actual==held,'project_writer_original_custody_changed')
                    yield actual
        cp.guard=fresh
        try:yield
        finally:cp.guard=original
    finally:lock.release()


class NativeFile:
    """Source-chosen exclusive leaf, one preallocated native data write."""
    def __init__(self):
        c.require(os.name=='nt','project_writer_native_Windows_required')
        from ctypes import wintypes as w
        self.w=w;self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
        self.k.CreateFileW.restype=w.HANDLE
        self.k.SetFileInformationByHandle.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
        self.k.GetFileInformationByHandleEx.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
        self.k.WriteFile.argtypes=[w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
        self.k.FlushFileBuffers.argtypes=[w.HANDLE];self.k.CloseHandle.argtypes=[w.HANDLE]
    def info(self,handle):
        class Standard(ctypes.Structure):
            _fields_=[('allocation',ctypes.c_int64),('size',ctypes.c_int64),
                ('links',ctypes.c_uint32),('deleted',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]
        class Basic(ctypes.Structure):
            _fields_=[('creation',ctypes.c_int64),('access',ctypes.c_int64),
                ('write',ctypes.c_int64),('change',ctypes.c_int64),('attributes',ctypes.c_uint32)]
        standard=Standard();basic=Basic()
        c.require(self.k.GetFileInformationByHandleEx(handle,1,ctypes.byref(standard),ctypes.sizeof(standard))
            and self.k.GetFileInformationByHandleEx(handle,0,ctypes.byref(basic),ctypes.sizeof(basic)),
            'project_writer_native_info_UNKNOWN')
        c.require(not standard.deleted and not standard.directory and standard.links==1
            and not basic.attributes&0xe00,'project_writer_reparse_compressed_sparse_or_alias')
        return int(standard.allocation),int(standard.size)
    def write(self,target,payload,bound):
        c.require(type(payload) is bytes and 0<len(payload)<=MAX_PAYLOAD and
            type(bound) is int and len(payload)<=bound,'project_writer_payload_bound')
        # CREATE_NEW + share0: no overwrite and no simultaneous external file
        # writer. Allocation is explicitly reserved before the payload write.
        handle=self.k.CreateFileW(str(target),0xc0000000,0,None,1,0x80200000,None)
        c.require(handle not in (None,ctypes.c_void_p(-1).value),'project_writer_exclusive_create_UNKNOWN')
        try:
            amount=ctypes.c_int64(bound)
            c.require(self.k.SetFileInformationByHandle(handle,5,ctypes.byref(amount),ctypes.sizeof(amount)),
                'project_writer_preallocate_UNKNOWN')
            allocated,size=self.info(handle)
            c.require(0<=allocated<=bound and size==0,'project_writer_native_allocation_exceeds_bound')
            raw=ctypes.create_string_buffer(payload);written=self.w.DWORD()
            c.require(self.k.WriteFile(handle,raw,len(payload),ctypes.byref(written),None)
                and written.value==len(payload),'project_writer_short_write_UNKNOWN')
            c.require(self.k.FlushFileBuffers(handle),'project_writer_flush_UNKNOWN')
            allocated,size=self.info(handle)
            c.require(0<=allocated<=bound and size==len(payload),'project_writer_readback_UNKNOWN')
            return allocated
        finally:c.require(self.k.CloseHandle(handle),'project_writer_close_UNKNOWN')


def original_context(owner,task):
    if hasattr(owner,'_original_task'):
        value=owner._original_task(task).get('params',{}).get('D_storage_context')
    else:
        value=owner._record(task)
    c.require(type(value) is dict,'project_writer_original_context_UNKNOWN')
    return deepcopy(value.get('external_pending')),deepcopy(value.get('external_index'))


def produce(owner,io,task,payload):
    """Called by both actual owners and the existing diagnostic consumer."""
    from qf_research_d_io import input_identity,within
    c.require(selected(io.worker) and io.owner is owner and io.active is None and io._task is None
        and 'positive_writer_budget_ref' not in io.binding and
        'owned_evidence_outbox_version' not in io.binding,'project_writer_separate_original_mode')
    c.require(getattr(io,'_owned_evidence_outbox_token',None) is None,
        'owned_outbox_token_already_consumed')
    c.require(task.get('task_type')=='system_observability' and
        task.get('params',{}).get('D_storage_readonly')=='worker_D_local_facts_r2',
        'project_writer_original_diagnostic_only')
    c.require(payload is _RESOURCE_DIAGNOSTIC or
        (type(payload) is bytes and 0<len(payload)<=MAX_PAYLOAD),'project_writer_payload_bound')
    native=NativeFile() # unsupported platform refuses before charge or output
    saved=deepcopy(task);identity=input_identity(saved);io._task=saved
    try:
        with checkpoint_custody(io,saved),io._guard() as boundary:
            source=source_pin(__file__);owner_sha=source_pin(Path(__file__).with_name('qf_research_d_owner.py'))
            from qf_d_canonical_inventory import read as canonical_read
            canonical_inventory=canonical_read(io.worker,io,saved)
            if payload is _RESOURCE_DIAGNOSTIC:
                from qf_d_resource_producer import produce as resource_produce
                payload=c.encoded({'schema':'original_owned_resource_diagnostic_v2',
                    'native_partial_resources':resource_produce(io.worker),
                    'writer_inventory':owner.positive_writer_inventory(io),
                    'read_only':False,'controlled_metadata_written':True,
                    'engine_started':False,'admission_issued':False})
                c.require(type(payload) is bytes and 0<len(payload)<=MAX_PAYLOAD,
                    'project_writer_payload_bound')
            pending,index=original_context(owner,saved)
            first=project.bounded_native(io.scope,io.binding['temp_root'])
            unit=first['volume']['allocation_unit_bytes']
            c.require(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,
                'project_writer_native_unit_UNKNOWN')
            data_bound=((MAX_PAYLOAD+unit-1)//unit)*unit
            metadata=12*((MAX_RECORD+8192+unit-1)//unit)*unit+16*unit
            request={'task_id':task['task_id'],'input_sha256':identity,
                'persistent_growth_bound_bytes':data_bound+metadata,'temp_peak_bound_bytes':0,
                'peak_bound_bytes':data_bound+metadata,'bounds_basis':'allocated_bytes_upper_bound',
                'bounds_source':'actual_fixed_one_file_writer_and_original_checkpoint_MAX_RECORD'}
            budget=project.budget_candidate(io,first,request,pending,index,at=datetime.now(timezone.utc).isoformat())
            c.require(budget['arithmetic_cap_candidate'],'project_writer_original_budget_UNKNOWN_or_overcap')
            started=c.instant(first['started_at']);expires=min(c.instant(boundary['lease_expires_at']),started+timedelta(seconds=30))
            value={'schema':'original_owned_file_budget_v2','source_contract':MODE,
                'task_id':task['task_id'],'input_sha256':identity,'scope_sha256':io.scope_hash,
                'generation':boundary['generation'],'business_day':day.day(started),
                'expires_utc':expires.isoformat(),'source_sha256':source,'owner_source_sha256':owner_sha,
                'all11_sample_sha256':c.digest(first),'data_allocation_bound_bytes':data_bound,
                'payload_sha256':hashlib.sha256(payload).hexdigest(),'payload_size_bytes':len(payload),
                'max_files':1,'max_writes':1,'execution_eligible':False,
                'authority':'ORIGINAL_FINITE_CONTROL_FILE_ONLY'}
            ref={'sha256':c.digest(value),'contract':value}
            operation='owned-file-v2:'+c.digest({'input_sha256':identity,'contract_sha256':ref['sha256']})
            charge=day.reserve(io.checkpoint,operation,identity,data_bound,unit,research_validity=ref)
            # The checkpoint itself changes project allocation. Re-scan after
            # that retained charge; never carry the precharge watermark forward.
            sample=project.bounded_native(io.scope,io.binding['temp_root'])
            pending,index=original_context(owner,saved)
            final_budget=project.budget_candidate(io,sample,request,pending,index,at=datetime.now(timezone.utc).isoformat())
            c.require(final_budget['arithmetic_cap_candidate'],'project_writer_postcharge_budget_UNKNOWN_or_overcap')
            cp=io.checkpoint;state,head=cp.load();row=state[day.FIELD]['operations'][operation]
            c.require(row['input_sha256']==identity and row['boundary']==boundary,
                'project_writer_original_charge_changed')
            c.require(owner.fs.path(within(io.binding['checkpoint_root'],io.scope['persistent_roots']))==cp.path,
                'project_writer_original_destination_changed')
            leaf='project-owned-'+c.digest({'operation':operation,'payload_sha256':value['payload_sha256']})+'.bin'
            target=cp.path/leaf;plain(target);c.require(not target.exists(),'project_writer_output_consumed')
            write=native.write
            # Complete fallible native/custody/checkpoint I/O before the final
            # source read; only pure validity checks precede native create.
            project.native_recheck(sample)
            with io.owner.guard(saved) as terminal:
                current,current_head=cp.load();plain(cp.path/'pending.json')
                c.require((current,current_head)==(state,head) and not (cp.path/'pending.json').exists(),
                    'project_writer_final_checkpoint_UNKNOWN')
                c.require(source_pin(__file__)==source and source_pin(Path(__file__).with_name('qf_research_d_owner.py'))==owner_sha,
                    'project_writer_source_changed')
                now=datetime.now(timezone.utc)
                c.require(terminal==boundary and 0<=(now-started).total_seconds()<=30
                    and 0<=(now-c.instant(sample['started_at'])).total_seconds()<=5
                    and now<c.instant(terminal['lease_expires_at']) and
                    day.day(now)==day.day(started),'project_writer_terminal_age_day_or_custody')
                day.check_research_validity(ref,io.scope_hash,operation,identity,terminal)
                allocated=write(target,payload,data_bound)
            return {'schema':'original_project_owned_file_result_v1','operation':operation,'leaf':leaf,
                'payload_bytes':len(payload),'native_file_allocated_bytes':allocated,
                'native_file_data_allocation_limit_bytes':data_bound,'original_charge':charge,
                'all11_budget':final_budget,'source_contract':MODE,'phase_writer_admitted':True,
                'original_canonical_inventory_readback':canonical_inventory,
                'execution_eligible':False,'full_research_qualification':False,
                'physical_internal_churn_bound_bytes':None,'all_external_writer_coverage':'UNKNOWN',
                'automatic_result_or_evidence_flush':False,'refund':False,'automatic_retry':False}
    finally:io._task=None
