"""Local fixed controls; original grant verifiers/auth/locks are explicit fixtures."""
import ast,copy,hashlib,hmac,importlib.util,json,sys,tempfile,types
from contextlib import nullcontext
from datetime import datetime,timedelta,timezone
from pathlib import Path
D=Path(__file__).resolve().parent;P=D/'research_daily_envelope_v1.R11.R8.Source.py'
spec=importlib.util.spec_from_file_location('daily_transition_test',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
KEY=b'SYNTHETIC_LOCAL_KEY_NOT_CREDENTIAL';NOW=datetime(2026,10,22,7,tzinfo=timezone.utc)
checks=[]
sys.modules['research_program_review']=types.SimpleNamespace(reviewed_termination=lambda *a,**kw:None)
def enc(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def sha(v):return hashlib.sha256(v).hexdigest()
def need(v):assert v;return True
def check(name,fn,code=None):
 try:
  detail=fn();assert code is None;checks.append({'name':name,'pass':True,'detail':detail})
 except Exception as e:checks.append({'name':name,'pass':code is not None and code in str(e),'class':type(e).__name__,'error':str(e)[:150],'expected':code})
def fixture():
 root=Path(tempfile.mkdtemp(prefix='qf-stop-transition-fixture-'))
 def write(path,value,raw=False):
  p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value if raw else enc(value));return {'path':str(path),'sha256':sha(p.read_bytes())}
 def read(ref,cap=16777216):
  raw=(root/ref['path']).read_bytes();assert len(raw)<=cap and sha(raw)==ref['sha256'];return raw
 base=Path('11_packages/research_supply/synthetic-old-policy');schema='SYNTHETIC_OLD_FINITE_SCHEMA'
 previous_policy={'id':'SYNTHETIC_K_POLICY'};prev_policy_ref=write('04_reports/old-k-policy.json',previous_policy)
 prev_grant=write('04_reports/old-k-grant.json',{'id':'SYNTHETIC_K_GRANT'})
 prev_plan=write('04_reports/old-k-intent.json',{'total_reserved_executions':3,'grant':prev_grant,'policy':previous_policy})
 before_plan={'programs':[],'development_supply':dict(enabled=False,grant=prev_grant,**prev_policy_ref)}
 source_program=write('04_reports/source-program.json',{'program_id':'SYNTHETIC_OLD_PROGRAM','trials':[{'trial_id':'SYNTHETIC_OLD_TRIAL'}]})
 delegation={'path':'04_reports/old-native-receipt.json','sha256':'d'*64}
 prior={'catalog':[{'program':source_program}],'delegation':delegation,'expires_at':m.stamp(NOW-timedelta(hours=1)),'not_before':m.stamp(NOW-timedelta(hours=2)),'limits':{'max_executions':1,'max_task_seconds':300},'epoch':1,'revocation_generation':13,'registry_before_sha256':sha(enc(before_plan)),'predecessor':prev_policy_ref}
 policy=write(base/'policy.json',prior)
 oldscope={'revocation_generation':13,'max_epochs':3,'not_before':m.stamp(NOW-timedelta(hours=4)),'expires_at':m.stamp(NOW-timedelta(minutes=30)),'limits':prior['limits']}
 grant_unsigned={'schema_version':'hermes_deterministic_finite_grant_v1','policy':prior,'issued_at':m.stamp(NOW-timedelta(hours=2,minutes=30)),'issuer_delegation':delegation}
 grant_value=dict(grant_unsigned,signature=hmac.new(KEY,b'SYNTHETIC_ORIGINAL_DOMAIN\0'+enc(grant_unsigned),hashlib.sha256).hexdigest())
 grant=write(base/'issued-grant.json',grant_value)
 registered=copy.deepcopy(before_plan);registered['development_supply']=dict(enabled=True,**policy,grant=grant,epoch=1,revocation_generation=13)
 receipt={'schema_version':schema,'status':'REGISTERED_READ_BACK_NOT_ACCEPTANCE','policy':policy,'grant':grant,'model_calls':0,'provider_calls':0,'actual_worker_seconds':None,'reserved_executions':1,'reserved_worker_seconds':300,'acceptance':False}
 plan={'schema_version':schema,'grant':grant,'policy':prior,'receipt':receipt,'total_reserved_executions':4,'registry_before':enc(before_plan).decode(),'registry_after':enc(registered).decode()}
 intent=write(base/'registration-intent.json',plan);pub=write(base/'publication.json',receipt)
 active=json.loads(read(source_program));active.update(enabled=True,registered=True,deterministic_grant=policy)
 active_ref=write(base/'requests/001/active-program.json',active)
 before=copy.deepcopy(registered);before['programs']=[dict(enabled=True,**active_ref)]
 tx={'grant':grant,'program':active_ref,'catalog':prior['catalog'][0],'task_write':False,'economic_acceptance':False,'after':enc(before).decode()}
 program_pub=write(base/'requests/001/publication.json',tx);write(base/'requests/001/publication-intent.json',tx)
 accounting_unsigned={'schema_version':'hermes_deterministic_published_unmaterialized_recovery_cut_v1','recovery_decision':prev_policy_ref,'old_grant':prev_grant,'old_policy':prev_policy_ref,'old_registration_intent':prev_plan,'old_registration_publication':prev_plan,'old_program':prev_policy_ref,'old_program_publication':prev_policy_ref,'old_revocation':prev_policy_ref,'new_delegation':delegation,'new_policy_sha256':sha(enc(prior)),'registry_before_sha256':prior['registry_before_sha256'],'disposition':{'no_refund':True},'cut':{'actual_worker_seconds':None,'no_refund':True,'at_utc':m.stamp(NOW-timedelta(hours=3))}}
 accounting=dict(accounting_unsigned,signature=hmac.new(KEY,b'SYNTHETIC_ORIGINAL_DOMAIN\0'+enc(accounting_unsigned),hashlib.sha256).hexdigest())
 accounting_ref=write(base/'published-unmaterialized-recovery-cut.json',accounting)
 spent=Path('14_ledgers/SYNTHETIC-spent.json');write(spent,{'grant':grant,'intent_sha256':sha(enc(plan))})
 revpath=base/'revocation.json';after=copy.deepcopy(before);after['development_supply'].update(enabled=False,revocation_path=str(revpath))
 unsigned={'schema_version':'hermes_deterministic_revoke_v1','grant':grant,'delegation':prior['delegation'],'registry_before':tx['after'],'registry_after':enc(after).decode(),'at_utc':m.stamp(NOW-timedelta(minutes=30)),'no_refund':True}
 revoke=dict(unsigned,signature=hmac.new(KEY,b'SYNTHETIC_ORIGINAL_DOMAIN\0'+enc(unsigned),hashlib.sha256).hexdigest())
 revoke_ref=write(revpath,revoke);reg_ref=write('04_reports/old-registry.raw.json',after);scope_ref=write('04_reports/old-current-scope-pointer.raw.json',{'path':'04_reports/current-finite-receipt.json','sha256':'e'*64})
 history=[grant,policy,active_ref,revoke_ref,program_pub,intent,pub,accounting_ref]
 value={'schema':m.STOP_TRANSITION,'transition_id':'SYNTHETIC_STOP_OLD','mission':m.MISSION,'owner_source':{'path':'04_reports/OWNER.txt','sha256':m.OWNER_SHA},'action':m.STOP_ACTION,'decided_at':m.stamp(NOW),'old_emission_state':'UNKNOWN_RETAINED','old_cost_state':'UNKNOWN_RETAINED','retained_reserved_executions':4,'retained_actual_worker_seconds':None,'no_refund':True,'new_old_supply':'FORBIDDEN','settlement_responsibility':'CONTINUE_ORIGINAL_CONSUMER','history_refs':history,'old_registry':reg_ref,'old_scope_pointer':scope_ref,'old_policy':policy,'old_grant':grant,'old_registration_intent':intent,'old_registration_publication':pub,'old_program':active_ref,'old_program_publication':program_pub,'old_revocation':revoke_ref,'old_accounting_cut':accounting_ref}
 transition=write('04_reports/transition.json',value)
 upper={'schema':m.UPPER_TRANSITION_SCHEMA,'owner_source':value['owner_source'],'created_at':m.stamp(NOW),'retained_finite':{'reserved_executions':4,'actual_worker_seconds':None,'history_refs':history,'supply_transition':transition}}
 upper_ref=write('04_reports/upper.json',upper);parent={'resource_decision':upper_ref};fullcalls=[]
 def full_grant(r,ref,live=False):fullcalls.append('SIGNED_GRANT_FULL');return json.loads(read(ref)),oldscope
 def full_plan(r,p,registry,live=False):fullcalls.append('VERIFY_POLICY_FULL');return copy.deepcopy(plan)
 g=types.SimpleNamespace(obj=lambda r,ref,cap=16777216:json.loads(read(ref,cap)),ref=lambda r,ref,cap=16777216:read(ref,cap),raw_file=lambda p,cap=16777216:Path(p).read_bytes(),physical=lambda r,p:r/p,decode=json.loads,encoded=enc,digest=lambda x:sha(enc(x)),sha=sha,key=lambda r:KEY,DOMAIN=b'SYNTHETIC_ORIGINAL_DOMAIN\0',SCHEMA=schema,policy_dir=lambda p:base,signed_grant=full_grant,verify_policy=full_plan,timestamp=m.instant,authenticated_scope=lambda r,ref,field:parent,REGISTRY='09_configs/research_programs_v1.json',reference=lambda r,p:{'path':str(Path(p).relative_to(r)),'sha256':sha(Path(p).read_bytes())},delegation=lambda r,live=False,scope_ref=None:(delegation,oldscope),validate_policy=lambda *a:None,catalog_scope=lambda *a:None,spent_paths=lambda p:[spent])
 write(g.REGISTRY,after);write('09_configs/deterministic_research_issuer.json',read(scope_ref),raw=True)
 return types.SimpleNamespace(root=root,write=write,read=read,g=g,base=base,prior=prior,plan=plan,after=after,value=value,transition=transition,upper=upper,parent=parent,scope={'allocation_id':'SYNTHETIC_DAILY','parent_acceptance':{'path':'04_reports/PARENT_RECEIPT.json','sha256':'f'*64}},fullcalls=fullcalls,accounting=accounting,spent=spent)
def call(f,**kw):return m.validate_original_supply_transition(f.root,f.transition,f.g,upper=f.upper,**kw)
def positive():
 f=fixture();before={str(p):sha(p.read_bytes()) for p in f.root.rglob('*') if p.is_file()};r=call(f,current_registry=enc(f.after),current_scope=f.read(f.value['old_scope_pointer']));after={str(p):sha(p.read_bytes()) for p in f.root.rglob('*') if p.is_file()};return need(r['oldplan']['total_reserved_executions']==4 and before==after and r['request']['old_emission_state']=='UNKNOWN_RETAINED')
check('original_revoke_HMAC_exact_history_readonly_positive',positive)
for key,bad in [('no_refund',False),('old_emission_state','UNEMITTED'),('old_cost_state','ZERO'),('retained_actual_worker_seconds',0),('retained_reserved_executions',0),('new_old_supply','ALLOW'),('settlement_responsibility','STOP'),('owner_source',{'path':'x','sha256':'0'*64})]:
 check('reject_false_transition_'+key,lambda key=key,bad=bad:m.transition_contract(dict(fixture().value,**{key:bad})),'STOP_IS_NOT_ABSENCE_COST_ZERO_OR_REFUND')
check('template_missing_refs_refuses',lambda:m.transition_contract(dict(fixture().value,old_registry=None)),'REFERENCE')
def changed_scope():
 f=fixture();return call(f,current_scope=b'changed')
check('reject_stale_current_finite_scope_preimage',changed_scope,'STOP_CURRENT_ORIGINAL_SCOPE_PREIMAGE')
def changed_registry():
 f=fixture();return call(f,current_registry=enc(dict(f.after,foreign=True)))
check('reject_stale_current_registry_preimage',changed_registry,'STOP_CURRENT_REGISTRY_PREIMAGE')
def wrong_hmac():
 f=fixture();x=json.loads(f.read(f.value['old_revocation']));x['signature']='0'*64;f.value['old_revocation']=f.write(f.base/'revocation.json',x);f.transition=f.write('04_reports/transition.json',f.value);return call(f)
check('reject_fake_original_revocation_HMAC',wrong_hmac,'STOP_ORIGINAL_REVOKE_HMAC_EXACT_AFTER_NO_REFUND')
def refunded():
 f=fixture();f.g.verify_policy=lambda *a,**kw:dict(f.plan,total_reserved_executions=0);return call(f)
check('reject_reserved4_reset_in_original_plan',refunded,'STOP_ORIGINAL_RESERVED_UNKNOWN_RETAINED')
def mutable_snapshot():
 f=fixture();f.value['old_scope_pointer']=f.write('09_configs/snapshot.json',json.loads(f.read(f.value['old_scope_pointer'])));f.transition=f.write('04_reports/transition.json',f.value);return call(f)
check('reject_mutable09config_as_retained_preimage',mutable_snapshot,'STOP_IMMUTABLE_PUBLIC_PREIMAGES_REQUIRED')
def upper_mismatch():
 f=fixture();f.upper['retained_finite']['reserved_executions']=3;return call(f)
check('reject_Main_upper_reset_reserved_total',upper_mismatch,'STOP_MAIN_UPPER_EXACT_RETAINED_JOIN')
def bare_Main_no_parent():
 f=fixture();f.g.authenticated_scope=lambda *a:(_ for _ in ()).throw(ValueError('SYNTHETIC_NATIVE_SIGNATURE_REQUIRED'));return m.native_stopped_prior(f.root,f.scope,f.after,f.g)
check('bare_Main_JSON_is_not_native_parent_authority',bare_Main_no_parent,'SYNTHETIC_NATIVE_SIGNATURE_REQUIRED')
def Native_prior():
 f=fixture();r=m.native_stopped_prior(f.root,f.scope,f.after,f.g);return need(r['kind']==m.STOP_ACTION and r['actual_worker_seconds'] is None and r['settlement_continues'] and not r['not_economic_acceptance'] is False)
check('typed_parent_join_retains_unknown_not_economic_success',Native_prior)
# The fixed transition path itself never queries latest_tasks/SQLite/outbox.
t=ast.parse(P.read_bytes());fns={x.name:x for x in t.body if isinstance(x,ast.FunctionDef)}
transition_code='\n'.join(ast.unparse(fns[n]) for n in ('transition_contract','validate_original_supply_transition','native_stop_transition_review','native_stopped_prior'))
check('no_global_outbox_task_sql_or_finite_issue_register',lambda:need(all(word not in transition_code for word in ('sqlite3','json_tree','latest_tasks','canonical_bound_absence','prepare_unemitted','activate_next('))))
# A real local receipt write is exercised; authority/controller/locks remain fixtures.
def retained(cost):
 f=fixture();controller_path=f.root/'04_reports/controller.py';controller_path.write_text('# SYNTHETIC CONTROLLER\n')
 controller=types.SimpleNamespace(__file__=str(controller_path),canonical_program_rows=lambda *a:([],{}),observed_program_evidence=lambda *a:({'SYNTHETIC_OLD_TRIAL':{'development_interpretation':{'kind':'SYNTHETIC_RECOMPUTED_COST'}}} if cost else {}))
 f.scope['source_pins']={'research_program_controller.py':sha(controller_path.read_bytes())}
 oldlock=m.original_writer_locks;m.original_writer_locks=lambda *a:nullcontext()
 def frozen(path,raw):
  path.parent.mkdir(parents=True,exist_ok=True)
  if path.exists():assert path.read_bytes()==raw
  else:
   with path.open('xb') as out:out.write(raw)
 module=types.SimpleNamespace(frozen=frozen);saved=sys.modules.get('research_development_supply');sys.modules['research_development_supply']=module
 before=f.read(f.value['old_registry'])
 try:
  r=m.consume_retained_original_supply(f.root,f.scope,f.g,controller)
  again=m.consume_retained_original_supply(f.root,f.scope,f.g,controller)
 finally:
  m.original_writer_locks=oldlock
  if saved is None:sys.modules.pop('research_development_supply',None)
  else:sys.modules['research_development_supply']=saved
 return need(r==again and r['new_old_calculation'] is False and before==f.read(f.value['old_registry']) and (r['status']=='RETAINED_ORIGINAL_COST_CONSUMED' if cost else r['status']=='RETAINED_FINITE_UNKNOWN_SETTLEMENT_PENDING'))
check('retained_unknown_consumer_kept_pending_no_compute',lambda:retained(False))
check('late_original_cost_consumed_idempotent_without_old_reservation_rewrite',lambda:retained(True))
def native_positive():
 f=fixture();r=call(f,native_review=True)
 return need(r['oldplan']['total_reserved_executions']==4 and f.fullcalls==[])
check('Native12_pure_signed_history_no_business_verifier_calls',native_positive)
def runtime_full():
 f=fixture();call(f);return need(f.fullcalls==['SIGNED_GRANT_FULL','VERIFY_POLICY_FULL'])
check('RUN_retains_both_complete_original_verifiers',runtime_full)
def bad_cut():
 f=fixture();x=dict(f.accounting,signature='0'*64);f.value['old_accounting_cut']=f.write(f.base/'published-unmaterialized-recovery-cut.json',x);f.transition=f.write('04_reports/transition.json',f.value);return call(f,native_review=True)
check('fake_accounting_cut_HMAC_refuses',bad_cut,'STOP_HMAC_ACCOUNTING_CUT_EXACT_POLICY_SCOPE')
def bad_spent():
 f=fixture();f.write(f.spent,{'grant':f.value['old_grant'],'intent_sha256':'0'*64});return call(f,native_review=True)
check('missing_or_changed_original_spent_marker_refuses',bad_spent,'STOP_ORIGINAL_RESERVATION_SPENT_MARKER_RETAINED')
def bad_grant():
 f=fixture();x=json.loads(f.read(f.value['old_grant']));x['signature']='0'*64;f.value['old_grant']=f.write(f.base/'issued-grant.json',x);f.transition=f.write('04_reports/transition.json',f.value);return call(f,native_review=True)
check('Native_original_grant_HMAC_refuses',bad_grant,'STOP_NATIVE_ORIGINAL_GRANT_HMAC')
report={'schema':'local_typed_stop_old_supply_transition_controls_v1','source_bytes':P.stat().st_size,'source_sha256':sha(P.read_bytes()),'checks':checks,'passed':sum(v['pass'] for v in checks),'failed':sum(not v['pass'] for v in checks),'limits':['Original grant verifier, Native parent authentication, controller cost return and locks are explicit synthetic fixtures.','Real local file hashes, original-style HMAC, immutable receipt readback and input no-mutation comparison were executed.','No Root, canonical database, actual Native signing, SDK adoption or cost production is claimed.']}
p=D/'LOCAL_DAILY_STOP_TRANSITION_CONTROLS_R11_R8.json'
with p.open('x') as out:json.dump(report,out,sort_keys=True,indent=2);out.write('\n')
print(json.dumps({'passed':report['passed'],'failed':report['failed'],'sha256':sha(p.read_bytes())}))
if report['failed']:raise SystemExit(1)
