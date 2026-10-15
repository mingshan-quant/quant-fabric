"""Pure received-cost consumption; no engine, SDK, network or native action."""
from pathlib import Path
import ast
import base64
from copy import deepcopy
import hashlib
import importlib.util
import json
import sys
import types

HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent
sys.dont_write_bytecode=True
# Fixed previously reviewed pure capsule/cost namespace, never vendor or SDK.
caproot=BASE/'typed-ft9-capsule-forward-r2/runtime';sys.path.insert(0,str(caproot))
import qf_ft9_capsule_forward_r2 as capsule
spec=importlib.util.spec_from_file_location('_own_forward_economic',HERE/'forward_run/development_economic_interpretation.py');e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
source=(HERE/'forward_run/research_program_controller.py').read_bytes()
def outcome_env(raw,economic,name='evidence_outcome'):
 nodes=[n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name in {'evidence_outcome','source_candidate_evidence_outcome'}]
 mod=ast.Module(body=nodes,type_ignores=[]);ast.fix_missing_locations(mod)
 env=dict(development_scope=economic.development_scope,digest=economic.digest,validated_cashflow=economic.validated_cashflow)
 exec(compile(mod,'<exact_controller_evidence_outcome>','exec'),env);return env[name]
outcome=outcome_env(source,e);candidate_outcome=outcome_env(source,e,'source_candidate_evidence_outcome')
v=json.loads((BASE/'typed-ft9-capsule-forward-r2/verification/SYNTHETIC_REQUEST.json').read_bytes())
raw=base64.b64decode(v['capsule_b64']);original_params=v['params'];ctx=v['context'];window=v['window']
paired=capsule.recompute_paired(raw,original_params,ctx,window)
cash=paired['report']['cashflow'];assert cash['valid'] and cash['complete']
params=dict(original_params,runtime_profile='freqtrade-2026.9-staged-v1',D_ft_child_export='typed-FT9-finite-backtesting-memory-r5',research_only=True,candidate_stage='development',evidence_authority_class=e.SAMPLE_CLASS,slippage_assumption=0)
_,capsule_parts=capsule.read_capsule(raw)
native=json.loads(capsule_parts['stats.json'])['strategy'][original_params['strategy']]
structured=lambda value:{'trade_cashflow_evidence':value,'total_trades':native['total_trades'],'profit_total_abs':native['profit_total_abs']}
cases=[]
def check(name,ok):assert ok,name;cases.append({'name':name,'status':'PASS'})
def reject(name,fn,code):
 try:fn()
 except (ValueError,TypeError,KeyError) as err:
  assert code in str(err),(name,str(err));cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':str(err)})
 else:raise AssertionError(name)
def rehash(value):value['canonical_sha256']=e.digest({k:v for k,v in value.items() if k!='canonical_sha256'});return value
def evidence(value):return {'status_ok':True,'structured_backtest_result':structured(value)}
summary=e.validated_cashflow(structured(cash),params)
check('explicit_FT9_v2_aggregate_consumed_without_relabelling',summary['status']=='VALID' and cash['schema']=='cashflow_evidence_v2')
check('pure_candidate_consumes_same_v2_report_without_schema_relabel',candidate_outcome(evidence(cash),params)==cash)
check('actual_controller_FT9_closed_until_received_capsule_custody',outcome(evidence(cash),params) is None)
check('positive_funding_once_and_actual_two_leg_fee_unchanged',summary['totals']['funding_pnl']=='1' and summary['totals']['fees']=='0.21' and summary['native_profit_total_abs']=='10.79')
check('branch_preserves_original_price_carry_cost_operator',e.cashflow_branch(cash)=='PRICE_RISK_DOMINATES')
check('source_aggregate_NOT_independent_acceptance',summary['independent_acceptance'] is False and cash['formal_acceptance'] is False)
check('missing_task_not_defaulted_to_FT9',outcome(evidence(cash),None) is None)
q=dict(params,freqtrade_version='2026.8');reject('v2_for_FT8_task_rejected',lambda:e.validated_cashflow(structured(cash),q),'v2_task_source')
q=deepcopy(params);q['native_execution_contract']['source_commit']='0'*40;reject('wrong_FT9_source_profile',lambda:e.validated_cashflow(structured(cash),q),'v2_task_source')
bad=deepcopy(cash);bad['source']['freqtrade_version']='2026.8';rehash(bad);reject('source_version_spoof_with_fresh_hash',lambda:e.validated_cashflow(structured(bad),params),'v2_source_semantics')
bad=deepcopy(cash);bad['contract']['funding_basis']='ignored';bad['contract_sha256']=e.digest(bad['contract']);rehash(bad);reject('ignored_funding_contract_not_new_permission',lambda:e.validated_cashflow(structured(bad),params),'v2_contract_semantics')
bad=deepcopy(cash);bad['totals']['funding_pnl']='2';rehash(bad);reject('double_funding_fresh_hash_still_mismatches',lambda:e.validated_cashflow(structured(bad),params),'native_profit_mismatch')
bad=deepcopy(cash);bad['totals']['fees']='0';rehash(bad);reject('fee_zero_fresh_hash_still_mismatches',lambda:e.validated_cashflow(structured(bad),params),'native_profit_mismatch')
bad=deepcopy(cash);bad['complete']=False;rehash(bad);reject('incomplete_not_accepted',lambda:e.validated_cashflow(structured(bad),params),'not_valid_complete')
bad=deepcopy(cash);bad['canonical_sha256']='0'*64;reject('bad_canonical_hash_refused',lambda:e.validated_cashflow(structured(bad),params),'hash_mismatch')
bad=deepcopy(cash);bad['formal_acceptance']=True;rehash(bad);reject('claimed_formal_acceptance_refused',lambda:e.validated_cashflow(structured(bad),params),'v2_source_semantics')
# Compatibility: exact old v1 aggregate branch remains available. This synthetic
# v1 value is an aggregate fixture, not an old/new runtime attestation.
v1=deepcopy(cash);v1['native_profit_total_abs']=native['profit_total_abs'];v1['schema']='cashflow_evidence_v1';v1['contract']['schema']='cashflow_evidence_v1';v1['contract']['freqtrade_version']='2026.8';v1['contract_sha256']=e.digest(v1['contract']);rehash(v1)
p1=dict(params,freqtrade_version='2026.8',cashflow_evidence_contract=v1['contract'])
oldspec=importlib.util.spec_from_file_location('_old_economic_fixture',BASE/'review-hub-contract-r1/sources/development_economic_interpretation.py');old=importlib.util.module_from_spec(oldspec);oldspec.loader.exec_module(old)
check('old_v1_aggregate_exact_result_unchanged',e.validated_cashflow(structured(v1),p1)==old.validated_cashflow(structured(v1),p1))
check('old_controller_v1_result_unchanged',outcome(evidence(v1),p1)==outcome_env((BASE/'review-hub-contract-r1/sources/research_program_controller.py').read_bytes(),old)(evidence(v1),p1))
reject('v1_relabel_cannot_feed_FT9',lambda:e.validated_cashflow(structured(v1),params),'v1_not_FT9')
check('sealed_OOS_params_remain_outside_controller',outcome(evidence(cash),dict(params,oos_timerange='20260101-20260103')) is None)
# Check exact unchanged other functions, including custody, dispatch, retries,
# gate thresholds, selection/accounting and received evidence handling.
for name,allowed in [('development_economic_interpretation.py',{'validated_cashflow','ft9_cashflow_source_contract','cashflow_branch'}),('research_program_controller.py',{'evidence_outcome','source_candidate_evidence_outcome'})]:
 oldtree=ast.parse((BASE/'review-hub-contract-r1/sources'/name).read_bytes());newtree=ast.parse((HERE/'forward_run'/name).read_bytes())
 funcs=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
 a,b=funcs(oldtree),funcs(newtree)
 check('all_other_original_functions_exact_'+name,{k:v for k,v in a.items() if k not in allowed}=={k:v for k,v in b.items() if k not in allowed})
spec=importlib.util.spec_from_file_location('_own_profile_rebase',HERE/'forward_run/build_profile_candidate.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
profile=json.loads(next((BASE/'inputs/new-subject-a16fd01/current-hub/11_packages/research_supply').glob('*/profile.json')).read_bytes())
original_bytes={n:(BASE/'review-hub-contract-r1/sources'/n).read_bytes() for n in builder.OLD}
forward_bytes={n:(HERE/'forward_run'/n).read_bytes() for n in builder.NEW}
newprofile=builder.candidate(profile,original_bytes,forward_bytes)
check('only_two_original_RUN_control_pins_forward',sum(profile['profiles'][r][k]!=v for r,pins in newprofile['profiles'].items() for k,v in pins.items())==2 and newprofile['dependencies']==profile['dependencies'])
check('new_content_address_no_old_RUN_hot_overlay',newprofile['source_directory']!=profile['source_directory'] and profile['profiles']['control']==json.loads(next((BASE/'inputs/new-subject-a16fd01/current-hub/11_packages/research_supply').glob('*/profile.json')).read_bytes())['profiles']['control'])
wrong=dict(original_bytes);wrong['research_program_controller.py']+=b'\n'
reject('different_actual_base_cannot_be_whitelisted',lambda:builder.candidate(profile,wrong,forward_bytes),'BASE_SOURCE_MISMATCH')
result={'schema':'FT9_original_result_consumer_source_checks_r4','tests':len(cases),'cases':cases,'input':'retained synthetic pure capsule; one illustrative trade, not evaluation sample or market result','engine_native_SDK_model_network_grant':False,'upstream_custody_not_reissued':True,'economic_acceptance':False,'actual_FT9_program_outcome_enabled':False}
print(json.dumps(result,sort_keys=True))
