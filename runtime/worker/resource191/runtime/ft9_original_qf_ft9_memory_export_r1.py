"""Finite pure FT9 memory-result export and explicit v3 arithmetic consumer.

This changes no FT8 route and launches no engine, CLI, network or writer.
The parent must obtain results and runtime identity from a source-qualified,
actually owned child. These pure functions neither acquire nor attest them.
"""
import qf_owned_leaf_economics_v2 as owned_v2

import ast
from copy import deepcopy
import hashlib
from io import BytesIO
import json
import math
from pathlib import PureWindowsPath
import re
from zipfile import ZIP_STORED,ZipFile,ZipInfo

import qf_ft9_exact_r4_adapter_r2 as exact_r4
from qf_native_cashflow_v2 import PROFILE,SCHEMA as CASHFLOW_SCHEMA
from qf_native_execution_contract import check_execution_v3,FREQTRADE_2026_9_PROJECT_BOT_SHA256

MODE='typed_FT9_memory_result_parent_export_r1'
MAX_STATS=4*1024*1024
MAX_METADATA=1024*1024
MAX_STRATEGY=128*1024
MAX_NODES=262144
MAX_TRADES=1000
MAX_AGGREGATE=6*1024*1024
PROFILE_CONTRACT=dict(PROFILE,schema='qf_native_execution_contract_v3',cashflow_schema=CASHFLOW_SCHEMA,
    freqtradebot_sha256=FREQTRADE_2026_9_PROJECT_BOT_SHA256)


def need(ok,code):
    if not ok:raise ValueError('ft9_memory_export:'+code)


def strategy(params):
    if owned_v2.selected(params):
        raw=owned_v2.strategy_source(params)
        return params["strategy_class"],params["strategy_file_name"],raw
    """The original materializer's exact basename/inline-source semantics."""
    name=params.get('strategy_class');leaf=params.get('strategy_file_name')
    need(type(name) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}',name) and
        re.sub(r'[^A-Za-z0-9_]+','_',name).strip('_')[:80]==name and params.get('strategy')==name and
        ('class_name' not in params or params['class_name']==name),'strategy_class')
    need(type(leaf) is str and leaf==name+'.py' and not PureWindowsPath(leaf).is_reserved(),'strategy_file_name')
    need(not any(k in params for k in ('strategy_file_base64','strategy_file_content_base64','strategy_file_url','strategy_url')),'inline_strategy_only')
    content=params.get('strategy_file_content');need(type(content) is str and content.endswith('\n'),'inline_strategy')
    raw=content.encode('utf-8');need(0<len(raw)<=MAX_STRATEGY,'strategy_bytes_bound')
    digest=hashlib.sha256(raw).hexdigest()
    need(params.get('strategy_file_sha256')==params.get('strategy_artifact_sha256')==digest,'strategy_hash')
    try:tree=ast.parse(raw)
    except (SyntaxError,ValueError,RecursionError):raise ValueError('ft9_memory_export:strategy_syntax') from None
    need([n.name for n in tree.body if isinstance(n,ast.ClassDef)]==[name],'exact_strategy_class')
    return name,leaf,raw


def finite_config(original_config,params):
    """Project an already built original config into the new explicit route.

    No Arguments, CLI, config override or fallback path is accepted here.
    Paths are retained for source-qualified reads, never derived from task
    overrides. Path shape alone does not attest custody or filesystem identity.
    Original start with export=none produces in-memory stats without its ZIP,
    metadata/latest/config/Feather/wallet/pickle export writers.
    """
    need(type(original_config) is dict and type(params) is dict,'config_and_params')
    typed_params=exact_r4.execution_view(params)
    need(params.get('freqtrade_version')=='2026.9' and typed_params.get('native_execution_contract')==PROFILE_CONTRACT and
        params.get('require_trade_cashflows') is True,'explicit_v3_request')
    forbidden=('argv','config_override','config_path_override','install_path','repo_dir','venv_path','python_exe','user_data_path','data_path','logs_path','reports_path','strategy_path','strategy_file','strategy_file_url','strategy_url','cache','cache_policy','runtime_records')
    need(not any(key in params for key in forbidden),'task_path_or_command_override')
    name,leaf,_=strategy(params)
    need(original_config.get('strategy')==name and not original_config.get('strategy_list'),'one_strategy')
    need(original_config.get('backtest_cache')=='none','cache_must_already_be_disabled')
    need(original_config.get('dataformat_ohlcv')==original_config.get('dataformat_trades')=='json','original_json_data')
    for key in ('freqai_backtest_live_models','position_stacking','enable_dynamic_pairlist'):
        need(original_config.get(key,False) is False,'unsupported_'+key)
    freqai=original_config.get('freqai',{})
    need(type(freqai) is dict and freqai.get('enabled',False) is False,'freqai_forbidden')
    need(params.get('auto_download_missing_data') is False and
        params.get('research_only') is True and params.get('live_forbidden') is True and
        params.get('dry_run_forbidden') is True,'research_offline_only')
    for key in ('user_data_dir','datadir','strategy_path'):
        value=original_config.get(key);need(isinstance(value,(str,PureWindowsPath)),'config_path_'+key)
        path=PureWindowsPath(value)
        need(path.is_absolute() and path.drive.upper()=='D:' and '..' not in path.parts,'D_config_path_'+key)
    need(PureWindowsPath(original_config['strategy_path'])==PureWindowsPath(original_config['user_data_dir'])/'strategies','exact_strategy_directory')
    pairs=params.get('pairs');need(type(pairs) is list and 0<len(pairs)<=32 and
        all(type(p) is str and 0<len(p)<=96 for p in pairs) and len(set(pairs))==len(pairs),'finite_pairs')
    exchange=original_config.get('exchange')
    need(type(exchange) is dict and exchange.get('pair_whitelist')==pairs,'original_pair_whitelist')
    need(original_config.get('pairlists')==[{'method':'StaticPairList'}],'static_pairlist')
    need(original_config.get('timeframe')==params.get('timeframe') and
        original_config.get('timerange')==params.get('timerange'),'original_dimensions')
    need(type(params.get('timerange')) is str and re.fullmatch(r'[0-9]{8}-[0-9]{8}',params['timerange']),'finite_date_range')
    output=deepcopy(original_config)
    output['export']='none'  # Explicit forward memory route, never the old CLI.
    return output


def bounded_json(value,limit):
    count=0;upper=0
    def visit(obj,depth):
        nonlocal count,upper
        count+=1;upper+=4
        need(count<=MAX_NODES and depth<=32,'tree_bound')
        if type(obj) is dict:
            need(all(type(k) is str and len(k)<=1024 for k in obj),'dict_keys')
            upper+=sum(6*len(k.encode('utf-8'))+4 for k in obj)
            for v in obj.values():visit(v,depth+1)
        elif type(obj) is list:
            for v in obj:visit(v,depth+1)
        elif type(obj) is str:
            need(len(obj)<=limit,'string_bound');upper+=6*len(obj.encode('utf-8'))+2
        elif type(obj) is int:need(obj.bit_length()<=4096,'integer_bound');upper+=obj.bit_length()+4
        elif type(obj) is float:need(math.isfinite(obj),'nonfinite_value');upper+=32
        else:need(obj is None or type(obj) is bool,'exact_json_types');upper+=8
        need(upper<=limit,'pre_serialization_bound')
    visit(value,0)
    raw=json.dumps(value,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
    need(0<len(raw)<=limit,'serialized_bound')
    return raw


def result_payloads(results,params,appendix):
    """Return three bounded bytes payloads; no filesystem writer is called.

    Results must be a lossless JSON-domain projection of actual original stats.
    Unsupported numpy/frame/custom values refuse; this function does not use
    default=str, omit trades, or reinterpret missing values as zero.
    """
    name,leaf,source=strategy(params)
    need(type(appendix) is str and re.fullmatch('[A-Za-z0-9_-]{1,80}',appendix),'parent_appendix')
    need(type(results) is dict and set(results)=={'strategy','metadata','strategy_comparison'} and type(results.get('strategy')) is dict and
        set(results['strategy'])=={name} and type(results.get('metadata')) is dict and
        set(results['metadata'])=={name},'one_result_strategy')
    native=results['strategy'][name]
    need(type(native) is dict and type(native.get('trades')) is list and
        len(native['trades'])<=MAX_TRADES and type(native.get('total_trades')) is int and
        native['total_trades']==len(native['trades']),'complete_trade_count')
    need(type(results.get('strategy_comparison')) is list and len(results['strategy_comparison'])<=1,'one_strategy_comparison')
    stats=bounded_json({'strategy':results['strategy'],'strategy_comparison':results['strategy_comparison']},MAX_STATS)
    meta=bounded_json(results['metadata'],MAX_METADATA)
    stem='backtest-result-'+appendix
    output=BytesIO()
    with ZipFile(output,'w',compression=ZIP_STORED) as archive:
        for filename,raw in ((stem+'.json',stats),(stem+'_'+name+'.py',source)):
            info=ZipInfo(filename,date_time=(2026,9,9,0,0,0));info.external_attr=0o644<<16
            archive.writestr(info,raw,compress_type=ZIP_STORED)
    archive=output.getvalue();latest=bounded_json({'latest_backtest':stem+'.zip'},1024)
    payloads=((stem+'.zip',archive),(stem+'.meta.json',meta),('.last_result.json',latest))
    need(sum(len(v) for _,v in payloads)<=MAX_AGGREGATE,'aggregate_payload_bound')
    return payloads


def recompute_v3(export,metadata,params,embedded_strategy,runtime_identity,window,*,summary=None):
    """Pure original v3 consumer; does not authenticate audit acquisition.

    The existing loaded-source verifier must qualify this complete closure;
    original parent/Hub must verify task/claim/audit/archive custody separately.
    Nothing here accepts an audit synthesized from task params or version text.
    """
    name,_,source=strategy(params)
    need(type(embedded_strategy) is bytes and embedded_strategy==source,'same_strategy_bytes')
    need(type(runtime_identity) is dict,'bound_runtime_identity_required')
    for key,expected in PROFILE_CONTRACT.items():
        if key not in ('schema','cashflow_schema'):
            need(key in runtime_identity and runtime_identity[key]==expected,'runtime_identity_'+key)
    need(type(window) in (list,tuple) and len(window)==2 and
        all(type(v) is int and v>0 for v in window) and window[0]<=window[1],'external_execution_window')
    typed_params=exact_r4.execution_view(params)
    need(typed_params.get('native_execution_contract')==PROFILE_CONTRACT,'execution_contract')
    bounded_json(export,MAX_STATS);bounded_json(metadata,MAX_METADATA)
    return check_execution_v3(export,metadata,typed_params,name,embedded_strategy,
        runtime_identity['freqtrade_version'],execution_contract=PROFILE_CONTRACT,
        runtime_identity=runtime_identity,summary=summary,expected_run_seconds=tuple(window))
