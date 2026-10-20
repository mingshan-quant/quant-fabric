"""Explicit FT2026.8 child entry: original parser/config/ctor/start, finite export.

Three original export sinks and the required original offline audit are captured.
The original installer and serializer use call-scoped finite read/write sinks;
only the parent materializes the fourth audit on its original admitted path. The explicit source-pinned Python
audit barrier refuses setup/constructor/data/cache file effects; native and
already-open descriptor effects remain UNKNOWN. No research admission is granted.
No ResearchDIO, parent lock, checkpoint or lease authority enters the child.
Ordinary ``python -m freqtrade`` remains the original entry.
"""
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path,PureWindowsPath
from types import FunctionType
import ast,hashlib,json,math,os,re,sys
import qf_d_ft2026_8_storage as ft
import qf_d_export_pipe_protocol_audit as wire
import qf_d_ft_metadata_audit_capture as audit
import qf_d_ft_child_readonly_effects as effects

MODE='original_ft2026_8_child_parent_restricted_export_v3'
EFFECTS_SHA='425151389ebdd2a94b082387b84e6a8d45919a17faf86058f92fbaee03ce63b4'
_BARRIER=None
_AUDIT_PAYLOAD=None
DATA_PINS={
 'data/history/datahandlers/idatahandler.py':'fa555aef8c27d0085d99a76bacfd683ae963a7bfc33842c92cea5862696a9392',
 'data/history/datahandlers/jsondatahandler.py':'e33020f61b55a9784b8cba18e5772b3c03a65234dc0c6c502c47e4db657353d6'}
ENV='QF_D_FT_CHILD_EXPORT_V1'
HANDSHAKE=b'QFDROOT1'
OFFLINE_SHA='ff1e0e382af0d427c1e5e533edf853ce9d40bfecf46520291f664aeb2a08aff2'
CLI_PINS={
 '__main__.py':'7f4c0cc1db1b59103028a67064fa516dc8e401d61c815e918bfad64ce080bc8d',
 'main.py':'caa5ba0b21e6c120d0805c29e286b8ac1ccb2ac255b9539d0e2f108116ce611a',
 'commands/arguments.py':'d5dc442fecaa5574fce7ccc8f13c7f7d2f2b4e482fe8e2fa18d75ae04ebfce19',
 'commands/optimize_commands.py':'4ee2e9ecf083fbadb8322d6c97a358177f2ffc66c1780953b74e5160b8b6e6c7'}
SPEC_KEYS={'mode','context','report_root','userdir','strategy_class',
 'strategy_file_name','strategy_sha256','offline_metadata_required','audit_binding'}
MAX_STATS_BYTES=4*1024*1024
MAX_STATS_NODES=262144
MAX_TRADES=1000

def bounded_stats(stats,strategy):
    """New child-only bound; real original orjson serialization, no truncation."""
    import numpy as np
    import orjson
    need(type(stats) is dict and type(stats.get('strategy')) is dict and set(stats['strategy'])=={strategy},
        'one_claimed_stats_strategy')
    rows=stats['strategy'][strategy]
    need(type(rows) is dict and type(rows.get('trades')) is list and len(rows['trades'])<=MAX_TRADES,
        'actual_trades_count_bound')
    count=0;upper=0
    scalars={np.int8,np.int16,np.int32,np.int64,np.uint8,np.uint16,np.uint32,np.uint64,np.bool_}
    def visit(value,depth):
        nonlocal count,upper
        count+=1;need(count<=MAX_STATS_NODES and depth<=32,'stats_tree_bound')
        upper+=4
        if type(value) is dict:
            need(all(type(k) is str and len(k)<=1024 for k in value),'stats_dict_keys')
            upper+=sum(6*len(k.encode('utf-8'))+4 for k in value)
            for item in value.values():visit(item,depth+1)
        elif type(value) is list:
            for item in value:visit(item,depth+1)
        elif type(value) in scalars:upper+=32
        elif type(value) in {np.float32,np.float64}:upper+=32;need(bool(np.isfinite(value)),'finite_stats_numpy')
        elif type(value) is np.ndarray:
            need(value.ndim<=2 and value.size<=MAX_STATS_NODES and value.nbytes<=MAX_STATS_BYTES and
                value.dtype.kind in 'biufmM' and value.flags.c_contiguous,'stats_numpy_bound')
            count+=value.size;need(count<=MAX_STATS_NODES,'stats_tree_bound')
            upper+=80*value.size
            need(value.dtype.kind!='f' or bool(np.isfinite(value).all()),'finite_stats_numpy')
        else:
            need(value is None or type(value) in (str,bool,int) or type(value) is float and math.isfinite(value),
                'exact_stats_values')
            if type(value) is str:
                need(len(value)<=ft.MAX_INPUT,'stats_string_bound');upper+=6*len(value.encode('utf-8'))+2
            elif type(value) is int:need(value.bit_length()<=4096,'stats_integer_bound');upper+=value.bit_length()+4
            else:upper+=32
        need(upper<=MAX_STATS_BYTES,'stats_pre_serialization_bound')
    visit(stats,0)
    need(len(orjson.dumps(stats,default=str,option=orjson.OPT_SERIALIZE_NUMPY))<=MAX_STATS_BYTES,'stats_serialized_bound')

def prepare_export(root,config,stats,appendix,strategy,**kwargs):
    """Call-local validator replacement; frozen R4 prepare and body unchanged.

    Only stats gets the new <=1000 trade / 4 MiB bound. Original config keeps
    the original 96 KiB validator. The same received original store/helper
    bodies, actual orjson, real Feather and three-output bounds run below.
    """
    bounded_stats(stats,strategy)
    def validate(value):
        if value is stats:bounded_stats(value,strategy)
        else:ft.json_input(value)
    namespace=dict(ft.prepare.__globals__);namespace['json_input']=validate
    scoped=FunctionType(ft.prepare.__code__,namespace,ft.prepare.__name__,ft.prepare.__defaults__)
    scoped.__kwdefaults__=dict(ft.prepare.__kwdefaults__ or {})
    return scoped(root,config,stats,appendix,**kwargs)

def need(ok,code):ft.need(ok,'child:'+code)

def strict_pairs(items):
    value={}
    for k,v in items:
        need(k not in value,'duplicate_spec_key');value[k]=v
    return value

def specification(value):
    need(type(value) is dict and set(value)==SPEC_KEYS and value['mode']==MODE,'explicit_spec_fields')
    out=deepcopy(value);out['context']=wire.context(value['context'])
    need(out['offline_metadata_required'] is True,'required_original_metadata_only')
    out['audit_binding']=audit.binding(out['audit_binding'])
    for key in ('report_root','userdir','strategy_class','strategy_file_name'):
        need(type(out[key]) is str and 0<len(out[key])<=1024,'spec_'+key)
    name=out['strategy_class'];leaf=out['strategy_file_name']
    need(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,79}',name) is not None and name.strip('_')==name and
        leaf==name+'.py' and not PureWindowsPath(leaf).is_reserved(),'exact_strategy_basename')
    need(wire._sha(out['strategy_sha256']),'spec_strategy_sha')
    return out

def load_spec(raw):
    need(type(raw) is str and 0<len(raw.encode())<=wire.MAX_HEADER,'spec_bound')
    return specification(json.loads(raw,object_pairs_hook=strict_pairs,
        parse_constant=lambda _:need(False,'nonfinite_spec')))

def source_pins():
    need(ft.source_pin(effects.__file__)==EFFECTS_SHA,'readonly_effects_source_changed')
    pins=ft.sources()
    for name,expected in DATA_PINS.items():
        need(hashlib.sha256(ft.source_bytes(ft.ROOT/name)).hexdigest()==expected,'received_data_source_changed:'+name)
        pins[name]=expected
    for name,expected in CLI_PINS.items():
        raw=ft.source_bytes(ft.ROOT/name)
        need(hashlib.sha256(raw).hexdigest()==expected,'CLI_source_changed:'+name)
        pins[name]=expected
    pins['qf_d_ft2026_8_child_restricted.py']=ft.source_pin(__file__)
    pins['qf_d_ft_child_readonly_effects.py']=EFFECTS_SHA
    pins['qf_d_export_pipe_protocol_audit.py']=ft.source_pin(wire.__file__)
    pins['qf_d_ft_metadata_audit_capture.py']=ft.source_pin(audit.__file__)
    import qf_freqtrade_offline_metadata as metadata
    need(ft.source_pin(metadata.__file__)==OFFLINE_SHA,'original_offline_loader_source_changed')
    pins['qf_freqtrade_offline_metadata.py']=OFFLINE_SHA
    return pins

def loaded(module,name):
    need(module is not None and Path(module.__file__)==ft.ROOT/name,'loaded_source_path:'+name)

def code_binding(module,path,names,*,klass=None):
    tree=ast.parse(ft.source_bytes(ft.ROOT/path));body=tree.body
    if klass is not None:body=next(n.body for n in body if isinstance(n,ast.ClassDef) and n.name==klass)
    selected=[deepcopy(n) for n in body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in selected}==set(names),'loaded_function_missing')
    unit=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*selected],type_ignores=[])
    ast.fix_missing_locations(unit);namespace={};exec(compile(unit,str(ft.ROOT/path),'exec'),namespace)
    owner=module if klass is None else getattr(module,klass)
    for name in names:
        actual=getattr(owner,name)
        need(ft.code_identity(actual.__code__)==ft.code_identity(namespace[name].__code__) and not actual.__closure__,
            'loaded_function_body_changed:'+name)

def data_code_binding(module,name,klass,names):
    """Two Windows-received JSON handler bodies, no source substitution."""
    loaded(module,name)
    raw=ft.source_bytes(ft.ROOT/name)
    need(hashlib.sha256(raw).hexdigest()==DATA_PINS[name],'received_data_source_changed:'+name)
    tree=ast.parse(raw);body=next(n.body for n in tree.body if isinstance(n,ast.ClassDef) and n.name==klass)
    selected=[deepcopy(n) for n in body if isinstance(n,ast.FunctionDef) and n.name in names]
    need({n.name for n in selected}==set(names),'received_data_function_missing')
    unit=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*selected],type_ignores=[])
    ast.fix_missing_locations(unit);namespace={};exec(compile(unit,str(ft.ROOT/name),'exec'),namespace)
    for key in names:
        actual=getattr(getattr(module,klass),key);actual=getattr(actual,'__func__',actual)
        expected=namespace[key];expected=getattr(expected,'__func__',expected)
        need(ft.code_identity(actual.__code__)==ft.code_identity(expected.__code__) and not actual.__closure__,
            'received_data_loaded_body_changed:'+key)

def bound_json_handlers():
    import freqtrade.data.history.datahandlers.idatahandler as idata
    import freqtrade.data.history.datahandlers.jsondatahandler as jdata
    data_code_binding(idata,'data/history/datahandlers/idatahandler.py','IDataHandler',
        {'__init__','ohlcv_purge','create_dir_if_needed','ohlcv_load','rename_futures_data'})
    data_code_binding(jdata,'data/history/datahandlers/jsondatahandler.py','JsonDataHandler',
        {'ohlcv_store','_ohlcv_load','_trades_store','_trades_load'})

def capture_start(backtesting,spec,pins):
    """The received original start body, with one call-local store alias."""
    need(type(_BARRIER) is effects.Barrier,'readonly_barrier_required')
    _BARRIER.assert_clean()
    spec=specification(spec)
    module=sys.modules.get('freqtrade.optimize.backtesting')
    loaded(module,'optimize/backtesting.py')
    need(type(backtesting) is module.Backtesting,'actual_Backtesting_type')
    original=module.Backtesting.start
    expected=ft.original_functions('optimize/backtesting.py',['start'],{},klass='Backtesting')['start']
    need(ft.code_identity(original.__code__)==ft.code_identity(expected.__code__) and not original.__closure__,
        'loaded_start_body_changed')
    need(source_pins()==pins==spec['context']['source_pins'],'entry_source_association')
    outputs=[];called=False
    def store(config,stats,appendix,**kwargs):
        nonlocal called
        need(not called,'one_original_store_only');called=True
        need(type(config) is dict and Path(config.get('exportdirectory',''))==Path(spec['report_root']) and
            Path(config.get('user_data_dir',spec['userdir']))==Path(spec['userdir']),'original_paths_changed')
        path=Path(spec['userdir'])/'strategies'/spec['strategy_file_name']
        need(kwargs.get('strategy_files')=={spec['strategy_class']:str(path)},'claimed_strategy_path')
        ft.plain(path.with_suffix('.json'));need(not path.with_suffix('.json').exists(),'strategy_sidecar_UNSUPPORTED')
        raw=ft.source_bytes(path)
        need(hashlib.sha256(raw).hexdigest()==spec['strategy_sha256'],'strategy_source_changed')
        need([n.name for n in ast.parse(raw).body if isinstance(n,ast.ClassDef)]==[spec['strategy_class']],
            'claimed_strategy_class_changed')
        result,prepared=prepare_export(Path(spec['report_root']),config,stats,spec['context']['appendix'],spec['strategy_class'],
            _strategy_buffers={str(path):raw},**kwargs)
        outputs.extend((p.name,b) for p,b in prepared)
        return result
    namespace=dict(original.__globals__);namespace['store_backtest_results']=store
    # Original dt_now is used here only to form the export appendix. The
    # actual start passes it to the scoped store, which uses the parent's
    # associated appendix; no strategy, price, range or result is altered.
    scoped=FunctionType(original.__code__,namespace,original.__name__,original.__defaults__)
    scoped(backtesting)
    need(called,'original_start_did_not_export')
    need(type(_AUDIT_PAYLOAD) is bytes,'required_original_audit_capture_missing')
    audit.decode(_AUDIT_PAYLOAD,spec['audit_binding'])
    chunks=wire.encode_chunks(spec['context'],(*tuple(outputs),('runtime_audit.json',_AUDIT_PAYLOAD)))
    need(source_pins()==pins and hashlib.sha256(ft.source_bytes(
        Path(spec['userdir'])/'strategies'/spec['strategy_file_name'])).hexdigest()==spec['strategy_sha256'],
        'completion_source_changed')
    _BARRIER.assert_clean()
    return chunks

def execute(argv,spec):
    """Explicit entry, not a clone of the vendor's entire main dispatcher."""
    global _BARRIER,_AUDIT_PAYLOAD
    spec=specification(spec);pins=source_pins()
    need(pins==spec['context']['source_pins'],'parent_source_association')
    need(_BARRIER is None,'readonly_single_execution_only')
    _BARRIER=effects.install(mode=effects.MODE,expected_source_sha256=EFFECTS_SHA,child_pid=os.getpid())
    _BARRIER.assert_clean()
    if spec['offline_metadata_required']:
        import qf_freqtrade_offline_metadata as metadata
        need(ft.source_pin(metadata.__file__)==OFFLINE_SHA,'original_offline_loader_source_changed')
        # The existing attested kill-switch/market loader remains mandatory.
        need(_AUDIT_PAYLOAD is None,'single_audit_capture_only')
        _AUDIT_PAYLOAD=audit.install_capture(metadata,spec['audit_binding'],_BARRIER)
    import freqtrade.commands.arguments as arguments
    import freqtrade.commands.optimize_commands as commands
    import freqtrade.optimize.backtesting as backtesting
    from freqtrade.enums import RunMode
    loaded(arguments,'commands/arguments.py');loaded(commands,'commands/optimize_commands.py')
    loaded(backtesting,'optimize/backtesting.py')
    code_binding(arguments,'commands/arguments.py',{'__init__','get_parsed_arg'},klass='Arguments')
    code_binding(commands,'commands/optimize_commands.py',{'start_backtesting','setup_optimize_configuration'})
    code_binding(backtesting,'optimize/backtesting.py',{'__init__'},klass='Backtesting')
    need(type(argv) is list and all(type(x) is str for x in argv) and sum(map(len,argv))<=32768,'argv_bound')
    args=arguments.Arguments(argv).get_parsed_arg()
    need(type(args) is dict and args.get('func') is commands.start_backtesting,'only_original_backtesting_command')
    need(source_pins()==pins,'configuration_entry_source_changed')
    config=commands.setup_optimize_configuration(args,RunMode.BACKTEST)
    need(type(config) is dict and config.get('export')=='trades' and
        Path(config.get('exportdirectory',''))==Path(spec['report_root']) and
        Path(config.get('user_data_dir',''))==Path(spec['userdir']),'original_config_paths_required')
    need(config.get('strategy')==spec['strategy_class'] and not config.get('strategy_list'),
        'single_claimed_strategy_config')
    need(config.get('dataformat_ohlcv')=='json' and config.get('dataformat_trades')=='json','received_JSON_data_format_required')
    bound_json_handlers()
    need(source_pins()==pins,'constructor_entry_source_changed')
    instance=backtesting.Backtesting(config)
    _BARRIER.assert_clean()
    chunks=capture_start(instance,spec,pins)
    bound_json_handlers()
    if spec['offline_metadata_required']:
        need(ft.source_pin(metadata.__file__)==OFFLINE_SHA,'terminal_offline_loader_source_changed')
    _BARRIER.assert_clean()
    return chunks

def main():
    # stdout belongs exclusively to binary framing in this explicit child.
    # Parent independently bounds stderr to the original 256 KiB ceiling.
    output=sys.stdout.buffer
    spec=load_spec(os.environ.get(ENV,''))
    need(spec['context']['root_binding_sha256']=='0'*64,'unbound_entry_marker_required')
    # Read no more than the fixed handshake + one extra byte. Parent closes
    # this fresh stdin after its single 72-byte write; the owned Job deadline
    # bounds this child's wait. No FT parser/constructor runs before it.
    frame=sys.stdin.buffer.read(len(HANDSHAKE)+64+1)
    need(type(frame) is bytes and len(frame)==len(HANDSHAKE)+64 and frame[:len(HANDSHAKE)]==HANDSHAKE,
        'actual_parent_root_handshake_required')
    digest=frame[len(HANDSHAKE):].decode('ascii')
    need(wire._sha(digest) and digest!='0'*64,'root_handshake_digest')
    spec['context']['root_binding_sha256']=digest
    with redirect_stdout(sys.stderr):chunks=execute(sys.argv[1:],spec)
    need(type(_BARRIER) is effects.Barrier,'readonly_barrier_required')
    _BARRIER.assert_clean()
    for chunk in chunks:
        view=memoryview(chunk)
        for offset in range(0,len(view),65536):
            block=view[offset:offset+65536]
            need(output.write(block)==len(block),'short_binary_pipe_write')
    output.flush()

if __name__=='__main__':main()
