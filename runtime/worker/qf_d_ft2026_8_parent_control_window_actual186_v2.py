"""Finite original-parent C control directory custody for selected D research.

Actual original active/runtime/log/queue sinks must physically stay on C. Keep
C ancestors open without WRITE/DELETE sharing through this call-private phase;
no ACL change, mkdir, sweep, new ledger or global monkeypatch. This is not full
D-writer authority or a pending/replay producer. D controls require mediation.
"""
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path,PureWindowsPath
from types import MethodType,FunctionType,CodeType
import ast,ctypes,hashlib,logging,os,re,sys,time
from logging.handlers import RotatingFileHandler
import qf_d_maintenance_source_reader_v1 as reader

FIELDS=('config_path','work_dir','evidence_dir','log_dir','outbox_dir','evidence_outbox_dir','result_outbox_dir',
    '_active_task_state_path','_runtime_identity_path','_installed_identity_path','_instance_lock_path')
METHODS=('_setup_logging','_write_active_task_state','_research_d_atomic_active_state','_write_runtime_identity')
ORIGINAL=object()


def need(ok,why):
    if not ok:raise ValueError('D_FT_parent_window:'+why)


def dos(value):
    if value.startswith('\\\\?\\'):value=value[4:]
    p=PureWindowsPath(value)
    need(type(value) is str and p.is_absolute() and p.drive.upper()=='C:' and
        '..' not in p.parts and all(':' not in part for part in p.parts[1:]),'actual_C_control_path_required')
    return str(p)


def control_path(value):
    # Original Worker configuration can use relative work/log/outbox paths.
    # Resolve using its actual process cwd, then verify every native ancestor;
    # a descriptor string is never a C-drive physical-existence proof.
    value=str(value)
    if not PureWindowsPath(value).is_absolute():value=str(Path(value).absolute())
    return dos(value)


def source(worker):
    methods=[getattr(worker,k) for k in METHODS]
    need(all(type(v) is MethodType and v.__self__ is worker and type(v.__func__) is FunctionType for v in methods),
        'actual_original_parent_methods_required')
    paths={Path(v.__func__.__code__.co_filename).absolute() for v in methods};need(len(paths)==1,'one_original_parent_source')
    path=paths.pop();raw=reader.bounded_bytes(path,1024*1024);sha=hashlib.sha256(raw).hexdigest()
    need(sha==worker._runtime_source_hash,'actual_executing_parent_source_CHANGED')
    klass=reader._class_code(compile(raw,str(path),'exec',dont_inherit=True))
    codes={v.co_name:v for v in klass.co_consts if isinstance(v,CodeType)}
    modules={v.__func__.__module__ for v in methods};need(len(modules)==1,'original_parent_namespace')
    module=sys.modules.get(modules.pop())
    need(module is not None and Path(module.__file__).absolute()==path and all(v.__func__.__globals__ is vars(module) and
        reader.code_identity(v.__func__.__code__)==reader.code_identity(codes[n])
        for n,v in zip(METHODS,methods)),'original_parent_loaded_body_CHANGED')
    atomic=vars(module).get('atomic_write_json');top={v.co_name:v for v in compile(raw,str(path),'exec',dont_inherit=True).co_consts if isinstance(v,CodeType)}
    need(type(atomic) is FunctionType and atomic.__globals__ is vars(module) and
        reader.code_identity(atomic.__code__)==reader.code_identity(top['atomic_write_json']),
        'original_atomic_control_body_CHANGED')
    return {str(path):sha}


class Native:
    def __init__(self):
        need(os.name=='nt','Windows_native_required')
        from ctypes import wintypes as w
        self.w=w;self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE];self.k.CreateFileW.restype=w.HANDLE
        self.k.GetFinalPathNameByHandleW.argtypes=[w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD];self.k.GetFinalPathNameByHandleW.restype=w.DWORD
        self.k.GetFileAttributesW.argtypes=[w.LPCWSTR];self.k.GetFileAttributesW.restype=w.DWORD
        self.k.GetFileInformationByHandleEx.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]
        self.k.GetFileInformationByHandleEx.restype=w.BOOL
        self.k.CloseHandle.argtypes=[w.HANDLE];self.k.CloseHandle.restype=w.BOOL
        self.k.GetFileType.argtypes=[w.HANDLE];self.k.GetFileType.restype=w.DWORD
        self.k.GetVolumeNameForVolumeMountPointW.argtypes=[w.LPCWSTR,w.LPWSTR,w.DWORD]
        self.k.GetVolumeNameForVolumeMountPointW.restype=w.BOOL
    def directory(self,path):
        attrs=self.k.GetFileAttributesW(path)
        need(attrs!=0xffffffff and attrs&0x10 and not attrs&0x400,'existing_plain_C_ancestor_required')
        # Read attributes only; disallow concurrent WRITE/DELETE opens on the
        # retained directory. Child file creation is not directory-handle I/O.
        handle=self.k.CreateFileW(path,0x80,1,None,3,0x02200000,None)
        need(handle not in (None,ctypes.c_void_p(-1).value),'C_directory_window_open_UNKNOWN')
        try:
            self.directory_tag(handle)
            actual=self.final(handle);need(PureWindowsPath(actual)==PureWindowsPath(path),'physical_C_ancestor_alias_UNKNOWN')
            return handle
        except BaseException:
            self.k.CloseHandle(handle);raise
    def directory_tag(self,handle):
        class Tag(ctypes.Structure):
            _fields_=[('attributes',self.w.DWORD),('tag',self.w.DWORD)]
        value=Tag()
        need(self.k.GetFileInformationByHandleEx(handle,9,ctypes.byref(value),ctypes.sizeof(value)),
            'held_C_directory_tag_UNKNOWN')
        need(value.attributes&0x10 and not value.attributes&0x400 and value.tag==0,
            'held_C_directory_reparse_or_type_UNKNOWN')
    def final(self,handle):
        buffer=ctypes.create_unicode_buffer(1024);n=self.k.GetFinalPathNameByHandleW(handle,buffer,1024,0)
        need(0<n<1024,'native_final_control_path_UNKNOWN');return dos(buffer.value)
    def stream(self,stream):
        import msvcrt
        handle=msvcrt.get_osfhandle(stream.fileno());kind=self.k.GetFileType(handle)
        if kind in (2,3):return 'CONSOLE_OR_PIPE_IMMEDIATE_EFFECT_ONLY'
        need(kind==1,'native_console_handle_UNKNOWN');self.final(handle)
        need(self.handle_volume(handle)!=self.mounted_volume('D:\\'),'control_stream_shares_D_volume_UNKNOWN')
        return 'PHYSICAL_C_FILE'
    def mounted_volume(self,drive):
        buffer=ctypes.create_unicode_buffer(1024)
        need(self.k.GetVolumeNameForVolumeMountPointW(drive,buffer,1024),'native_volume_identity_UNKNOWN')
        return self.volume_name(buffer.value)
    def volume_name(self,value):
        match=re.match(r'^\\\\\?\\(Volume\{[0-9a-fA-F-]{36}\})\\',value)
        need(match is not None,'native_volume_GUID_UNKNOWN');return match.group(1).casefold()
    def handle_volume(self,handle):
        buffer=ctypes.create_unicode_buffer(1024)
        n=self.k.GetFinalPathNameByHandleW(handle,buffer,1024,1)
        need(0<n<1024,'native_control_volume_UNKNOWN');return self.volume_name(buffer.value)
    def close(self,handle):need(self.k.CloseHandle(handle),'C_window_close_UNKNOWN')

_NATIVE_CLASS=Native


def native_binding(value):
    need(Native is _NATIVE_CLASS and type(value) is _NATIVE_CLASS and
        not any(n in vars(value) for n in ('__init__','directory','directory_tag','final','stream','close','mounted_volume','volume_name','handle_volume')),'actual_native_C_reader_CHANGED')
    raw=reader.bounded_bytes(__file__,128*1024)
    compiled=compile(raw,__file__,'exec',dont_inherit=True)
    code=next(v for v in compiled.co_consts if isinstance(v,CodeType) and v.co_name=='Native')
    codes={v.co_name:v for v in code.co_consts if isinstance(v,CodeType)}
    for n in ('__init__','directory','directory_tag','final','stream','close','mounted_volume','volume_name','handle_volume'):
        fn=vars(_NATIVE_CLASS)[n]
        need(type(fn) is FunctionType and fn.__globals__ is globals() and
            reader.code_identity(fn.__code__)==reader.code_identity(codes[n]),'native_C_body_CHANGED')
    return hashlib.sha256(raw).hexdigest()


def paths(worker):
    values={k:control_path(getattr(worker,k)) for k in FIELDS}
    work=PureWindowsPath(values['work_dir']);out=PureWindowsPath(values['outbox_dir'])
    need(PureWindowsPath(values['_active_task_state_path'])==work/'active_task_state.json' and
        PureWindowsPath(values['_runtime_identity_path'])==work/'worker_runtime_identity.json' and
        PureWindowsPath(values['_installed_identity_path'])==work/'installed_package_identity.json' and
        PureWindowsPath(values['_instance_lock_path'])==work/(worker.node_id+'.worker.instance.lock') and
        PureWindowsPath(values['evidence_outbox_dir'])==out/'evidence' and
        PureWindowsPath(values['result_outbox_dir'])==out/'results','original_control_layout_CHANGED')
    return values


def handlers(worker):
    need(type(worker.logger) is logging.Logger,'actual_logging_tree_required')
    node=worker.logger;seen=set();result=[]
    setup=worker._setup_logging.__func__
    nested={v.co_name:v for v in setup.__code__.co_consts if isinstance(v,CodeType)}
    for _ in range(8):
        need(id(node) not in seen,'logging_tree_cycle');seen.add(id(node))
        for handler in node.handlers:
            if type(handler) is RotatingFileHandler:
                path=dos(handler.baseFilename)
                need(PureWindowsPath(path).parent==PureWindowsPath(control_path(worker.log_dir)) and
                    262144<=handler.maxBytes<=128*1024**2 and 1<=handler.backupCount<=20,'bounded_original_C_log_required')
                # The actual Worker uses gzip rotation, not the default rename
                # rotator. Preserve its received body and C-target derivation.
                for field,code in (('rotator',nested['_gzip_rotator']),('namer',nested['<lambda>'])):
                    fn=getattr(handler,field)
                    need(type(fn) is FunctionType and fn.__globals__ is setup.__globals__ and not fn.__closure__ and
                        reader.code_identity(fn.__code__)==reader.code_identity(code),
                        'original_C_rotation_body_CHANGED')
                result.append(('C_rotating_log',handler,path))
            elif type(handler) is logging.StreamHandler and handler.stream in (sys.stdout,sys.stderr):
                # A pipe/console export is not a physical D-file write in this
                # process. This does not prove the downstream consumer's sink.
                result.append(('original_console_or_pipe',handler,handler.stream))
            else:need(False,'logging_sink_UNSUPPORTED')
        if not node.propagate or node.parent is None:break
        node=node.parent
    else:need(False,'logging_ancestor_bound')
    return result


class Window:
    def __init__(self,worker):
        self.worker=worker;self.identity=(worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)
        self.values=paths(worker);self.handlers=handlers(worker);self.pins=source(worker)
        self.handles=[];self.native=Native();self.native_source=native_binding(self.native);self.closed=False;self.error=None;self.cleanup_complete=False
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic();self.last=self.tick
        directories=set()
        directory_fields={'work_dir','evidence_dir','log_dir','outbox_dir','evidence_outbox_dir','result_outbox_dir'}
        for name,value in self.values.items():
            target=PureWindowsPath(value) if name in directory_fields else PureWindowsPath(value).parent
            directories.update(str(p) for p in (target,*target.parents))
        need(len(directories)<=64,'C_directory_window_bound')
        try:
            self.D_volume=self.native.mounted_volume('D:\\')
            for path in sorted(directories,key=lambda p:len(PureWindowsPath(p).parts)):
                self.handles.append((path,self.native.directory(path)))
            self.check()
        except BaseException as error:
            self.error=error;self.close();raise error
    def check(self):
        need(not self.closed,'closed_window')
        need(paths(self.worker)==self.values and handlers(self.worker)==self.handlers,'original_control_paths_CHANGED')
        for path,handle in self.handles:
            self.native.directory_tag(handle)
            need(PureWindowsPath(self.native.final(handle))==PureWindowsPath(path),'retained_C_directory_CHANGED')
            need(self.native.handle_volume(handle)!=self.D_volume,'C_controls_share_D_volume_UNKNOWN')
        for kind,handler,path_or_stream in self.handlers:
            if kind=='original_console_or_pipe':self.native.stream(path_or_stream)
            elif handler.stream is not None:
                need(self.native.stream(handler.stream)=='PHYSICAL_C_FILE','rotating_log_handle_not_C')
        need(source(self.worker)==self.pins,'original_control_source_CHANGED')
        need(native_binding(self.native)==self.native_source,'native_control_source_CHANGED')
        now=datetime.now(timezone.utc);tick=time.monotonic()
        need((self.worker._runtime_instance_id,self.worker._runtime_source_hash,self.worker.node_id)==self.identity and
            now>=self.started and self.last<=tick and tick-self.tick<=2400,'terminal_actual_identity_or_clock')
        self.last=tick
    def close(self):
        if self.closed:return
        for index in reversed(range(len(self.handles))):
            path,handle=self.handles[index]
            try:
                self.native.close(handle)
                self.handles.pop(index)  # Only confirmed CloseHandle removes custody.
            except BaseException as error:
                if self.error is None:self.error=error
        self.closed=True
        self.cleanup_complete=not self.handles
        if self.error is not None:raise self.error
    def __enter__(self):return self
    def __exit__(self,t,v,b):
        if v is not None and self.error is None:self.error=v
        self.close()
    def observation(self):
        self.check();return {'schema':'original_parent_control_C_directory_window_v1','C_path_count':len(self.values),
            'C_retained_directory_count':len(self.handles),'original_parent_source_pins':deepcopy(self.pins),
            'known_parent_control_targets_outside_eleven_D_roots':True,
            'native_control_volumes_distinct_from_D':True,
            'native_C_directory_window_qualified':True,'D_parent_sink_mediation':False,
            'downstream_pipe_sink_coverage':'UNKNOWN','external_pending_complete':False,
            'full_D_writer_coverage':False,'execution_eligible':False}


def actual(io):
    value=getattr(io,'_ft_parent_C_control_window',None)
    need(type(value) is Window and value.worker is io.worker and not value.closed,
        'actual_call_private_parent_window_required')
    value.check();return value
