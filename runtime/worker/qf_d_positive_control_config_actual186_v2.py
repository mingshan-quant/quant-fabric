"""Source-owned original C config body with mutation-time custody guards.

The original descriptor/ReplaceFile contract is retained; this is a new adapter,
not unchanged vendor code. No fullD/native qualification or IO is manufactured.
"""
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path,PureWindowsPath
import ctypes,hashlib,os,time
import qf_d_positive_control_writer_actual186_v4 as control
from qf_d_storage.checkpoint import plain

CONTROL_SHA='c8e194a97b8f20856468bf98cc3214de479925d7adca04070cff672e906684cc'
ORIGIN_SHA='3d19280b6cfae26745a19a26dd29b1f656b0300577c527c150e47ae06e9fb3bd'
SEAL=object()
MAX_MUTATIONS=4  # C CREATE_NEW, WriteFile, FlushFileBuffers, ReplaceFileW


def need(ok,reason):control.need(ok,'config:'+reason)


class ConfigPhase:
    def __init__(self,actual_completed_control,disk,changed):
        p=actual_completed_control
        need(type(p) is control.Phase and p.seal is control.SEAL and p.completed
            and p.marker_removed and p.first_error is None,'actual_completed_initial_control_required')
        need(type(disk) is dict and type(changed) is bytes and 0<len(changed)<=control.original.origin.MAX_CONFIG
            and changed==control.original.config_bytes(disk,p.binding)
            and hashlib.sha256(changed).hexdigest()==p.config_after,'original_exact_changed_config_required')
        self.seal=SEAL;self.control=p;self.worker=p.worker;self.disk=deepcopy(disk);self.raw=changed
        self.path=Path(self.worker.config_path)
        # The actual held C Window checks this same exact original config path.
        need(PureWindowsPath(str(self.path))==PureWindowsPath(p.C_window.values['config_path']),
             'actual_original_C_config_path_required')
        mark=p.prepared_state[control.original.FIELD]
        need(mark['expected_config_before_sha256']==p.config_before
            and mark['expected_config_after_sha256']==p.config_after,'actual_durable_config_CAS_identity_required')
        self.before=p.config_before;self.after=p.config_after
        self.transaction=control.c.digest(p.binding)
        self.temp=self.path.with_name('.'+self.path.name+'.D-first-'+self.transaction+'.tmp')
        self.backup=self.path.with_name('.'+self.path.name+'.D-first-'+self.transaction+'.before')
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic()
        self.own_sha=control.source_hash(__import__(__name__))
        self.snapshot=(deepcopy(p.binding),deepcopy(p.prepared_state),deepcopy(p.prepared_reference),
                       p.expected_head_raw,p.expected_binding_raw,deepcopy(p.context))
        self.attempted=False;self.mutations=0;self.replaced=False;self.first_error=None
        self.check()

    def check(self):
        if self.first_error is not None:raise self.first_error
        p=self.control
        try:
            need(self.seal is SEAL and type(p) is control.Phase and p.seal is control.SEAL
                and p.completed and p.marker_removed and p.first_error is None,
                'completed_control_identity_changed')
            need(self.snapshot==(p.binding,p.prepared_state,p.prepared_reference,
                p.expected_head_raw,p.expected_binding_raw,p.context),'original_control_inputs_changed')
            p.window.observation();p.C_window.observation()
            with self.worker._research_d_state_lock:
                with p.owner.guard(p.task) as actual:
                    p.host.recheck()
                    control.original.check_context(p.context,p.owner.scope,p.task,p.C_window.D_volume)
            p.host.recheck();plain(p.cp.path/'pending.json')
            need(not (p.cp.path/'pending.json').exists(),'unknown_initial_pending_retained')
            need(p.cp.load()==(p.prepared_state,control.c.digest(p.prepared_reference))
                 and p.cp.read('binding.json')==p.expected_binding_raw,'original_completed_checkpoint_changed')
            p.history_check();p.pins()
            need(control.source_hash(control)==CONTROL_SHA and
                control.source_hash(control.original.origin)==ORIGIN_SHA and
                control.source_hash(__import__(__name__))==self.own_sha,'config_source_changed')
            need(p.identity==(self.worker._runtime_instance_id,self.worker._runtime_source_hash,self.worker.node_id)
                 and Path(self.worker.config_path)==self.path,'actual_worker_or_config_path_changed')
            self.boundary=deepcopy(actual);self.clock()
        except BaseException as error:
            if self.first_error is None:self.first_error=error
            raise self.first_error

    def clock(self):
        now=datetime.now(timezone.utc);p=self.control
        need(p.started<=self.started<=now and 0<=time.monotonic()-p.tick<=5
             and now<control.c.instant(self.boundary['lease_expires_at']),
             'terminal_actual_clock_or_lease')
        p.history.final_clock(now)
        need(control.c.fence_covers(p.context['all_writer_fence'],p.owner.scope,now.isoformat(),now.isoformat()),
             'terminal_project_window')
        exclusion=p.context['config_writer_exclusion']
        need(control.c.instant(exclusion['start'])<=now<=control.c.instant(exclusion['end']),
             'terminal_config_window')
        need(control.c.v2.business_window(now.isoformat(),p.binding['adopted_at'])['start']==
             control.c.v2.business_window(p.started.isoformat(),p.binding['adopted_at'])['start'],
             'terminal_business_day')

    def effect(self):
        need(self.mutations<MAX_MUTATIONS,'finite_config_effect_limit')
        self.check();self.mutations+=1;self.clock()


def replace_config(phase):
    need(type(phase) is ConfigPhase and phase.seal is SEAL and not phase.attempted
         and phase.first_error is None,'single_actual_config_attempt_required')
    phase.attempted=True
    first=None;handle=None
    try:
        need(os.name=='nt','native_original_C_config_required')
        origin=control.original.origin
        need(origin.digest(origin.b.read(phase.path,origin.MAX_CONFIG))==phase.before,
             'original_config_preimage_changed')
        for p in (phase.temp,phase.backup):
            plain(p);need(not p.exists(),'existing_original_config_stage_or_backup_retained')
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        security=ctypes.WinDLL('advapi32',use_last_error=True)
        get_security=security.GetFileSecurityW
        get_security.argtypes=[w.LPCWSTR,w.DWORD,w.LPVOID,w.DWORD,ctypes.POINTER(w.DWORD)]
        get_security.restype=w.BOOL
        required=w.DWORD();get_security(str(phase.path),7,None,0,ctypes.byref(required))
        need(0<required.value<=65536,'original_config_security_bound')
        descriptor=ctypes.create_string_buffer(required.value)
        need(get_security(str(phase.path),7,descriptor,len(descriptor),ctypes.byref(required)),
             'original_config_security_unproven')
        class Attributes(ctypes.Structure):
            _fields_=[('length',w.DWORD),('descriptor',w.LPVOID),('inherit',w.BOOL)]
        attrs=Attributes(ctypes.sizeof(Attributes),ctypes.cast(descriptor,w.LPVOID),False)
        create=kernel.CreateFileW
        create.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.POINTER(Attributes),w.DWORD,w.DWORD,w.HANDLE]
        create.restype=w.HANDLE
        write=kernel.WriteFile;write.argtypes=[w.HANDLE,w.LPCVOID,w.DWORD,ctypes.POINTER(w.DWORD),w.LPVOID];write.restype=w.BOOL
        flush=kernel.FlushFileBuffers;flush.argtypes=[w.HANDLE];flush.restype=w.BOOL
        close=kernel.CloseHandle;close.argtypes=[w.HANDLE];close.restype=w.BOOL
        replace=kernel.ReplaceFileW
        replace.argtypes=[w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,w.DWORD,w.LPVOID,w.LPVOID];replace.restype=w.BOOL
        text=str(phase.temp);data=ctypes.create_string_buffer(phase.raw);count=w.DWORD();count_ptr=ctypes.byref(count)
        phase.effect();handle=create(text,0xc0000000,0,ctypes.byref(attrs),1,0x80200000,None)
        need(handle not in (None,ctypes.c_void_p(-1).value),'original_private_config_create_UNKNOWN')
        # Actual held C ancestry and native final path/volume are required for
        # this exact new file. A D target cannot borrow the config C contract.
        need(PureWindowsPath(phase.control.C_window.native.final(handle))==PureWindowsPath(text)
             and phase.control.C_window.native.handle_volume(handle)!=phase.control.C_window.D_volume,
             'actual_config_temp_not_original_C')
        info=control.NativeFile();allocated,logical=info.info(handle)
        need(logical==0,'original_config_new_file_not_empty')
        phase.effect();need(write(handle,data,len(phase.raw),count_ptr,None) and count.value==len(phase.raw),
                            'original_config_short_write_UNKNOWN')
        phase.effect();need(flush(handle),'original_config_flush_UNKNOWN')
        allocated,logical=info.info(handle);need(logical==len(phase.raw),'original_config_size_CHANGED')
        need(close(handle),'original_config_close_UNKNOWN');handle=None
        need(origin.b.read(phase.temp,origin.MAX_CONFIG)==phase.raw and
             origin.digest(origin.b.read(phase.path,origin.MAX_CONFIG))==phase.before,
             'original_config_CAS_changed_before_replace')
        plain(phase.path);plain(phase.backup);need(not phase.backup.exists(),'original_config_backup_appeared')
        path_text,temp_text,backup_text=str(phase.path),str(phase.temp),str(phase.backup)
        phase.effect();need(replace(path_text,temp_text,backup_text,0,None,None),'original_config_replace_UNKNOWN')
        phase.replaced=True
        need(origin.b.read(phase.path,origin.MAX_CONFIG)==phase.raw and
             origin.digest(origin.b.read(phase.backup,origin.MAX_CONFIG))==phase.before,
             'original_config_readback_CHANGED')
        phase.check()
        result={'schema':'bounded_original_C_first_config_replace_v1','config_postimage_sha256':phase.after,
            'original_config_backup_retained':True,'config_adopted':True,
            'original_control_charge_retained_bytes':phase.control.charge,'C_mutating_syscall_count':phase.mutations,
            'research_IO_attached':False,'execution_eligible':False,'new_admission':False,'refund':False,'retry':False,
            'positive_D_filesystem_metadata_bound_bytes':None}
        control.c.encoded(result);phase.check();phase.clock()
        return result
    except BaseException as error:first=error
    finally:
        if handle is not None:
            try:need(kernel.CloseHandle(handle),'original_config_cleanup_close_UNKNOWN')
            except BaseException as error:
                if first is None:first=error
    if phase.first_error is None:phase.first_error=first
    raise phase.first_error
