"""Pure paired v3 source capsule; never claims archive/auth/resource custody.

The old v1 artifact wrapper/FT8 route are untouched. Caller must acquire actual
source-qualified child results, runtime audit and original expected context.
This bounded codec compares their association; it cannot authenticate inputs.
"""
import hashlib
from decimal import Decimal
from io import BytesIO
import json
import re
import stat
from zipfile import ZIP_STORED,ZipFile,ZipInfo,BadZipFile

from qf_ft9_memory_export_r1 import MAX_STATS,MAX_METADATA,MAX_STRATEGY,PROFILE_CONTRACT,bounded_json,strategy
from qf_native_execution_contract import check_execution_v3
from qf_research_cashflow import load_export_bytes,_validate_tree

import qf_ft9_exact_r4_adapter_r2 as exact_r4
SCHEMA='typed_FT9_native_source_capsule_v2'
R4_SCHEMA='typed_FT9_native_source_capsule_exact_R4_v1'
CONTEXT_SCHEMA='typed_FT9_original_parent_context_v1'
PART_LIMITS={'stats.json':MAX_STATS,'export_metadata.json':MAX_METADATA,
             'strategy.py':MAX_STRATEGY,'runtime_audit.json':256*1024,'source.json':16384}
MAX_CAPSULE=6*1024*1024
CONTEXT_KEYS={'schema','task_id','claim_id','worker_generation','params_sha256',
              'grant_sha256','runtime_ready_sha256','parent_window_sha256'}
AUDIT_KEYS={'schema_version','status','installed_at','bundle_path','bundle_sha256',
    'contract_sha256','contract_hash_algorithm','semantic_class','historical_truth',
    'network_mode','exchange_id','required_symbols','raw_exchange_info_sha256',
    'ccxt_version','freqtrade_version','freqtrade_static_leverage_tiers_sha256',
    'execution_assumption_sha256','network_block','runtime_control_forward'}

def need(ok,code):
 if not ok:raise ValueError('ft9_capsule_r2:'+code)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def strict_object(pairs):
 result={}
 for key,value in pairs:
  need(key not in result,'duplicate_JSON_key');result[key]=value
 return result

def decode(raw,limit):
 need(type(raw) is bytes and 0<len(raw)<=limit,'JSON_byte_bound')
 value=json.loads(raw,object_pairs_hook=strict_object,parse_constant=lambda _:need(False,'nonfinite_JSON'))
 need(type(value) is dict,'JSON_object');bounded_json(value,limit)
 return value

def params_digest(params):
 bounded_json(params,MAX_METADATA)
 return sha(json.dumps(params,sort_keys=True,separators=(',',':'),allow_nan=False).encode())

def cost_object(raw,limit):
 need(type(raw) is bytes and 0<len(raw)<=limit,'cost_JSON_byte_bound')
 value=json.loads(raw,parse_float=Decimal,object_pairs_hook=strict_object,parse_constant=lambda _:need(False,'nonfinite_JSON'))
 need(type(value) is dict,'cost_JSON_object');_validate_tree(value)
 return value

def context(value):
 need(type(value) is dict and set(value)==CONTEXT_KEYS and value['schema']==CONTEXT_SCHEMA,'context_fields')
 for key in ('task_id','claim_id','worker_generation'):
  need(type(value[key]) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,200}',value[key]),'context_identifier_'+key)
 for key in CONTEXT_KEYS-{'schema','task_id','claim_id','worker_generation'}:
  need(type(value[key]) is str and re.fullmatch('[0-9a-f]{64}',value[key]),'context_digest_'+key)
 return dict(value)

def execution_window(value):
 need(type(value) in (list,tuple) and len(value)==2 and all(type(x) is int and x>0 for x in value) and value[0]<=value[1],'execution_window')
 return list(value)

def audit_object(value):
 need(type(value) is dict and set(value)<=AUDIT_KEYS and value.get('schema_version')=='freqtrade_offline_metadata_runtime_audit_v1' and
      value.get('status')=='installed' and value.get('freqtrade_version')=='2026.9' and
      value.get('historical_truth') is False and value.get('network_mode')=='offline_replay_fail_closed' and
      value.get('network_block')=='ccxt_sync_and_async_fetch_for_binanceusdm','offline_audit_shape')
 for key in ('bundle_sha256','contract_sha256'):
  need(type(value.get(key)) is str and re.fullmatch('[0-9a-f]{64}',value[key]),'offline_audit_hash_'+key)
 need(type(value.get('installed_at')) is str,'audit_time_required')
 return dict(value)

def identity(value):
 need(type(value) is dict and set(value)==set(PROFILE_CONTRACT)-{'schema','cashflow_schema'},'runtime_identity_fields')
 need(all(value[key]==PROFILE_CONTRACT[key] for key in value),'runtime_identity_mismatch')
 return dict(value)

def make_capsule(stats_raw,metadata_raw,params,embedded_strategy,runtime_audit,runtime_identity,expected_context,window):
 name,_,expected_strategy=strategy(params)
 need(type(stats_raw) is bytes and 0<len(stats_raw)<=MAX_STATS,'stats_raw_byte_bound')
 export=load_export_bytes(stats_raw);metadata=cost_object(metadata_raw,MAX_METADATA)
 need(type(embedded_strategy) is bytes and embedded_strategy==expected_strategy,'same_strategy_source')
 need(type(export) is dict and type(export.get('strategy')) is dict and set(export['strategy'])=={name} and
      type(metadata) is dict and set(metadata)=={name},'one_complete_strategy')
 native=export['strategy'][name]
 need(type(native) is dict and type(native.get('trades')) is list and len(native['trades'])<=1000 and
      type(native.get('total_trades')) is int and native['total_trades']==len(native['trades']),'finite_complete_trade_count')
 c=context(expected_context);w=execution_window(window);a=audit_object(runtime_audit);i=identity(runtime_identity)
 need(c['params_sha256']==params_digest(params),'params_context_mismatch')
 parts={'stats.json':stats_raw,'export_metadata.json':metadata_raw,
        'strategy.py':embedded_strategy,'runtime_audit.json':bounded_json(a,PART_LIMITS['runtime_audit.json'])}
 source=dict(schema=SCHEMA,context=c,execution_window_seconds=w,runtime_identity=i,
             files={name:dict(bytes=len(raw),sha256=sha(raw)) for name,raw in parts.items()},
             qualification='ASSOCIATION_AND_ARITHMETIC_ONLY')
 if exact_r4.selected(params):
  source['schema']=R4_SCHEMA
  source['exact_R4_projection']=exact_r4.cost_projection_record(params)
 parts['source.json']=bounded_json(source,PART_LIMITS['source.json'])
 output=BytesIO()
 with ZipFile(output,'w',compression=ZIP_STORED) as archive:
  for name,raw in sorted(parts.items()):
   info=ZipInfo(name,date_time=(2026,9,9,0,0,0));info.external_attr=0o644<<16;archive.writestr(info,raw,compress_type=ZIP_STORED)
 raw=output.getvalue();need(len(raw)<=MAX_CAPSULE,'capsule_byte_bound');return raw

def read_capsule(raw):
 need(type(raw) is bytes and 0<len(raw)<=MAX_CAPSULE,'capsule_byte_bound')
 try:
  with ZipFile(BytesIO(raw)) as archive:
   rows=archive.infolist()
   need(len(rows)==len(PART_LIMITS) and {x.filename for x in rows}==set(PART_LIMITS),'exact_capsule_members')
   need(len({x.filename for x in rows})==len(rows),'duplicate_capsule_member')
   parts={};total=0
   for item in rows:
    need(item.compress_type==ZIP_STORED and not stat.S_ISLNK(item.external_attr>>16) and
         0<item.file_size<=PART_LIMITS[item.filename] and item.compress_size==item.file_size,'capsule_member_shape')
    total+=item.file_size;need(total<=MAX_CAPSULE,'expanded_capsule_bound')
    with archive.open(item) as handle:part=handle.read(PART_LIMITS[item.filename]+1)
    need(len(part)==item.file_size,'capsule_member_size');parts[item.filename]=part
 except (BadZipFile,KeyError,OSError,RuntimeError,NotImplementedError):
  raise ValueError('ft9_capsule_r2:invalid_archive') from None
 source=decode(parts.pop('source.json'),PART_LIMITS['source.json'])
 base_keys={'schema','context','execution_window_seconds','runtime_identity','files','qualification'}
 need((set(source)==base_keys and source['schema']==SCHEMA or
       set(source)==base_keys|{'exact_R4_projection'} and source['schema']==R4_SCHEMA) and
      source['qualification']=='ASSOCIATION_AND_ARITHMETIC_ONLY','capsule_source_schema')
 context(source['context']);execution_window(source['execution_window_seconds']);identity(source['runtime_identity'])
 need(type(source['files']) is dict and set(source['files'])==set(parts),'capsule_file_index')
 for name,part in parts.items():
  row=source['files'][name]
  need(type(row) is dict and set(row)=={'bytes','sha256'} and type(row['bytes']) is int and
       row['bytes']==len(part) and row['sha256']==sha(part),'capsule_file_identity')
 return source,parts

def recompute_paired(raw,params,expected_context,window,*,summary=None):
 """Explicit original v3 entry; no old-v1 result or audit version fallback."""
 source,parts=read_capsule(raw);c=context(expected_context);w=execution_window(window)
 need(source['context']==c and source['execution_window_seconds']==w,'external_context_or_window_mismatch')
 need(c['params_sha256']==params_digest(params),'params_context_mismatch')
 audit=audit_object(decode(parts['runtime_audit.json'],PART_LIMITS['runtime_audit.json']))
 if exact_r4.selected(params):
  need(audit.get('runtime_control_forward')==exact_r4.ccxt_runtime_forward(params) and audit.get('ccxt_version')==exact_r4.RUNTIME_CCXT_FORWARD['loaded_ccxt_version'],'exact_R4_runtime_control_forward')
 else:need('runtime_control_forward' not in audit,'generic_runtime_control_forbidden')
 contract=params.get('deterministic_validator_metadata')
 need(type(contract) is dict and contract.get('bundle_sha256')==audit['bundle_sha256'] and
      contract.get('execution_contract_sha256')==audit['contract_sha256'] and
      contract.get('freqtrade_version_expected')==audit['freqtrade_version'],'original_offline_contract_binding')
 from datetime import datetime
 try:installed=datetime.fromisoformat(audit['installed_at'].replace('Z','+00:00'))
 except (ValueError,TypeError):raise ValueError('ft9_capsule_r2:audit_time') from None
 need(installed.tzinfo is not None and w[0]<=installed.timestamp()<=w[1],'audit_execution_window')
 name,_,expected_strategy=strategy(params)
 need(parts['strategy.py']==expected_strategy,'same_strategy_source')
 typed_params=exact_r4.execution_view(params)
 if exact_r4.selected(params):
  need(source['schema']==R4_SCHEMA and source.get('exact_R4_projection')==exact_r4.cost_projection_record(params),'exact_R4_projection')
 else:need(source['schema']==SCHEMA,'capsule_source_schema')
 need(typed_params.get('native_execution_contract')==PROFILE_CONTRACT,'explicit_v3_contract')
 export=load_export_bytes(parts['stats.json']);metadata=cost_object(parts['export_metadata.json'],MAX_METADATA)
 native=export.get('strategy',{}).get(name,{})
 need(type(native.get('trades')) is list and len(native['trades'])<=1000,'finite_trade_count')
 report=check_execution_v3(export,metadata,typed_params,name,parts['strategy.py'],
      source['runtime_identity']['freqtrade_version'],execution_contract=PROFILE_CONTRACT,
      runtime_identity=source['runtime_identity'],summary=summary,expected_run_seconds=tuple(w))
 result=dict(schema='typed_FT9_paired_native_candidate_v2',report=report,capsule_sha256=sha(raw),
             context=c,scope='SUPPORTED_FIELD_ASSOCIATION_AND_V3_ARITHMETIC_ONLY',
             archive_or_audit_authentication=False,loaded_runtime_proven=False,
             resource_qualification=False,execution_eligible=False,economic_admission=False)
 if exact_r4.selected(params):
  result['schema']='typed_FT9_paired_native_candidate_exact_R4_v1'
  result['exact_R4_projection']=exact_r4.cost_projection_record(params)
 return result
