"""Explicit, source-pinned FT2026.8 export adapter; no vendor/global patch.

Three original backtest-store outputs are prepared in bounded memory, then
permanently precharged in the original CP and exclusively/native bounded written.
Other engine/data/cache writers, metadata churn and external pending remain
unqualified. This adapter is not an engine launch/resource admission authority.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from functools import partial
from io import BytesIO,StringIO
from pathlib import Path,PureWindowsPath
from types import FunctionType
from zipfile import ZipFile,ZIP_DEFLATED
import ast,ctypes,hashlib,json,math,os,re,stat,sys,time
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain,MAX_RECORD
import qf_d_day_charge as day
from qf_d_owned_file_producer import source_pin,MAX_PAYLOAD
from qf_d_project_owned_writer import NativeFile,checkpoint_custody
from qf_d_finite_control import native_allocation_unit
from qf_research_d_io import ResearchDIO,input_identity,validate_derived_strategy_filename,TASK_TYPES

MODE='original_ft2026_8_bounded_export_v1'
ROOT=Path(r'C:\quant-fabric\freqtrade\freqtrade\freqtrade-stable\freqtrade')
PINS={
 'optimize/backtesting.py':'2420410f96451cb993a7b475e9f7a4232d89480185cc25c59da8883551be6384',
 'optimize/optimize_reports/bt_storage.py':'1188cb6d128fbeb8b20c7b735bb7de6f8235872030c9eae466f9fe3536f40e18',
 'optimize/optimize_reports/__init__.py':'042d2c3200beb22e6edcf7895c639665176eded1dea98713fe393d3f773bb617',
 'misc.py':'71e307111720704f2736ac24fcfae32870131cfcbc99499cfdf7f7779eaca21b',
 'configuration/config_secrets.py':'df764272e444e3b607cc1b36d05c2a1c30575dd76a31057605d3e5a79c55980c',
 'optimize/backtest_caching.py':'c4df81ed9ff785d20d73847942cec8f32b2aeb4e8b36e33a1fd11154eeb1078d',
 'constants.py':'9d7db7b89cb93c1ab7dd1a9934aced94f4fe922373d0ef6451398d9f34c27ed1'}
MAX_INPUT=96*1024
MAX_EXPORT=8*1024*1024
MAX_FRAME=4*1024*1024
MAX_FRAME_ROWS=32768
_ORIGINAL_NATIVE_WRITE=NativeFile.write


def export_native_write(native,target,payload,bound,terminal):
    """Source-backed original exclusive native operations, bounded export only.

    Preparation precedes a real source-owned phase check at each data mutation.
    Closing a handle is mandatory cleanup and cannot erase the first failure.
    The original frozen NativeFile/128 KiB other consumers are never changed.
    """
    need(type(terminal) is _Phase,'source_owned_terminal_phase_required')
    need(type(payload) is bytes and 0<len(payload)<=MAX_EXPORT and type(bound) is int and len(payload)<=bound,'native_export_payload_bound')
    target_text=str(target);amount=ctypes.c_int64(bound);amount_ptr=ctypes.byref(amount);amount_size=ctypes.sizeof(amount)
    raw=ctypes.create_string_buffer(payload);written=native.w.DWORD();written_ptr=ctypes.byref(written)
    terminal.check()
    handle=native.k.CreateFileW(target_text,0xc0000000,0,None,1,0x80200000,None)
    c.require(handle not in (None,ctypes.c_void_p(-1).value),'project_writer_exclusive_create_UNKNOWN')
    failure=None
    try:
        terminal.check()
        c.require(native.k.SetFileInformationByHandle(handle,5,amount_ptr,amount_size),'project_writer_preallocate_UNKNOWN')
        allocated,size=native.info(handle)
        c.require(0<=allocated<=bound and size==0,'project_writer_native_allocation_exceeds_bound')
        terminal.check()
        c.require(native.k.WriteFile(handle,raw,len(payload),written_ptr,None) and written.value==len(payload),'project_writer_short_write_UNKNOWN')
        terminal.check()
        c.require(native.k.FlushFileBuffers(handle),'project_writer_flush_UNKNOWN')
        allocated,size=native.info(handle)
        c.require(0<=allocated<=bound and size==len(payload),'project_writer_readback_UNKNOWN')
    except BaseException as exc:failure=exc
    finally:
        try:c.require(native.k.CloseHandle(handle),'project_writer_close_UNKNOWN')
        except BaseException as exc:
            if failure is None:failure=exc
    if failure is not None:raise failure
    terminal.check()
    return allocated


def need(ok,reason):c.require(ok,'D_FT_storage:'+reason)


def sources():
    pins={name:source_pin(ROOT/name) for name in PINS}
    need(pins==PINS,'actual_vendor_source_missing_or_changed')
    pins['qf_d_ft2026_8_storage.py']=source_pin(__file__)
    from qf_d_project_owned_writer import __file__ as writer_path
    from qf_research_d_owner import __file__ as owner_path
    pins['qf_d_project_owned_writer.py']=source_pin(writer_path)
    pins['qf_research_d_owner.py']=source_pin(owner_path)
    return pins


def nodes(name):
    path=ROOT/name;raw=source_bytes(path);need(hashlib.sha256(raw).hexdigest()==PINS[name],'compile_source_changed')
    return ast.parse(raw),str(path)


def source_bytes(path):
    """One bounded FD, stable original object/path; no second unbounded read."""
    path=Path(path);plain(path);before=path.stat();started=time.monotonic()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    need(stat.S_ISREG(before.st_mode) and 0<before.st_size<=128*1024,'compile_source_bound')
    with path.open('rb') as stream:
        fd_before=os.fstat(stream.fileno())
        raw=stream.read(128*1024+1)
        fd_after=os.fstat(stream.fileno())
    plain(path);after=path.stat();elapsed=time.monotonic()-started
    need(key(fd_before)==key(before)==key(fd_after)==key(after) and len(raw)==before.st_size and
        len(raw)<=128*1024 and 0<=elapsed<=1,'compile_source_stale_or_changed')
    return raw


def original_functions(name,names,env,*,klass=None):
    tree,path=nodes(name)
    body=tree.body if klass is None else next(n.body for n in tree.body if isinstance(n,ast.ClassDef) and n.name==klass)
    selected=[deepcopy(n) for n in body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in selected}==set(names),'original_function_missing')
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*selected],type_ignores=[])
    ast.fix_missing_locations(module);exec(compile(module,path,'exec'),env)
    return {n:env[n] for n in names}


def json_input(value):
    import numpy as np
    import orjson
    integers={np.int8,np.int16,np.int32,np.int64,np.uint8,np.uint16,np.uint32,np.uint64}
    floats={np.float32,np.float64}
    count=0
    def walk(v,depth):
        nonlocal count
        count+=1;need(count<=32768 and depth<=32,'input_tree_bound')
        if type(v) is dict:
            need(all(type(k) is str for k in v),'JSON_keys');[walk(x,depth+1) for x in v.values()]
        elif type(v) is list:[walk(x,depth+1) for x in v]
        elif type(v) in integers or type(v) is np.bool_:pass
        elif type(v) in floats:need(bool(np.isfinite(v)),'finite_numpy_scalar_required')
        elif type(v) is np.ndarray:
            need(v.ndim<=2 and v.size<=32768 and v.nbytes<=MAX_INPUT and v.dtype.kind in 'biufmM'
                and v.flags.c_contiguous,'bounded_numeric_numpy_array_required')
            need(v.dtype.kind not in 'f' or bool(np.isfinite(v).all()),'finite_numpy_array_required')
        else:
            need(v is None or type(v) in (str,bool,int) or type(v) is float and math.isfinite(v),'exact_JSON_values')
            if type(v) is str:need(len(v)<=MAX_INPUT,'input_string_bound')
            if type(v) is int:need(v.bit_length()<=4096,'input_integer_bound')
    walk(value,0)
    # Match the original dump helper's real serializer; numeric numpy values
    # generated by original stats are not replaced with fabricated JSON data.
    need(len(orjson.dumps(value,default=str,option=orjson.OPT_SERIALIZE_NUMPY))<=MAX_INPUT,'input_byte_bound')


class BoundedBytes(BytesIO):
    def write(self,payload):
        need(max(len(self.getbuffer()),self.tell()+len(payload))<=MAX_EXPORT,'memory_output_bound')
        return super().write(payload)


class BoundedText(StringIO):
    def write(self,text):
        need(len((self.getvalue()+text).encode())<=MAX_EXPORT,'memory_text_bound')
        return super().write(text)


def prepare(root,config,stats,dtappendix,*,market_change_data=None,wallet_summary=None,analysis_results=None,strategy_files=None,_strategy_buffers=None):
    """Run the actual original store body against only bounded memory sinks."""
    import orjson
    from pandas import DataFrame
    need(type(config) is dict and config.get('export')=='trades','only_explicit_trades_export_supported')
    need(type(dtappendix) is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}',dtappendix),'original_appendix_required')
    need(Path(config['exportdirectory'])==root,'existing_original_reports_directory_required')
    need(type(stats) is dict and all(k in stats for k in ('metadata','strategy','strategy_comparison')),'original_stats_fields')
    json_input(stats);json_input(config['original_config'])
    buffers=_strategy_buffers or {}
    need(strategy_files is None or type(strategy_files) is dict and len(strategy_files)<=1 and
        all(type(k) is str and type(v) is str and v in buffers for k,v in strategy_files.items()),'strategy_file_binding_required')
    need(all(type(k) is str and type(v) is bytes and 0<len(v)<=MAX_PAYLOAD for k,v in buffers.items()),'strategy_memory_bound')
    need(market_change_data is None or type(market_change_data) is DataFrame,'actual_DataFrame_required')
    need(wallet_summary is None or type(wallet_summary) is dict and len(wallet_summary)<=8 and
        all(type(k) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,79}',k) and type(v) is DataFrame for k,v in wallet_summary.items()),'wallet_DataFrames_required')
    frames=([market_change_data] if market_change_data is not None else [])+list((wallet_summary or {}).values())
    need(sum(frame.memory_usage(deep=True).sum() for frame in frames)<=32*1024*1024,'aggregate_dataframe_bound')
    for frame in frames:
        need(frame.shape[0]<=MAX_FRAME_ROWS and frame.shape[1]<=32 and frame.memory_usage(deep=True).sum()<=MAX_FRAME and
            frame.index.dtype.kind!='O' and all(type(k) is str for k in frame.columns) and
            all(dtype.kind in 'biufmM' for dtype in frame.dtypes),'feather_input_bound_or_object_UNSUPPORTED')
    class CapturedPath:
        def __init__(self,path):self.path=Path(path)
        def is_file(self):return str(self.path) in buffers
        def open(self,mode):
            need(mode=='rb' and str(self.path) in buffers,'unbound_strategy_read');return BytesIO(buffers[str(self.path)])
        def with_suffix(self,suffix):return CapturedPath(self.path.with_suffix(suffix))
    def private_path(value):return CapturedPath(value) if str(value) in buffers else Path(value)
    private_path.joinpath=Path.joinpath
    env={'Path':private_path,'BytesIO':BoundedBytes,'StringIO':BoundedText,'ZIP_DEFLATED':ZIP_DEFLATED,'deepcopy':deepcopy,'orjson':orjson}
    dump=original_functions('misc.py',['dump_json_to_file'],env)['dump_json_to_file']
    tree,_=nodes('configuration/config_secrets.py')
    sensitive=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_SENSITIVE_KEYS' for t in n.targets))
    env['_SENSITIVE_KEYS']=sensitive
    original_functions('configuration/config_secrets.py',['sanitize_config'],env)
    original_functions('optimize/backtest_caching.py',['get_backtest_metadata_filename'],env)
    tree,_=nodes('constants.py');env['LAST_BT_RESULT_FN']=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='LAST_BT_RESULT_FN' for t in n.targets))
    outputs=[]
    def capture(path,data,is_zip=False,log=True):
        need(is_zip is False,'gzip_disk_sink_UNSUPPORTED');buf=BoundedText();dump(buf,data);outputs.append((Path(path),buf.getvalue().encode()))
    class MemoryZip:
        def __init__(self,path,mode,compression):
            need(mode=='w' and compression==ZIP_DEFLATED,'original_zip_mode');self.path=Path(path);self.buf=BoundedBytes();self.zip=ZipFile(self.buf,mode,compression)
        def __enter__(self):return self.zip
        def __exit__(self,*args):
            self.zip.close()
            if args[0] is None:outputs.append((self.path,self.buf.getvalue()))
    env.update(file_dump_json=capture,ZipFile=MemoryZip)
    functions=original_functions('optimize/optimize_reports/bt_storage.py',['_generate_filename','store_backtest_results'],env)
    original={'export':'trades','exportdirectory':root,'original_config':deepcopy(config['original_config'])}
    result=functions['store_backtest_results'](original,deepcopy(stats),dtappendix,market_change_data=market_change_data,
        wallet_summary=wallet_summary,analysis_results=analysis_results,strategy_files=strategy_files)
    need(len(outputs)==3 and len({p for p,b in outputs})==3 and result==outputs[-1][0] and
        all(p.parent==root and 0<len(b)<=MAX_EXPORT for p,b in outputs),'fixed_three_output_inventory')
    return result,outputs


class _Phase:
    """Restriction tied to the actual original owner/CP, never caller authority."""
    def __init__(self,io,saved,boundary,charged,operation,ref,pins,strategy_hashes,total,started,tick,expires,token):
        self.io=io;self.saved=saved;self.boundary=boundary;self.charged=charged;self.operation=operation
        self.ref=ref;self.pins=pins;self.strategy_hashes=strategy_hashes;self.total=total
        self.started=started;self.tick=tick;self.expires=expires;self.token=token
    def check(self):
        io=self.io;cp=io.checkpoint;value=self.ref['contract'];identity=value['input_sha256']
        # Actual owner and complete CP/native preparations precede terminal
        # source reads, then the last pure clock/lease/day/contract check.
        with io.owner.guard(self.saved) as actual:
            need(actual==self.boundary,'phase_actual_custody_changed')
            current,head=cp.load();plain(cp.path/'pending.json')
            need(not (cp.path/'pending.json').exists() and (current,head)==self.charged and
                cp.load()==(current,head),'phase_pending_or_head_CHANGED')
            row=current.get(day.FIELD,{}).get('operations',{}).get(self.operation)
            need(type(row) is dict and row['input_sha256']==identity and row['boundary']==self.boundary and
                row['bound_bytes']>=self.total and row['charged_day']==value['business_day'] and row['terminal'] is False and
                self.token is io._ft_bounded_export_token and 0<=self.token['files']<=3,'phase_same_aggregate_charge_required')
        # Original owner.guard also authenticates after yield. Its exit may
        # perform fallible original claim lookup; finish it before last pins.
        need(sources()==self.pins,'phase_source_CHANGED')
        need(all(source_pin(path)==sha for path,sha in self.strategy_hashes.items()),'terminal_claimed_strategy_CHANGED')
        day.check_research_validity(self.ref,io.scope_hash,self.operation,identity,actual)
        self.clock(actual)
    def clock(self,actual):
        """Pure final condition only; no serializer/source/CP/custody I/O."""
        now=datetime.now(timezone.utc)
        need(0<=time.monotonic()-self.tick<=30 and self.started<=now<self.expires and
            now<c.instant(actual['lease_expires_at']) and day.day(now)==day.day(self.started),'phase_clock_lease_or_day_CHANGED')


class ControlledExport:
    """A real per-execution supported adapter, never a full eightphase witness."""
    def __init__(self,io):
        need(isinstance(io,ResearchDIO),'original_ResearchDIO_required');self.io=io
    def context(self):
        io=self.io;task=io._task
        need(type(task) is dict and task.get('task_type') in TASK_TYPES and task.get('params',{}).get('D_ft_storage_adapter')==MODE and
            type(task['params']['D_ft_storage_adapter']) is str,'explicit_claimed_version_required')
        need(io.active is not None and io.active['task_id']==task['task_id'] and
            io.active['decision']['admission_allowed'] is True,'original_active_admission_required')
        root=Path(io.active_path('reports'));plain(root)
        need(root==Path(io.paths(task['task_id'],input_identity(task))['reports']) and root.is_dir(),'original_existing_reports_path_changed')
        return deepcopy(task),root
    def store(self,config,stats,dtappendix,**kwargs):
        io=self.io;saved,root=self.context()
        need(not hasattr(io,'_ft_bounded_export_token'),'export_operation_already_occupied')
        pins=sources();buffers={};strategy_hashes={};sidecars=[]
        files=kwargs.get('strategy_files')
        if files:
            params=saved['params'];validate_derived_strategy_filename(params)
            need('strategy_file_name' in params and type(files) is dict and len(files)==1,'single_claimed_strategy_required')
            name=params['strategy_class'];path=Path(io.active_path('userdir'))/'strategies'/params['strategy_file_name']
            need(files=={name:str(path)},'original_strategy_path_REQUIRED');plain(path)
            sidecar=path.with_suffix('.json');plain(sidecar);need(not sidecar.exists(),'strategy_sidecar_UNSUPPORTED');sidecars.append(sidecar)
            expected=params['strategy_file_sha256'];need(source_pin(path)==expected,'claimed_strategy_sha_CHANGED')
            with path.open('rb') as fp:raw=fp.read(MAX_PAYLOAD+1)
            need(0<len(raw)<=MAX_PAYLOAD and hashlib.sha256(raw).hexdigest()==expected and source_pin(path)==expected,'bounded_strategy_source_CHANGED')
            buffers[str(path)]=raw;strategy_hashes[str(path)]=expected
        zip_path,outputs=prepare(root,config,stats,dtappendix,_strategy_buffers=buffers,**kwargs)
        native=NativeFile();unit=native_allocation_unit();need(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,'native_unit_UNKNOWN')
        bounds=[((len(b)+unit-1)//unit)*unit for p,b in outputs];total=sum(bounds)
        task_identity=input_identity(saved)
        # The original STARTED reservation retains its complete input identity.
        # This distinct positive phase charge does not replay that reservation
        # or infer any free allowance from it; both conservatively remain held.
        identity=c.digest({'task_input_sha256':task_identity,'phase_contract':MODE})
        tick=time.monotonic();started=datetime.now(timezone.utc)
        with checkpoint_custody(io,saved),io._guard() as boundary:
            cp=io.checkpoint;state,_=cp.load();record=state['reservations'].get(saved['task_id'])
            need(type(record) is dict and record.get('status')=='STARTED' and record.get('claim_id')==boundary['claim_id'] and
                record.get('generation')==boundary['generation'] and (record.get('request') or {}).get('input_sha256')==task_identity,'original_STARTED_reservation_required')
            request=record['request'];metadata=12*((MAX_RECORD+8192+unit-1)//unit)*unit+16*unit
            need(all(type(request.get(k)) is int and request[k]>=total+metadata for k in
                ('persistent_growth_bound_bytes','peak_bound_bytes')),'original_task_bounds_do_not_cover_export')
            need(all(not p.exists() for p,b in outputs),'original_outputs_exclusive_required')
            for p,b in outputs:plain(p)
            expires=min(c.instant(boundary['lease_expires_at']),started+timedelta(seconds=30))
            value={'schema':'original_owned_file_budget_v2','source_contract':MODE,'task_id':saved['task_id'],
                'input_sha256':identity,'task_input_sha256':task_identity,'scope_sha256':io.scope_hash,'generation':boundary['generation'],
                'business_day':day.day(started),'expires_utc':expires.isoformat(),'source_pins':pins,
                'phase':'backtest_export','data_allocation_bound_bytes':total,'claimed_strategy_source_pins':strategy_hashes,
                'outputs':[{'leaf':p.name,'payload_sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'native_data_bound':n} for (p,b),n in zip(outputs,bounds)],
                'max_files':3,'max_writes':3,'authority':'EXISTING_ADMITTED_TASK_FINITE_EXPORT_ONLY','execution_eligible':False}
            ref={'sha256':c.digest(value),'contract':value};operation='owned-file-v2:'+c.digest({'input_sha256':identity,'contract_sha256':ref['sha256']})
            charge=day.reserve(cp,operation,identity,total,unit,research_validity=ref)
            token={'operation':operation,'input_sha256':identity,'task_input_sha256':task_identity,'ref':ref,'poisoned':True,'files':0,'data_allocation_bytes':0}
            io._ft_bounded_export_token=token
            charged_state,charged_head=cp.load()
            terminal=_Phase(io,saved,boundary,(charged_state,charged_head),operation,ref,pins,strategy_hashes,total,started,tick,expires,token)
            for (target,payload),bound in zip(outputs,bounds):
                # All path/platform preparation precedes CP/owner/source final IO.
                plain(root);plain(target);need(root.is_dir() and not target.exists(),'terminal_destination_changed')
                for sidecar in sidecars:plain(sidecar);need(not sidecar.exists(),'terminal_strategy_sidecar_UNSUPPORTED')
                token['files']+=1
                allocated=export_native_write(native,target,payload,bound,terminal);token['data_allocation_bytes']+=allocated
            terminal.check()
        # Original outer IO/CP custody exits are fallible too. Completion is
        # authenticated again after those exits, with a final pure clock last.
        terminal.check()
        token['poisoned']=False
        io._ft_bounded_export_receipt={'schema':'original_ft_bounded_export_result_v1','operation':operation,
            'task_input_sha256':task_identity,'phase_charge_input_sha256':identity,
            'outputs':value['outputs'],'original_charge':charge,'native_file_data_allocated_bytes':token['data_allocation_bytes'],
            'source_pins':pins,'physical_internal_churn_bound_bytes':None,'all_writer_coverage':'UNKNOWN',
            'external_pending_complete':False,'execution_eligible':False,'refund':False,'automatic_retry':False}
        return zip_path


def code_identity(code):
    # Same interpreter compile; ignore filenames, line tables and annotations.
    return (code.co_code,code.co_names,code.co_varnames,code.co_argcount,code.co_kwonlyargcount,
        tuple(code_identity(v) if isinstance(v,type(code)) else v for v in code.co_consts))


def run_start(backtesting,io):
    """Call-scoped original start alias replacement; no module/class mutation.

    Main calls inside its existing original D execution and sealed RAM Job guard.
    This function starts no process and supplies no additional admission. All
    other original start/engine writers remain governed by their old consumers.
    """
    need(isinstance(io,ResearchDIO) and io._task is not None,'original_execution_context_required')
    params=io._task.get('params',{})
    if 'D_ft_storage_adapter' not in params:return backtesting.start()
    adapter=ControlledExport(io);adapter.context();pins=sources()
    module=sys.modules.get('freqtrade.optimize.backtesting')
    need(module is not None and Path(module.__file__)==ROOT/'optimize/backtesting.py' and
        type(backtesting) is module.Backtesting,'actual_loaded_Backtesting_required')
    original=module.Backtesting.start
    expected=original_functions('optimize/backtesting.py',['start'],{},klass='Backtesting')['start']
    need(code_identity(original.__code__)==code_identity(expected.__code__) and not original.__closure__,'loaded_start_body_CHANGED')
    namespace=dict(original.__globals__);namespace['store_backtest_results']=adapter.store
    scoped=FunctionType(original.__code__,namespace,original.__name__,original.__defaults__)
    need(sources()==pins,'entry_source_CHANGED')
    return scoped(backtesting)
