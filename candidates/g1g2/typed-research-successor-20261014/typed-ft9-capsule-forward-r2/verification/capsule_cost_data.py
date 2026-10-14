"""Synthetic pure cost/funding/time and capsule association; no vendor/runtime."""
import copy,hashlib,json,sys
from pathlib import Path
from decimal import Decimal
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_ft9_capsule_forward_r2 as c
from qf_ft9_memory_export_r1 import PROFILE_CONTRACT
cases=[]
def reject(label,fn,field):
 try:fn()
 except ValueError as e:assert field in str(e),str(e);cases.append(label)
 else:raise AssertionError(label)
def encoded(obj):return json.dumps(obj,separators=(',',':'),allow_nan=False).encode()
source=b'class Minimal:\n    pass\n';pin=hashlib.sha256(source).hexdigest()
contract=dict(schema='cashflow_evidence_v2',evidence_class='development',freqtrade_version='2026.9',source_commit=PROFILE_CONTRACT['source_commit'],amount_semantics='freqtrade_base_currency',position_model='single_entry_single_exit',export_order_profile='native_bt_data_columns_minified',funding_basis='native_signed_trade_aggregate_positive_income_added_once',market_type='futures',stake_currency='USDT',max_trades=1000,fee_rate_per_leg='0.001',slippage=dict(open_rate='0',close_rate='0'),preregistered_stress=dict(registration_id='synthetic-registered',open_slippage_rate='0',close_slippage_rate='0',additional_fee_rate='0',adverse_funding_rate_once='0'))
p=dict(strategy='Minimal',strategy_class='Minimal',strategy_file_name='Minimal.py',strategy_file_content=source.decode(),strategy_file_sha256=pin,strategy_artifact_sha256=pin,freqtrade_version='2026.9',native_execution_contract=PROFILE_CONTRACT,cashflow_evidence_contract=contract,require_trade_cashflows=True,pairs=['BTC/USDT:USDT'],market_type='futures',timeframe='5m',timerange='20260101-20260103',stake_amount=100,max_open_trades=1,fee='0.001',initial_balance=1000,deterministic_validator_metadata=dict(bundle_sha256='a'*64,execution_contract_sha256='b'*64,freqtrade_version_expected='2026.9'))
opened=1767225600000;closed=1767225900000;run_start=1791986400;window=[run_start,run_start+10]
trade=dict(pair='BTC/USDT:USDT',is_open=False,is_short=False,amount='1',open_rate='100',close_rate='110',leverage='1',stake_amount='100',open_timestamp=opened,close_timestamp=closed,fee_open='0.001',fee_close='0.001',funding_fees='1',profit_abs='10.79',orders=[dict(amount='1',safe_price='100',ft_is_entry=True,ft_order_side='buy',ft_order_tag=None,order_filled_timestamp=opened,cost='100'),dict(amount='1',safe_price='110',ft_is_entry=False,ft_order_side='sell',ft_order_tag=None,order_filled_timestamp=closed,cost='110')])
native=dict(strategy_name='Minimal',pairlist=p['pairs'],trading_mode='futures',stake_currency='USDT',timeframe='5m',timeframe_detail='',timerange=p['timerange'],starting_balance=1000,dry_run_wallet=1000,stake_amount=100,max_open_trades_setting=1,max_open_trades=1,backtest_start_ts=opened,backtest_end_ts=closed,backtest_run_start_ts=run_start,backtest_run_end_ts=run_start+1,total_trades=1,trades=[trade],profit_total_abs='10.79',profit_total='0.01079',profit_total_pct='1.079',freqtrade_version='2026.9')
export=dict(strategy={'Minimal':native},strategy_comparison=[dict(key='Minimal',trades=1)])
meta={'Minimal':dict(run_id='d'*40,timeframe='5m',timeframe_detail=None,backtest_start_ts=opened//1000,backtest_end_ts=closed//1000,backtest_start_time=run_start)}
audit=dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1',status='installed',freqtrade_version='2026.9',installed_at='2026-10-14T14:00:01+00:00',historical_truth=False,network_mode='offline_replay_fail_closed',network_block='ccxt_sync_and_async_fetch_for_binanceusdm',bundle_sha256='a'*64,contract_sha256='b'*64)
identity={k:v for k,v in PROFILE_CONTRACT.items() if k not in ('schema','cashflow_schema')}
context=dict(schema=c.CONTEXT_SCHEMA,task_id='qf-synthetic-only',claim_id='synthetic-claim',worker_generation='synthetic-generation',params_sha256=c.params_digest(p),grant_sha256='c'*64,runtime_ready_sha256='d'*64,parent_window_sha256='e'*64)
def make(e=export,m=meta,a=audit,ctx=context):return c.make_capsule(encoded(e),encoded(m),p,source,a,identity,ctx,window)
raw=make();replay=c.recompute_paired(raw,p,context,window)
report=replay['report'];cash=report['cashflow']
assert cash['valid'] and cash['complete'],cash
assert cash['totals']['funding_pnl']=='1' and cash['totals']['fees']=='0.21' and cash['totals']['reconstructed_net_profit']=='10.79'
assert len([x for x in cash['transactions'] if x['kind']=='funding_aggregate'])==1;cases.append('signed_positive_funding_added_once_two_leg_fees_exact')
assert report['checks']['time_units_and_windows']['quality']=='MATCH';cases.append('original_metadata_seconds_stats_milliseconds_match')
assert report['checks']['runtime_version_consistency_only']['quality']=='MATCH' and not replay['execution_eligible'];cases.append('v3_identity_match_is_not_execution_qualification')
for funding,profit,label in (('-1','8.79','signed_negative_funding_subtracted_once'),('0','9.79','explicit_funding_zero_fixture')):
 e=copy.deepcopy(export);t=e['strategy']['Minimal']['trades'][0];t['funding_fees']=funding;t['profit_abs']=profit;e['strategy']['Minimal']['profit_total_abs']=profit
 cash=c.recompute_paired(make(e),p,context,window)['report']['cashflow'];assert cash['valid'] and cash['totals']['funding_pnl']==funding;cases.append(label)
e=copy.deepcopy(export);e['strategy']['Minimal']['trades'][0].pop('funding_fees')
cash=c.recompute_paired(make(e),p,context,window)['report']['cashflow'];assert not cash['valid'] and cash['totals'] is None;cases.append('absent_funding_not_zero_or_complete')
e=copy.deepcopy(export);e['strategy']['Minimal']['trades'][0]['orders'][0]['funding_fee']='1'
cash=c.recompute_paired(make(e),p,context,window)['report']['cashflow'];assert not cash['valid'];cases.append('per_order_funding_outside_minified_contract_refused')
m=copy.deepcopy(meta);m['Minimal']['backtest_start_ts']=opened
r=c.recompute_paired(make(m=m),p,context,window)['report'];assert r['checks']['time_units_and_windows']['quality']=='MISMATCH';cases.append('metadata_milliseconds_wrong_unit_not_silent_conversion')
e=copy.deepcopy(export);e['strategy']['Minimal']['trades'][0]['close_timestamp']=closed+1
r=c.recompute_paired(make(e),p,context,window)['report'];assert r['checks']['trade_dimensions']['quality']=='MISMATCH';cases.append('trade_outside_native_window_refused')
bad=dict(context);bad['claim_id']='different-claim';reject('external_claim_mismatch',lambda:c.recompute_paired(raw,p,bad,window),'external_context_or_window')
reject('external_time_window_mismatch',lambda:c.recompute_paired(raw,p,context,[window[0],window[1]+1]),'external_context_or_window')
bad=copy.deepcopy(p);bad['fee']='0.002';reject('external_params_mismatch',lambda:c.recompute_paired(raw,bad,context,window),'params_context')
a=dict(audit);a['installed_at']='2026-10-14T14:00:20+00:00';reject('audit_outside_actual_execution_window',lambda:c.recompute_paired(make(a=a),p,context,window),'audit_execution_window')
bad=copy.deepcopy(p);bad['deterministic_validator_metadata']['bundle_sha256']='f'*64;ctx=dict(context);ctx['params_sha256']=c.params_digest(bad)
b=c.make_capsule(encoded(export),encoded(meta),bad,source,audit,identity,ctx,window);reject('offline_original_bundle_binding_mismatch',lambda:c.recompute_paired(b,bad,ctx,window),'original_offline_contract')
reject('duplicate_JSON_keys',lambda:c.decode(b'{"a":1,"a":2}',100),'duplicate_JSON_key')
v=c.cost_object(b'{"decimal":0.1234567890123456789012345678}',1024);assert v['decimal']==Decimal('0.1234567890123456789012345678');cases.append('raw_decimal_precision_retained_without_float_roundtrip')
assert c.params_digest(dict(reversed(list(p.items()))))==c.params_digest(p);cases.append('original_sorted_params_context_order_invariant')
value=dict(schema='FT9_capsule_pure_cost_funding_time_author_r2',tests=len(cases),cases=cases,fixture='one synthetic single-entry-exit linear futures trade and exact source modules',funding_completeness_from_real_data=False,application=False,vendor_imported=False,engine=False,network=False,Signer=False,grant=False,production=False)
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(value,indent=2)+'\n');(HERE/'verification/SYNTHETIC_REQUEST.json').write_text(json.dumps(dict(params=p,context=context,window=window,capsule_b64=__import__('base64').b64encode(raw).decode()),separators=(',',':'))+'\n');print(json.dumps(value))
