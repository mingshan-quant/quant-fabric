"""Synthetic pure config/result/cost checks. No vendor import or engine."""
import copy,hashlib,json,sys
from pathlib import Path,PureWindowsPath
from io import BytesIO
from zipfile import ZipFile
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE/'runtime'))
import qf_ft9_memory_export_r1 as k
import qf_native_cashflow_v2 as cash
cases=[]
def reject(name,fn,field):
 try:fn()
 except ValueError as exc:
  assert field in str(exc),str(exc);cases.append(name)
 else:raise AssertionError(name)
source='class Minimal:\n    pass\n';pin=hashlib.sha256(source.encode()).hexdigest()
contract=dict(schema='cashflow_evidence_v2',evidence_class='development',freqtrade_version='2026.9',source_commit=k.PROFILE['source_commit'],amount_semantics='freqtrade_base_currency',position_model='single_entry_single_exit',export_order_profile='native_bt_data_columns_minified',funding_basis='native_signed_trade_aggregate_positive_income_added_once',market_type='spot',stake_currency='USDT',max_trades=1000,fee_rate_per_leg='0.001',slippage=dict(open_rate='0',close_rate='0'),preregistered_stress=dict(registration_id='synthetic-registration',open_slippage_rate='0',close_slippage_rate='0',additional_fee_rate='0',adverse_funding_rate_once='0'))
p=dict(strategy='Minimal',strategy_class='Minimal',strategy_file_name='Minimal.py',strategy_file_content=source,strategy_file_sha256=pin,strategy_artifact_sha256=pin,freqtrade_version='2026.9',native_execution_contract=k.PROFILE_CONTRACT,require_trade_cashflows=True,cashflow_evidence_contract=contract,auto_download_missing_data=False,research_only=True,live_forbidden=True,dry_run_forbidden=True,pairs=['BTC/USDT'],timeframe='5m',timerange='20260101-20260103',market_type='spot',stake_amount=100)
c=dict(strategy='Minimal',backtest_cache='none',dataformat_ohlcv='json',dataformat_trades='json',user_data_dir=PureWindowsPath('D:/quant-fabric/research/synthetic'),datadir=PureWindowsPath('D:/quant-fabric/research/synthetic/data'),strategy_path=PureWindowsPath('D:/quant-fabric/research/synthetic/strategies'),exchange=dict(pair_whitelist=['BTC/USDT']),pairlists=[{'method':'StaticPairList'}],timeframe='5m',timerange='20260101-20260103',export='trades')
projected=k.finite_config(c,p);assert projected['export']=='none' and c['export']=='trades';cases.append('explicit_memory_export_without_original_writer')
for name,key,val,field in (
 ('cache_read_refused','backtest_cache','day','cache_must_already_be_disabled'),
 ('freqai_refused','freqai',{'enabled':True},'freqai_forbidden'),
 ('C_path_refused','datadir','C:/temp','D_config_path'),
 ('dynamic_pairlist_refused','pairlists',[{'method':'VolumePairList'}],'static_pairlist')):
 bad=copy.deepcopy(c);bad[key]=val;reject(name,lambda:k.finite_config(bad,p),field)
bad=copy.deepcopy(p);bad['argv']=['anything'];reject('task_command_override_refused',lambda:k.finite_config(c,bad),'task_path_or_command_override')
bad=copy.deepcopy(p);bad['strategy_file_name']='../Minimal.py';reject('strategy_path_escape_refused',lambda:k.strategy(bad),'strategy_file_name')
bad=copy.deepcopy(p);bad['strategy_file_sha256']='0'*64;reject('strategy_source_drift_refused',lambda:k.strategy(bad),'strategy_hash')
native=dict(trades=[],total_trades=0,trading_mode='spot',stake_currency='USDT',profit_total_abs=0,strategy_name='Minimal')
results=dict(strategy={'Minimal':native},metadata={'Minimal':{'run_id':'a'*40}},strategy_comparison=[{'key':'Minimal','trades':0}])
payloads=k.result_payloads(results,p,'fixed_synthetic')
assert len(payloads)==3 and payloads[2][0]=='.last_result.json'
with ZipFile(BytesIO(payloads[0][1])) as z:
 assert z.namelist()==['backtest-result-fixed_synthetic.json','backtest-result-fixed_synthetic_Minimal.py']
 assert z.read(z.namelist()[1])==source.encode();decoded=json.loads(z.read(z.namelist()[0]));assert decoded['strategy']==results['strategy']
cases.append('complete_stats_strategy_bytes_metadata_three_finite_payloads')
assert results['metadata']==json.loads(payloads[1][1]);cases.append('metadata_units_preserved_no_synthetic_audit')
bad=copy.deepcopy(results);bad['unregistered_extra_result']={};reject('unregistered_result_field_not_silently_dropped',lambda:k.result_payloads(bad,p,'fixed'),'one_result_strategy')
bad=copy.deepcopy(results);bad['strategy']['Minimal']['trades']=[{}];reject('declared_trade_count_mismatch_refused',lambda:k.result_payloads(bad,p,'fixed'),'complete_trade_count')
bad=copy.deepcopy(results);bad['strategy']['Minimal']['trades']=[{}]*1001;bad['strategy']['Minimal']['total_trades']=1001;reject('finite_trade_count_refused',lambda:k.result_payloads(bad,p,'fixed'),'complete_trade_count')
reject('nan_refused',lambda:k.bounded_json({'x':float('nan')},1024),'nonfinite')
reject('custom_object_refused_without_default_str',lambda:k.bounded_json({'x':object()},1024),'exact_json_types')
reject('aggregate_preallocation_bound',lambda:k.bounded_json({'x':'x'*2048},1024),'string_bound')
reject('audit_absent_not_task_version_fallback',lambda:k.recompute_v3(decoded,results['metadata'],p,source.encode(),None,[1,2]),'bound_runtime_identity')
identity={n:v for n,v in k.PROFILE_CONTRACT.items() if n not in ('schema','cashflow_schema')}
for key in ('trade_model_sha256','freqtradebot_sha256'):
 bad=dict(identity);bad[key]='0'*64
 reject('audit_'+key+'_mismatch_refused',lambda:k.recompute_v3(decoded,results['metadata'],p,source.encode(),bad,[1,2]),'runtime_identity_'+key)
report=k.recompute_v3(decoded,results['metadata'],p,source.encode(),identity,[1,2])
assert report['execution_contract']==k.PROFILE_CONTRACT and report['cashflow']['valid'] is True and report['cashflow']['complete'] is True
assert report['cashflow_qualification']=='CANDIDATE_MINIFIED_NATIVE_ARITHMETIC_NOT_ECONOMIC_ADMISSION'
assert any(x['quality']!='MATCH' for x in report['checks'].values());cases.append('original_v3_cashflow_pure_zero_trade_fixture_not_native_qualification')
bad=copy.deepcopy(results);bad['strategy']['Minimal']['trades']=[{'orders':[{'extra_full_order_field':1}]}];bad['strategy']['Minimal']['total_trades']=1
r=cash.build_cashflow_evidence_v2({'strategy':bad['strategy']},'Minimal',p,runtime_version='2026.9',runtime_identity=identity)
assert not r['valid'] and not r['complete'];cases.append('unsupported_full_order_history_not_cashflow_zero')
value=dict(schema='FT9_memory_export_pure_author_r1',tests=len(cases),cases=cases,fixture='synthetic config/statistics/zero-trade arithmetic only',vendor_imported=False,engine=False,native=False,grant=False,production=False,Provider=False,old_FT8_route_changed=False)
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value))
