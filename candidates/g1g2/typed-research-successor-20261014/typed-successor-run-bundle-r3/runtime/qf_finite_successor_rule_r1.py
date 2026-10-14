"""Finite relative generation under new original native-accepted authority.

No signer/key/scope is supplied by this module. Original issuer delegation,
process identity, shared expense/reservation accounting, catalog and current
resource/claim/result checks still run. New catalogs are fixed before issue;
publication/custody UNKNOWN cannot create another instance or refund a charge.
"""
import ast,builtins,copy,dis,hashlib,json,sys,types
from datetime import datetime,timedelta,timezone
from pathlib import Path,PurePosixPath
import qf_successor_stdlib_r1 as stdlib_binding

SCHEMA='deterministic_finite_successor_rule_v1'
SCOPE_SCHEMA='hermes_deterministic_relative_RUN_issuer_scope_v4'
INSTANCE_SCHEMA='original_finite_successor_instance_v1'
RULE_FIELDS=frozenset(('schema_version','source_pins','owner_continuation_source','shared_budget_decision',
    'start_lead_seconds','epoch_seconds','max_new_epochs','catalog_recipes','per_instance_limits'))
ROW_FIELDS=('epoch','policy_id','grant_id','resource_id','not_before','expires_at','limits','catalog')
PROTECTED_PARAMS=frozenset(('deterministic_grant','D_grant','research_program_id','execution_instance_id'))


def need(value,code):
 if not value:raise ValueError('finite_successor_rule:'+code)


def encoded(value):return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode('ascii')
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def rules(root,scope,original):
 rule=original.obj(root,scope['successor_rule'],131072)
 need(type(rule) is dict and set(rule)==RULE_FIELDS and rule['schema_version']==SCHEMA,
      'rule_schema')
 need(digest(rule)==scope['catalog_sha256'],'signed_rule_identity')
 need(type(rule['source_pins']) is dict and rule['source_pins']==scope['source_pins'],
      'same_original_source_binding')
 for key in ('owner_continuation_source','shared_budget_decision'):
  need(type(rule[key]) is dict and set(rule[key])=={'path','sha256'},'authority_source_reference')
  original.ref(root,rule[key],131072)
 need(type(rule['start_lead_seconds']) is int and 10<=rule['start_lead_seconds']<=300 and
      type(rule['epoch_seconds']) is int and 1<=rule['epoch_seconds']<=scope['limits']['max_epoch_seconds'] and
      type(rule['max_new_epochs']) is int and 1<=rule['max_new_epochs']<=128,
      'relative_finite_window')
 need(rule['max_new_epochs']<=scope['max_epochs'],'rule_epoch_cap')
 original.validate_limits(rule['per_instance_limits'])
 need(all(rule['per_instance_limits'][k]<=scope['limits'][k] for k in rule['per_instance_limits']),
      'same_signed_resource_caps')
 recipes=rule['catalog_recipes']
 need(type(recipes) is list and 1<=len(recipes)<=128,'recipe_count')
 recipe_markers=[]
 for recipe in recipes:
  need(type(recipe) is dict and set(recipe)=={'family','program','dependencies','execution_inputs'},'recipe_fields')
  need(recipe['family'] in {'trend','reversion','breakout'},'original_template_family')
  # Ref bytes are fixed by the accepted rule, not by a free-form request.
  program=original.obj(root,recipe['program'],65536)
  need(program.get('enabled') is False and program.get('registered') is False and
       type(program.get('trials')) is list and len(program['trials'])==1,'rule_original_unregistered_template')
  trial=program['trials'][0];path=trial['task_payload_path']
  if Path(path).is_absolute():path=str(Path(path).relative_to(root))
  task=original.obj(root,{'path':path,'sha256':trial['task_payload_sha256']},262144)
  need(type(task.get('params')) is dict and task.get('task_type')=='freqtrade_min_backtest' and
       task.get('target_node')=='local-01','original_finite_task_shape')
  recipe_markers.append(semantic(task))
  need(type(recipe['dependencies']) is list and 1<=len(recipe['dependencies'])<=64,'recipe_dependencies')
  for ref in recipe['dependencies']:original.ref(root,ref,16777216)
 need(len(set(recipe_markers))==len(recipe_markers),'rule_semantic_duplicate')
 return rule


def validate_scope(root,scope,original,*,live=True,allow_expired=False):
 expected={'schema_version','mission','batch','owner_source','issuer','issuer_uid','issuer_entry','issuer_python',
  'source_pins','consumer_owners','not_before','expires_at','max_epochs','max_total_executions','limits',
  'operations','revocation_generation','catalog_sha256','consumer_load_profile','successor_rule'}
 need(set(scope)==expected and scope['schema_version']==SCOPE_SCHEMA and scope['mission']==original.MISSION and
      scope['batch']==original.BATCH and scope['issuer']=='cloud-hub-01 / Hermes','new_scope_exact_fields')
 need(scope['owner_source']['sha256']==original.OWNER_SHA and len(original.ref(root,scope['owner_source']))==14122,
      'original_owner_identity')
 need(scope['operations']==['issue','revoke'] and type(scope['issuer_uid']) is int and scope['issuer_uid']>=0 and
      type(scope['revocation_generation']) is int and scope['revocation_generation']>=0,'original_native_capability')
 need(type(scope['max_epochs']) is int and 1<=scope['max_epochs']<=128 and
      type(scope['max_total_executions']) is int and 1<=scope['max_total_executions']<=1024,'finite_role_caps')
 original.validate_limits(scope['limits'])
 profile=original.obj(root,scope['consumer_load_profile'],131072)
 core=profile.get('core_profile') if profile.get('schema_version')=='deterministic_RUN_private_resource_bundle_profile_v2' else profile
 need(type(core) is dict,'qualified_core_profile_required')
 original.run_profile_contract(core,scope['source_pins'])
 need({'research_deterministic_grant.py','qf_finite_successor_rule_r1.py',
       'research_development_supply.py','research_program_controller.py',
       'research_development_supply_contract.py','canonical_delivery_registry.py','active_root_contract.py',
       'research_consumer_bootstrap.py','safe_task_ingestion.py','hypothesis_execution_gate.py',
       'worker_dispatch_gate.py','v8_canonical_kernel.py','qf_claim_reply_cache.py',
       'deterministic_preengine_snapshot.py','deterministic_snapshot_query.py','deterministic_snapshot_sandbox.py',
       'research_run_profile.py','research_run_bootstrap.py'}<=set(scope['source_pins']),'critical_consumer_pins')
 need('qf_successor_stdlib_r1.py' in core['profiles']['material'],'stdlib_material_role_source_binding')
 need(scope['issuer_entry']['path']==profile['source_directory']+'/research_deterministic_grant.py' and
      scope['issuer_entry']['sha256']==scope['source_pins']['research_deterministic_grant.py'],'issuer_entry_binding')
 now=datetime.now(timezone.utc)
 start,end=original.timestamp(scope['not_before']),original.timestamp(scope['expires_at'])
 need(start<end and (not live or allow_expired or start<=now<end),'scope_time_not_old_expired_ticket')
 owners=scope['consumer_owners']
 need(type(owners) is dict and set(owners)=={'main','observer_candidate_bridge'},'original_consumer_owners')
 for name,binding in owners.items():
  need(type(binding) is dict and set(binding)=={'path','sha256'},'original_owner_reference')
  if live:
   original.ref(root,binding,1048576);module=sys.modules.get(name)
   if module is not None:
    need(Path(module.__file__)==original.physical(root,binding['path']) and
         getattr(module,'_QF_VERIFIED_SOURCE_SHA',None)==binding['sha256'],'original_loaded_owner_binding')
 if live:
  original.ref(root,scope['issuer_entry'],524288);original.executable_ref(root,scope['issuer_python'])
  import research_run_profile as loader
  directory,pins=loader.verify(root,profile,scope['source_pins'])
  need(pins.get('research_deterministic_grant.py')==original._IMPORTED_SELF_SHA and
       Path(original.__file__)==directory/'research_deterministic_grant.py','original_loaded_RUN_issuer')
  own=original.ref(root,{'path':profile['source_directory']+'/qf_finite_successor_rule_r1.py',
                         'sha256':pins['qf_finite_successor_rule_r1.py']},524288)
  qualify_self(own,directory/'qf_finite_successor_rule_r1.py')
  qualified_stdlib=original.ref(root,{'path':profile['source_directory']+'/qf_successor_stdlib_r1.py',
                         'sha256':pins['qf_successor_stdlib_r1.py']},524288)
  qualify_stdlib_module(qualified_stdlib,directory/'qf_successor_stdlib_r1.py')
  qualify_issuer(original.ref(root,scope['issuer_entry'],524288),original)
 return rules(root,scope,original)


def instance_path(original,policy):return original.policy_dir(policy)/'successor-instance.json'


def catalog_scope(root,scope,policy,original):
 rule=rules(root,scope,original)
 instance=original.obj(root,original.reference(root,original.physical(root,instance_path(original,policy))),131072)
 need(set(instance)=={'schema','rule','row','recipe_semantics','predecessor','registry_before_sha256'} and
      instance['schema']==INSTANCE_SCHEMA and instance['rule']==scope['successor_rule'], 'frozen_instance_binding')
 need(all(policy[k]==instance['row'][k] for k in ROW_FIELDS) and
      policy['predecessor']==instance['predecessor'] and policy['registry_before_sha256']==instance['registry_before_sha256'],
      'frozen_instance_not_cloned_ticket')
 start,end=original.timestamp(policy['not_before']),original.timestamp(policy['expires_at'])
 need(original.timestamp(scope['not_before'])<=start<end<=original.timestamp(scope['expires_at']) and
      (end-start).total_seconds()<=rule['epoch_seconds'],'instance_finite_interval')
 need(policy['limits']==rule['per_instance_limits'] and 1<=len(policy['catalog'])<=policy['limits']['max_executions'],
      'instance_original_limits')
 need(type(instance['recipe_semantics']) is list and len(instance['recipe_semantics'])==len(policy['catalog']) and
      len(set(instance['recipe_semantics']))==len(instance['recipe_semantics']),'instance_semantic_identity')
 intent=original.obj(root,original.reference(root,original.physical(root,
      generation_base(policy['delegation'],policy['predecessor'])/'generation-intent.json')),131072)
 need(intent.get('schema')=='bounded_successor_generation_intent_v1' and intent.get('scope')==policy['delegation'] and
      intent.get('predecessor')==policy['predecessor'] and intent.get('rule')==scope['successor_rule'] and
      intent.get('epoch')==policy['epoch'] and intent.get('window')==[policy['not_before'],policy['expires_at']] and
      intent.get('registry_before_sha256')==policy['registry_before_sha256'],'original_prepared_window_binding')
 for entry,marker in zip(policy['catalog'],instance['recipe_semantics']):
  matches=[]
  for recipe in rule['catalog_recipes']:
   template=original.obj(root,recipe['program'],65536);trial=template['trials'][0]
   template_path=trial['task_payload_path']
   if Path(template_path).is_absolute():template_path=str(Path(template_path).relative_to(root))
   task_ref={'path':template_path,'sha256':trial['task_payload_sha256']}
   template_task=original.obj(root,task_ref,262144)
   if semantic(template_task)!=marker:continue
   matches.append(recipe)
   expected_task=copy.deepcopy(template_task)
   name='successor-%s-%06d-%s'%(digest(rule)[:12],policy['epoch'],marker[:12])
   expected_task['task_id']=name
   program=original.obj(root,entry['program'],65536)
   new_trial=program['trials'][0]
   actual_task=original.obj(root,{'path':new_trial['task_payload_path'],'sha256':new_trial['task_payload_sha256']},262144)
   need(actual_task==expected_task,'instance_task_changed_from_fixed_recipe')
   expected_program=copy.deepcopy(template);expected_program['program_id']=name
   expected_program['expires_at']=policy['expires_at']
   expected_program['trials'][0]['task_payload_path']=new_trial['task_payload_path']
   expected_program['trials'][0]['task_payload_sha256']=new_trial['task_payload_sha256']
   need(program==expected_program,'instance_program_changed_from_fixed_recipe')
   expected_entry=copy.deepcopy(recipe);expected_entry['program']=entry['program']
   expected_entry['dependencies']=[ref for ref in recipe['dependencies'] if ref!=task_ref]+[
       {'path':new_trial['task_payload_path'],'sha256':new_trial['task_payload_sha256']}]
   need(entry==expected_entry,'instance_dependencies_changed_from_fixed_recipe')
  need(len(matches)==1,'fixed_recipe_semantic_not_unique')
 return instance


def fresh_interval(scope,rule,original,now):
 start=now+timedelta(seconds=rule['start_lead_seconds'])
 end=start+timedelta(seconds=rule['epoch_seconds'])
 need(original.timestamp(scope['not_before'])<=now<start<end<=original.timestamp(scope['expires_at']),
      'accepted_rule_scope_capacity_or_expiry')
 return start.isoformat(),end.isoformat()


def semantic(task):
 # Freeze/namespace metadata cannot disguise repeating the same calculation.
 params=copy.deepcopy(task['params'])
 for key in PROTECTED_PARAMS:need(key not in params,'already_bound_template_not_rebindable')
 return digest(dict(task_type=task['task_type'],target_node=task['target_node'],params=params))


def historical_semantics(root,prior,original):
 """Complete bounded original registration chain, no previous-batch reset."""
 markers=set();seen=set();policies=[];totals=[]
 for _ in range(129):
  if prior.get('schema_version')!=original.SCHEMA:break
  key=digest(prior);need(key not in seen,'original_history_cycle');seen.add(key)
  # Exact signatures, reconstructed intents, original receipts/spent lineage.
  registry=original.decode(original.raw_file(original.physical(root,original.REGISTRY),16777216))
  registration=original.verify_policy(root,prior,registry,live=False)
  total=registration.get('total_reserved_executions')
  need(type(total) is int and total>=prior['limits']['max_executions'],'old_reservations_not_released')
  totals.append(total);policies.append(prior)
  for item in prior['catalog']:
   program=original.obj(root,item['program']);trial=program['trials'][0]
   path=trial['task_payload_path']
   if Path(path).is_absolute():path=str(Path(path).relative_to(root))
   marker=semantic(original.obj(root,{'path':path,'sha256':trial['task_payload_sha256']}))
   need(marker not in markers,'original_history_repeated_semantics');markers.add(marker)
  prior=original.obj(root,prior['predecessor'])
 else:need(False,'original_history_bound')
 for newer,older,policy in zip(totals,totals[1:],policies):
  need(newer==older+policy['limits']['max_executions'],'cumulative_reservation_chain')
 return markers,policies


def prepare_catalog(root,scope,rule,number,window,old_semantics,original):
 from research_development_supply import frozen
 selected=[];markers=[];available=[]
 for candidate in rule['catalog_recipes']:
  program=original.obj(root,candidate['program'],65536);trial=program['trials'][0]
  path=trial['task_payload_path']
  if Path(path).is_absolute():path=str(Path(path).relative_to(root))
  task=original.obj(root,{'path':path,'sha256':trial['task_payload_sha256']},262144)
  marker=semantic(task)
  if marker not in old_semantics:available.append(candidate)
 need(len(available)>=rule['per_instance_limits']['max_executions'],'material_semantics_exhausted_no_repeat')
 prefix=PurePosixPath('04_reports/deterministic-successor-instances')/digest(rule)/('%06d'%number)
 for candidate in available:
  if len(selected)>=rule['per_instance_limits']['max_executions']:break
  program=original.obj(root,candidate['program'],65536)
  need(program.get('enabled') is False and program.get('registered') is False and len(program['trials'])==1,
       'original_unregistered_template_required')
  trial=program['trials'][0];task_ref={'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
  if Path(task_ref['path']).is_absolute():task_ref['path']=str(Path(task_ref['path']).relative_to(root))
  task=original.obj(root,task_ref,262144);marker=semantic(task)
  if marker in old_semantics or marker in markers:continue
  need(task['task_type']=='freqtrade_min_backtest' and task['target_node']=='local-01','original_research_task_kind')
  name='successor-%s-%06d-%s'%(digest(rule)[:12],number,marker[:12])
  new_task=copy.deepcopy(task);new_task['task_id']=name
  task_path=prefix/(name+'-task.json');task_raw=original.encoded(new_task)
  need(len(task_raw)<=262144,'generated_task_payload_bound')
  frozen(original.physical(root,task_path),task_raw)
  new_task_ref=original.reference(root,original.physical(root,task_path))
  new_program=copy.deepcopy(program);new_program['program_id']=name;new_program['expires_at']=window[1]
  new_program['trials'][0]['task_payload_path']=str(task_path)
  new_program['trials'][0]['task_payload_sha256']=new_task_ref['sha256']
  program_path=prefix/(name+'-program.json');program_raw=original.encoded(new_program)
  need(len(program_raw)<=65536,'generated_program_payload_bound')
  frozen(original.physical(root,program_path),program_raw)
  program_ref=original.reference(root,original.physical(root,program_path))
  entry=copy.deepcopy(candidate);entry['program']=program_ref
  entry['dependencies']=[ref for ref in entry['dependencies'] if ref!=task_ref]+[new_task_ref]
  selected.append(entry);markers.append(marker)
 need(len(selected)==rule['per_instance_limits']['max_executions'],'material_semantics_exhausted_no_repeat')
 return selected,markers


def qualify_self(raw,path):
 """Pin loaded rule bodies, defaults and namespace before generation."""
 module=sys.modules[__name__]
 expected={'__name__':module.__name__,'__file__':str(path),'__package__':module.__package__};exec(compile(raw,str(path),'exec',dont_inherit=True),expected)
 guard=expected['need'];global_check=expected['qualify_globals']
 guard(Path(module.__file__)==Path(path),'rule_loaded_path')
 tree=ast.parse(raw)
 for node in tree.body:
  if isinstance(node,ast.FunctionDef):
   actual=vars(module).get(node.name);fixed=expected[node.name]
   guard(type(actual) is types.FunctionType and actual.__builtins__ is vars(builtins) and not hasattr(actual,'__wrapped__') and
        actual.__globals__ is vars(module) and actual.__code__==fixed.__code__ and
        actual.__defaults__==fixed.__defaults__ and actual.__kwdefaults__==fixed.__kwdefaults__,
        'rule_loaded_function_changed')
   global_check(actual,fixed,vars(module),expected)
  elif isinstance(node,ast.Assign):
   for target in node.targets:
    if isinstance(target,ast.Name):guard(vars(module).get(target.id)==expected[target.id],'rule_loaded_constant_changed')
 guard(module.sys is sys and module.Path is Path and module.datetime is datetime and
      module.timedelta is timedelta and module.hashlib is hashlib and module.json is json,
      'rule_dependency_binding')


def predecessor(root,scope_ref,scope,prior,pointer,registry,original,base):
 """Use the original result consumer under its own historic signed scope."""
 if prior.get('schema_version')!=original.SCHEMA:
  need(original.timestamp(prior['expires_at'])<=datetime.now(timezone.utc),'legacy_predecessor_not_expired')
  return
 prior_ref,prior_scope=original.delegation(root,live=False,scope_ref=prior['delegation'],allow_expired=True)
 need(prior_ref==prior['delegation'],'old_native_authority_binding')
 base(root,prior_ref,prior_scope,prior,pointer,registry)
 # A different new role cannot clear or rewrite the old signed accounting.
 need(scope_ref!=prior_ref or scope['revocation_generation']==prior['revocation_generation'],
      'same_role_revocation_binding')


def generation_base(scope_ref,predecessor_ref):
 return PurePosixPath('04_reports/deterministic-successor-instances')/digest(scope_ref)/digest(predecessor_ref)


def advance(root,original,base_predecessor):
 """Original live issuer transitions with immutable preparation recovery.

 A unique scope+predecessor preparation is kept when its time has passed. It
 never silently regenerates a later window. Only an explicitly accepted new
 bounded rule can authorize another instance after that unresolved outcome.
 """
 from research_development_supply import frozen,lock
 root=Path(root);scope_ref,scope=original.delegation(root);original.issuer_process(root,scope)
 need(scope['schema_version']==SCOPE_SCHEMA,'new_native_accepted_rule_required')
 rule=rules(root,scope,original)
 with lock(original.physical(root,'14_ledgers/.deterministic_successor_generation.lock')):
  scope_ref2,scope2=original.delegation(root)
  need(scope_ref2==scope_ref and scope2==scope,'accepted_rule_changed')
  before=original.raw_file(original.physical(root,original.REGISTRY),16777216)
  registry=original.decode(before);pointer=registry.get('development_supply') or {}
  prior_ref={k:pointer[k] for k in ('path','sha256')};prior=original.obj(root,prior_ref)
  if prior.get('schema_version')==original.SCHEMA and not original.physical(root,original.policy_dir(prior)/'publication.json').exists():
   # Original CAS recovery only; no new policy or duplicate allocation.
   receipt=original.register(root,pointer['grant'])
   return dict(status='ORIGINAL_REGISTRATION_RECOVERED',registration=receipt,new_grant=False,task_write=False)
  predecessor(root,scope_ref,scope,prior,pointer,registry,original,base_predecessor)
  semantics,history=historical_semantics(root,prior,original)
  current=sum(policy.get('delegation')==scope_ref for policy in history)
  number=(prior['epoch']+1) if prior.get('schema_version')==original.SCHEMA else 1
  if current>=rule['max_new_epochs'] or number>scope['max_epochs']:
   return dict(status='FINITE_RULE_CAPACITY_EXHAUSTED',new_grant=False,task_write=False)
  new_allocation=rule['per_instance_limits']['max_executions']
  if prior.get('schema_version')==original.SCHEMA:
   registered_total=original.verify_policy(root,prior,registry,live=False)['total_reserved_executions']
   need(type(registered_total) is int and registered_total>=prior['limits']['max_executions'] and
        registered_total+new_allocation<=scope['max_total_executions'],'old_plus_new_allocation_cap')
  else:
   # A legacy policy has no finite-grant execution counter. It is neither a
   # zero expense balance nor a release of reservations/CP/day UNKNOWN. The
   # original new native role's allocation limit applies to its first typed
   # grant, while runtime_resources and original signing/registration retain
   # the legacy Registry preimage and separate shared accounting untouched.
   registered_total=None
   need(new_allocation<=scope['max_total_executions'],'first_typed_role_allocation_cap')
  # Qualification precedes even selecting/freezing a new finite window.
  # Original runtime_resources consumes limits and the actual same-cut current
  # node/dispatcher/native/CP/day producer. No guessed P or preview receipt.
  original.runtime_resources(root,{'limits':rule['per_instance_limits']})
  base=generation_base(scope_ref,prior_ref);intent_path=original.physical(root,base/'generation-intent.json')
  if intent_path.exists():
   intent=original.decode(original.raw_file(intent_path,131072))
   need(set(intent)=={'schema','scope','predecessor','registry_before_sha256','epoch','window','rule'} and
        intent['schema']=='bounded_successor_generation_intent_v1' and intent['scope']==scope_ref and
        intent['predecessor']==prior_ref and intent['registry_before_sha256']==original.sha(before) and
        intent['epoch']==number and intent['rule']==scope['successor_rule'],'immutable_generation_intent_changed')
   window=intent['window']
  else:
   window=fresh_interval(scope,rule,original,datetime.now(timezone.utc))
   intent=dict(schema='bounded_successor_generation_intent_v1',scope=scope_ref,predecessor=prior_ref,
        registry_before_sha256=original.sha(before),epoch=number,window=list(window),rule=scope['successor_rule'])
   frozen(intent_path,original.encoded(intent))
  need(len(window)==2 and original.timestamp(window[0])<original.timestamp(window[1]),'fixed_prepared_window')
  suffix='%s-%06d'%(digest(scope_ref)[:12],number)
  policy_id=original.PREFIX+suffix
  policy=dict(schema_version=original.SCHEMA,enabled=True,mission=original.MISSION,batch=original.BATCH,
   policy_id=policy_id,grant_id='det-grant-'+suffix,resource_id='det-resource-'+suffix,epoch=number,
   delegation=scope_ref,revocation_generation=scope['revocation_generation'],not_before=window[0],
   expires_at=window[1],boundaries=copy.deepcopy(original.ZERO),limits=copy.deepcopy(rule['per_instance_limits']),
   catalog=[],predecessor=prior_ref,registry_before_sha256=original.sha(before))
  issued=original.physical(root,original.policy_dir(policy)/'issued-grant.json')
  if issued.exists():
   grant_ref=original.reference(root,issued);value,_=original.signed_grant(root,grant_ref,live=False)
   expected=copy.deepcopy(value['policy']);expected['catalog']=[]
   need(expected==policy,'prepared_grant_identity_changed')
   policy=value['policy'];created=False
  else:
   now=datetime.now(timezone.utc)
   need(now<=original.timestamp(window[0])<=now+timedelta(seconds=300),
        'prepared_window_passed_no_retime_or_refund')
   policy['catalog'],markers=prepare_catalog(root,scope,rule,number,window,semantics,original)
   instance=dict(schema=INSTANCE_SCHEMA,rule=scope['successor_rule'],row={k:policy[k] for k in ROW_FIELDS},
       recipe_semantics=markers,predecessor=prior_ref,registry_before_sha256=original.sha(before))
   frozen(original.physical(root,instance_path(original,policy)),original.encoded(instance))
   original.validate_policy(policy,original.timestamp(policy['not_before']))
   original.catalog_scope(root,scope,policy);original.validate_catalog(root,policy);original.runtime_resources(root,policy)
   need(original.raw_file(original.physical(root,original.REGISTRY),16777216)==before,'registry_changed_before_issue')
   path=original.physical(root,original.policy_dir(policy)/'epoch-policy-input.json');frozen(path,original.encoded(policy))
   grant_ref=original.issue(root,original.reference(root,path));created=True
  if datetime.now(timezone.utc)<original.timestamp(policy['not_before']):
   return dict(status='FINITE_RULE_ISSUED_WAITING_START',epoch=number,grant=grant_ref,new_grant=created,
               task_write=False,registered=False,provider_calls=0)
  receipt=original.register(root,grant_ref)
  return dict(status='FINITE_RULE_REGISTERED',epoch=number,grant=grant_ref,new_grant=created,
              registration=receipt,task_write=False,provider_calls=0)


def qualify_issuer(raw,original):
 """All ordinary issuer function bodies used by new rule must stay bound.

 The one original declared contextmanager keeps its original wrapper path;
 its body/self closure are checked here, and original RUN loader dependencies
 still own stdlib qualification. No undeclared ordinary wrapper is accepted.
 """
 tree=ast.parse(raw);expected=dict(vars(original));nodes=[];declared={}
 declared_names=set()
 for item in tree.body:
  if isinstance(item,(ast.FunctionDef,ast.ClassDef)):declared_names.add(item.name)
  elif isinstance(item,ast.Assign):declared_names.update(n.id for n in item.targets if isinstance(n,ast.Name))
  elif isinstance(item,(ast.Import,ast.ImportFrom)):
   declared_names.update(n.asname or (n.name.split('.')[0] if isinstance(item,ast.Import) else n.name) for n in item.names)
 expected={k:v for k,v in expected.items() if k in declared_names or k.startswith('__')}
 expected['__builtins__']=vars(builtins)
 for node in tree.body:
  if not isinstance(node,ast.FunctionDef):continue
  clone=copy.deepcopy(node);declared[node.name]=node.decorator_list
  clone.decorator_list=[];nodes.append(clone)
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(original.__file__),'exec',dont_inherit=True),expected)
 for name,decorators in declared.items():
  actual=vars(original).get(name);plain=actual
  if decorators:
   need(len(decorators)==1 and isinstance(decorators[0],ast.Name) and
        decorators[0].id=='contextmanager','issuer_unsupported_declared_wrapper')
   need(type(actual) is types.FunctionType and type(getattr(actual,'__wrapped__',None)) is types.FunctionType,
        'issuer_declared_wrapper_missing')
   import contextlib
   stdlib_binding.contextmanager_source()
   standard=contextlib.contextmanager(expected[name])
   need(actual.__code__==standard.__code__ and actual.__globals__ is vars(contextlib) and
        actual.__defaults__==standard.__defaults__ and actual.__kwdefaults__==standard.__kwdefaults__ and
        actual.__closure__ is not None and len(actual.__closure__)==1 and
        actual.__closure__[0].cell_contents is actual.__wrapped__,'issuer_declared_wrapper_changed')
   plain=actual.__wrapped__
  else:need(type(actual) is types.FunctionType and not hasattr(actual,'__wrapped__'),'issuer_undeclared_wrapper')
  need(plain.__builtins__ is vars(builtins) and plain.__code__==expected[name].__code__ and plain.__globals__ is vars(original) and
       plain.__defaults__==expected[name].__defaults__ and plain.__kwdefaults__==expected[name].__kwdefaults__,
       'issuer_loaded_body_or_defaults_changed')
  qualify_globals(plain,expected[name],vars(original),expected)
 need(original._successor_rule is sys.modules[__name__] and original.RELATIVE_ISSUER_SCHEMA==SCOPE_SCHEMA,
      'issuer_rule_module_pointer')


def qualify_stdlib_module(raw,path):
 need(Path(stdlib_binding.__file__)==Path(path),'stdlib_qualifier_loaded_path')
 expected={'__name__':stdlib_binding.__name__,'__file__':str(path),'__package__':stdlib_binding.__package__};exec(compile(raw,str(path),'exec',dont_inherit=True),expected)
 for node in ast.parse(raw).body:
  if isinstance(node,ast.FunctionDef):
   actual=vars(stdlib_binding).get(node.name);fixed=expected[node.name]
   need(type(actual) is types.FunctionType and actual.__builtins__ is vars(builtins) and not hasattr(actual,'__wrapped__') and
        actual.__globals__ is vars(stdlib_binding) and actual.__code__==fixed.__code__ and
        actual.__defaults__==fixed.__defaults__ and actual.__kwdefaults__==fixed.__kwdefaults__,
        'stdlib_qualifier_function_changed')
   qualify_globals(actual,fixed,vars(stdlib_binding),expected)
 stdlib_binding.contextmanager_source()


def qualify_globals(actual,fixed,namespace,expected):
 """Use the function's captured builtins, never only module.__builtins__."""
 need(actual.__builtins__ is vars(builtins),'captured_builtins_changed')
 pending=[actual.__code__]
 while pending:
  code=pending.pop();pending.extend(c for c in code.co_consts if isinstance(c,types.CodeType))
  for instruction in dis.get_instructions(code):
   if instruction.opname!='LOAD_GLOBAL':continue
   name=instruction.argval
   got=namespace.get(name,actual.__builtins__.get(name))
   wanted=expected.get(name,vars(builtins).get(name))
   if type(wanted) is types.FunctionType and wanted.__globals__ is expected:
    need(type(got) is types.FunctionType and got is namespace.get(name) and
         got.__globals__ is namespace and got.__builtins__ is vars(builtins) and
         got.__code__==wanted.__code__ and got.__defaults__==wanted.__defaults__ and
         got.__kwdefaults__==wanted.__kwdefaults__ and not hasattr(got,'__wrapped__'),
         'declared_guard_global_function_changed')
   elif isinstance(wanted,dict):
    need(type(got) is dict and got==wanted,'declared_guard_global_dictionary_changed')
   else:need(got is wanted or type(got)==type(wanted) and got==wanted,'guard_global_binding_changed')
