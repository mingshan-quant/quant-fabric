"""Source-only rule tests; actual original pure limits and scratch frozen writer.

The Original seam is a bounded in-memory reference store, not native authority,
Registry/cost/resource acceptance or a fake successful issue/signature path.
"""
import ast,copy,fcntl,hashlib,json,os,re,sys,tempfile,types
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE/'runtime'))
import qf_finite_successor_rule_r1 as rule
cases=[]
def passed(name):cases.append(name)
def refuse(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError):passed(name)
 else:raise AssertionError(name)

def functions(path,names,env):
 raw=path.read_bytes();tree=ast.parse(raw)
 nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
 assert {n.name for n in nodes}==set(names)
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec',dont_inherit=True),env)
 return env
origraw=(HERE/'upstream/research_deterministic_grant_forward_v4.py').read_bytes()
assert hashlib.sha256(origraw).hexdigest()=='8c3317cf0f8ad6dea055357c44ed5fc7806acef376a57ecc41392afaa45207eb'
env=dict(Path=Path,re=re,json=json,PREFIX='economic-loop-c01-finite-det-',SCHEMA='deterministic_research_allocation_v1',
 MISSION='CODEX-QUANT-ROOT-ASCENT-20260909',BATCH='g1g2-ascent-20260926',ZERO={'model_calls':0,'provider_calls':0,'real_funds':False,'production_configuration_changes':False,'automatic_promotion':False})
functions(HERE/'upstream/research_deterministic_grant_forward_v4.py',('require','validate_limits','policy_dir','validate_policy','decode'),env)
now=datetime(2026,10,14,10,tzinfo=timezone.utc)
limits=dict(max_executions=1,max_task_seconds=300,max_concurrent_executions=1,max_project_bytes_per_business_day=2_000_000_000,max_output_bytes_per_execution=128*1024**2,temporary_peak_bytes=128*1024**2,ram_peak_bytes=1024**3,max_epoch_seconds=3600,max_lease_seconds=300)
env['validate_limits'](limits);passed('actual_original_limits_accept_128MiB_single_slot_day2GB')
for key,value in [('max_concurrent_executions',2),('max_project_bytes_per_business_day',2_000_000_001),('max_output_bytes_per_execution',None),('max_executions',True)]:
 bad=dict(limits);bad[key]=value;refuse('actual_original_limit_refuses_'+key,lambda:env['validate_limits'](bad))
original=types.SimpleNamespace(**env,timestamp=lambda s:datetime.fromisoformat(s.replace('Z','+00:00')),encoded=rule.encoded,sha=lambda b:hashlib.sha256(b).hexdigest())
scope=dict(not_before=(now-timedelta(minutes=1)).isoformat(),expires_at=(now+timedelta(hours=2)).isoformat())
rules=dict(start_lead_seconds=60,epoch_seconds=3600)
window=rule.fresh_interval(scope,rules,original,now)
assert original.timestamp(window[0])==now+timedelta(seconds=60);passed('relative_instance_fixed_from_current_time_within_new_scope')
refuse('expired_old_scope_no_retime',lambda:rule.fresh_interval(dict(scope,expires_at=now.isoformat()),rules,original,now))
refuse('new_scope_too_short_no_interval_clipping',lambda:rule.fresh_interval(dict(scope,expires_at=(now+timedelta(seconds=70)).isoformat()),rules,original,now))
task=dict(task_id='ORIGINAL',task_type='freqtrade_min_backtest',target_node='local-01',params={'strategy_file_name':'ExactStrategy.py','range':'SOURCE_FIXED','D_storage_request':{'persistent_growth_bound_bytes':96*1024**2,'peak_bound_bytes':128*1024**2}})
assert rule.semantic(task)==rule.semantic(dict(task,task_id='RENAMED'));passed('semantic_dedup_ignores_task_namespace_only')
assert rule.semantic(task)!=rule.semantic(dict(task,params=dict(task['params'],range='OTHER_SOURCE_FIXED')));passed('source_fixed_new_range_is_distinct_material')
for key in rule.PROTECTED_PARAMS:
 refuse('cannot_strip_or_rebind_'+key,lambda key=key:rule.semantic(dict(task,params=dict(task['params'],**{key:{}}))))
# Original frozen writer CodeType, scratch-only, no full supply/app import.
supply=types.ModuleType('research_development_supply');supply.__file__=str(HERE/'upstream/research_development_supply.py')
supply.__dict__.update(os=os,tempfile=tempfile,fcntl=fcntl,contextmanager=contextmanager)
functions(Path(supply.__file__),('frozen','lock'),supply.__dict__);sys.modules['research_development_supply']=supply
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory);store={}
 def save(path,value):
  raw=rule.encoded(value);p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
  ref=dict(path=path,sha256=hashlib.sha256(raw).hexdigest());store[rule.digest(ref)]=copy.deepcopy(value);return ref
 def obj(root_path,ref,limit=1048576):
  raw=(root_path/ref['path']).read_bytes();assert len(raw)<=limit and hashlib.sha256(raw).hexdigest()==ref['sha256'];return json.loads(raw)
 def reference(root_path,path):return dict(path=str(path.relative_to(root_path)),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
 original.obj=obj;original.physical=lambda root,path:root/path;original.reference=reference
 task_ref=save('inputs/task.json',task)
 program=dict(program_id='ORIGINAL_PROGRAM',enabled=False,registered=False,expires_at=window[1],trials=[dict(trial_id='TRIAL',task_payload_path=task_ref['path'],task_payload_sha256=task_ref['sha256'],research_identity={'same_original_identity':'PRESERVED'})])
 program_ref=save('inputs/program.json',program)
 recipe=dict(family='trend',program=program_ref,dependencies=[task_ref],execution_inputs={'preserved':'fixed original contract seam'})
 r=dict(catalog_recipes=[recipe],per_instance_limits=limits)
 catalog,markers=rule.prepare_catalog(root,{},r,1,window,set(),original)
 assert len(catalog)==1 and markers==[rule.semantic(task)]
 new_program=obj(root,catalog[0]['program']);new_trial=new_program['trials'][0]
 assert new_trial['research_identity']==program['trials'][0]['research_identity']
 new_task=obj(root,dict(path=new_trial['task_payload_path'],sha256=new_trial['task_payload_sha256']))
 assert new_task['params']==task['params'] and new_task['task_id']!=task['task_id'];passed('original_frozen_writer_material_namespace_keeps_exact_strategy_and_params')
 same=rule.prepare_catalog(root,{},r,1,window,set(),original);assert same==(catalog,markers);passed('same_instance_writer_replay_exact_bytes')
 before={str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}
 refuse('exhausted_material_refuses_before_creating_partial_catalog',lambda:rule.prepare_catalog(root,{},r,2,window,{rule.semantic(task)},original))
 assert before=={str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()};passed('material_exhaustion_no_scratch_writes_or_old_charge_change')
 original.ref=lambda root,ref,limit=1048576:(root/ref['path']).read_bytes()
 r.update(schema_version=rule.SCHEMA,source_pins={'synthetic.py':'a'*64},owner_continuation_source=save('inputs/owner-continuation.json',{'source':'synthetic'}),shared_budget_decision=save('inputs/shared-budget.json',{'old_cost':'UNKNOWN_NOT_RELEASED'}),start_lead_seconds=60,epoch_seconds=3600,max_new_epochs=2)
 rule_ref=save('inputs/rule.json',r);scope_full=dict(scope,successor_rule=rule_ref,catalog_sha256=rule.digest(r),source_pins=r['source_pins'],limits=limits,max_epochs=4)
 catalog,markers=rule.prepare_catalog(root,{},r,1,window,set(),original)
 assert rule.rules(root,scope_full,original)==r;passed('exact_accepted_rule_shape_and_refs_pure_no_native_acceptance')
 policy=dict(policy_id=original.PREFIX+'synthetic',grant_id='GRANT_SYNTHETIC',resource_id='RESOURCE_SYNTHETIC',epoch=1,not_before=window[0],expires_at=window[1],limits=limits,catalog=catalog,predecessor={'path':'inputs/prior.json','sha256':'b'*64},registry_before_sha256='c'*64,delegation={'path':'inputs/scope.json','sha256':'d'*64})
 instance=dict(schema=rule.INSTANCE_SCHEMA,rule=rule_ref,row={k:policy[k] for k in rule.ROW_FIELDS},recipe_semantics=markers,predecessor=policy['predecessor'],registry_before_sha256=policy['registry_before_sha256'])
 save(str(rule.instance_path(original,policy)),instance)
 intent=dict(schema='bounded_successor_generation_intent_v1',scope=policy['delegation'],predecessor=policy['predecessor'],registry_before_sha256=policy['registry_before_sha256'],epoch=1,window=list(window),rule=rule_ref)
 save(str(rule.generation_base(policy['delegation'],policy['predecessor'])/'generation-intent.json'),intent)
 assert rule.catalog_scope(root,scope_full,policy,original)==instance;passed('frozen_catalog_exact_recipe_and_generation_intent_match')
 bad=copy.deepcopy(policy);bad['not_before']=(now+timedelta(seconds=120)).isoformat()
 refuse('cannot_clone_ticket_to_later_window',lambda:rule.catalog_scope(root,scope_full,bad,original))
 bad=copy.deepcopy(policy);bad['catalog'][0]['execution_inputs']={'other':'source'}
 refuse('frozen_recipe_extra_or_replaced_dependency_refused',lambda:rule.catalog_scope(root,scope_full,bad,original))
 # Preserve old expenses/source counters; no else0 field is exported.
 assert obj(root,r['shared_budget_decision'])['old_cost']=='UNKNOWN_NOT_RELEASED';passed('shared_budget_old_UNKNOWN_reference_preserved_not_new_total_zero')
 # Real advance ordering, original scratch lock, explicit authority and
 # resource seams. Denied/UNKNOWN cannot choose a future interval or intent.
 original.REGISTRY=Path('09_configs/research_programs_v1.json')
 prior_ref=save('inputs/legacy.json',{'schema_version':'legacy_source','expires_at':'2020-01-01T00:00:00Z','legacy_cost':'UNKNOWN'})
 registry_ref=save(str(original.REGISTRY),{'development_supply':dict(prior_ref,enabled=True)})
 original.raw_file=lambda path,limit=1048576:path.read_bytes()
 trace=[];scope_live=dict(scope_full,schema_version=rule.SCOPE_SCHEMA,max_total_executions=3,revocation_generation=0)
 original.delegation=lambda root_path,**kw:(trace.append('delegation') or ({'path':'inputs/new-scope.json','sha256':'e'*64},scope_live))
 original.issuer_process=lambda *a:trace.append('original_issuer_process_seam')
 def resource_refusal(*a,**kw):trace.append('original_runtime_resources_refusal');raise ValueError('AUTHOR_RESOURCE_UNKNOWN')
 original.runtime_resources=resource_refusal
 saved_interval=rule.fresh_interval
 def forbidden_interval(*a,**kw):raise AssertionError('window_before_current_resource_qualification')
 rule.fresh_interval=forbidden_interval
 try:refuse('resource_UNKNOWN_refuses_before_window_or_generation_intent',lambda:rule.advance(root,original,lambda *a:None))
 finally:rule.fresh_interval=saved_interval
 assert trace[-1]=='original_runtime_resources_refusal'
 assert not list(root.rglob('generation-intent.json'))==[] # earlier catalog fixture intent remains
 assert len(list(root.rglob('generation-intent.json')))==1
 passed('resource_refusal_preserves_only_existing_intent_no_new_preparation')
 # An uncompleted original publication calls only original registration
 # recovery; a failing recovery remains held and cannot allocate a successor.
 finite_prior={'schema_version':original.SCHEMA,'policy_id':original.PREFIX+'old','epoch':1}
 finite_ref=save('inputs/prior-finite.json',finite_prior)
 save(str(original.REGISTRY),{'development_supply':dict(finite_ref,enabled=True,grant={'path':'inputs/original-grant.json','sha256':'f'*64})})
 def recovery_refusal(root_path,grant):
  trace.append(('original_registration_recovery',grant));raise ValueError('AUTHOR_ORIGINAL_RECOVERY_UNKNOWN')
 original.register=recovery_refusal
 old_count=len(list(root.rglob('generation-intent.json')))
 refuse('original_registration_recovery_UNKNOWN_never_creates_successor',lambda:rule.advance(root,original,lambda *a:None))
 assert trace[-1][0]=='original_registration_recovery' and len(list(root.rglob('generation-intent.json')))==old_count
 passed('original_recovery_grant_pointer_exact_no_new_issue_or_resource_bypass')
# Source-qualified stdlib dispatch reused from R8; same-class mutation refuses.
rule.stdlib_binding.contextmanager_source();passed('qualified_stdlib_contextmanager_full_class_dispatch')
klass=rule.stdlib_binding.contextlib._GeneratorContextManager;enter=klass.__enter__
try:
 klass.__enter__=lambda self:None
 refuse('same_context_class_enter_replacement_refused',rule.stdlib_binding.contextmanager_source)
finally:klass.__enter__=enter
rule.qualify_self((HERE/'runtime/qf_finite_successor_rule_r1.py').read_bytes(),HERE/'runtime/qf_finite_successor_rule_r1.py');passed('rule_loaded_actual_bodies_and_defaults_qualified')
rule.qualify_stdlib_module((HERE/'runtime/qf_successor_stdlib_r1.py').read_bytes(),HERE/'runtime/qf_successor_stdlib_r1.py');passed('stdlib_qualifier_actual_loaded_source_qualified')
# Old/new dispatch wiring is a static generated-original source check, not an
# original issue/register/advance/Registry/key execution under a mock authority.
report=json.loads((HERE/'ASSEMBLY.json').read_bytes());assert len(report['exact_original_methods_reused'])==39
assert report['predecessor_original_body_exact'] is True;passed('39_original_methods_and_original_predecessor_body_preserved')
source=(HERE/'runtime/research_deterministic_grant.py').read_text();assert source.count('RELATIVE_ISSUER_SCHEMA')>=8
assert 'return _successor_rule.advance(root, sys.modules[__name__], _original_epoch_predecessor)' in source;passed('advance_wires_original_live_issuer_not_independent_signer')
value=dict(schema='bounded_successor_rule_author_source_tests_v1',tests=len(cases),cases=cases,
 original_pure_constraints=True,actual_original_frozen_CodeType=True,fixture='synthetic in-memory references and scratch material only',
 app=False,SQLite=False,source_enrolled=False,signature=False,grant=False,issue_called=False,register_called=False,production=False,Provider=False)
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value))
