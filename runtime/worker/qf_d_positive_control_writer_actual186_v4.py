"""Finite native initial-checkpoint DATA writer; never a metadata quota/fence.

Source-owned named records only, pending first, CREATE_NEW/preallocate/write,
original actual claimed owner/Host/history checks at every effect. No retries,
refund, existing-head recovery, research launch or UNKNOWN-to-zero inference.
This is an independent next adapter. The frozen v4 route is unchanged.
"""
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
import ctypes,hashlib,os,time
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint,MAX_RECORD,plain
from qf_d_project_owned_writer import NativeFile
from qf_research_d_io import d_path
import qf_d_ft2026_8_first_stock_evaluated_history as original
import qf_d_claimed_owner_parent_window_actual186_v2 as claimed
import qf_d_ft2026_8_parent_control_window_actual186_v2 as parent_C

ORIGINAL_SHA='56dc1a9e3102bbcdca3343f5e895bca2319c66aeca46097c9cae19d0c50810aa'
CLAIMED_SHA='09402a9a57ade1803a6cfbaba35ef3678c457a9872ba9b48de0ae59874357ced'
C_SHA='6ef4478f07ea88e99220e2832074f2cc50f3cc04ab62cb18b4761cc156bd1dcd'
NATIVE_SHA='9c4fc453493cba21b3f91b6950a9e2c617ee21cb5eb79e21fcdb9a07fe1aa4e9'
MAX_FILES=5
MAX_MUTATIONS=23  #5*4 native DATA effects +2 create-only publishes +1 exact-handle cleanup
SEAL=object()


def need(ok,reason):c.require(ok,'D_first_control:'+reason)


def source_hash(module):
    raw=original.b.read(Path(module.__file__),128*1024)
    return hashlib.sha256(raw).hexdigest()


class Phase:
    """Actual retained original objects, not caller complete/authority flags."""
    def __init__(self, cp, window, C_window, host_chain, history, binding, context,
                 config_before, config_after, allocation_unit):
        need(type(window) is claimed.Window and not window.closed,'actual_claimed_owner_window_required')
        need(type(C_window) is parent_C.Window and type(history) is original.EvaluatedHistory,
             'actual_C_and_evaluated_history_required')
        need(type(host_chain) is original.origin.HostProcessChain,'actual_original_Host_chain_required')
        worker=window.worker;owner=window.owner
        need(type(cp) is Checkpoint and cp.scope==binding['scope'] and cp.scope_hash==binding['scope_sha256']
             and binding==window.binding and history.worker is worker and history.window is window
             and history.context is context,'actual_source_objects_and_scope_required')
        need(cp.path==owner.fs.check(d_path(original.ROOT)),'fixed_original_checkpoint_root_required')
        need(C_window.worker is worker,'actual_same_parent_C_owner_required')
        self.seal=SEAL;self.cp,self.window,self.C_window=cp,window,C_window
        self.host,self.history,self.worker,self.owner=host_chain,history,worker,owner
        self.binding,self.context=deepcopy(binding),context
        self.task=deepcopy(window.task)
        self.identity=(worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)
        self.unit=allocation_unit
        self.charge=original.initial_charge(binding,allocation_unit)
        self.config_before,self.config_after=config_before,config_after
        need(all(type(x) is str and len(x)==64 for x in (config_before,config_after)),
             'original_config_digests_required')
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic()
        self.own_sha=source_hash(__import__(__name__))
        self.first_error=None;self.attempted=False;self.mutations=0;self.completed=False
        self.pending_raw=None;self.created=[];self.open_leaf=None
        self.expected_head_raw=None;self.expected_binding_raw=None;self.staged=False;self.published=False
        self.locked_cleanup=None;self.marker_removed=False;self.cleanup_attempted=False
        self.check()

    def pins(self):
        import qf_d_project_owned_writer as native
        need(source_hash(original)==ORIGINAL_SHA and source_hash(claimed)==CLAIMED_SHA
             and source_hash(parent_C)==C_SHA and source_hash(native)==NATIVE_SHA,
             'actual_source_changed')
        need(source_hash(__import__(__name__))==self.own_sha,'actual_writer_source_changed')

    def check(self):
        if self.first_error is not None:raise self.first_error
        try:
            need(self.seal is SEAL and not self.completed,'actual_uncompleted_phase_required')
            self.window.observation();self.C_window.observation()
            # Real original claim/lease and Host, including guard exit checks.
            with self.worker._research_d_state_lock:
                with self.owner.guard(self.task) as boundary:
                    self.host.recheck()
                    original.check_context(self.context,self.owner.scope,self.task,
                        self.C_window.D_volume)
            self.host.recheck()
            plain(self.cp.path)
            if self.expected_head_raw is None:
                need(not (self.cp.path/'checkpoint.json').exists(),'existing_head_requires_original_reconciliation')
            else:
                need(self.cp.read('checkpoint.json')==self.expected_head_raw
                     and self.cp.load()[0]==self.prepared_state, 'actual_published_head_changed')
            if self.expected_binding_raw is not None:
                need(self.cp.read('binding.json')==self.expected_binding_raw,'actual_published_binding_changed')
            if self.marker_removed:
                need(not (self.cp.path/'pending.json').exists(),'removed_first_pending_reappeared')
            elif self.locked_cleanup is not None:
                import qf_d_ft2026_8_result_effects as effects
                held=self.locked_cleanup
                need(type(held) is effects.LockedFile and held.phase is self and not held.closed
                    and not held.deleted and held.path==self.cp.path/'pending.json',
                    'actual_owned_pending_cleanup_handle_required')
                need(held.read_exact()==self.pending_raw,'actual_first_pending_changed')
            elif self.open_leaf=='pending.json':
                # The exact CREATE_NEW share0 handle is still owned here. Its
                # payload is not a complete durable intent until CloseHandle.
                pass
            elif self.pending_raw is None:
                need(not (self.cp.path/'pending.json').exists(),'existing_pending_requires_original_reconciliation')
            else:
                need(self.cp.read('pending.json')==self.pending_raw,'actual_first_pending_changed')
            self.history_check();self.pins()
            need(self.identity==(self.worker._runtime_instance_id,self.worker._runtime_source_hash,
                self.worker.node_id),'actual_worker_changed')
            self.boundary=deepcopy(boundary)
            self.final_clock(datetime.now(timezone.utc))
        except BaseException as error:
            self.first_error=error
            raise

    def history_check(self):
        """One actual Receipt.check, retaining original index_for semantics.

        Original EvaluatedHistory.check validates the same receipt twice via
        index_for then check. This bounded phase performs the one actual check
        and derives the identical four-field index from its validated view.
        Receipt times, custody, transport/source checks and sticky errors stay.
        """
        history=self.history
        if history.first_error is not None:raise history.first_error
        try:
            actual=history.source();receipt=history.receipt
            need(history.started and type(history) is original.EvaluatedHistory
                and type(receipt) is actual.Receipt and receipt.seal is actual.SEAL
                and receipt.worker is self.worker and receipt.window is self.window
                and (history.task==receipt.evaluated_task or history.task==receipt.task),
                'actual_evaluated_receipt_and_task_required')
            value=receipt.check()
            expected={'source':'original-evaluated-query:'+value['original_reply_sha256'],
                'observed_at':value['checked_at'],'complete':True,
                'entries':[{'task_id':row['task_id'],'input_sha256':row['input_sha256']}
                           for row in value['entries']]}
            need(history.context.get('external_index')==expected,
                 'actual_evaluated_index_changed')
            history.last_observation=deepcopy(value)
            return value
        except BaseException as error:
            if history.first_error is None:history.first_error=error
            raise history.first_error

    def final_clock(self,now):
        # No source/path/owner/native I/O after this pure terminal decision.
        need(self.started<=now and 0<=time.monotonic()-self.tick<=5,
             'finite_initial_write_deadline')
        need(now<c.instant(self.boundary['lease_expires_at']),'actual_lease_expired')
        self.history.final_clock(now)
        need(c.fence_covers(self.context['all_writer_fence'],self.owner.scope,
             now.isoformat(),now.isoformat()),'actual_project_window_expired')
        config=self.context['config_writer_exclusion']
        need(c.instant(config['start'])<=now<=c.instant(config['end']),
             'actual_config_window_expired')
        need(c.v2.business_window(now.isoformat(),self.binding['adopted_at'])['start']==
             c.v2.business_window(self.started.isoformat(),self.binding['adopted_at'])['start'],
             'business_day_crossed')

    def before_mutation(self):
        need(self.mutations<MAX_MUTATIONS,'finite_syscall_budget_exhausted')
        self.check()
        self.mutations+=1
        self.final_clock(datetime.now(timezone.utc))


def native_new(native,phase,target,payload,bound):
    """Finite exact bytes; actual allocation info limits DATA only, not MFT."""
    need(type(phase) is Phase and phase.seal is SEAL,'source_owned_phase_required')
    need(type(payload) is bytes and 0<len(payload)<=MAX_RECORD and type(bound) is int
         and len(payload)<=bound,'native_payload_bound')
    target=Path(target)
    need(target.parent==phase.cp.path and phase.records.get(target.name)==payload
         and bound==((len(payload)+phase.unit-1)//phase.unit)*phase.unit,
         'exact_source_prepared_record_and_allocation_required')
    text=str(target);amount=ctypes.c_int64(bound);amount_pointer=ctypes.byref(amount)
    data=ctypes.create_string_buffer(payload);written=native.w.DWORD();out=ctypes.byref(written)
    phase.before_mutation()
    h=native.k.CreateFileW(text,0xc0000000,0,None,1,0x80200000,None)
    need(h not in (None,ctypes.c_void_p(-1).value),'exclusive_create_UNKNOWN')
    phase.created.append(str(target))
    phase.open_leaf=Path(target).name
    failure=None
    try:
        phase.before_mutation()
        need(native.k.SetFileInformationByHandle(h,5,amount_pointer,ctypes.sizeof(amount)),
             'preallocation_UNKNOWN')
        allocation,size=native.info(h)
        need(0<=allocation<=bound and size==0,'native_DATA_allocation_exceeded')
        phase.before_mutation()
        need(native.k.WriteFile(h,data,len(payload),out,None) and written.value==len(payload),
             'native_short_write_UNKNOWN')
        phase.before_mutation()
        need(native.k.FlushFileBuffers(h),'native_flush_UNKNOWN')
        allocation,size=native.info(h)
        need(0<=allocation<=bound and size==len(payload),'native_DATA_readback_UNKNOWN')
    except BaseException as error:failure=error
    finally:
        try:need(native.k.CloseHandle(h),'native_close_UNKNOWN')
        except BaseException as error:
            if failure is None:failure=error
    phase.open_leaf=None
    if failure is not None:raise failure
    if Path(target).name=='pending.json':phase.pending_raw=payload
    phase.check()
    return allocation


def initial_records(phase):
    """Same original pending/state/binding identities; no original index removed."""
    need(type(phase) is Phase and phase.seal is SEAL,'source_owned_phase_required')
    phase.check();b=phase.binding
    state={'schema':'original_consumer_storage_checkpoint_v1','scope_sha256':b['scope_sha256'],
        'sequence':1,'latest_sample':None,'active_boundary':None,'reservations':{},
        'previous_head_sha256':None,'last_boundary':deepcopy(phase.boundary),
        'last_operation':original.OPERATION,
        original.FIELD:{'identity':deepcopy(b[original.FIELD]),'binding_sha256':c.digest(b),
            'native_initialization_not_old_head':True,
            'expected_config_before_sha256':phase.config_before,
            'expected_config_after_sha256':phase.config_after,
            'external_pending_at_initialization':deepcopy(phase.context['external_pending']),
            'external_index_at_initialization':deepcopy(phase.context['external_index']),
            'historical_usage':'UNKNOWN_NOT_ZERO'},
        original.CONTROL_FIELD:{'schema':original.CONTROL_FIELD,'used_bytes':phase.charge,
            'charged_bytes':phase.charge,'allowance_bytes':b[original.FIELD]['control_allocation']['bytes'],
            'refund':False,'prior_state':None}}
    ref={'path':'state-'+c.digest(state)+'.json','sha256':c.digest(state)}
    intent={'schema':'storage_checkpoint_intent_v1','operation':original.OPERATION,
        'before_head':None,'after':ref,'boundary':deepcopy(phase.boundary),'proposed_state':state}
    records=[('pending.json',c.encoded(intent)),('intent-'+c.digest(intent)+'.json',c.encoded(intent)),
        (ref['path'],c.encoded(state)),('.binding-'+c.digest(b)+'.stage',c.encoded(b)),
        ('.head-forward-'+c.digest(ref)+'.tmp',c.encoded(ref))]
    need(len(records)==MAX_FILES and all(0<len(raw)<=MAX_RECORD for _,raw in records)
        and len(records[3][1])<=65536,'finite_initial_records_bound')
    original.lineage(state,b)
    phase.records={name:raw for name,raw in records}
    phase.prepared_state=deepcopy(state);phase.prepared_reference=deepcopy(ref)
    need(sum(((len(raw)+phase.unit-1)//phase.unit)*phase.unit for _,raw in records)<=phase.charge,
         'original_control_charge_cannot_cover_DATA_stages')
    return records,state,ref


def write_initial_stages(phase):
    """Real pending-first bounded DATA stages only; publish remains unsupported.

    Deliberately does not call legacy unchecked promote/binding publishers.
    Existing stages/pending are never retried, replaced or deleted. Caller must
    explicitly reconcile via a new guarded create-only publisher before any
    binding/config/admission; all directory/MFT positive growth remains unknown.
    """
    need(type(phase) is Phase and phase.seal is SEAL and not phase.attempted,
         'single_initial_attempt_no_retry')
    phase.attempted=True
    try:
        records,state,ref=initial_records(phase)
        # All bounded path preparation precedes the final original checks.
        for name,_ in records:
            target=phase.cp.path/name;plain(target)
            need(not target.exists(),'initial_stage_conflict_retained')
        native=NativeFile()
        allocated=0
        for ordinal,(name,raw) in enumerate(records):
            target=phase.cp.path/name
            bound=((len(raw)+phase.unit-1)//phase.unit)*phase.unit
            allocated+=native_new(native,phase,target,raw,bound)
            if ordinal==0:phase.pending_raw=raw
        phase.check()
        phase.staged=True
        return dict(schema='bounded_initial_control_DATA_stages_v1',stage_count=MAX_FILES,
            mutating_syscall_count=phase.mutations,actual_DATA_allocated_bytes=allocated,
            original_control_charge_retained_bytes=phase.charge,pending_first=True,
            head_published=False,binding_published=False,original_state_sha256=c.digest(state),
            reference=ref,positive_filesystem_metadata_bound_bytes=None,
            execution_eligible=False,new_admission=False,refund=False,retry=False)
    except BaseException as error:
        if phase.first_error is None:phase.first_error=error
        raise



def publish_initial_stages(phase):
    """Two create-only native publishes, with original pending retained.

    This commits the exact prepared binding/head without cleanup or config
    adoption. The original unresolved marker stays occupied until a separate
    exact source-controlled cleanup is available. No old record is removed.
    """
    need(type(phase) is Phase and phase.seal is SEAL and phase.staged
         and not phase.published and phase.first_error is None,'single_staged_publish_required')
    phase.published=True  # occupy before any fallible preparation/syscall
    try:
        need(os.name=='nt','native_Windows_publication_required')
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        move=kernel.MoveFileExW
        move.argtypes=[w.LPCWSTR,w.LPCWSTR,w.DWORD];move.restype=w.BOOL
        publications=[('.binding-'+c.digest(phase.binding)+'.stage','binding.json',c.encoded(phase.binding)),
            ('.head-forward-'+c.digest(phase.prepared_reference)+'.tmp','checkpoint.json',c.encoded(phase.prepared_reference))]
        for source_name,final_name,raw in publications:
            source=phase.cp.path/source_name;final=phase.cp.path/final_name
            plain(source);plain(final)
            need(phase.records.get(source_name)==raw and phase.cp.read(source_name)==raw
                 and not final.exists(),'create_only_original_stage_CAS')
            source_text,final_text=str(source),str(final)
            phase.before_mutation()
            # WRITE_THROUGH only. No REPLACE_EXISTING or copy fallback: a late
            # unknown final is retained, not overwritten or classified ours.
            need(move(source_text,final_text,8),'create_only_publication_UNKNOWN')
            if final_name=='binding.json':phase.expected_binding_raw=raw
            else:phase.expected_head_raw=raw
            phase.check()
        result=dict(schema='bounded_initial_control_create_only_publication_v1',
            checkpoint_head_sha256=c.digest(phase.prepared_reference),
            binding_sha256=c.digest(phase.binding),original_control_charge_retained_bytes=phase.charge,
            mutating_syscall_count=phase.mutations,pending_retained=True,
            pending_cleanup='REQUIRES_SEPARATE_EXACT_SOURCE_CONTROLLED_HANDLE',
            config_adopted=False,positive_filesystem_metadata_bound_bytes=None,
            execution_eligible=False,new_admission=False,refund=False,retry=False)
        c.encoded(result);phase.check()
        return result
    except BaseException as error:
        if phase.first_error is None:phase.first_error=error
        raise


EFFECTS_SHA='d69a09ba414737bf72d1d2772114fec60bc78e9204f9d9f9c8be7b1a93a75fbf'

def cleanup_initial_pending(phase):
    """Single exact-handle cleanup after original five-leaf publication.

    The shared read uses the retained DELETE handle, not original CRT rb.
    Unknown replacement is never removed. No refund/retry/config adoption.
    """
    if type(phase) is Phase and phase.seal is SEAL and phase.first_error is not None:
        raise phase.first_error
    need(type(phase) is Phase and phase.seal is SEAL and phase.published
         and phase.expected_head_raw is not None and not phase.cleanup_attempted
         and not phase.completed and phase.first_error is None,'single_exact_initial_cleanup_required')
    phase.cleanup_attempted=True
    held=None;first=None
    try:
        import qf_d_ft2026_8_result_effects as effects
        need(source_hash(effects)==EFFECTS_SHA,'original_existing_effects_source_changed')
        phase.check();native=effects.Native()
        held=effects.LockedFile(native,phase.cp.path/'pending.json',phase.pending_raw,phase)
        phase.locked_cleanup=held
        # All handle/path/preimage preparation before terminal original checks.
        flag=ctypes.c_int(1);pointer=ctypes.byref(flag);size=ctypes.sizeof(flag)
        held.verify();phase.before_mutation()
        need(native.k.SetFileInformationByHandle(held.handle,4,pointer,size),
             'exact_initial_pending_disposition_UNKNOWN')
        held.deleted=True
    except BaseException as error:first=error
    finally:
        if held is not None:
            try:held.close()
            except BaseException as error:
                if first is None:first=error
        phase.locked_cleanup=None
    if held is not None and held.deleted:
        # Native disposition may have succeeded even if close/terminal checks
        # fail. Keep that truthful observation; all positive charge survives.
        phase.marker_removed=True
    if first is not None:
        if phase.first_error is None:phase.first_error=first
        raise phase.first_error
    try:
        phase.check()
        result={'schema':'bounded_initial_control_exact_pending_cleanup_v2',
            'pending_removed_by_exact_handle':phase.marker_removed,
            'checkpoint_head_sha256':c.digest(phase.prepared_reference),
            'binding_sha256':c.digest(phase.binding),
            'original_control_charge_retained_bytes':phase.charge,
            'mutating_syscall_count':phase.mutations,
            'config_adopted':False,'new_admission':False,'execution_eligible':False,
            'refund':False,'retry':False,'positive_filesystem_metadata_bound_bytes':None}
        c.encoded(result);phase.check()
        need(source_hash(effects)==EFFECTS_SHA,'terminal_existing_effects_source_changed')
        phase.final_clock(datetime.now(timezone.utc));phase.completed=True
        return result
    except BaseException as error:
        if phase.first_error is None:phase.first_error=error
        raise phase.first_error
