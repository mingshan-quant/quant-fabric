"""Versioned two-sink parent preparation from actual original Worker bodies.

Existing directories only. Original serializers and inline strategy writer run
against private in-memory paths; only the last config and exact strategy bytes
reach native exclusive writes after original checkpoint precharge. No sync,
download, conversion, helper launch, engine admission or full-writer authority.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import FunctionType,MethodType,CodeType,SimpleNamespace
import ast,ctypes,hashlib,json,math,os,re,stat,time
import qf_d_ft2026_8_storage as ft
import qf_d_day_charge as day
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import plain,MAX_RECORD
from qf_d_owned_file_producer import source_pin,MAX_PAYLOAD
from qf_d_project_owned_writer import NativeFile,checkpoint_custody
from qf_d_finite_control import native_allocation_unit
from qf_research_d_io import ResearchDIO,input_identity,validate_derived_strategy_filename,TASK_TYPES

MODE='original_ft2026_8_cached_parent_preparation_v2'
MAX_CONFIG=96*1024
MAX_EXPORT=128*1024
MAX_READY=8*1024*1024
MAX_READY_FILES=8
METHOD_PINS={'_normalize_market_type': '59aab1d00cb3781d69dd21d8d591ef55f55628cdc245ad3dfcd66250cbf4882a', '_normalize_exchange_name': '12a421aa3913fc562866af3382701620f353b398f445341e1a8ac0724d50a0cc', '_normalize_pairs_for_market': '9e0db9b334d693d7b6698a8794ed69d2d4fd10b2ac9b44e20711b2811ef2fd92', '_deep_merge_preserve': 'b761c253880d2eb2729d30db5854ba108527864517ac41f07c73ffe677c39e2e', '_freqtrade_api_server_block': '1eff0e0b2577c56fcea451ed7e212cb5b225385585743d593950cacefe729d77', '_write_json_config_preserve': '509815981c10d4cbfeb9dfd926663ef78bfbc01a56b2241671c08bf2295ed0bd', '_freqtrade_2026_required_config_defaults': 'ffff80387102050f4fe16715688d1152dc69a2dbdce1a6742748cdee3246e097', '_apply_freqtrade_2026_required_config_defaults': '1e66d3ff50bad1f07791f41a8beead0c5b74a38fea3b635b456debf0a65a0ab6', '_write_public_freqtrade_config': 'b4e4adf2c62d3067da62fae1b3fcd9c1305e25f299bd70318900b5a0611199bd', '_freqtrade_pair_filename': 'a272bde680242cb7d5a5c1d0b0a07df090cfe2a7fae2bfc5c349bc8ccbebd6b1', '_freqtrade_ohlcv_json_path': 'd2d931c199d6f64116a1ded630a864a3b889ce34dacf65bc6f57b023bbad1e8b', '_safe_identifier': '62bb259c8e6c8059903e176297e51770b616ffe570fd5fcd5748ef539e3313b0', '_safe_strategy_filename': '29cf1cb519ea16c5ea289c58dfb9104a8bac68da1edbe596cd19143271f83121', '_deploy_strategy_payload_file': '93548a7f68b1bcf2387524aeab42b54e931160015b8611ad54e45662d0299a31'}


def need(ok,reason):c.require(ok,'D_FT_parent_prepare:'+reason)


def bounded_bytes(path,limit):
    path=Path(path);plain(path);before=path.stat();tick=time.monotonic()
    key=lambda v:(v.st_dev,v.st_ino,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
    need(stat.S_ISREG(before.st_mode) and 0<before.st_size<=limit,'bounded_regular_source_required')
    with path.open('rb') as stream:
        fd=os.fstat(stream.fileno());raw=stream.read(limit+1);end=os.fstat(stream.fileno())
    plain(path);after=path.stat()
    need(key(before)==key(fd)==key(end)==key(after) and len(raw)==before.st_size and
        0<=time.monotonic()-tick<=1,'bounded_source_changed_or_stale')
    return raw


def _class_code(code):
    return next(v for v in code.co_consts if isinstance(v,CodeType) and v.co_name=='LocalWorker')


def original_methods(worker):
    """Verify actual loaded bodies and compile full bounded source without exec."""
    actual={name:getattr(worker,name) for name in METHOD_PINS}
    need(all(hasattr(v,'__func__') and not v.__func__.__closure__ for v in actual.values()),'actual_original_bound_methods_required')
    paths={Path(v.__func__.__code__.co_filename) for v in actual.values()}
    need(len(paths)==1,'original_methods_source_identity_required');path=paths.pop()
    raw=bounded_bytes(path,1024*1024);tree=ast.parse(raw)
    klass=next((n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker'),None)
    need(klass is not None,'original_Worker_class_missing')
    methods={n.name:n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in METHOD_PINS}
    need(set(methods)==set(METHOD_PINS) and all(hashlib.sha256(ast.dump(methods[k],include_attributes=False).encode()).hexdigest()==v
        for k,v in METHOD_PINS.items()),'original_preparation_body_CHANGED')
    compiled=_class_code(compile(raw,str(path),'exec'))
    codes={v.co_name:v for v in compiled.co_consts if isinstance(v,CodeType)}
    need(all(ft.code_identity(actual[k].__func__.__code__)==ft.code_identity(codes[k]) for k in METHOD_PINS),
        'loaded_original_preparation_body_CHANGED')
    return actual,{str(path):hashlib.sha256(raw).hexdigest()}


class MemorySink:
    def __init__(self,target,parent,payloads,limit,calls):
        self.target=Path(target);self.directory=Path(parent);self.payloads=payloads;self.limit=limit;self.calls=calls
    def __str__(self):return str(self.target)
    @property
    def parent(self):return MemoryDirectory(self.directory)
    def exists(self):return False
    def write_text(self,text,encoding):
        need(encoding=='utf-8' and type(text) is str,'original_text_encoding_required')
        return self._write(text.encode('utf-8'),len(text))
    def write_bytes(self,raw):return self._write(raw,len(raw))
    def _write(self,raw,returned):
        need(type(raw) is bytes and 0<len(raw)<=self.limit and len(self.calls)<3,'memory_capture_bound')
        self.calls.append((self.target,raw));self.payloads[self.target]=raw;return returned


class MemoryDirectory:
    def __init__(self,path):self.path=Path(path)
    def mkdir(self,*,parents,exist_ok):
        need(parents is True and exist_ok is True,'original_existing_parent_only')
    def __truediv__(self,leaf):raise ValueError('D_FT_parent_prepare:unexpected_directory_write')


def capture(worker,layout,params,pairs):
    """Actual original two function bodies; no global Path/module mutation."""
    methods,pins=original_methods(worker);payloads={};calls=[]
    config=Path(layout['config_path']);strategy=Path(layout['strategies_path'])/params['strategy_file_name']
    sinks={config:MemorySink(config,config.parent,payloads,MAX_CONFIG,calls),
        strategy:MemorySink(strategy,strategy.parent,payloads,MAX_PAYLOAD,calls)}
    def private_path(value):
        if isinstance(value,MemorySink):return value
        path=Path(value)
        return sinks[path] if path in sinks else path
    proxy=SimpleNamespace()
    for name,method in methods.items():
        namespace=dict(method.__func__.__globals__);namespace['Path']=private_path
        scoped=FunctionType(method.__func__.__code__,namespace,name,method.__func__.__defaults__)
        scoped.__kwdefaults__=method.__func__.__kwdefaults__
        setattr(proxy,name,MethodType(scoped,proxy))
    private_layout=dict(layout);private_layout['config_path']=sinks[config]
    class StrategyDir:
        def __truediv__(self,leaf):
            need(type(leaf) is str and leaf==strategy.name,'exact_original_strategy_leaf_required');return sinks[strategy]
    private_layout['strategies_path']=StrategyDir()
    returned=proxy._write_public_freqtrade_config(private_layout,pairs,deepcopy(params))
    deployed=proxy._deploy_strategy_payload_file(private_layout,deepcopy(params),params['strategy_class'])
    need(returned is sinks[config] and len(calls)==3 and [p for p,b in calls]==[config,config,strategy],
        'original_fixed_capture_inventory_required')
    need(deployed['sha256_ok'] is True and deployed['source_type']=='inline_content' and deployed['existed_before'] is False and
        deployed['target_path']==str(strategy) and deployed['sha256']==params['strategy_file_sha256'],
        'original_inline_deploy_binding_required')
    need(all(source_pin(path,1024*1024)==sha for path,sha in pins.items()),'capture_source_CHANGED')
    return ((config,payloads[config]),(strategy,payloads[strategy])),deployed,pins


def selected(params):
    if 'D_ft_parent_preparation' not in params:return False
    need(type(params['D_ft_parent_preparation']) is str and params['D_ft_parent_preparation']==MODE,'unsupported_explicit_selector')
    return True


def context(worker,io,task_id,params):
    need(isinstance(io,ResearchDIO) and io.worker is worker and io._task is not None,'original_ResearchDIO_required')
    task=deepcopy(io._task)
    need(task.get('task_type') in TASK_TYPES and len(io.scope['persistent_roots'])==11,'original_research_all11_scope_required')
    cash=params.get('cashflow_evidence_contract') or {};native=params.get('native_execution_contract') or {}
    need(params.get('freqtrade_version') in (None,'2026.8') and
        not (isinstance(cash,dict) and (cash.get('schema')=='cashflow_evidence_v2' or cash.get('freqtrade_version')=='2026.9')) and
        not (isinstance(native,dict) and native.get('schema')=='qf_native_execution_contract_v3'),
        'cost_route_separate_contract_required')
    need(selected(params) and task['task_id']==task_id and params==task['params'] and io.active is not None and
        io.active['task_id']==task_id and io.active['decision']['admission_allowed'] is True,'actual_claimed_active_task_required')
    need(not hasattr(io,'_ft_parent_preparation_token'),'preparation_operation_already_occupied')
    validate_derived_strategy_filename(params)
    need('strategy_file_name' in params,'explicit_derived_inline_strategy_required')
    unsupported=('research_input_artifact_url','strategy_file','strategy_path','strategy_file_url',
        'strategy_url','strategy_file_base64','strategy_file_content_base64','freqai_model','freqai_model_path',
        'freqai_config_path','feature_sidecars','auto_download_missing_data')
    need(not any(params.get(k) for k in unsupported),'sync_download_conversion_or_override_UNSUPPORTED')
    need(str(params.get('backtest_cache_policy') or params.get('cache_policy') or params.get('cache') or 'none')=='none',
        'cache_writes_UNSUPPORTED')
    import qf_d_ft2026_8_cached_artifact as cache
    retained_cache=cache.existing_artifact(worker,io,task_id,params) if params.get('research_input_artifact') is not None else None
    layout=io.layout(params)
    if retained_cache is not None:
        layout['data_path']=Path(retained_cache['prepared']['data_root'])
    for key in ('user_data_path','strategies_path','data_path','backtest_results_path','logs_path','reports_path'):
        path=Path(layout[key]);plain(path);need(path.is_dir(),'existing_original_layout_directories_required')
    config=Path(layout['config_path']);strategy=Path(layout['strategies_path'])/params['strategy_file_name']
    for path in (config,strategy):plain(path);need(not path.exists(),'exclusive_preparation_destinations_required')
    methods,method_pins=original_methods(worker)
    pairs=params.get('pairs') or [params.get('pair') or 'BTC/USDT']
    need(type(pairs) is list and 1<=len(pairs)<=MAX_READY_FILES and all(type(p) is str and 0<len(p)<=80 for p in pairs),
        'bounded_original_pairs_required')
    market=methods['_normalize_market_type'](params,pairs);pairs=methods['_normalize_pairs_for_market'](pairs,market)
    timeframe=params.get('timeframe') or '5m'
    need(type(timeframe) is str and re.fullmatch(r'[1-9][0-9]{0,3}[mhdw]',timeframe),'bounded_original_timeframe_required')
    ready=dict(retained_cache['ready_input_source_pins']) if retained_cache is not None else {}
    if retained_cache is not None:method_pins.update(retained_cache['source_pins'])
    total=0
    for pair in pairs:
        path=Path(methods['_freqtrade_ohlcv_json_path'](layout,pair,timeframe,market));plain(path)
        need(Path(layout['data_path']) in path.parents,'original_data_path_required')
        raw=bounded_bytes(path,MAX_READY);total+=len(raw);need(total<=MAX_READY,'aggregate_ready_input_bound')
        rows=json.loads(raw)
        need(type(rows) is list and 0<len(rows)<=32768 and all(type(row) is list and len(row)==6 and
            all(type(v) in (int,float) and not isinstance(v,bool) and math.isfinite(v) for v in row) for row in rows),
            'existing_original_JSON_OHLCV_required')
        need(all(rows[i][0]<rows[i+1][0] for i in range(len(rows)-1)),'ordered_existing_JSON_OHLCV_required')
        ready[str(path)]=hashlib.sha256(raw).hexdigest()
    return task,layout,pairs,ready,method_pins


class PreparationPhase:
    def __init__(self,io,saved,boundary,charged,operation,ref,pins,ready,total,started,tick,expires,token):
        self.io=io;self.saved=saved;self.boundary=boundary;self.charged=charged;self.operation=operation;self.ref=ref
        self.pins=pins;self.ready=ready;self.total=total;self.started=started;self.tick=tick;self.expires=expires;self.token=token
    def check(self):
        io=self.io;value=self.ref['contract'];identity=value['input_sha256'];cp=io.checkpoint
        with io.owner.guard(self.saved) as actual:
            need(actual==self.boundary,'phase_actual_custody_changed')
            current,head=cp.load();plain(cp.path/'pending.json')
            need(not (cp.path/'pending.json').exists() and (current,head)==self.charged and cp.load()==(current,head),
                'phase_pending_or_head_CHANGED')
            row=current.get(day.FIELD,{}).get('operations',{}).get(self.operation)
            need(type(row) is dict and row['input_sha256']==identity and row['boundary']==actual and
                row['bound_bytes']>=self.total and row['charged_day']==value['business_day'] and row['terminal'] is False and
                self.token is io._ft_parent_preparation_token and 0<=self.token['files']<=2,'same_aggregate_preparation_charge_required')
        for path,sha in self.ready.items():
            need(hashlib.sha256(bounded_bytes(path,32*1024*1024 if Path(path).name=='transport.zip' else MAX_READY)).hexdigest()==sha,'ready_input_CHANGED')
        need(preparation_sources(self.pins)==self.pins,'terminal_preparation_source_CHANGED')
        day.check_research_validity(self.ref,io.scope_hash,self.operation,identity,actual)
        self.clock(actual)
    def clock(self,actual):
        now=datetime.now(timezone.utc)
        need(0<=time.monotonic()-self.tick<=30 and self.started<=now<self.expires and now<c.instant(actual['lease_expires_at']) and
            day.day(now)==day.day(self.started),'phase_clock_lease_or_day_CHANGED')



def preparation_native_write(native,target,payload,bound,terminal):
    """Source-backed original exclusive native operations, bounded export only.

    Preparation precedes a real source-owned phase check at each data mutation.
    Closing a handle is mandatory cleanup and cannot erase the first failure.
    The original frozen NativeFile/128 KiB other consumers are never changed.
    """
    need(type(terminal) is PreparationPhase,'source_owned_terminal_phase_required')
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


def preparation_sources(extra):
    import qf_research_d_owner as owner
    import qf_d_project_owned_writer as writer
    names={str(Path(__file__)),str(Path(owner.__file__)),str(Path(writer.__file__)),str(Path(ft.__file__))}
    names.update(extra)
    return {path:source_pin(path,1024*1024) for path in names}


def prepare_parent_inputs(worker,task_id,params):
    io=getattr(worker,'_research_d_io',None)
    saved,layout,pairs,ready,method_pins=context(worker,io,task_id,params)
    outputs,deployed,captured_pins=capture(worker,layout,params,pairs)
    need(all(method_pins.get(k)==v for k,v in captured_pins.items()),'prepared_source_CHANGED')
    pins=preparation_sources(method_pins)
    native=NativeFile();unit=native_allocation_unit()
    need(type(unit) is int and 512<=unit<=2*1024*1024 and unit&(unit-1)==0,'native_unit_UNKNOWN')
    bounds=[((len(b)+unit-1)//unit)*unit for p,b in outputs];total=sum(bounds)
    identity=input_identity(saved);phase_identity=c.digest({'task_input_sha256':identity,'phase_contract':MODE})
    tick=time.monotonic();started=datetime.now(timezone.utc)
    with checkpoint_custody(io,saved),io._guard() as boundary:
        cp=io.checkpoint;state,_=cp.load();row=state['reservations'].get(saved['task_id'])
        need(type(row) is dict and row.get('status')=='STARTED' and row.get('claim_id')==boundary['claim_id'] and
            row.get('generation')==boundary['generation'] and (row.get('request') or {}).get('input_sha256')==identity,
            'actual_original_STARTED_reservation_required')
        metadata=12*((MAX_RECORD+8192+unit-1)//unit)*unit+16*unit
        request=row['request']
        need(all(type(request.get(k)) is int and request[k]>=total+metadata for k in
            ('persistent_growth_bound_bytes','peak_bound_bytes')),'original_task_bounds_do_not_cover_preparation')
        for p,b in outputs:plain(p);need(p.parent.is_dir() and not p.exists(),'initial_destination_changed')
        need(preparation_sources(pins)==pins,'initial_preparation_source_CHANGED')
        for p,sha in ready.items():need(hashlib.sha256(bounded_bytes(p,32*1024*1024 if Path(p).name=='transport.zip' else MAX_READY)).hexdigest()==sha,'initial_ready_input_CHANGED')
        expires=min(c.instant(boundary['lease_expires_at']),started+timedelta(seconds=30))
        value={'schema':'original_owned_file_budget_v2','source_contract':MODE,'task_id':saved['task_id'],
            'input_sha256':phase_identity,'task_input_sha256':identity,'scope_sha256':io.scope_hash,'generation':boundary['generation'],
            'business_day':day.day(started),'expires_utc':expires.isoformat(),'source_pins':pins,'ready_input_source_pins':ready,
            'phase':'parent_config_inline_strategy','data_allocation_bound_bytes':total,
            'outputs':[{'path':str(p),'bytes':len(b),'payload_sha256':hashlib.sha256(b).hexdigest(),'native_data_bound':bound}
                for (p,b),bound in zip(outputs,bounds)],'max_files':2,'max_writes':2,
            'authority':'EXISTING_ADMITTED_TASK_FINITE_PARENT_PREPARATION_ONLY','execution_eligible':False}
        ref={'sha256':c.digest(value),'contract':value};operation='owned-file-v2:'+c.digest({'input_sha256':phase_identity,'contract_sha256':ref['sha256']})
        charge=day.reserve(cp,operation,phase_identity,total,unit,research_validity=ref)
        token={'operation':operation,'input_sha256':phase_identity,'task_input_sha256':identity,'poisoned':True,'files':0,'data_allocation_bytes':0}
        io._ft_parent_preparation_token=token
        phase=PreparationPhase(io,saved,boundary,cp.load(),operation,ref,pins,ready,total,started,tick,expires,token)
        for (path,raw),bound in zip(outputs,bounds):
            plain(path);need(path.parent.is_dir() and not path.exists(),'terminal_destination_changed')
            token['files']+=1;token['data_allocation_bytes']+=preparation_native_write(native,path,raw,bound,phase)
        phase.check()
    phase.check()
    receipt={'schema':MODE,'operation':operation,'task_input_sha256':identity,'outputs':value['outputs'],
        'original_charge':charge,'native_file_data_allocated_bytes':token['data_allocation_bytes'],'inline_strategy':deployed,
        'ready_input_source_pins':ready,'source_pins':pins,'original_config_intermediate_writes_captured_in_RAM':2,
        'strategy_helper_precheck':'UNSUPPORTED_REQUIRES_SEALED_JOB_RAM_AND_RESTRICTED_FACTORY',
        'original_artifact_cache_validation':bool(saved['params'].get('research_input_artifact')),'timerange_completeness':'UNKNOWN','constructor_cache_TEMP_native_writers':'UNKNOWN','external_pending_complete':False,
        'all_writer_coverage':'UNKNOWN','physical_internal_churn_bound_bytes':None,'execution_eligible':False,
        'refund':False,'automatic_retry':False}
    phase.check()
    token['poisoned']=False;io._ft_parent_preparation_receipt=receipt
    return receipt


def run_preparation_stage(worker,task_id,params):
    receipt=prepare_parent_inputs(worker,task_id,params)
    return {'status_ok':False,'result_status':'held','failure_reason':receipt['strategy_helper_precheck'],
        'engine_started':False,'economic_outcome':False,'execution_eligible':False,'D_parent_preparation':receipt}
