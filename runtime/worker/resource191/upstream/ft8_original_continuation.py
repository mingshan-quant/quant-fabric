"""Parent-owned selected export consumer; no new D/RAM/research admission.

Existing admitted STARTED task, sealed engine2 guard, real owned Job and CP
remain mandatory. A dedicated binary stdout carries four finite original exports/audit.
Only this new selector binds a private write-restricted factory to the original Job. The selected child refuses audited Python writes before setup/constructor;
native/direct/inherited-descriptor effects and external writers remain UNKNOWN.
"""
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from pathlib import Path
import ctypes,hashlib,json,math,os,secrets,stat,subprocess,time
import qf_d_ft2026_8_storage as ft
import qf_d_ft2026_8_child_restricted as child
import qf_d_windows_ft_child_token as restricted
import qf_d_ft_child_scope_binding as scope_binding
import qf_d_ft_metadata_audit_continuation as audit
import qf_d_export_pipe_protocol_audit as wire
import qf_d_export_pipe_channel as channel
import qf_process_scope as jobs
import qf_deterministic_preengine as engine
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import MAX_RECORD,plain
import qf_d_day_charge as day
from qf_d_project_owned_writer import checkpoint_custody
from qf_research_d_io import input_identity,ResearchDIO

MAX_LOG=256*1024
MAX_SECONDS=1800
PROCESS_SHA='1eabb6414d3765dd8672d39c7af9a21131d24f5ecc65cc35bc68b4b38de7bbc5'
ENGINE_SHA='5cd3b517e87d36e9d2fc7b6d5b7f2a9b44b26062bb38defbe057a363079a3429'
WIRE_SHA='5d212187f8ebcf246d42bba677ed4021ad87562a13134abc5266b35c39a1c1ab'
TOKEN_SHA='294d4a0bb4f6626994e03f357efcea48a13948777a868bb5c1f94d230c784f4d'
BINDING_SHA='d84e22539a8ca4ec050e7bcca46136d595aa0be4978848bfd4c94abf1f82100e'
CHANNEL_SHA='dcc922c619ebc6b2d056dadf4276579d2cb97a971eb4f7d5fcdbf78962d523bd'

def need(ok,code):ft.need(ok,'child_parent:'+code)

def runtime_pins():
    expected={jobs.__file__:PROCESS_SHA,engine.__file__:ENGINE_SHA,
        wire.__file__:WIRE_SHA,channel.__file__:CHANNEL_SHA,
        restricted.__file__:TOKEN_SHA,scope_binding.__file__:BINDING_SHA}
    need(all(ft.source_pin(p)==sha for p,sha in expected.items()),'sealed_runtime_sources_changed')
    expected[__file__]=ft.source_pin(__file__)
    expected[child.__file__]=ft.source_pin(child.__file__)
    expected[audit.__file__]=ft.source_pin(audit.__file__)
    return expected

def executable_reference(path):
    """Observe the actual original-layout image; no supplied hash authority.

    This pins this finite operation only. It does not establish Windows loaded
    qualification or a protected writer window for unknown external writers.
    """
    p=Path(path)
    need(p.is_absolute() and p.resolve(strict=True)==p,'physical_original_executable')
    for ancestor in (p,*p.parents):
        info=ancestor.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,
            'executable_reparse_path')
    before=p.lstat();shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=restricted.MAX_IMAGE,
        'executable_source_bound')
    digest=hashlib.sha256();total=0
    with p.open('rb',buffering=0) as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'executable_open_changed')
        while total<=restricted.MAX_IMAGE:
            block=stream.read(min(256*1024,restricted.MAX_IMAGE+1-total))
            if not block:break
            total+=len(block);digest.update(block)
        need(total<=restricted.MAX_IMAGE and shape(os.fstat(stream.fileno()))==shape(before),
            'executable_read_changed_or_bound')
    need(shape(p.lstat())==shape(before) and total==before.st_size,'executable_path_changed')
    reference={'sha256':digest.hexdigest(),'size_bytes':total}
    restricted.image_identity(str(p),reference)
    return {'path':str(p),'reference':reference}

def install_restricted_scope(scope,io,guard,executable):
    """One exact original Job and eleven original persistent roots only."""
    need(type(scope) is jobs.ProcessScope and scope.engine2_guard is guard and
        engine.is_engine2_launch_guard(guard),'same_sealed_original_scope_guard')
    need(isinstance(io,ResearchDIO) and io.scope==io.owner.scope and
        io.scope_hash==c.scope_identity(io.scope),'original_eleven_scope_binding')
    roots=tuple(io.scope['persistent_roots'])
    need(len(roots)==11 and len(set(roots))==11,'complete_original_eleven_roots')
    restricted.image_identity(executable['path'],executable['reference'])
    factory=restricted.Factory(guard=guard,eleven_roots=roots,executable=executable['reference'])
    scope_binding.install(scope,jobs,factory)
    return factory

class AuditReceiver(channel.Receiver):
    """Same fixed channel clocks/poison; explicit four-payload decoder only."""
    def __init__(self,expected,*,deadline_monotonic,monotonic=time.monotonic):
        from types import FunctionType
        namespace=dict(channel.Receiver.__init__.__globals__);namespace['Decoder']=wire.Decoder
        scoped=FunctionType(channel.Receiver.__init__.__code__,namespace,'audit_receiver_init',channel.Receiver.__init__.__defaults__)
        scoped.__kwdefaults__=channel.Receiver.__init__.__kwdefaults__
        scoped(self,expected,deadline_monotonic=deadline_monotonic,monotonic=monotonic)
    def eof(self):
        self._check()
        try:
            channel.require(not self.eof_seen,'duplicate_EOF')
            channel.require(self.decoder.inventory is not None and self.decoder.index==4,'partial_frame_at_EOF')
            self._check();self.eof_seen=True
        except BaseException as exc:self._poison(exc);raise

def audit_native_write(native, target, payload, bound, terminal):
    """Source-backed original exclusive native operations, bounded export only.

    Preparation precedes a real source-owned phase check at each data mutation.
    Closing a handle is mandatory cleanup and cannot erase the first failure.
    The original frozen NativeFile/128 KiB other consumers are never changed.
    """
    need(type(terminal) is AuditPhase, 'source_owned_terminal_phase_required')
    need(type(payload) is bytes and 0 < len(payload) <= wire.MAX_PAYLOAD and (type(bound) is int) and (len(payload) <= bound), 'native_export_payload_bound')
    target_text = str(target)
    amount = ctypes.c_int64(bound)
    amount_ptr = ctypes.byref(amount)
    amount_size = ctypes.sizeof(amount)
    raw = ctypes.create_string_buffer(payload)
    written = native.w.DWORD()
    written_ptr = ctypes.byref(written)
    terminal.check()
    handle = native.k.CreateFileW(target_text, 3221225472, 0, None, 1, 2149580800, None)
    c.require(handle not in (None, ctypes.c_void_p(-1).value), 'project_writer_exclusive_create_UNKNOWN')
    failure = None
    try:
        terminal.check()
        c.require(native.k.SetFileInformationByHandle(handle, 5, amount_ptr, amount_size), 'project_writer_preallocate_UNKNOWN')
        allocated, size = native.info(handle)
        c.require(0 <= allocated <= bound and size == 0, 'project_writer_native_allocation_exceeds_bound')
        terminal.check()
        c.require(native.k.WriteFile(handle, raw, len(payload), written_ptr, None) and written.value == len(payload), 'project_writer_short_write_UNKNOWN')
        terminal.check()
        c.require(native.k.FlushFileBuffers(handle), 'project_writer_flush_UNKNOWN')
        allocated, size = native.info(handle)
        c.require(0 <= allocated <= bound and size == len(payload), 'project_writer_readback_UNKNOWN')
    except BaseException as exc:
        failure = exc
    finally:
        try:
            c.require(native.k.CloseHandle(handle), 'project_writer_close_UNKNOWN')
        except BaseException as exc:
            if failure is None:
                failure = exc
    if failure is not None:
        raise failure
    terminal.check()
    return allocated

class AuditPhase:
    """Restriction tied to the actual original owner/CP, never caller authority."""

    def __init__(self, io, saved, boundary, charged, operation, ref, pins, strategy_hashes, total, started, tick, expires, token):
        self.io = io
        self.saved = saved
        self.boundary = boundary
        self.charged = charged
        self.operation = operation
        self.ref = ref
        self.pins = pins
        self.strategy_hashes = strategy_hashes
        self.total = total
        self.started = started
        self.tick = tick
        self.expires = expires
        self.token = token

    def check(self):
        io = self.io
        cp = io.checkpoint
        binding = audit.revalidate_parent_binding(io,self.ref['contract']['original_metadata_binding'])
        need(hashlib.sha256(audit.read_bound(binding['bundle_path'], audit.MAX_BUNDLE)).hexdigest() == binding['bundle_sha256'], 'phase_original_bundle_CHANGED')
        value = self.ref['contract']
        identity = value['input_sha256']
        with io.owner.guard(self.saved) as actual:
            need(actual == self.boundary, 'phase_actual_custody_changed')
            current, head = cp.load()
            plain(cp.path / 'pending.json')
            need(not (cp.path / 'pending.json').exists() and (current, head) == self.charged and (cp.load() == (current, head)), 'phase_pending_or_head_CHANGED')
            row = current.get(day.FIELD, {}).get('operations', {}).get(self.operation)
            need(type(row) is dict and row['input_sha256'] == identity and (row['boundary'] == self.boundary) and (row['bound_bytes'] >= self.total) and (row['charged_day'] == value['business_day']) and (row['terminal'] is False) and (self.token is io._ft_bounded_export_token) and (0 <= self.token['files'] <= 4), 'phase_same_aggregate_charge_required')
        need(ft.sources() == self.pins, 'phase_source_CHANGED')
        need(all((ft.source_pin(path) == sha for path, sha in self.strategy_hashes.items())), 'terminal_claimed_strategy_CHANGED')
        image=value['original_executable']
        restricted.image_identity(image['path'],image['reference'])
        day.check_research_validity(self.ref, io.scope_hash, self.operation, identity, actual)
        self.clock(actual)

    def clock(self, actual):
        """Pure final condition only; no serializer/source/CP/custody I/O."""
        now = datetime.now(timezone.utc)
        need(0 <= time.monotonic() - self.tick <= 30 and self.started <= now < self.expires and (now < c.instant(actual['lease_expires_at'])) and (day.day(now) == day.day(self.started)), 'phase_clock_lease_or_day_CHANGED')

class NativePipe:
    """Only this parent reads its anonymous child pipe; no blocking read loop."""
    def __init__(self,stream):
        need(os.name=='nt','Windows_pipe_required')
        import msvcrt
        from ctypes import wintypes as w
        self.w=w;self.handle=msvcrt.get_osfhandle(stream.fileno())
        self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.k.PeekNamedPipe.argtypes=[w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.c_void_p,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
        self.k.PeekNamedPipe.restype=w.BOOL
        self.k.ReadFile.argtypes=[w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
        self.k.ReadFile.restype=w.BOOL
    def poll(self):
        available=self.w.DWORD()
        if not self.k.PeekNamedPipe(self.handle,None,0,None,ctypes.byref(available),None):
            need(ctypes.get_last_error()==109,'native_pipe_query_UNKNOWN');return b''
        if available.value==0:return None
        size=min(available.value,65536);buf=ctypes.create_string_buffer(size);read=self.w.DWORD()
        need(self.k.ReadFile(self.handle,buf,size,ctypes.byref(read),None) and 0<read.value<=size,
            'native_pipe_read_UNKNOWN')
        return buf.raw[:read.value]

def send_root(proc,digest,pre,guard):
    """Single fixed handshake to a freshly created, parent-owned stdin pipe."""
    need(os.name=='nt' and wire._sha(digest) and digest!='0'*64,'native_root_handshake_required')
    import msvcrt
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL('kernel32',use_last_error=True);handle=msvcrt.get_osfhandle(proc.stdin.fileno())
    kernel.GetNamedPipeInfo.argtypes=[w.HANDLE,ctypes.POINTER(w.DWORD),ctypes.POINTER(w.DWORD),ctypes.POINTER(w.DWORD),ctypes.POINTER(w.DWORD)]
    kernel.GetNamedPipeInfo.restype=w.BOOL
    kernel.WriteFile.argtypes=[w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p];kernel.WriteFile.restype=w.BOOL
    flags=w.DWORD();outbound=w.DWORD();inbound=w.DWORD();instances=w.DWORD()
    need(kernel.GetNamedPipeInfo(handle,ctypes.byref(flags),ctypes.byref(outbound),ctypes.byref(inbound),ctypes.byref(instances))
        and outbound.value>=72,'native_handshake_pipe_capacity_UNKNOWN')
    # Fresh stdin, exactly one parent write, child has not started FT; this
    # fixed 72-byte frame fits the actual read-back anonymous pipe buffer.
    payload=child.HANDSHAKE+digest.encode('ascii');buf=ctypes.create_string_buffer(payload);written=w.DWORD();written_ptr=ctypes.byref(written)
    need(type(pre) is Precharge and engine.is_engine2_launch_guard(guard),'source_owned_handshake_guard_required')
    pre.launch_phase.check();guard();pre.launch_phase.clock(pre.boundary)
    failure=None
    try:need(kernel.WriteFile(handle,buf,len(payload),written_ptr,None) and written.value==len(payload),'native_handshake_short_write')
    except BaseException as exc:failure=exc
    finally:
        try:proc.stdin.close()
        except BaseException as exc:
            if failure is None:failure=exc
    if failure is not None:raise failure
    pre.launch_phase.check()

class Precharge:
    """Actual original CP positive allocation held even if child/pipe fails."""
    def __init__(self,io,timeout,*,metadata_binding,executable):
        need(isinstance(io,ResearchDIO),'original_ResearchDIO_required');self.io=io
        self.saved,self.root=ft.ControlledExport(io).context()
        self.executable=executable_reference(executable)
        self.audit_binding=audit.revalidate_parent_binding(io,metadata_binding)
        self.audit_target=Path(self.audit_binding['audit_path']);self.bundle_target=Path(self.audit_binding['bundle_path'])
        plain(self.audit_target);plain(self.bundle_target)
        need(self.audit_target.parent.is_dir() and not self.audit_target.exists(),'exclusive_original_audit_target')
        need(hashlib.sha256(audit.read_bound(self.bundle_target,audit.MAX_BUNDLE)).hexdigest()==self.audit_binding['bundle_sha256'],'original_bundle_CHANGED')
        ft.validate_derived_strategy_filename(self.saved['params'])
        need(self.saved['params'].get('D_ft_child_export')==child.MODE and
            type(self.saved['params']['D_ft_child_export']) is str,'explicit_original_task_selector')
        need(not hasattr(io,'_ft_bounded_export_token'),'export_operation_already_occupied')
        self.pins=ft.sources();self.child_pins=child.source_pins();self.extra=runtime_pins()
        self.extra.update({str(ft.ROOT/name):sha for name,sha in {**child.CLI_PINS,**child.DATA_PINS}.items()})
        self.extra[child.effects.__file__]=child.EFFECTS_SHA
        import qf_freqtrade_offline_metadata as metadata
        need(ft.source_pin(metadata.__file__)==child.OFFLINE_SHA,'original_offline_loader_source_changed')
        self.extra[metadata.__file__]=child.OFFLINE_SHA
        self.native=ft.NativeFile();self.unit=ft.native_allocation_unit()
        need(type(self.unit) is int and 512<=self.unit<=2*1024*1024 and self.unit&(self.unit-1)==0,'native_unit_UNKNOWN')
        self.bounds=[((limit+self.unit-1)//self.unit)*self.unit for limit in wire.PAYLOAD_LIMITS];self.total=sum(self.bounds)
        self.task_identity=input_identity(self.saved)
        self.identity=c.digest({'task_input_sha256':self.task_identity,'phase_contract':child.MODE})
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic()
        path=Path(io.active_path('userdir'))/'strategies'/self.saved['params']['strategy_file_name']
        plain(path);self.extra[str(path)]=self.saved['params']['strategy_file_sha256']
        need(ft.source_pin(path)==self.extra[str(path)],'claimed_strategy_source_changed')
        with checkpoint_custody(io,self.saved),io._guard() as boundary:
            self.boundary=deepcopy(boundary);state,_=io.checkpoint.load();record=state['reservations'].get(self.saved['task_id'])
            need(type(record) is dict and record.get('status')=='STARTED' and record.get('claim_id')==boundary['claim_id'] and
                record.get('generation')==boundary['generation'] and record.get('request',{}).get('input_sha256')==self.task_identity,
                'original_STARTED_reservation_required')
            metadata=12*((MAX_RECORD+8192+self.unit-1)//self.unit)*self.unit+16*self.unit
            need(all(type(record['request'].get(k)) is int and record['request'][k]>=self.total+metadata for k in
                ('persistent_growth_bound_bytes','peak_bound_bytes')),'original_task_bounds_do_not_cover_child_export')
            self.expires=min(c.instant(boundary['lease_expires_at']),self.started+timedelta(seconds=timeout+2))
            value={'schema':'original_owned_file_budget_v2','source_contract':child.MODE,'task_id':self.saved['task_id'],
                'input_sha256':self.identity,'task_input_sha256':self.task_identity,'scope_sha256':io.scope_hash,
                'generation':boundary['generation'],'business_day':day.day(self.started),'expires_utc':self.expires.isoformat(),
                'source_pins':self.pins,'child_source_pins':self.child_pins,'parent_runtime_and_strategy_pins':self.extra,
                'original_executable':self.executable,'restricted_child_token_sources':{restricted.__file__:TOKEN_SHA,scope_binding.__file__:BINDING_SHA},
                'phase':'child_backtest_export','data_allocation_bound_bytes':self.total,'max_files':4,'max_writes':4,'original_metadata_binding':self.audit_binding,
                'output_leaves':list(wire.leaves({'appendix':self.started.strftime('%Y-%m-%d_%H-%M-%S')})),
                'authority':'EXISTING_ADMITTED_TASK_FINITE_EXPORT_ONLY','execution_eligible':False}
            self.ref={'sha256':c.digest(value),'contract':value}
            self.operation='owned-file-v2:'+c.digest({'input_sha256':self.identity,'contract_sha256':self.ref['sha256']})
            self.charge=day.reserve(io.checkpoint,self.operation,self.identity,self.total,self.unit,research_validity=self.ref)
            self.token={'operation':self.operation,'input_sha256':self.identity,'task_input_sha256':self.task_identity,
                'ref':self.ref,'poisoned':True,'files':0,'data_allocation_bytes':0}
            io._ft_bounded_export_token=self.token
            self.charged=io.checkpoint.load()
        self.launch_phase=self.phase(self.started,self.tick)
        self.launch_phase.check()
    def phase(self,started,tick):
        return AuditPhase(self.io,self.saved,self.boundary,self.charged,self.operation,self.ref,
            self.pins,self.extra,self.total,started,tick,self.expires,self.token)
    def commit(self,payloads,scope,root_record):
        need(type(payloads) is tuple and len(payloads)==4 and
            all(type(item) is tuple and len(item)==2 for item in payloads) and
            tuple(item[0] for item in payloads)==tuple(self.ref['contract']['output_leaves']),'fixed_pipe_inventory')
        budget=engine.engine2_budget(scope.engine2_guard)
        need(budget['task_id']==self.saved['task_id'] and budget['claim_id']==self.boundary['claim_id'] and
            budget['worker_generation']==self.boundary['generation'] and budget['params_sha256']==c.digest(self.saved['params']),
            'completed_Job_original_task_binding')
        _finished_job(scope,self.io.worker,root_record)
        # Child lifetime is separately bounded. These 30 seconds bound only
        # terminal parent writes; the original charge/day/lease never reset.
        phase=self.phase(max(self.started,datetime.now(timezone.utc)),time.monotonic())
        outputs=[]
        with checkpoint_custody(self.io,self.saved),self.io._guard() as boundary:
            need(boundary==self.boundary,'completion_custody_changed')
            audit.decode(payloads[-1][1],self.audit_binding)
            for index,((leaf,payload),bound) in enumerate(zip(payloads,self.bounds)):
                target=self.root/leaf if index<3 else self.audit_target
                parent=target.parent;plain(parent);plain(target)
                need(parent.is_dir() and not target.exists() and (target.parent==self.root if index<3 else target==self.audit_target) and
                    type(payload) is bytes and 0<len(payload)<=wire.PAYLOAD_LIMITS[index],'exclusive_terminal_outputs')
                self.token['files']+=1
                allocated=audit_native_write(self.native,target,payload,bound,phase)
                self.token['data_allocation_bytes']+=allocated
                outputs.append({'leaf':leaf,'bytes':len(payload),'sha256':hashlib.sha256(payload).hexdigest(),'allocated_bytes':allocated})
            phase.check()
        _finished_job(scope,self.io.worker,root_record)
        phase.check()
        receipt={'schema':'original_ft_child_export_result_v1','operation':self.operation,'task_input_sha256':self.task_identity,
            'outputs':outputs,'original_charge':self.charge,'all_writer_coverage':'UNKNOWN','external_pending_complete':False,
            'physical_internal_churn_bound_bytes':None,'restricted_child_token_native_qualification':False,
            'protected_external_writer_window':'UNKNOWN','execution_eligible':False,'refund':False,'automatic_retry':False}
        return receipt,phase

def _live_job(scope,worker):
    need(type(scope) is jobs.ProcessScope and scope.platform=='windows_job' and scope.containment_established,
        'actual_original_Windows_Job_required')
    snapshot=jobs.read_live_job_snapshot(worker_generation=worker._runtime_instance_id,worker_source_sha256=worker._runtime_source_hash)
    rows=[r for r in snapshot['jobs'] if r['job_id']==scope._registry_id]
    need(snapshot['status']=='MATCH' and len(rows)==1 and rows[0]['status']=='MATCH' and
        rows[0]['binding']==engine.engine2_budget(scope.engine2_guard) and rows[0]['root']==scope._registry_record['root'] and
        rows[0]['root']['pid']==scope.proc.pid and rows[0]['owner']==snapshot['current_worker'],'native_root_and_budget_binding_UNKNOWN')
    return deepcopy(rows[0])

def _finished_job(scope,worker,root):
    need(type(scope) is jobs.ProcessScope and scope.exit_receipt is not None and
        scope.exit_receipt.get('tree_exit_confirmed') is True and scope.exit_receipt.get('close_succeeded') is True and
        scope.proc.returncode==0,'actual_owned_tree_exit_or_close_UNKNOWN')
    snapshot=jobs.read_live_job_snapshot(worker_generation=worker._runtime_instance_id,worker_source_sha256=worker._runtime_source_hash)
    rows=[r for r in snapshot['retired_jobs'] if r['job_id']==scope._registry_id]
    need(snapshot['status']=='MATCH' and len(rows)==1 and rows[0]['lifecycle']=='RETIRED_CONFIRMED' and
        rows[0]['root']==root['root'] and rows[0]['owner']==root['owner'] and rows[0]['binding']==root['binding'] and
        rows[0]['tree_exit_confirmed'] is True and rows[0]['handle_closed'] is True,'actual_retired_root_binding_UNKNOWN')

def selected_report_root(worker,task_id,params):
    """Original existing admitted reports; no selected-path mkdir or redirect."""
    io=getattr(worker,'_research_d_io',None)
    need(isinstance(io,ResearchDIO) and io.worker is worker,'original_selected_worker_required')
    saved,root=ft.ControlledExport(io).context()
    need(saved['task_id']==task_id and type(params) is dict and
        params.get('D_ft_child_export')==saved['params'].get('D_ft_child_export')==child.MODE and
        type(params['D_ft_child_export']) is str and
        params.get('D_ft_storage_adapter')==saved['params']['D_ft_storage_adapter'],
        'selected_original_task_and_phase_binding')
    with io.owner.guard(saved):pass
    return root

def selected_arguments(argv,root,io,params):
    """Validate the real original CLI destinations before a durable new charge."""
    need(type(argv) is list and argv and argv[0]=='backtesting' and all(type(a) is str for a in argv),
        'selected_original_backtesting_arguments')
    expected={'--backtest-directory':str(root),'--userdir':str(io.active_path('userdir')),
        '--strategy':params['strategy_class'],'--strategy-path':str(Path(io.active_path('userdir'))/'strategies'),
        '--export':'trades'}
    for flag,value in expected.items():
        locations=[i for i,arg in enumerate(argv) if arg==flag or arg.startswith(flag+'=')]
        need(len(locations)==1 and argv[locations[0]]==flag and locations[0]+1<len(argv) and
            argv[locations[0]+1]==value,'selected_CLI_destination_changed:'+flag)
    # Arguments uses argparse's default allow_abbrev and vendor aliases.
    # This selected route accepts only the exact option tokens emitted by
    # the original method, never an alias/prefix/inline override.
    allowed={'--config','--userdir','--datadir','--strategy','--strategy-path',
        '--timeframe','--timerange','--export','--backtest-directory','--export-filename',
        '--cache','--pairs','--freqaimodel','--freqaimodel-path','--dry-run-wallet',
        '--fee','--stake-amount','--max-open-trades'}
    negative_numbers={'--dry-run-wallet','--fee','--stake-amount','--max-open-trades'}
    seen=set();index=1
    need(sum(map(len,argv))<=32768,'canonical_CLI_bound')
    while index<len(argv):
        flag=argv[index]
        need(flag in allowed and flag not in seen,'canonical_CLI_option')
        seen.add(flag);index+=1
        if flag=='--pairs':
            beginning=index
            while index<len(argv) and not argv[index].startswith('-'):
                need(0<len(argv[index])<=256,'canonical_CLI_pair_bound');index+=1
            need(0<index-beginning<=64,'canonical_CLI_pairs')
        else:
            need(index<len(argv) and argv[index]!='','canonical_CLI_value')
            value=argv[index]
            if value.startswith('-'):
                need(flag in negative_numbers,'canonical_CLI_value_option')
                try:number=float(value)
                except ValueError:need(False,'canonical_CLI_numeric_value')
                need(math.isfinite(number),'canonical_CLI_numeric_value')
            index+=1

def run_process(worker,argv,*,layout,metadata_prepare,cwd,env,timeout,before_launch=None,**kwargs):
    """Narrow original structured-backtest callsite adapter; absent => old route."""
    io=getattr(worker,'_research_d_io',None);task=getattr(io,'_task',None)
    params=(task or {}).get('params',{})
    if 'D_ft_child_export' not in params:
        return worker._run_process(argv,cwd=cwd,env=env,timeout=timeout,before_launch=before_launch,**kwargs)
    need(type(params['D_ft_child_export']) is str and params['D_ft_child_export']==child.MODE,'unsupported_explicit_selector')
    need(isinstance(io,ResearchDIO) and io.worker is worker and type(argv) is list and not kwargs,
        'original_worker_selected_context')
    need(os.name=='nt' and type(timeout) is int and 0<timeout<=MAX_SECONDS,'bounded_Windows_child_required')
    need(engine.is_engine2_launch_guard(before_launch),'sealed_original_RAM_guard_required')
    budget=engine.engine2_budget(before_launch)
    need(budget['task_id']==task['task_id'] and budget['claim_id']==task['claim_id'] and
        budget['worker_generation']==task['worker_generation']==worker._runtime_instance_id and
        budget['runtime_source_hash']==worker._runtime_source_hash and budget['params_sha256']==c.digest(params),
        'sealed_budget_original_task_binding')
    need(type(budget['ram_peak_bytes']) is int and budget['ram_peak_bytes']>=256*1024*1024,
        'sealed_child_capture_RAM_cap_too_small')
    required=type(metadata_prepare) is dict and metadata_prepare.get('required') is True
    need(required,'required_metadata_audit_route_only')
    start=2 if required else 3
    need(argv==worker._freqtrade_execution_command(layout,metadata_prepare,*argv[start:]) and
        Path(cwd)==Path(layout['repo_dir']),'original_command_and_cwd_required')
    if required:
        need(ft.source_pin(argv[1])=='1b4cc33852b8ed5fee07bfabd91f0d8adb0fcae14755365ce2e54a768e713d94',
            'original_offline_launcher_source_changed')
    report_root=selected_report_root(worker,task['task_id'],params)
    selected_arguments(argv[start:],report_root,io,params)
    audit_binding=audit.parent_binding(worker,io,layout,report_root,metadata_prepare)
    need(type(env) is dict and all(env.get(k)==v for k,v in audit.environment(audit_binding).items()),'actual_child_metadata_environment_CHANGED')
    pre=Precharge(io,timeout,metadata_binding=audit_binding,executable=str(layout['python_exe']))
    guard=engine.compose_launch_guard(before_launch,pre.launch_phase.check)
    context={'task_id':task['task_id'],'input_sha256':input_identity(task),'generation':task['worker_generation'],
        'source_pins':pre.child_pins,'root_binding_sha256':'0'*64,'nonce':secrets.token_hex(32),
        'appendix':pre.started.strftime('%Y-%m-%d_%H-%M-%S')}
    spec=child.specification({'mode':child.MODE,'context':context,'report_root':str(pre.root),
        'userdir':str(io.active_path('userdir')),'strategy_class':params['strategy_class'],
        'strategy_file_name':params['strategy_file_name'],'strategy_sha256':params['strategy_file_sha256'],
        'offline_metadata_required':required,'audit_binding':audit_binding})
    raw=json.dumps(spec,sort_keys=True,separators=(',',':'),allow_nan=False)
    need(len(raw.encode())<=wire.MAX_HEADER,'environment_spec_bound')
    environment=io.child_environment(env);environment[child.ENV]=raw
    command=[str(layout['python_exe']),str(Path(child.__file__).resolve()),*argv[start:]]
    scope=None;factory=None;proc=None;error=None;logs=bytearray();payloads=None;root=None;exit_receipt=None
    begun=time.monotonic();wall=datetime.now(timezone.utc)
    need(pre.started<=wall<pre.expires,'prelaunch_wall_or_lease_CHANGED')
    deadline=begun+min(timeout,(pre.expires-wall).total_seconds());receiver=None;streams=[]
    try:
        scope=jobs.ProcessScope(engine2_guard=guard)
        factory=install_restricted_scope(scope,io,guard,pre.executable)
        proc=scope.launch(command,cwd=str(cwd),env=environment,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,shell=False,before_launch=guard)
        streams=[proc.stdin,proc.stdout,proc.stderr]
        root=_live_job(scope,worker)
        context['root_binding_sha256']=c.digest({'job_id':root['job_id'],'root':root['root'],'owner':root['owner'],
            'binding':root['binding'],'scope_sha256':io.scope_hash,'phase_operation':pre.operation})
        receiver=AuditReceiver(context,deadline_monotonic=deadline)
        out=NativePipe(proc.stdout);err=NativePipe(proc.stderr)
        send_root(proc,context['root_binding_sha256'],pre,guard)
        eof_out=eof_err=False;last_tick=begun
        for _ in range(math.ceil(timeout/.02)+3):
            # Actual original active-state/claim reads finish (including guard
            # exit) before pure wait conditions. No task expiry is trusted as
            # a substitute for the originally authenticated active lease.
            with io.owner.guard(pre.saved) as actual:
                need(actual==pre.boundary,'running_actual_custody_CHANGED')
            wall=datetime.now(timezone.utc)
            need(pre.started<=wall<pre.expires and day.day(wall)==day.day(pre.started),'running_day_or_lease_CHANGED')
            now=time.monotonic();need(last_tick<=now<deadline,'child_clock_or_deadline_CHANGED');last_tick=now
            if not eof_out:
                block=out.poll()
                if block==b'':receiver.eof();eof_out=True
                elif block is not None:receiver.feed(block)
            if not eof_err:
                block=err.poll()
                if block==b'':eof_err=True
                elif block is not None:
                    need(len(logs)+len(block)<=MAX_LOG,'original_stderr_bound');logs.extend(block)
            if eof_out and eof_err and proc.poll() is not None:break
            time.sleep(.02)
        else:need(False,'bounded_poll_iterations_exhausted')
        need(proc.returncode==0,'original_child_failed')
        payloads=receiver.finish()
    except BaseException as exc:error=exc
    finally:
        if scope is not None:
            try:exit_receipt=scope.finish(timeout=2)
            except BaseException as exc:
                if error is None:error=exc
            finally:
                if factory is not None:
                    try:error=scope_binding.close_after_finish(scope,factory,error)
                    except BaseException as exc:
                        if error is None:error=exc
        for stream in streams:
            try:
                if not stream.closed:stream.close()
            except BaseException as exc:
                if error is None:error=exc
    if error is not None:raise error
    receipt,phase=pre.commit(payloads,scope,root)
    result={'returncode':0,'timeout':False,'stdout':'','stderr':logs.decode('utf-8',errors='replace')[-12000:],
        'started_at':pre.started.isoformat(),'finished_at':datetime.now(timezone.utc).isoformat(),
        'tree_exit_confirmed':True,'tree_exit_receipt':exit_receipt,'D_ft_child_export':receipt,
        'execution_eligible':False,'command':' '.join(command),'cwd':str(cwd)}
    # Result decoding/formatting and all real retired-Job/native/source/CP
    # work precede the final original owner + pure phase clock. Publish only
    # after that boundary; any failure retains three outputs/charge/poison.
    _finished_job(scope,worker,root)
    phase.check()
    pre.token['poisoned']=False
    io._ft_bounded_export_receipt=receipt
    return result
