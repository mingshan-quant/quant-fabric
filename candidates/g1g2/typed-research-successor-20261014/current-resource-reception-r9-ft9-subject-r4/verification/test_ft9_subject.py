"""Own pure source fixtures only; no native entry, RuleR2, SDK, market or child."""
from copy import deepcopy
from datetime import datetime, timezone
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import types

HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m=load('_own_r4',HERE/'runtime/latebind_subject.py');f=load('_own_ft9_source',HERE/'runtime/ft9_candidate.py')
# Production reads protected fixed source through Cut. These tests run only pure
# functions in this shared-author workspace, with explicit own fixed bytes.
assert m.sha((HERE/'runtime/ft9_candidate.py').read_bytes())==m.FT9_CHECKER_SHA
assert m.sha((HERE/'runtime/qf_ft9_finite_plan_r5.py').read_bytes())==f.FINITE_SHA
m.fixed_ft9=lambda:f
m.fixed_original_program_contract=lambda:load('_fixed_own_program_fixture',HERE/'runtime/program_contract_original.py')
original=BASE/'inputs/new-subject-a16fd01/materialized'
oldindex=m.strict((BASE/'current-resource-reception-r9-subject-latebind-r3/TEMPLATE_SOURCE_INDEX.json').read_bytes())
oldraw={r['path']:(original/r['path']).read_bytes() for r in oldindex['files']}
oldplan=m.strict(oldraw['epoch-plan.json']);raws=deepcopy(oldraw);plan=deepcopy(oldplan)
engine={'schema_version':'FT9_source_engine_descriptor_r4','freqtrade_version':'2026.9','runtime_profile':'freqtrade-2026.9-staged-v1',
 'native_execution_contract':f.PROFILE,'child_selector':f.SELECTOR,'cashflow_consumer_sha256':f.CASH_SHA,'native_cost_consumer_sha256':f.NATIVE_SHA,
 'source_only':True,'runnable':False,'authority':False}
engine_raw=m.encode(engine);raws['execution/engine.json']=engine_raw
for number,item in enumerate(plan['epochs'][0]['catalog'],1):
 program=m.strict(raws[item['program']['path']]);trial=program['trials'][0];task=m.strict(raws[trial['task_payload_path']]);p=task['params']
 name='SyntheticSourceOnly'+str(number)
 strategy=('from freqtrade.strategy import IStrategy\nclass '+name+'(IStrategy):\n    INTERFACE_VERSION = 3\n    timeframe = "5m"\n    def populate_indicators(self, dataframe, metadata):\n        return dataframe\n    def populate_entry_trend(self, dataframe, metadata):\n        dataframe["enter_long"] = '+str(number%2)+'\n        return dataframe\n    def populate_exit_trend(self, dataframe, metadata):\n        dataframe["exit_long"] = 0\n        return dataframe\n').encode()
 sh=m.sha(strategy);p.update(freqtrade_version='2026.9',runtime_profile='freqtrade-2026.9-staged-v1',native_execution_contract=f.PROFILE,
 D_ft_child_export=f.SELECTOR,cache_policy='none',timerange='20261001-20261003',timeframe='5m',timeout_seconds=1800,
 strategy=name,strategy_class=name,strategy_file_name=name+'.py',strategy_file_content=strategy.decode(),strategy_file_sha256=sh,strategy_artifact_sha256=sh)
 p.pop('deterministic_grant',None);p.pop('require_native_execution_contract_v1',None)
 c=p['cashflow_evidence_contract'];c.update(schema='cashflow_evidence_v2',freqtrade_version='2026.9',source_commit=f.PROFILE['source_commit'],
 export_order_profile='native_bt_data_columns_minified',funding_basis='native_signed_trade_aggregate_positive_income_added_once')
 identity=trial['research_identity'];identity['window']=p['timerange'];identity['mechanism']='SYNTHETIC_NOT_RESEARCH_'+str(number)
 identity['intervention']={'fixture':number,'strategy_sha256':sh}
 p['research_identity']=deepcopy(identity);p['research_semantic_sha256']=m.sha(m.canonical(identity))
 ai=p['research_input_artifact']['research_identity'];ai.update(timerange=p['timerange'],timeframe='5m',strategy_artifact_sha256=sh)
 p['research_input_artifact']['research_identity_sha256']=m.sha(m.canonical(ai))
 contract=m.strict(raws[trial['strategy_contract_path']]);contract.update(research_identity=identity,artifact_sha256=sh,artifact_file=name+'.py')
 contract['gates']['discovery']['minimum_trades']=100
 for k in ('research_only','live_forbidden','dry_run_forbidden','deploy_forbidden','no_real_funds','no_automatic_promotion'):contract[k]=True
 raws[trial['strategy_contract_path']]=m.encode(contract);trial['strategy_contract_sha256']=m.sha(raws[trial['strategy_contract_path']])
 p['strategy_contract_sha256']=trial['strategy_contract_sha256'];ai['strategy_contract_sha256']=trial['strategy_contract_sha256']
 p['research_input_artifact']['research_identity_sha256']=m.sha(m.canonical(ai))
 old_strategy=item['execution_inputs']['strategy']['path'];new_strategy=str(Path(trial['strategy_contract_path']).parent/(name+'.py'))
 raws[new_strategy]=strategy;raws.pop(old_strategy)
 for v in [*item['dependencies'],*item['execution_inputs'].values()]:
  if v['path']==old_strategy:v['path']=new_strategy
 raws[trial['task_payload_path']]=m.encode(task);trial['task_payload_sha256']=m.sha(raws[trial['task_payload_path']])
 raws[item['program']['path']]=m.encode(program)
 # Update all internal dependencies after candidate bytes are frozen.
 for v in [item['program'],*item['dependencies'],*item['execution_inputs'].values()]:
  if v['path'] in raws:v['sha256']=m.sha(raws[v['path']])
raws['epoch-plan.json']=m.encode(plan)
def index_for(v):return m.encode({'schema':'FT9_candidate_material_index_r4','files':[{'path':k,'bytes':len(x),'sha256':m.sha(x)} for k,x in sorted(v.items())],'archives':oldindex['archives']})
index_raw=index_for(raws)
# Existing archives are refs only; their bytes are not read or copied.
# This source fixture retains their original bounds; R4 must not weaken kernel.
for row in oldindex['archives']:assert row['bytes']<=32*1024*1024
cases=[]
def check(name,condition):assert condition,name;cases.append({'name':name,'status':'PASS'})
def reject(name,call,substring=None):
 try:call()
 except (ValueError,KeyError,TypeError) as e:
  if substring:assert substring in str(e),(name,str(e))
  cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':str(e) if type(e) is ValueError else type(e).__name__})
 else:raise AssertionError(name)
def mutate_task(fn):
 v=deepcopy(raws);item=plan['epochs'][0]['catalog'][0];pg=m.strict(v[item['program']['path']]);tr=pg['trials'][0];t=m.strict(v[tr['task_payload_path']]);fn(t)
 v[tr['task_payload_path']]=m.encode(t);tr['task_payload_sha256']=m.sha(v[tr['task_payload_path']]);v[item['program']['path']]=m.encode(pg)
 pl=deepcopy(plan);pi=pl['epochs'][0]['catalog'][0];pi['program']['sha256']=m.sha(v[item['program']['path']])
 for d in pi['dependencies']:
  if d['path'] in v:d['sha256']=m.sha(v[d['path']])
 v['epoch-plan.json']=m.encode(pl)
 return m.qualify(index_for(v),v,engine_raw)

def mutate_program(fn):
 v=deepcopy(raws);pl=deepcopy(plan);pi=pl['epochs'][0]['catalog'][0];pg=m.strict(v[pi['program']['path']]);fn(pg)
 v[pi['program']['path']]=m.encode(pg);pi['program']['sha256']=m.sha(v[pi['program']['path']])
 for dep in pi['dependencies']:
  if dep['path']==pi['program']['path']:dep['sha256']=pi['program']['sha256']
 v['epoch-plan.json']=m.encode(pl)
 return m.qualify(index_for(v),v,engine_raw)
reject('replication_requires_original_lineage_not_just_kind',lambda:mutate_program(lambda p:p['trials'][0].update(experiment_kind='REPLICATION',parent_lineage=None,fresh_reason=None)),'provenance_required')
reject('single_trial_cannot_have_unbound_when',lambda:mutate_program(lambda p:p['trials'][0].update(when={'trial_id':'not_previous','class':'PRICE_RISK_DOMINATES'})),'branch_contract_invalid')
reject('program_retry_policy_not_infinite_or_new_effect',lambda:mutate_program(lambda p:p.update(transport_retry_policy={'schema_version':'pre_execution_transport_retry_v1','max_retries_per_trial':1,'cooldown_seconds':60})),'EFFECT_SCOPE')
reject('program_type_not_changed_behind_backtest_task',lambda:mutate_program(lambda p:p.update(execution_task_type='research_paired_calibration')),'EFFECT_SCOPE')
definition=m.qualify(index_raw,raws,engine_raw);definition_raw=m.encode(definition)
reject('JSON_exponent_overflow_is_not_finite_material',lambda:m.strict(b'{"gate":1e999}'),'NONFINITE_FLOAT')
item=plan['epochs'][0]['catalog'][0];pg=m.strict(raws[item['program']['path']]);tr=pg['trials'][0];task=m.strict(raws[tr['task_payload_path']]);co=m.strict(raws[tr['strategy_contract_path']])
# Integer criteria are additionally bounded to the original parser/consumer's finite decimal scale.
for gate in ('minimum_profit_factor','minimum_net_pnl','minimum_slippage_stress_net'):
 bad=deepcopy(co);bad['gates']['discovery'][gate]=float('inf')
 reject('pure_gate_overflow_'+gate,lambda bad=bad:f.task_source(task,pg,bad,raws[item['execution_inputs']['strategy']['path']]),'FINITE_ECONOMIC')
big=deepcopy(co);big['gates']['discovery']['minimum_profit_factor']=10**400
reject('huge_integer_gate_has_bounded_finite_predicate',lambda:f.task_source(task,pg,big,raws[item['execution_inputs']['strategy']['path']]),'FINITE_ECONOMIC')
bad_co=deepcopy(co);bad_co['gates']=[]
reject('malformed_gates_bounded_predicate',lambda:f.task_source(task,pg,bad_co,raws[item['execution_inputs']['strategy']['path']]),'CRITERIA_SHAPE')
bad=deepcopy(co);bad['gates']['discovery']['minimum_trades']=60
reject('Root60_does_not_lower_Owner_default100',lambda:f.task_source(task,pg,bad,raws[item['execution_inputs']['strategy']['path']]),'CRITERIA_NOT_LOWERED')
check('source_phase_needs_no_worker_generation_window_IO_or_grant',definition['worker_identity'] is definition['window'] is definition['scope'] is None and definition['grant'] is False)
check('does_not_claim_fast_screen_data_economic_or_native_acceptance',all(t['economic_acceptance'] is t['data_coverage_or_fast_screen_proven'] is False for t in definition['trials']))
check('risk17760256_retained_not_released_as_balance',definition['old_unknown_risk_micro_cny']==17760256 and definition['old_risk_is_not_balance'])
reject('FT8_descriptor_not_relabelled_as_FT9',lambda:m.qualify(index_raw,raws,oldraw['execution/engine.json']),'DESCRIPTOR')
reject('legacy_v1_cashflow_rejected',lambda:mutate_task(lambda t:t['params']['cashflow_evidence_contract'].update(schema='cashflow_evidence_v1')),'CASHFLOW')
reject('old_406_day_window_not_truncated',lambda:mutate_task(lambda t:t['params'].update(timerange='20250601-20260712')),'TWO_DAY')
reject('arbitrary_child_selector',lambda:mutate_task(lambda t:t['params'].update(D_ft_child_export='arbitrary')),'TASK_SOURCE')
reject('fake_grant_in_source_template',lambda:mutate_task(lambda t:t['params'].update(deterministic_grant={})), 'NO_GRANT')
reject('source_template_must_not_download',lambda:mutate_task(lambda t:t['params'].update(auto_download_missing_data=True)),'BOUNDARY')
reject('unqualified_cashflow_source_profile',lambda:mutate_task(lambda t:t['params']['native_execution_contract'].update(source_commit='0'*40)),'SOURCE_CONTRACT')
reject('base_fee_not_zero',lambda:mutate_task(lambda t:t['params']['cashflow_evidence_contract'].update(fee_rate_per_leg='0')),'BASE_COST')
reject('funding_semantics_not_changed',lambda:mutate_task(lambda t:t['params']['cashflow_evidence_contract'].update(funding_basis='ignored')),'V2_CONTRACT')
reject('actual_backtest_fee_not_zero',lambda:mutate_task(lambda t:t['params'].update(fee=0)),'ACTUAL_COST')
reject('legacy_native_activation_refused',lambda:mutate_task(lambda t:t['params'].update(require_native_execution_contract_v1=True)),'LEGACY_NATIVE')
reject('semantic_task_identity_not_stale',lambda:mutate_task(lambda t:t['params'].update(research_semantic_sha256='0'*64)),'SEMANTIC_IDENTITY')
reject('stress_not_lowered',lambda:mutate_task(lambda t:t['params']['cashflow_evidence_contract']['preregistered_stress'].update(open_slippage_rate='0')),'STRESS')
# A version-only edit to actual old task still fails the typed envelope.
oldtask=m.strict(oldraw[m.strict(oldraw[oldplan['epochs'][0]['catalog'][0]['program']['path']])['trials'][0]['task_payload_path']]);oldtask['params']['freqtrade_version']='2026.9'
reject('old_actual_task_version_only_is_not_migration',lambda:f.task_source(oldtask,{}, {},b''),'SOURCE_CONTRACT')
profile_raw=next((BASE/'inputs/new-subject-a16fd01/current-hub/11_packages/research_supply').glob('*/profile.json')).read_bytes()
now=datetime(2026,10,20,1,tzinfo=timezone.utc)
ref=lambda n,r:{'path':'04_reports/SYNTHETIC_NOT_LIVE/'+n,'sha256':m.sha(r)}
binding={'schema':'late_bound_original_RUN_v3_inputs_r9','observed_utc':now.isoformat(),
 'worker':{'version':'1.1.23.999','source_hash':'a'*64,'package_hash':'b'*64,'manifest_identity_hash':'c'*64},'worker_generation':'d'*32,
 'run_profile':ref('profile.json',profile_raw),'issuer_python':{'path':'04_reports/SYNTHETIC_NOT_LIVE/python','sha256':'e'*64},
 'consumer_owners':{k:{'path':'04_reports/SYNTHETIC_NOT_LIVE/'+k+'.py','sha256':'f'*64} for k in ('main','observer_candidate_bridge')},
 'engine':ref('engine.json',engine_raw),'readiness_evidence':{k:{'path':'04_reports/SYNTHETIC_NOT_LIVE/'+k+'.json','sha256':'1'*64} for k in ('IO','resources','engine','data','worker','RUN')},
 'epoch_delay_seconds':3600,'scope_start_delay_seconds':120,'constructed_by':'SYNTHETIC_SOURCE_FIXTURE','revocation_generation':2}
tag=m.sha(m.canonical({'binding':binding,'original_index':m.sha(index_raw),'FT9_definition':m.sha(definition_raw)}))[:20]
prefix='04_reports/SYNTHETIC_NOT_LIVE/subject-'+tag
output=m.construct(binding,profile_raw,engine_raw,index_raw,raws,prefix,now,definition_raw)
scope=m.strict(output[prefix+'/scope.json']);outplan=m.strict(output[prefix+'/epoch-plan.json'])
check('original_v3_scope_and_original_v2_plan_not_new_authority_schema',scope['schema_version']=='hermes_deterministic_RUN_role_delegation_v3' and outplan['schema_version']=='deterministic_finite_epoch_plan_v2')
check('original_caps_not_mission_lifetime_cap',scope['max_epochs']==1 and scope['max_total_executions']==3 and scope['limits']==m.ORIGINAL_LIMITS)
check('new_instance_preserves_FT9_strategy_and_cost', all(output[new['execution_inputs']['strategy']['path']]==raws[old['execution_inputs']['strategy']['path']] for old,new in zip(plan['epochs'][0]['catalog'],outplan['epochs'][0]['catalog'])))
for old,new in zip(plan['epochs'][0]['catalog'],outplan['epochs'][0]['catalog']):
 pg=m.strict(output[new['program']['path']]);t=m.strict(output[pg['trials'][0]['task_payload_path']])
 assert t['params']['freqtrade_version']=='2026.9' and t['params']['native_execution_contract']==f.PROFILE
 assert pg['trials'][0]['research_identity']==m.strict(raws[old['program']['path']])['trials'][0]['research_identity']
check('no_archives_or_protected_config_or_grants_written',not any(k.endswith('.zip') or k.startswith(('09_configs/','11_packages/','15_hub_acceptance/')) for k in output))
reject('unobserved_live_identity_not_source_default',lambda:m.construct(dict(binding,worker_generation=None),profile_raw,engine_raw,index_raw,raws,prefix,now,definition_raw),'GENERATION')
reject('source_definition_tamper_before_window_bind',lambda:m.construct(binding,profile_raw,engine_raw,index_raw,raws,prefix,now,m.encode(dict(definition,grant=True))),'DEFINITION_CHANGED')
# Reuse actual original issuer AST body selection, not a native/Rule execution.
source=BASE/'native-assembly-r2/runtime/research_deterministic_grant.py';sr=source.read_bytes();assert m.sha(sr)=='0745a2ccb696b79c656f3e3f18dbd9a9044f9b8776a7b295e3b08141ae5bcbc6'
names={'run_profile_contract','validate_delegation_scope','validate_intake_delegation','epoch_plan','validate_limits','policy_dir'}
nodes=[v for v in ast.parse(sr).body if isinstance(v,ast.FunctionDef) and v.name in names];module=ast.Module(body=nodes,type_ignores=[]);ast.fix_missing_locations(module)
allfiles=dict(output,**{m.OWNER['path']:(BASE/'finite-subject-r2/root'/m.OWNER['path']).read_bytes(),binding['run_profile']['path']:profile_raw})
def get(root,v,*_):assert m.sha(allfiles[v['path']])==v['sha256'];return m.strict(allfiles[v['path']])
class Clock:
 @classmethod
 def now(cls,*_):return now.replace(minute=3)
import re
from pathlib import PurePosixPath
env=dict(require=lambda ok,code:m.need(ok,'ORIGINAL:'+code),Path=Path,PurePosixPath=PurePosixPath,json=json,hashlib=hashlib,re=re,SHA=re.compile('[0-9a-f]{64}'),obj=get,ref=lambda root,v,*_:allfiles[v['path']],digest=lambda v:m.sha(m.canonical(v)),timestamp=m.stamp,datetime=Clock,timezone=timezone,MISSION=m.MISSION,BATCH='g1g2-ascent-20260926',OWNER_SHA=m.OWNER['sha256'],ISSUER_SCHEMA='hermes_deterministic_program_delegation_v1',EPOCH_ISSUER_SCHEMA='hermes_deterministic_epoch_plan_delegation_v2',RUN_ISSUER_SCHEMA='hermes_deterministic_RUN_role_delegation_v3',PREFIX='economic-loop-c01-finite-det-')
exec(compile(module,str(source),'exec'),env);env['validate_intake_delegation'](Path('/SYNTHETIC_NOT_LIVE'),scope)
check('original0745_intake_source_schema_accepts_FT9_catalog_refs',True)
# Original catalog/program structural consumers, with only the untransferred
# archive byte read replaced by an explicitly declared reference-only double.
# No archive, market rows, application or live state is loaded here.
import sys
ctrlraw=(BASE/'review-hub-contract-r1/sources/research_program_controller.py').read_bytes()
assert m.sha(ctrlraw)=='27e37539edaac37de3dbe31771021bd4054786234d0b4d40fcf010cdef1ba298'
cn=next(n for n in ast.parse(ctrlraw).body if isinstance(n,ast.FunctionDef) and n.name=='validate_program_contract')
cm=ast.Module(body=[cn],type_ignores=[]);ast.fix_missing_locations(cm)
cenv=dict(SCHEMA='governed_research_program_v1',timestamp=m.stamp,digest=lambda v:m.sha(m.canonical(v)),KINDS={'MECHANISM','MECHANISM_IMPROVEMENT','EVALUATOR_CALIBRATION','REPLICATION','BASELINE'})
exec(compile(cm,'<original_program_contract_only>','exec'),cenv)
cnmod=types.ModuleType('research_program_controller');cnmod.validate_program_contract=cenv['validate_program_contract']
catnode=next(n for n in ast.parse(sr).body if isinstance(n,ast.FunctionDef) and n.name=='validate_catalog')
catmod=ast.Module(body=[catnode],type_ignores=[]);ast.fix_missing_locations(catmod)
archives={r['path']:r['sha256'] for r in oldindex['archives']}
allfiles[binding['engine']['path']]=engine_raw
def declared_ref(root,v,*_):
 if v['path'] in allfiles:
  assert m.sha(allfiles[v['path']])==v['sha256'];return allfiles[v['path']]
 assert archives.get(v['path'])==v['sha256'];return b''
cat_env=dict(env,ref=declared_ref)
exec(compile(catmod,'<original_catalog_shape_only>','exec'),cat_env)
prior=sys.modules.get('research_program_controller');sys.modules['research_program_controller']=cnmod
try:actual_tasks=cat_env['validate_catalog'](Path('/SYNTHETIC_NOT_LIVE'),outplan['epochs'][0])
finally:
 if prior is None:sys.modules.pop('research_program_controller',None)
 else:sys.modules['research_program_controller']=prior
check('original0745_catalog_and_program_structure_accepts_with_declared_archive_reader_double',len(actual_tasks)==3)

report={'schema':'FT9_subject_forward_source_checks_r4','cases':cases,'tests':len(cases),'fixture':'SYNTHETIC_NOT_RESEARCH_OR_LIVE','native_or_RuleR2_executed':False,'catalog_archive_reader_double':'declared refs only; no complete archive coverage claimed','market_data_read':False,'model_or_provider_calls':0,'scope_grant_registry_written':False,'output_files':len(output),'output_bytes':sum(map(len,output.values()))}
print(json.dumps(report,sort_keys=True))
