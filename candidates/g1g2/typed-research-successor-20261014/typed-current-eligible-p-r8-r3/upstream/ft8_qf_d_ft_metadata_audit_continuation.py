"""Source-bound capture of the required original offline metadata audit.

Only two installer read/write boundaries are scoped: a bounded immutable bundle
read and the original audit Path sink. No global module patch or write whitelist.
The original install body, CCXT kill switches and original JSON serialization run.
Captured bytes are data, never a native effects or D admission certificate.
"""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from types import FunctionType
from datetime import datetime
import ast,hashlib,json,os,stat
import qf_d_ft2026_8_storage as ft

MODE='original_ft2026_8_parent_metadata_audit_v1'
OFFLINE_SHA='ff1e0e382af0d427c1e5e533edf853ce9d40bfecf46520291f664aeb2a08aff2'
MAX_AUDIT=256*1024
MAX_BUNDLE=1024*1024
MAX_STATIC_TIERS=4*1024*1024
BINDING_KEYS={'audit_path','bundle_path','bundle_sha256','contract_sha256','contract_hash_algorithm',
 'required_symbols','raw_exchange_info_sha256','metadata_semantic_class','freqtrade_version_expected','ccxt_version_expected'}
AUDIT_KEYS={'schema_version','status','installed_at','bundle_path','bundle_sha256','contract_sha256',
 'contract_hash_algorithm','semantic_class','historical_truth','network_mode','exchange_id','required_symbols',
 'raw_exchange_info_sha256','ccxt_version','freqtrade_version','freqtrade_static_leverage_tiers_sha256',
 'execution_assumption_sha256','network_block'}

def need(ok,code):ft.need(ok,'audit_capture:'+code)
def sha(value):return type(value) is str and len(value)==64 and all(v in '0123456789abcdef' for v in value)

_WORKSPACE_SOURCE='import hashlib\ndef _metadata_compact_workspace(layout, run_dir, bundle_sha256, contract_sha256):\n    """Choose a bounded local workspace for one immutable metadata input.\n\n        Worker task identifiers and Hub bundle filenames are intentionally\n        descriptive and can exceed the legacy Windows path boundary when they\n        are nested below a structured-backtest run directory. The local\n        materialization path is therefore derived from immutable identities,\n        never from a mutable filename. The original contract filename remains\n        the Hub retrieval identity; this compact name is only a local storage\n        representation and is re-hashed before use.\n        """\n    root = Path(layout[\'backtest_results_path\']) / \'.qf_meta\'\n    seed = \'\\x00\'.join((str(run_dir), str(bundle_sha256).lower(), str(contract_sha256).lower()))\n    workspace_id = hashlib.sha256(seed.encode(\'utf-8\')).hexdigest()[:24]\n    workspace = root / workspace_id\n    bundle_path = workspace / \'bundle.json\'\n    audit_path = workspace / \'runtime_audit.json\'\n    if max(len(str(bundle_path)), len(str(audit_path))) > 200:\n        raise RuntimeError(\'metadata_bundle_destination_path_budget_exceeded\')\n    return (workspace, bundle_path, audit_path)'

def binding(value):
    need(type(value) is dict and set(value)==BINDING_KEYS,'binding_fields')
    out=deepcopy(value)
    for k in BINDING_KEYS-{'required_symbols'}:
        need(type(out[k]) is str and 0<len(out[k])<=1024,'binding_string:'+k)
    for k in ('audit_path','bundle_path'):
        need(len(out[k])<=200 and Path(out[k]).is_absolute(),'binding_path')
    for k in ('bundle_sha256','contract_sha256','raw_exchange_info_sha256'):need(sha(out[k]),'binding_sha')
    need(out['contract_hash_algorithm']=='sha256_canonical_json_utf8_sort_keys_compact_v1' and
         out['metadata_semantic_class']=='AS_OF_AUTHORITATIVE_SNAPSHOT','binding_semantics')
    symbols=out['required_symbols'];need(type(symbols) is list and 1<=len(symbols)<=64 and
         all(type(x) is str and 0<len(x)<=128 for x in symbols) and symbols==sorted(set(symbols)),'binding_symbols')
    return out

def parent_binding(worker,io,layout,report_root,prepared):
    """Before any charge, bind the actual original path and immutable task contract."""
    contract=io._task.get('params',{}).get('deterministic_validator_metadata')
    need(type(contract) is dict and type(prepared) is dict and prepared.get('required') is True and
         prepared.get('all_ready') is True,'original_prepared_metadata_required')
    namespace={};exec(compile(_WORKSPACE_SOURCE,'original-Worker-workspace-body','exec'),
         {'Path':Path,'hashlib':hashlib},namespace)
    original=worker._metadata_compact_workspace
    need(ft.code_identity(original.__code__)==ft.code_identity(namespace['_metadata_compact_workspace'].__code__),
         'original_workspace_body_changed')
    userdir=Path(io.active_path('userdir'));reports=Path(io.active_path('reports'))
    need(Path(report_root)==reports and Path(layout['backtest_results_path'])==userdir/'backtest_results',
         'original_layout_binding')
    bundle=contract.get('bundle_sha256');digest=contract.get('execution_contract_sha256')
    need(sha(bundle) and sha(digest),'original_contract_hashes')
    identity={k:v for k,v in contract.items() if k!='execution_contract_sha256'}
    need(hashlib.sha256(json.dumps(identity,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()==digest,
         'original_contract_identity')
    workspace,bundle_path,audit_path=original(layout,reports,bundle,digest)
    value=binding({'audit_path':str(audit_path),'bundle_path':str(bundle_path),'bundle_sha256':bundle,
        'contract_sha256':digest,'contract_hash_algorithm':contract['contract_hash_algorithm'],
        'required_symbols':contract['required_symbols'],'raw_exchange_info_sha256':contract['raw_exchange_info_sha256'],
        'metadata_semantic_class':contract['metadata_semantic_class'],'freqtrade_version_expected':contract['freqtrade_version_expected'],
        'ccxt_version_expected':contract['ccxt_version_expected']})
    need(prepared.get('runtime_audit_path')==value['audit_path'] and prepared.get('bundle_path')==value['bundle_path'] and
         prepared.get('bundle_sha256')==bundle and prepared.get('execution_contract_sha256')==digest,'prepared_binding_changed')
    expected_env=environment(value)
    need(type(prepared.get('environment')) is dict and all(prepared['environment'].get(k)==v for k,v in expected_env.items()),
         'prepared_environment_changed')
    ft.plain(workspace);ft.plain(bundle_path);ft.plain(audit_path)
    need(workspace.is_dir() and bundle_path.is_file() and not audit_path.exists(),'existing_exclusive_audit_workspace')
    need(hashlib.sha256(read_bound(bundle_path,MAX_BUNDLE)).hexdigest()==bundle,'original_bundle_hash_changed')
    return value

def environment(value):
    value=binding(value)
    return {'QF_FREQTRADE_OFFLINE_METADATA_BUNDLE':value['bundle_path'],
        'QF_FREQTRADE_OFFLINE_METADATA_BUNDLE_SHA256':value['bundle_sha256'],
        'QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_SHA256':value['contract_sha256'],
        'QF_FREQTRADE_OFFLINE_METADATA_CONTRACT_HASH_ALGORITHM':value['contract_hash_algorithm'],
        'QF_FREQTRADE_OFFLINE_METADATA_REQUIRED_SYMBOLS':json.dumps(value['required_symbols'],ensure_ascii=True,separators=(',',':')),
        'QF_FREQTRADE_OFFLINE_METADATA_AUDIT_PATH':value['audit_path']}

def read_bound(path,cap):
    path=Path(path);ft.plain(path);before=path.stat()
    shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=cap,'bounded_regular_input')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as stream:
        need(shape(os.fstat(stream.fileno()))==shape(before),'input_open_changed')
        raw=stream.read(cap+1)
        need(len(raw)==before.st_size and shape(os.fstat(stream.fileno()))==shape(before),'input_read_changed')
    ft.plain(path);need(shape(path.stat())==shape(before),'input_path_changed')
    return raw

def payload(value,bound):
    bound=binding(bound);need(type(value) is dict and set(value)==AUDIT_KEYS,'audit_fields')
    need(value['schema_version']=='freqtrade_offline_metadata_runtime_audit_v1' and value['status']=='installed' and
        value['historical_truth'] is False and value['network_mode']=='offline_replay_fail_closed' and
        value['exchange_id']=='binanceusdm' and value['network_block']=='ccxt_sync_and_async_fetch_for_binanceusdm','audit_semantics')
    fields={'bundle_path':'bundle_path','bundle_sha256':'bundle_sha256','contract_sha256':'contract_sha256',
        'contract_hash_algorithm':'contract_hash_algorithm','semantic_class':'metadata_semantic_class',
        'required_symbols':'required_symbols','raw_exchange_info_sha256':'raw_exchange_info_sha256',
        'ccxt_version':'ccxt_version_expected','freqtrade_version':'freqtrade_version_expected'}
    need(all(value[k]==bound[v] for k,v in fields.items()),'audit_original_binding_changed')
    need(all(type(v) is str and len(v)<=1024 for k,v in value.items() if k not in ('historical_truth','required_symbols')),
         'audit_scalar_bound')
    need(sha(value['execution_assumption_sha256']) and (value['freqtrade_static_leverage_tiers_sha256']=='' or
         sha(value['freqtrade_static_leverage_tiers_sha256'])),'audit_source_hash')
    stamp=datetime.fromisoformat(value['installed_at'].replace('Z','+00:00'));need(stamp.tzinfo is not None,'audit_timestamp')
    raw=(json.dumps(value,ensure_ascii=True,indent=2)+'\n').encode('utf-8')
    need(0<len(raw)<=MAX_AUDIT,'audit_byte_bound');return raw

def decode(raw,bound):
    need(type(raw) is bytes and 0<len(raw)<=MAX_AUDIT,'audit_byte_bound')
    def pairs(items):
        out={}
        for k,v in items:need(k not in out,'audit_duplicate_keys');out[k]=v
        return out
    value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'audit_nonfinite'))
    need(payload(value,bound)==raw,'original_audit_serialization');return value

def install_capture(metadata,bound,barrier):
    """Execute actual source-pinned installer with only finite private I/O sinks."""
    bound=binding(bound);need(ft.source_pin(metadata.__file__)==OFFLINE_SHA,'original_loader_source_changed')
    raw=ft.source_bytes(metadata.__file__)
    # Compile the complete bounded source without executing it. Python's module
    # constant interning affects nested function bytecode; a detached AST body
    # is not an exact identity check for this installer.
    compiled=compile(raw,str(metadata.__file__),'exec',dont_inherit=True)
    for name in ('install_from_env','_audit','_read_bundle','_sha256_path','_freqtrade_static_leverage_hash'):
        codes=[value for value in compiled.co_consts if type(value) is type(compiled) and value.co_name==name]
        actual=getattr(metadata,name)
        need(len(codes)==1 and ft.code_identity(actual.__code__)==ft.code_identity(codes[0]) and not actual.__closure__,
             'original_loader_body_changed:'+name)
    need(all(os.environ.get(k)==v for k,v in environment(bound).items()),'child_original_environment_changed')
    barrier.assert_clean();bundle_raw=read_bound(bound['bundle_path'],MAX_BUNDLE)
    need(hashlib.sha256(bundle_raw).hexdigest()==bound['bundle_sha256'],'bundle_snapshot_hash')
    class Bundle:
        def __str__(self):return bound['bundle_path']
        def is_file(self):return True
        def open(self,mode):need(mode=='rb','bundle_read_mode');return BytesIO(bundle_raw)
        def read_text(self,encoding):need(encoding=='utf-8','bundle_encoding');return bundle_raw.decode('utf-8')
    immutable=Bundle()
    def bundle_path(path):need(str(path)==bound['bundle_path'],'bundle_path_changed');return immutable
    namespace=dict(metadata._sha256_path.__globals__);namespace['Path']=bundle_path
    hash_scoped=FunctionType(metadata._sha256_path.__code__,namespace,metadata._sha256_path.__name__)
    namespace=dict(metadata._read_bundle.__globals__);namespace.update(Path=bundle_path,_sha256_path=hash_scoped)
    read_scoped=FunctionType(metadata._read_bundle.__code__,namespace,metadata._read_bundle.__name__)
    captured=[];created=False
    class Sink:
        @property
        def parent(self):return self
        def mkdir(self,*,parents,exist_ok):
            nonlocal created
            need(parents is True and exist_ok is True and not created and not captured,'audit_sink_once');created=True
        def write_text(self,text,*,encoding):
            need(created and not captured and type(text) is str and encoding=='utf-8','audit_sink_sequence')
            raw=text.encode('utf-8');decode(raw,bound);captured.append(raw);return len(text)
    def audit_path(path):need(str(path)==bound['audit_path'],'audit_target_changed');return Sink()
    namespace=dict(metadata._audit.__globals__);namespace['Path']=audit_path
    original_audit=FunctionType(metadata._audit.__code__,namespace,metadata._audit.__name__)
    def capture(value):
        payload(value,bound) # bound before the original serializer allocation
        original_audit(value)
    static_observations=[]
    def static_hash(path):
        # The original find_spec/path/absent branch remains unchanged. A present
        # real static tier file is bounded and stable instead of an unbounded
        # hash iterator. Absence remains the original empty unknown value.
        digest=hashlib.sha256(read_bound(path,MAX_STATIC_TIERS)).hexdigest()
        static_observations.append((Path(path),digest));return digest
    namespace=dict(metadata._freqtrade_static_leverage_hash.__globals__);namespace['_sha256_path']=static_hash
    tiers=FunctionType(metadata._freqtrade_static_leverage_hash.__code__,namespace,metadata._freqtrade_static_leverage_hash.__name__)
    namespace=dict(metadata.install_from_env.__globals__);namespace.update(_audit=capture,_read_bundle=read_scoped,_freqtrade_static_leverage_hash=tiers)
    install=FunctionType(metadata.install_from_env.__code__,namespace,metadata.install_from_env.__name__)
    install();need(len(captured)==1,'required_original_audit_missing')
    need(hashlib.sha256(read_bound(bound['bundle_path'],MAX_BUNDLE)).hexdigest()==bound['bundle_sha256'] and
        ft.source_pin(metadata.__file__)==OFFLINE_SHA,'terminal_original_sources_changed')
    need(all(hashlib.sha256(read_bound(path,MAX_STATIC_TIERS)).hexdigest()==digest for path,digest in static_observations),
        'terminal_original_static_tiers_changed')
    barrier.assert_clean();return captured[0]


def revalidate_parent_binding(io,value):
    """No caller path/digest can widen the saved original task or active layout."""
    value=binding(value);task=io._task;contract=task.get('params',{}).get('deterministic_validator_metadata')
    need(type(contract) is dict,'actual_metadata_contract_required')
    identity={k:v for k,v in contract.items() if k!='execution_contract_sha256'}
    digest=hashlib.sha256(json.dumps(identity,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    need(digest==contract.get('execution_contract_sha256')==value['contract_sha256'],'actual_metadata_contract_identity')
    fields={'bundle_sha256':'bundle_sha256','contract_hash_algorithm':'contract_hash_algorithm',
        'required_symbols':'required_symbols','raw_exchange_info_sha256':'raw_exchange_info_sha256',
        'metadata_semantic_class':'metadata_semantic_class','freqtrade_version_expected':'freqtrade_version_expected',
        'ccxt_version_expected':'ccxt_version_expected'}
    need(all(value[k]==contract[v] for k,v in fields.items()),'actual_metadata_contract_changed')
    namespace={};exec(compile(_WORKSPACE_SOURCE,'retained-original-workspace-body','exec'),
        {'Path':Path,'hashlib':hashlib},namespace)
    layout={'backtest_results_path':Path(io.active_path('userdir'))/'backtest_results'}
    workspace,bundle,audit=namespace['_metadata_compact_workspace'](layout,Path(io.active_path('reports')),
        value['bundle_sha256'],value['contract_sha256'])
    need(value['bundle_path']==str(bundle) and value['audit_path']==str(audit),'actual_original_metadata_path_changed')
    return value
