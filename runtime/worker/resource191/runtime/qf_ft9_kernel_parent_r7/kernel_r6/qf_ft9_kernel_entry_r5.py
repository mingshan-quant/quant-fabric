"""Fixed source-limited original Backtesting child, no original CLI fallback.

This entry does not issue/validate grants or claim an OS filesystem/network
sandbox. The original parent must launch it in its owned Job with the same
numeric reservation, lease, finite effect window and physical pre/post account.
Installed source readonly is retained as the original READY requirement.
"""
import base64
import hashlib
import importlib.abc
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import time

MODE='typed-FT9-finite-backtesting-memory-r5'
MAX_INPUT=1024*1024
MAX_OUTPUT=9*1024*1024
INDEX_SHA='e40dd1157dd8f43413909ada800c4555d9a2866eb829186ca172d83112c46bc2'
_KERNEL_STAGE='SOURCE'
_KERNEL_EFFECT_ATTEMPTED=False

class Refusal(ValueError):
 def __init__(self,predicate,input_context=None):
  super().__init__(predicate);self.predicate=predicate;self.input_context=input_context

def need(ok,predicate):
 if not ok:raise Refusal(predicate)

class FixedLoader(importlib.abc.Loader):
 def __init__(self,path,pin):self.path,self.pin=path,pin
 def create_module(self,spec):return None
 def exec_module(self,module):
  # Use the same physical/nlink/hash reader as the private command builder.
  from qf_ft9_source_subset_r5 import shape
  import stat
  for part in (self.path,*self.path.parents):
   s=part.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'PRIVATE_SOURCE_REPARSE')
  before=self.path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=128*1024,'PRIVATE_SOURCE_SHAPE')
  fd=os.open(self.path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
  with os.fdopen(fd,'rb') as handle:
   need(shape(os.fstat(handle.fileno()))==shape(before),'PRIVATE_SOURCE_OPEN_CHANGED')
   raw=handle.read(128*1024+1)
   need(shape(os.fstat(handle.fileno()))==shape(before),'PRIVATE_SOURCE_READ_CHANGED')
  need(shape(self.path.lstat())==shape(before) and hashlib.sha256(raw).hexdigest()==self.pin,'PRIVATE_SOURCE_IDENTITY')
  exec(compile(raw,str(self.path),'exec',dont_inherit=True),vars(module))

class FixedFinder(importlib.abc.MetaPathFinder):
 def __init__(self,root,index):self.root,self.index=root,index
 def find_spec(self,name,path=None,target=None):
  if name not in self.index:return None
  row=self.index[name];source=self.root/row['path']
  return importlib.util.spec_from_file_location(name,source,loader=FixedLoader(source,row['sha256']))

def install_private():
 root=Path(__file__).resolve().parent;index_path=root/'SOURCE_INDEX.json'
 raw=index_path.read_bytes();need(len(raw)<=32768 and hashlib.sha256(raw).hexdigest()==INDEX_SHA,'PRIVATE_INDEX_IDENTITY')
 index=json.loads(raw)
 need(type(index) is dict and len(index)<=32 and all(type(name) is str and type(row) is dict and set(row)=={'path','bytes','sha256'} and type(row['path']) is str and not Path(row['path']).is_absolute() and '..' not in Path(row['path']).parts for name,row in index.items()),'PRIVATE_INDEX_SHAPE')
 need(not any(name in sys.modules for name in index),'PRIVATE_NAMESPACE_ALREADY_LOADED')
 # The first source module is installed by an identical local check to avoid
 # recursive import of the physical-reader helper inside its own loader.
 row=index['qf_ft9_source_subset_r5'];source=root/row['path']
 import stat,types
 for part in (source,*source.parents):
  info=part.lstat();need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,'PRIVATE_SOURCE_REPARSE')
 before=source.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==row['bytes'],'PRIVATE_SOURCE_SHAPE')
 stable=lambda v:(v.st_dev,v.st_ino,v.st_mode,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns,getattr(v,'st_file_attributes',0))
 raw=source.read_bytes();need(hashlib.sha256(raw).hexdigest()==row['sha256'] and stable(source.lstat())==stable(before),'PRIVATE_SOURCE_IDENTITY')
 module=types.ModuleType('qf_ft9_source_subset_r5');module.__file__=str(source)
 module.__spec__=importlib.util.spec_from_file_location(module.__name__,source)
 sys.modules[module.__name__]=module
 exec(compile(raw,str(source),'exec',dont_inherit=True),vars(module))
 finder=FixedFinder(root,index);sys.meta_path.insert(0,finder)
 return finder

def specification(value):
 from qf_ft9_capsule_forward_r2 import context,params_digest
 need(type(value) is dict and set(value)=={'mode','config','params','runtime_binding','source_context'} and value['mode']==MODE,'EXPLICIT_KERNEL_SPEC')
 params=value['params'];binding=value['runtime_binding'];ctx=context(value['source_context'])
 need(type(params) is type(binding) is type(value['config']) is dict,'KERNEL_FIELDS_SHAPE')
 need(ctx['params_sha256']==params_digest(params) and binding.get('task_id')==ctx['task_id'] and binding.get('ready_sha256')==ctx['runtime_ready_sha256'],'ORIGINAL_CONTEXT_AND_READY')
 need(binding.get('version')=='2026.9' and binding.get('runtime_profile')=='freqtrade-2026.9-staged-v1' and binding.get('source_readonly_required') is True,'ORIGINAL_RUNTIME_PROFILE')
 return value

def candle_rows(value,file_ordinal):
 need(type(value) is list,'FINITE_ORIGINAL_CANDLE_ROWS')
 for row_ordinal,row in enumerate(value):
  if type(row) is not list or not 2<=len(row)<=12:
   raise Refusal('FINITE_ORIGINAL_CANDLE_ROWS',dict(file_ordinal=file_ordinal,row_ordinal=row_ordinal,column_ordinal=None))
  for column_ordinal,scalar in enumerate(row):
   if not(type(scalar) is int and scalar.bit_length()<=4096 or type(scalar) is float and math.isfinite(scalar)):
    raise Refusal('CANDLE_SCALAR_NONFINITE_OR_TYPE',dict(file_ordinal=file_ordinal,row_ordinal=row_ordinal,column_ordinal=column_ordinal))
 return len(value)

def single_strategy_name(directory,expected):
 started=time.monotonic();count=0
 with os.scandir(directory) as scan:
  for entry in scan:
   count+=1
   need(time.monotonic()-started<=2.0,'STRATEGY_SEARCH_TIME_BOUND')
   need(count<=1 and entry.name==expected,'FINITE_STRATEGY_SEARCH_DIRECTORY')
 need(count==1 and time.monotonic()-started<=2.0,'FINITE_STRATEGY_SEARCH_DIRECTORY')

def data_inputs(config,params):
 from qf_ft9_migration_inventory_r5 import physical,shape,OHLCV_REGEX
 from qf_ft9_finite_plan_r5 import MAX_DATA_BYTES,MAX_DATA_FILE,MAX_DATA_ROWS,strategy_source
 strategy=Path(config['strategy_path'])/params['strategy_file_name']
 expected=strategy_source(params);before=physical(strategy)
 need(strategy.stat().st_size==len(expected) and strategy.read_bytes()==expected and physical(strategy)==before,'ACTUAL_STRATEGY_FILE_IDENTITY')
 # Refuse sidecars or other search candidates; do not silently ignore params.
 directory=Path(config['strategy_path']);ds=physical(directory,True)
 single_strategy_name(directory,strategy.name)
 need(physical(directory,True)==ds,'FINITE_STRATEGY_SEARCH_DIRECTORY')
 data=Path(config['datadir'])/'futures';ds=physical(data,True)
 before={};total=0;rows=0;started=time.monotonic()
 with os.scandir(data) as scan:
  for entry in scan:
   need(len(before)<256 and time.monotonic()-started<=2.0,'DATA_INVENTORY_BOUND')
   path=data/entry.name;state=physical(path)
   need(state[3]<=MAX_DATA_FILE,'DATA_FILE_BYTE_BOUND')
   total+=state[3];need(total<=MAX_DATA_BYTES,'DATA_TOTAL_BYTE_BOUND')
   before[entry.name]=state
   suffix=entry.name.lower() if os.name=='nt' else entry.name
   if suffix.endswith('.json') and OHLCV_REGEX.search(entry.name):
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as handle:
     need(shape(os.fstat(handle.fileno()))==state,'DATA_OPEN_CHANGED');raw=handle.read(MAX_DATA_FILE+1)
     need(shape(os.fstat(handle.fileno()))==state,'DATA_READ_CHANGED')
    value=json.loads(raw,parse_constant=lambda _:need(False,'NONFINITE_DATA_JSON'))
    rows+=candle_rows(value,len(before)-1);need(rows<=MAX_DATA_ROWS,'DATA_ROW_BOUND')
 need(physical(data,True)==ds and time.monotonic()-started<=2.0,'DATA_FINAL_INVENTORY_CHANGED_OR_TIME')
 for name,state in before.items():need(physical(data/name)==state,'DATA_FINAL_FILE_CHANGED')
 return {'schema':'FT9_finite_original_input_cut_r5','entries':len(before),'bytes':total,'rows':rows,
         'names_sha256':hashlib.sha256(json.dumps(sorted(before),separators=(',',':')).encode()).hexdigest(),
         'files':before,'directory_state':ds,'strategy_state':tuple(physical(strategy))}

def unchanged_inputs(config,params,cut):
 from qf_ft9_migration_inventory_r5 import physical
 data=Path(config['datadir'])/'futures'
 need(physical(data,True)==cut['directory_state'],'DATA_POST_DIRECTORY_CHANGED')
 with os.scandir(data) as scan:names=[entry.name for entry in scan]
 need(len(names)<=256 and set(names)==set(cut['files']),'DATA_POST_NAMES_CHANGED')
 for name,state in cut['files'].items():need(physical(data/name)==state,'DATA_POST_FILE_CHANGED')
 need(physical(Path(config['strategy_path'])/params['strategy_file_name'])==cut['strategy_state'],'STRATEGY_POST_CHANGED')

def run_kernel(value):
 global _KERNEL_STAGE,_KERNEL_EFFECT_ATTEMPTED
 window_start=int(time.time())
 _KERNEL_STAGE='INPUT_PLAN'
 from qf_ft9_finite_plan_r5 import finite_plan
 from qf_ft9_memory_export_r1 import finite_config,PROFILE_CONTRACT
 from qf_ft9_source_subset_r5 import loaded_subset,function,read_sources,leverage_source
 from qf_ft9_migration_inventory_r5 import observe,require_empty_selected_set
 from qf_ft9_capture_r5 import raw_results
 import qf_freqtrade_offline_metadata_r5 as offline
 value=specification(value);params=value['params'];binding=value['runtime_binding'];ctx=value['source_context']
 plan=finite_plan(value['config'],params,binding);config=finite_config(value['config'],params)
 # Match the original Backtesting constructor's internal research dry_run flag,
 # not a live/paper-bot grant. It selects Binance's original static tiers route.
 config['dry_run']=True
 for key in ('datadir','user_data_dir','strategy_path'):config[key]=Path(config[key])
 metadata=params.get('deterministic_validator_metadata')
 need(type(metadata) is dict and os.environ.get(offline.BUNDLE_SHA_ENV)==metadata.get('bundle_sha256') and
      os.environ.get(offline.CONTRACT_SHA_ENV)==metadata.get('execution_contract_sha256') and
      json.loads(os.environ.get(offline.EXPECTED_SYMBOLS_ENV,'null'))==params['pairs'],'ORIGINAL_OFFLINE_ENV_BINDING')
 bundle=Path(os.environ.get(offline.BUNDLE_ENV,''))
 need(bundle.is_file() and 0<bundle.stat().st_size<=1024*1024,'OFFLINE_BUNDLE_BYTE_BOUND')
 _KERNEL_STAGE='INPUT_INVENTORY'
 cut=data_inputs(config,params)
 _KERNEL_STAGE='OFFLINE_INSTALL';_KERNEL_EFFECT_ATTEMPTED=True
 import qf_ft9_exact_r4_adapter_r2 as exact_r4
 if exact_r4.selected(params):offline.install_from_env(runtime_forward=exact_r4.ccxt_runtime_forward(params))
 else:offline.install_from_env()  # Generic version equality remains original.
 from freqtrade.optimize import backtesting as bt
 package_root=Path(binding['expected_loaded']['module_path']).parent
 _KERNEL_STAGE='LOADED_SOURCE'
 subset=loaded_subset(package_root)
 tiers=leverage_source(package_root)
 # Use the original optional Exchange argument; do not replace migrate_data.
 _KERNEL_STAGE='ORIGINAL_EXCHANGE'
 exchange=bt.ExchangeResolver.load_exchange(config,load_leverage_tiers=True)
 binance=sys.modules.get('freqtrade.exchange.binance')
 need(binance is not None and type(exchange) is vars(binance).get('Binanceusdm') and exchange._config is config and
      exchange._api.id==exchange._api_async.id=='binanceusdm','ORIGINAL_BINANCEUSDM_INSTANCE')
 need(leverage_source(package_root)==tiers,'ORIGINAL_TIERS_POST_CHANGED')
 sources=read_sources(package_root)
 base_mod=sys.modules['freqtrade.exchange.exchange'];base=vars(base_mod)['Exchange']
 get_option=function(sources['exchange/exchange.py'],['Exchange','get_option'],base,base_mod)
 need(type(exchange.get_option).__name__=='method' and exchange.get_option.__self__ is exchange and exchange.get_option.__func__ is get_option,'ORIGINAL_EXCHANGE_OPTION_METHOD')
 _KERNEL_STAGE='MIGRATION_PRECHECK'
 ff=exchange.get_option('funding_fee_timeframe')
 data_module=sys.modules['freqtrade.data.history.datahandlers.idatahandler']
 names=sorted(cut['files']);timeframes={ff}
 from qf_ft9_migration_inventory_r5 import OHLCV_REGEX
 import re
 for name in names:
  match=OHLCV_REGEX.search(name)
  if match:timeframes.add(re.sub('1mo','1M',match[2],flags=re.IGNORECASE))
 seconds={tf:data_module.timeframe_to_seconds(tf) for tf in timeframes}
 migration=observe(config['datadir'],'futures',ff,seconds)
 require_empty_selected_set(migration);unchanged_inputs(config,params,cut)
 # Actual original constructor still invokes original migrate_data. The full
 # Backtesting class dispatch is source-checked immediately before and after.
 _KERNEL_STAGE='ORIGINAL_CONSTRUCTOR'
 instance=bt.Backtesting(config,exchange=exchange)
 need(type(instance) is bt.Backtesting and instance.config is config and instance.exchange is exchange,'ORIGINAL_BACKTESTING_INSTANCE')
 need(len(instance.strategylist)==1 and Path(instance.strategylist[0].__file__)==Path(config['strategy_path'])/params['strategy_file_name'],'ORIGINAL_LOADED_STRATEGY_FILE')
 loaded_subset(package_root);unchanged_inputs(config,params,cut);need(leverage_source(package_root)==tiers,'ORIGINAL_TIERS_POST_CHANGED')
 _KERNEL_STAGE='ORIGINAL_START'
 instance.start()
 need(instance.config is config and config.get('export')=='none' and config.get('backtest_cache')=='none','MEMORY_MODE_POST_CHANGED')
 loaded_subset(package_root);unchanged_inputs(config,params,cut);need(leverage_source(package_root)==tiers,'ORIGINAL_TIERS_POST_CHANGED')
 _KERNEL_STAGE='ACTUAL_CAPTURE'
 stats,meta=raw_results(instance.results,params['strategy_class'])
 # Actual on-disk original source facts + original loaded version, not a claim
 # that BOT (unused by Backtesting) was executed or every SDK helper is audited.
 from qf_ft9_source_inventory_r1 import observe_source_inventory
 observe_source_inventory(package_root)
 audit=offline.captured_audit()
 need(audit.get('bundle_sha256')==metadata['bundle_sha256'] and audit.get('contract_sha256')==metadata['execution_contract_sha256'],'ACTUAL_OFFLINE_AUDIT_ASSOCIATION')
 identity={k:v for k,v in PROFILE_CONTRACT.items() if k not in ('schema','cashflow_schema')}
 need(sys.modules['freqtrade'].__version__==identity['freqtrade_version'],'ACTUAL_LOADED_VERSION')
 # This process owns acquisition and uses its actual clock. The parent must
 # compare these seconds with its own launch/exit clock and source-bound Job.
 # No caller-provided capture, runtime audit or synthetic execution window.
 _KERNEL_STAGE='COST_CAPSULE'
 from qf_ft9_capsule_forward_r2 import make_capsule,recompute_paired
 window=[window_start,int(time.time())+1]
 capsule=make_capsule(stats,meta,params,params['strategy_file_content'].encode(),audit,identity,ctx,window)
 candidate=recompute_paired(capsule,params,ctx,window)
 output={'schema':'FT9_actual_memory_capture_r5','context':ctx,
         'capsule_b64':base64.b64encode(capsule).decode('ascii'),'capsule_sha256':hashlib.sha256(capsule).hexdigest(),
         'candidate':candidate,'execution_window_seconds':window,'runtime_identity':identity,
         'stats_sha256':hashlib.sha256(stats).hexdigest(),'metadata_sha256':hashlib.sha256(meta).hexdigest(),
         'source_subset':subset,'input_cut':{k:v for k,v in cut.items() if k not in ('files','directory_state','strategy_state')},
         'kernel_effect_mode':'FINITE_SOURCE_LIMITED_WITH_ORIGINAL_PARENT_ACCOUNTING',
         'OS_readonly_claimed':False,'native_network_firewall_claimed':False,
         'capsule_authenticated':False,'resource_or_grant_qualified':False,'economic_acceptance':False}
 raw=json.dumps(output,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
 need(len(raw)+1<=MAX_OUTPUT,'CAPTURE_STDOUT_BOUND')
 return raw

class DiagnosticSink:
 """Discard bounded vendor console text; never export secret original logs."""
 def __init__(self):self.count=0;self.failure=None
 def write(self,value):
  if self.failure is not None:raise Refusal(self.failure)
  if type(value) is not str:self.failure='VENDOR_STDIO_SHAPE'
  else:
   self.count+=len(value.encode())
   if self.count>1024*1024:self.failure='VENDOR_STDIO_BOUND'
  if self.failure is not None:raise Refusal(self.failure)
  return len(value)
 def flush(self):pass
 def isatty(self):return False

def main():
 original=sys.stdout;stage='SOURCE';effect_attempted=False
 try:
  install_private()
  raw=sys.stdin.buffer.read(MAX_INPUT+1);need(0<len(raw)<=MAX_INPUT,'KERNEL_INPUT_BOUND');stage='INPUT'
  def unique(pairs):
   value={}
   for key,item in pairs:need(key not in value,'DUPLICATE_JSON_KEY');value[key]=item
   return value
  value=json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:need(False,'NONFINITE_INPUT_JSON'))
  specification(value);stage='ORIGINAL_KERNEL';effect_attempted=True
  sink=DiagnosticSink();old_err=sys.stderr
  sys.stdout=sys.stderr=sink
  try:
   result=run_kernel(value)
   need(sink.failure is None,sink.failure or 'VENDOR_STDIO_BOUND')
  finally:sys.stdout=original;sys.stderr=old_err
  original.write(result.decode()+'\n');return 0
 except Exception as error:
  sys.stdout=original
  if 'sink' in locals() and sink.failure is not None:predicate=sink.failure
  elif type(error) is Refusal:predicate=error.predicate
  else:
   predicate='ORIGINAL_KERNEL_UNPROVEN' if stage=='ORIGINAL_KERNEL' else 'SOURCE_OR_INPUT_UNPROVEN'
   try:
    from qf_ft9_failure_codes_r5 import classify
    predicate=classify(error) or predicate
   except Exception:pass  # A failed source load stays the first bounded failure.
  klass=type(error).__name__;klass=klass if klass in ('ValueError','TypeError','Refusal','JSONDecodeError','OSError','FileNotFoundError','RecursionError') else 'OTHER'
  payload={'schema':'FT9_finite_kernel_first_failure_r6','stage':_KERNEL_STAGE if stage=='ORIGINAL_KERNEL' else stage,'predicate':predicate,'exception_class':klass,
           'first_failure_preserved':True,'raw_error_exported':False,'effect_attempted':_KERNEL_EFFECT_ATTEMPTED,
           'input_context':error.input_context if type(error) is Refusal else None,
           'execution_eligible':False,'automatic_retry':False}
  original.write(json.dumps(payload,sort_keys=True,separators=(',',':'))+'\n');return 2

if __name__=='__main__':raise SystemExit(main())
