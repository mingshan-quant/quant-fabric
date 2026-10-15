"""Source-only FT9 subject qualification; never enrolls or grants a task."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
import stat
from pathlib import Path, PurePosixPath
import types

FINITE_SHA='83b25d029010e946300fb01f205d629e6fb90f128c0916076472fc3de649b57c'
PROFILE={'freqtrade_version':'2026.9','source_commit':'1f394eaebc2f46a83d26971388628707802f8602',
 'trade_model_sha256':'0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6',
 'exchange_sha256':'d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',
 'backtesting_sha256':'1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1',
 'schema':'qf_native_execution_contract_v3','cashflow_schema':'cashflow_evidence_v2',
 'freqtradebot_sha256':'74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}
SELECTOR='typed-FT9-finite-backtesting-memory-r5'
COST={'fee_per_side':0.0005,'funding':'native_actual_settlements_signed','leverage':1.0,
 'slippage_per_side':0.0005,'stake_amount_usdt':100.0,'stress_slippage_per_side':0.001,
 'version':'actual-notional-fee-funding-slippage-v1'}
CASH_SHA='bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603'
NATIVE_SHA='bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b'

def need(ok, code):
 if not ok:raise ValueError('subject_latebind_r9:FT9_'+code)

def digest(raw):return hashlib.sha256(raw).hexdigest()
def canon(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def path(value):
 need(type(value) is str and 0<len(value)<=512 and '\\' not in value and not PurePosixPath(value).is_absolute() and
      PurePosixPath(value).as_posix()==value and not any(p in ('','.','..') for p in value.split('/')),'PATH')
 return value

def finite_module():
 # Fixed, self-contained stdlib checker. No candidate imports are executed.
 p=Path(__file__).absolute().parent/'qf_ft9_finite_plan_r5.py'
 before=p.lstat(); shape=lambda v:(v.st_dev,v.st_ino,v.st_mode,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
 need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==os.getuid() and not before.st_mode & 0o022 and 0<before.st_size<=65536,'FINITE_CHECKER_CUSTODY')
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
 with os.fdopen(fd,'rb') as stream:
  need(shape(os.fstat(stream.fileno()))==shape(before),'FINITE_CHECKER_OPEN_CHANGED')
  raw=stream.read(65537)
  need(len(raw)==before.st_size and shape(os.fstat(stream.fileno()))==shape(before),'FINITE_CHECKER_READ_CHANGED')
 need(shape(p.lstat())==shape(before) and digest(raw)==FINITE_SHA,'FINITE_CHECKER_SOURCE')
 m=types.ModuleType('_fixed_ft9_finite_source');m.__file__=str(p)
 exec(compile(raw,str(p),'exec',dont_inherit=True),m.__dict__)
 return m

def descriptor(engine):
 fields={'schema_version','freqtrade_version','runtime_profile','native_execution_contract','child_selector',
         'cashflow_consumer_sha256','native_cost_consumer_sha256','source_only','runnable','authority'}
 need(type(engine) is dict and set(engine)==fields,'DESCRIPTOR_FIELDS')
 need(engine['schema_version']=='FT9_source_engine_descriptor_r4' and engine['freqtrade_version']=='2026.9' and
      engine['runtime_profile']=='freqtrade-2026.9-staged-v1' and engine['native_execution_contract']==PROFILE and
      engine['child_selector']==SELECTOR and engine['cashflow_consumer_sha256']==CASH_SHA and
      engine['native_cost_consumer_sha256']==NATIVE_SHA,'DESCRIPTOR_SOURCE_CONTRACT')
 need(engine['source_only'] is True and engine['runnable'] is False and engine['authority'] is False,'DESCRIPTOR_NOT_AUTHORITY')
 return engine

def number(value):
 need(type(value) in (int,float,str),'COST_NUMBER')
 try:d=Decimal(str(value))
 except InvalidOperation:raise ValueError('subject_latebind_r9:FT9_COST_NUMBER') from None
 need(d.is_finite() and 0<=d<=1,'COST_NUMBER')
 return d

def task_source(task, program, contract, strategy_raw):
 need(type(task) is dict and task.get('task_type')=='freqtrade_min_backtest' and task.get('target_node')=='local-01','TASK_KIND')
 p=task.get('params');need(type(p) is dict,'PARAMS')
 need(p.get('freqtrade_version')=='2026.9' and p.get('runtime_profile')=='freqtrade-2026.9-staged-v1' and
      p.get('native_execution_contract')==PROFILE and p.get('D_ft_child_export')==SELECTOR,'TASK_SOURCE_CONTRACT')
 need(all(p.get(k) is True for k in ('research_only','live_forbidden','dry_run_forbidden','require_trade_cashflows')) and
      p.get('auto_download_missing_data') is False and p.get('cache_policy')=='none','TASK_EFFECT_BOUNDARY')
 need('deterministic_grant' not in p and not any(k in p for k in ('argv','command','config','config_path','data_path','user_data_dir','strategy_path','datadir','freqai_identifier','cache','logfile','db_url','research_model_proposal','provider','model','tools')),'NO_GRANT_OR_EFFECT_OVERRIDE')
 need(p.get('require_native_execution_contract_v1', False) is False, 'NO_LEGACY_NATIVE_ACTIVATION')
 need(type(p.get('timeout_seconds')) is int and 1<=p['timeout_seconds']<=1800,'TASK_TIMEOUT')
 need(program.get('registered') is False and program.get('enabled') is False and
      all(program.get(k) is True for k in ('research_only','no_real_funds','no_automatic_promotion')) and
      program.get('sample_class')=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS','PROGRAM_NOT_AUTHORITY_OR_OOS')
 trial=program['trials'][0];identity=trial.get('research_identity')
 need(type(identity) is dict and all(identity.get(k) for k in ('mechanism','information_source','intervention','window','cost_model')),'RESEARCH_IDENTITY')
 need(p.get('research_identity')==identity and p.get('research_semantic_sha256')==digest(canon(identity)) and p.get('sample_class')==program.get('sample_class'), 'TASK_SEMANTIC_IDENTITY')
 need(p.get('cost_model')==program.get('cost_model')==contract.get('cost_model')==identity.get('cost_model')==COST,'COST_OR_FUNDING_CHANGED')
 need(all(type(p.get(k)) in (int,float) and p[k]==v for k,v in {'fee':0.0005,'leverage':1,'stake_amount':100,'slippage_assumption':0.0005,'stress_slippage_assumption':0.001}.items()) and
      p.get('cost_model_version')==COST['version'] and p.get('stake_currency')=='USDT', 'TASK_ACTUAL_COST_INPUTS')
 need(contract.get('research_identity')==identity and contract.get('artifact_sha256')==digest(strategy_raw) and
      contract.get('artifact_file')==p.get('strategy_file_name') and
      all(contract.get(k) is True for k in ('research_only','live_forbidden','deploy_forbidden','dry_run_forbidden','no_real_funds','no_automatic_promotion')),'CONTRACT_BINDING')
 need(type(p.get('strategy_file_content')) is str and p['strategy_file_content'].encode()==strategy_raw,'STRATEGY_BYTES')
 f=finite_module()
 try:f.strategy_source(p)
 except SyntaxError:raise ValueError('subject_latebind_r9:FT9_STRATEGY_SYNTAX') from None
 except ValueError as e:
  if len(e.args)==1 and str(e.args[0]).startswith('FT9_finite_plan_r5:'):
   raise ValueError('subject_latebind_r9:FT9_'+e.args[0]) from None
  raise
 s,e=p.get('timerange','').split('-') if type(p.get('timerange')) is str and p['timerange'].count('-')==1 else ('','')
 try:a,b=datetime.strptime(s,'%Y%m%d'),datetime.strptime(e,'%Y%m%d')
 except ValueError:raise ValueError('subject_latebind_r9:FT9_DATE_RANGE') from None
 need(0<(b-a).total_seconds()<=172800,'FINITE_TWO_DAY_RANGE')
 need(identity['window']==p['timerange'],'SEMANTIC_WINDOW')
 artifact=p.get('research_input_artifact');need(type(artifact) is dict,'ARTIFACT_REQUIRED')
 ai=artifact.get('research_identity');need(type(ai) is dict and ai.get('timerange')==p['timerange'] and ai.get('timeframe')==p.get('timeframe') and
      ai.get('strategy_artifact_sha256')==digest(strategy_raw) and artifact.get('research_identity_sha256')==digest(canon(ai)),'ARTIFACT_SEMANTICS')
 need(type(contract.get('gates')) is dict and type(contract['gates'].get('discovery')) is dict,'ECONOMIC_CRITERIA_SHAPE')
 gates=contract['gates']['discovery']
 need(all((type(gates.get(k)) is int and abs(gates[k]) <= 10**96 or type(gates.get(k)) is float and math.isfinite(gates[k]) and abs(gates[k]) <= 10**96) for k in ('minimum_profit_factor','minimum_net_pnl','minimum_slippage_stress_net','maximum_drawdown','maximum_unknown_exit_ratio')), 'FINITE_ECONOMIC_CRITERIA')
 need(type(gates.get('minimum_trades')) is int and gates['minimum_trades']>=100 and
      type(gates.get('minimum_profit_factor')) in (int,float) and gates['minimum_profit_factor']>=1.05 and
      type(gates.get('minimum_net_pnl')) in (int,float) and gates['minimum_net_pnl']>=0 and
      type(gates.get('minimum_slippage_stress_net')) in (int,float) and gates['minimum_slippage_stress_net']>=0 and
      type(gates.get('maximum_drawdown')) in (int,float) and 0<=gates['maximum_drawdown']<=0.15 and
      type(gates.get('maximum_unknown_exit_ratio')) in (int,float) and 0<=gates['maximum_unknown_exit_ratio']<=0.05,'ECONOMIC_CRITERIA_NOT_LOWERED')
 c=p.get('cashflow_evidence_contract');expected={'schema':'cashflow_evidence_v2','evidence_class':'development','freqtrade_version':'2026.9',
 'source_commit':PROFILE['source_commit'],'amount_semantics':'freqtrade_base_currency','position_model':'single_entry_single_exit',
 'export_order_profile':'native_bt_data_columns_minified','funding_basis':'native_signed_trade_aggregate_positive_income_added_once',
 'market_type':'futures','stake_currency':'USDT','max_trades':1000}
 need(type(c) is dict and set(c)==set(expected)|{'fee_rate_per_leg','slippage','preregistered_stress'} and all(c[k]==v for k,v in expected.items()),'CASHFLOW_V2_CONTRACT')
 need(number(c['fee_rate_per_leg'])==Decimal('0.0005') and type(c['slippage']) is dict and set(c['slippage'])=={'open_rate','close_rate'} and
      all(number(v)==Decimal('0.0005') for v in c['slippage'].values()),'CASHFLOW_BASE_COST')
 stress=c['preregistered_stress'];need(type(stress) is dict and set(stress)=={'registration_id','open_slippage_rate','close_slippage_rate','additional_fee_rate','adverse_funding_rate_once'} and
      type(stress['registration_id']) is str and 0<len(stress['registration_id'])<=256 and
      number(stress['open_slippage_rate'])==number(stress['close_slippage_rate'])==Decimal('0.001') and
      number(stress['additional_fee_rate'])==number(stress['adverse_funding_rate_once'])==0,'CASHFLOW_STRESS')
 return {'semantic_sha256':digest(canon(identity)),'strategy_sha256':digest(strategy_raw),'timerange':p['timerange'],
         'sample_class':program['sample_class'],'cost_model_sha256':digest(canon(COST)),
         'economic_acceptance':False,'data_coverage_or_fast_screen_proven':False}
