"""Versioned finite supported computation plan, not a general Python sandbox."""
import qf_owned_leaf_economics_v2 as owned_v2

import ast
from datetime import datetime
import hashlib
import math
from pathlib import PureWindowsPath
import re
if __package__:
 from .. import qf_ft9_exact_r4_adapter_r2 as exact_r4
else:
 import qf_ft9_exact_r4_adapter_r2 as exact_r4

MAX_DATA_BYTES=32*1024*1024
MAX_DATA_FILE=2*1024*1024
MAX_DATA_ROWS=65536
MAX_INPUT=1024*1024
MAX_OUTPUT=9*1024*1024
ALLOWED_IMPORTS=frozenset(('freqtrade.strategy','pandas','numpy','talib.abstract','technical.indicators','technical.qtpylib','freqtrade.vendor.qtpylib.indicators','math','datetime'))
FORBIDDEN_NAMES=frozenset(('open','exec','eval','compile','__import__','globals','locals','vars','getattr','setattr','delattr','input','breakpoint','exit','quit'))
FORBIDDEN_ATTRS=frozenset(('to_csv','to_json','to_pickle','to_feather','to_parquet','to_sql','to_excel','save','dump','write','write_text','write_bytes','unlink','rename','replace_file','download','fetch','request','get_pair_dataframe_live'))
METHODS=frozenset(('populate_indicators','populate_entry_trend','populate_exit_trend'))
CALLED_MEMBERS=frozenset(('copy','assign','rolling','ewm','mean','min','max','sum','std','fillna','bfill','ffill','shift','pct_change','diff','astype','clip','abs','sort_index','where','select','maximum','minimum','isnan','nan_to_num','log','log1p','sqrt','exp','crossed_above','crossed_below','typical_price','bollinger_bands','RSI','EMA','SMA','BBANDS','ADX','CCI','MACD','MFI','ATR','STOCH','STOCHF','ROC','MOM','OBV','WILLR'))
NAMED_CALLS=frozenset(('abs','round','min','max','int','float','bool','list','dict','tuple','len','range','enumerate','sum','zip','DataFrame','Series','IntParameter','DecimalParameter','CategoricalParameter','BooleanParameter'))

def need(ok,code):
 if not ok:raise ValueError('FT9_finite_plan_r5:'+code)

def strategy_source(params):
 if owned_v2.selected(params):return owned_v2.strategy_source(params)
 if exact_r4.selected(params):return exact_r4.strategy_source(params)
 name=params.get('strategy_class');raw=params.get('strategy_file_content')
 need(type(name) is str and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,79}',name) and type(raw) is str and raw.endswith('\n'),'strategy_shape')
 data=raw.encode();need(0<len(data)<=128*1024,'strategy_bytes')
 need(params.get('strategy_file_name')==name+'.py' and params.get('strategy')==name and
      params.get('strategy_file_sha256')==params.get('strategy_artifact_sha256')==hashlib.sha256(data).hexdigest(),'strategy_identity')
 tree=ast.parse(raw)
 need(len(list(ast.walk(tree)))<=16384,'strategy_AST_bound')
 classes=[n for n in tree.body if type(n) is ast.ClassDef]
 need(len(classes)==1 and classes[0].name==name and not classes[0].decorator_list,'one_plain_strategy_class')
 need(len(classes[0].bases)==1 and type(classes[0].bases[0]) is ast.Name and classes[0].bases[0].id=='IStrategy','original_IStrategy_base')
 for node in tree.body:
  need(type(node) in (ast.Import,ast.ImportFrom,ast.ClassDef) or type(node) is ast.Expr and type(node.value) is ast.Constant and type(node.value.value) is str,'top_level_effect_shape')
 imported_names={}
 for node in ast.walk(tree):
  if type(node) is ast.ImportFrom:
   for alias in node.names:imported_names[alias.asname or alias.name]=alias.name
 for node in ast.walk(tree):
  if type(node) is ast.Import:need(all(alias.name in ALLOWED_IMPORTS for alias in node.names),'strategy_import')
  if type(node) is ast.ImportFrom:need(node.level==0 and node.module in ALLOWED_IMPORTS and all(alias.name!='*' for alias in node.names),'strategy_from_import')
  if type(node) is ast.Name:need(node.id not in FORBIDDEN_NAMES and not node.id.startswith('__'),'unsupported_strategy_name')
  if type(node) is ast.Attribute:need(not node.attr.startswith('_') and node.attr not in FORBIDDEN_ATTRS,'unsupported_strategy_attribute')
  if type(node) is ast.Call:
   need(type(node.func) in (ast.Name,ast.Attribute),'supported_call_shape')
   if type(node.func) is ast.Attribute:need(node.func.attr in CALLED_MEMBERS,'unsupported_strategy_call_member')
   else:need(imported_names.get(node.func.id,node.func.id) in NAMED_CALLS|CALLED_MEMBERS,'unsupported_strategy_named_call')
  need(type(node) not in (ast.AsyncFunctionDef,ast.Await,ast.Yield,ast.YieldFrom,ast.Global,ast.Nonlocal,ast.With,ast.AsyncWith,ast.While,ast.Try),'unsupported_strategy_control')
  if type(node) is ast.Constant and type(node.value) is str:need('__' not in node.value,'strategy_private_lookup')
  if type(node) in (ast.Assign,ast.AnnAssign,ast.AugAssign):
   targets=node.targets if type(node) is ast.Assign else [node.target]
   need(all(type(target) in (ast.Name,ast.Subscript,ast.Tuple) for target in targets),'strategy_object_mutation')
 for node in classes[0].body:
  if type(node) is ast.FunctionDef:
   need(node.name in METHODS and not node.decorator_list and not node.args.defaults and not node.args.kw_defaults,'supported_strategy_method')
  else:need(type(node) in (ast.Assign,ast.AnnAssign,ast.Pass) or type(node) is ast.Expr and type(node.value) is ast.Constant and type(node.value.value) is str,'supported_strategy_class_member')
 return data

def finite_plan(config,params,binding):
 need(type(config) is type(params) is type(binding) is dict,'plan_shape')
 strategy_source(params)
 start,end=params.get('timerange','').split('-') if type(params.get('timerange')) is str and params['timerange'].count('-')==1 else ('','')
 try:a=datetime.strptime(start,'%Y%m%d');b=datetime.strptime(end,'%Y%m%d')
 except ValueError:raise ValueError('FT9_finite_plan_r5:date_range') from None
 need(0<(b-a).total_seconds()<=2*86400 or exact_r4.selected(params) and (b-a).total_seconds()==exact_r4.duration_seconds(params) or owned_v2.selected(params) and owned_v2.economic_data(params) and (b-a).total_seconds()==406*86400,'finite_two_day_range')
 need(config.get('exchange',{}).get('name')=='binanceusdm' and config.get('trading_mode')=='futures','exact_offline_exchange_family')
 need(config.get('runmode')=='backtest' and config.get('margin_mode')=='isolated','explicit_backtest_isolated_mode')
 exchange=config['exchange']
 need(type(exchange) is dict and all(exchange.get(k,'')=='' for k in ('key','secret','password','uid')) and
      all(exchange.get(k,{})=={} for k in ('ccxt_config','ccxt_async_config')),'credentialless_static_exchange')
 need(type(config.get('max_open_trades')) is int and 1<=config['max_open_trades']<=32,'finite_open_trade_count')
 for key,upper in (('stake_amount',10**8),('dry_run_wallet',10**12)):
  amount=config.get(key);need(type(amount) in (int,float) and math.isfinite(amount) and 0<amount<=upper,'finite_amount_'+key)
 need(type(config.get('fee')) in (int,float) and math.isfinite(config['fee']) and 0<=config['fee']<=0.1,'explicit_bounded_fee')
 for key in ('logfile','db_url','api_server','external_message_consumer','webhook','internals','timeframe_detail'):
  need(key not in config,'unsupported_config_effect_'+key)
 need(config.get('enable_protections',False) is False and config.get('stake_amount')!='unlimited','finite_execution_options')
 paths=binding.get('layout')
 need(type(paths) is dict,'original_layout')
 for key,layout_key in (('datadir','data_path'),('user_data_dir','user_data_path'),('strategy_path','strategies_path')):
  need(type(config.get(key)) is str and type(paths.get(layout_key)) is str and
       PureWindowsPath(config[key])==PureWindowsPath(paths[layout_key]),'original_layout_'+key)
 for key in ('data_path','user_data_path','strategies_path'):
  path=PureWindowsPath(paths[key]);need(path.is_absolute() and path.drive.upper()=='D:' and '..' not in path.parts,'D_effect_domain')
 return {'schema':'FT9_finite_computation_plan_r5','max_data_bytes':MAX_DATA_BYTES,'max_data_file_bytes':MAX_DATA_FILE,'max_data_rows':MAX_DATA_ROWS,
         'max_directory_entries':256,'max_trades':1000,'max_stdout_bytes':MAX_OUTPUT,
         'child_export':'none','cache':'none','migration':'original_selected_set_empty_required',
         'source_readonly_required_meaning':'ORIGINAL_INSTALLED_SOURCE_IDENTITY',
         'OS_filesystem_sandbox_claimed':False,'native_network_firewall_claimed':False,'execution_eligible':False}
