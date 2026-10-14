"""Distinct FT9 source/plain-data checks; no vendor application/Job/Thread."""
import ast
from datetime import datetime,timezone,timedelta
from decimal import Decimal
import hashlib,json,math
from pathlib import Path
import runpy,sys

BASE=Path(__file__).resolve().parents[1]
R=BASE/'runtime'
def load(name):return runpy.run_path(str(R/(name+'.py')))
checks=[]
def good(name,fn):fn();checks.append(name)
def reject(name,fn):
 try:fn()
 except ValueError:checks.append(name)
 else:raise AssertionError(name)
plan=load('qf_ft9_finite_plan_r5');capture=load('qf_ft9_capture_r5');migration=load('qf_ft9_migration_inventory_r5')
source='from freqtrade.strategy import IStrategy\nclass Finite(IStrategy):\n    timeframe = "5m"\n    def populate_indicators(self, dataframe, metadata):\n        dataframe["mean"] = dataframe["close"].rolling(3).mean()\n        return dataframe\n    def populate_entry_trend(self, dataframe, metadata):\n        return dataframe\n    def populate_exit_trend(self, dataframe, metadata):\n        return dataframe\n'
def params(raw=source):
 return dict(strategy_class='Finite',strategy='Finite',strategy_file_name='Finite.py',strategy_file_content=raw,strategy_file_sha256=hashlib.sha256(raw.encode()).hexdigest(),strategy_artifact_sha256=hashlib.sha256(raw.encode()).hexdigest(),timerange='20261013-20261014')
good('finite_strategy_source',lambda:plan['strategy_source'](params()))
for name,raw in (
 ('strategy_file_effect',source.replace('return dataframe','open("x", "w")\n        return dataframe',1)),
 ('strategy_alias_memmap',source.replace('from freqtrade.strategy import IStrategy','from numpy import memmap as SMA\nfrom freqtrade.strategy import IStrategy').replace('return dataframe','SMA("x")\n        return dataframe',1)),
 ('strategy_read_csv',source.replace('return dataframe','dataframe.read_csv("x")\n        return dataframe',1)),
 ('strategy_while',source.replace('return dataframe','while True:\n            pass\n        return dataframe',1))):reject(name,lambda raw=raw:plan['strategy_source'](params(raw)))
layout=dict(data_path=r'D:\finite\data',user_data_path=r'D:\finite\user',strategies_path=r'D:\finite\user\strategies')
config=dict(exchange=dict(name='binanceusdm'),trading_mode='futures',runmode='backtest',margin_mode='isolated',max_open_trades=1,dry_run_wallet=10000,fee=0.001,stake_amount=10,datadir=layout['data_path'],user_data_dir=layout['user_data_path'],strategy_path=layout['strategies_path'])
good('explicit_USDM_finite_plan',lambda:plan['finite_plan'](config,params(),dict(layout=layout)))
reject('Binance_not_silently_rewritten',lambda:plan['finite_plan'](dict(config,exchange=dict(name='binance')),params(),dict(layout=layout)))
reject('three_day_not_finite',lambda:plan['finite_plan'](config,dict(params(),timerange='20261011-20261014'),dict(layout=layout)))
reject('CLI_effect_config',lambda:plan['finite_plan'](dict(config,logfile='x'),params(),dict(layout=layout)))
reject('active_runmode',lambda:plan['finite_plan'](dict(config,runmode='live'),params(),dict(layout=layout)))
reject('credentials',lambda:plan['finite_plan'](dict(config,exchange=dict(name='binanceusdm',key='secret')),params(),dict(layout=layout)))
reject('unbounded_amount',lambda:plan['finite_plan'](dict(config,stake_amount=float('inf')),params(),dict(layout=layout)))
value={'date':datetime(2026,10,13,tzinfo=timezone.utc),'duration':timedelta(seconds=30),'fee':Decimal('0.001')}
def encoding():
 v,raw=capture['normalise'](value,4096);assert v=={'date':'2026-10-13 00:00:00+00:00','duration':'0:00:30','fee':'0.001'} and json.loads(raw)==v
good('explicit_datetime_decimal_encoding',encoding)
reject('nonfinite_capture',lambda:capture['normalise']({'funding':float('nan')},4096))
reject('unsupported_object_not_default_str',lambda:capture['normalise']({'object':object()},4096))
cycle=[];cycle.append(cycle);reject('cyclic_capture',lambda:capture['normalise'](cycle,4096))
reject('wrong_trade_count_not_dropped',lambda:capture['raw_results']({'strategy':{'Finite':{'trades':[],'total_trades':1}},'metadata':{'Finite':{}},'strategy_comparison':[]},'Finite'))
def migration_cases():
 a=migration['classification'](['ETH_USDT_USDT-8h-funding_rate.json'],'futures','8h',{'8h':28800})
 b=migration['classification'](['ETH_USDT_USDT-1h-funding_rate.json'],'futures','8h',{'1h':3600,'8h':28800})
 assert a['writes_required'] is False and b['writes_required'] is None and b['candidate_ordinals']==[0]
good('original_migration_selection_preserved',migration_cases)
entry=load('qf_ft9_kernel_entry_r5');sink=entry['DiagnosticSink']()
reject('vendor_console_bound',lambda:sink.write('x'*(1024*1024+1)))
reject('vendor_console_first_failure_sticky',lambda:sink.write('later'))
def source_index():
 index=json.loads((R/'SOURCE_INDEX.json').read_bytes());assert len(index)==13
 for name,row in index.items():
  raw=(R/row['path']).read_bytes();assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256'];ast.parse(raw)
 command=load('qf_ft9_kernel_command_r5');assert command['INDEX_SHA']==entry['INDEX_SHA']==hashlib.sha256((R/'SOURCE_INDEX.json').read_bytes()).hexdigest()
 assert command['ENTRY_SHA']==hashlib.sha256((R/'qf_ft9_kernel_entry_r5.py').read_bytes()).hexdigest()
 assert command['BOOTSTRAP_SHA']==hashlib.sha256((R/'FT9_KERNEL_BOOTSTRAP.source.txt').read_bytes()).hexdigest()
good('entire_private_fixed_source_graph',source_index)
def original_call_graph():
 text=(R/'qf_ft9_kernel_entry_r5.py').read_text();tree=ast.parse(text)
 calls=[ast.unparse(n.func) for n in ast.walk(tree) if type(n) is ast.Call]
 for name in ('bt.ExchangeResolver.load_exchange','bt.Backtesting','instance.start','require_empty_selected_set','raw_results'):assert name in calls
 vendor=ast.parse((BASE/'upstream/freqtrade/optimize/backtesting.py').read_bytes())
 ctor=next(n for n in ast.walk(vendor) if type(n) is ast.FunctionDef and n.name=='__init__');assert any(type(n) is ast.Call and ast.unparse(n.func)=='migrate_data' for n in ast.walk(ctor))
 assert not any('migrate_data' in ast.unparse(n.targets) for n in ast.walk(tree) if type(n) is ast.Assign)
 assert 'TO_BE_FROZEN' not in text
good('original_constructor_start_and_migration_retained',original_call_graph)
def no_loader_cache():
 text=(R/'qf_ft9_kernel_command_r5.py').read_text();assert "'-I','-B','-c'" in text
 tree=ast.parse((R/'qf_ft9_kernel_entry_r5.py').read_bytes());loader=next(n for n in tree.body if type(n) is ast.ClassDef and n.name=='FixedLoader')
 assert not any(type(n) is ast.Call and ast.unparse(n.func).split('.')[-1] in ('write','write_bytes','write_text','mkdir','makedirs') for n in ast.walk(loader))
good('fixed_private_loader_no_PYC_writer',no_loader_cache)
failure=load('qf_ft9_failure_codes_r5')
assert failure['classify'](ValueError('FT9_capture_r5:nonfinite_result'))=='FT9_capture_r5:nonfinite_result';checks.append('finite_failure_exact_match')
assert failure['classify'](ValueError('private arbitrary path token')) is None;checks.append('arbitrary_error_not_exported')
print(json.dumps(dict(schema='FT9_kernel_source_and_plain_data_checks_r5',checks=checks,count=len(checks),vendor_application_imported=False,Job_or_Thread_executed=False,production=False,paid_or_network=False,native_or_resource_qualified=False),sort_keys=True))
