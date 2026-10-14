"""Exact actual188 claim slices + known full dispatch source, offline only.

Actual callback/context values are unknown; this validates the forward original
producer protocol against synthetic source-backed responses, not Windows7801.
"""
import ast,copy,ctypes,hashlib,importlib,json,os,shutil,sys,tempfile,textwrap,threading
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import ModuleType,CodeType,FunctionType,SimpleNamespace
HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent;INPUT=BASE/'inputs/actual188-7801-eb372d8'
sys.dont_write_bytecode=False;sys.path.insert(0,str(HERE/'runtime'))
import build_source_carrier_delta as delta
cases=[]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def ok(name):cases.append(name)
def main():
 raw=(INPUT/'CLOUD_INPUTS_7801.txt').read_bytes();assert len(raw)==41465 and sha(raw)=='be1926d6c26166876b0d2db6361a29c993ac0d2dd4b8c50d14ef9f86591b212a'
 old=(BASE/'frozen/base230/actual186-maintenance/local_worker_client.py').read_bytes()
 ot=ast.parse(old);oc=next(n for n in ot.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
 # Real fragments, not guessed statuses or canonical fields.
 for name in ['claim_task','_claim_context_for_task','_write_active_task_state']:
  fragment=(INPUT/f'source/LocalWorker.{name}.py.fragment').read_text()
  actual=ast.parse('class LocalWorker:\n'+fragment).body[0].body[0]
  known=next(n for n in oc.body if isinstance(n,ast.FunctionDef) and n.name==name)
  assert ast.dump(actual,include_attributes=False)==ast.dump(known,include_attributes=False)
 ok('actual188_three_whole_method_AST_matches_known_full_dispatch_fixture')
 # Use actual188 atomic preserving callback body (different from known186).
 atomic=next(n for n in oc.body if isinstance(n,ast.FunctionDef) and n.name=='_research_d_atomic_active_state')
 lines=old.splitlines(keepends=True)
 old=b''.join(lines[:atomic.lineno-1])+(INPUT/'source/LocalWorker._research_d_atomic_active_state.py.fragment').read_bytes()+b''.join(lines[atomic.end_lineno:])
 olddelta=ModuleType('old_delta');olddelta.__file__=str(BASE/'operational-source-carrier-r4/runtime/build_source_carrier_delta.py')
 exec(compile(Path(olddelta.__file__).read_bytes(),olddelta.__file__,'exec'),vars(olddelta))
 r4composed=olddelta.assemble(old,sha(old))
 r6delta=ModuleType('r6_delta');r6delta.__file__=str(BASE/'operational-source-carrier-r6/runtime/build_source_carrier_delta.py')
 exec(compile(Path(r6delta.__file__).read_bytes(),r6delta.__file__,'exec'),vars(r6delta))
 oldcomposed=r6delta.splice(r4composed);new=delta.splice(oldcomposed)
 assert oldcomposed.count(delta.OLD_CARRIER.encode())==3
 nt=ast.parse(new);nc=next(n for n in nt.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
 before=next(n for n in ast.parse(oldcomposed).body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
 bd={n.name:ast.dump(n,include_attributes=False) for n in before.body if isinstance(n,ast.FunctionDef)}
 nd={n.name:ast.dump(n,include_attributes=False) for n in nc.body if isinstance(n,ast.FunctionDef)}
 assert [k for k in bd if bd[k]!=nd[k]]==['claim_task','execute_task']
 ok('only_original_claim_and_existing_fixed_dispatch_two_methods_change')
 try:delta.assemble(oldcomposed,sha(oldcomposed))
 except ValueError as e:assert str(e)=='source_carrier:ACTUAL189_PREIMAGE_REQUIRED'
 else:raise AssertionError('fixture used as actual188')
 ok('production_builder_rejects_known186_fixture_preimage')
 try:delta.splice(new)
 except ValueError:pass
 else:raise AssertionError('rebase replay')
 ok('already_rebased_source_refused')
 caller=delta.caller(new,sha(new),'qf-r10r2-D-source-diagnostic-synthetic-001')
 assert len(caller['params'])==7 and caller['params']['worker_source_sha256']==sha(new)
 ok('pure_seven_param_caller_uses_exact_composed_source_not_future_identity')
 for value in ['0'*64]:
  try:delta.caller(new,value,'qf-r10r2-D-source-diagnostic-synthetic-001')
  except ValueError:pass
  else:raise AssertionError('wrong caller hash')
 ok('caller_wrong_source_identity_refused')
 with tempfile.TemporaryDirectory(prefix='carrier-source-only-') as tmp:
  package=Path(tmp).resolve()
  dependencies=json.loads((BASE/'operational-diagnostic-r1/metadata/SOURCE_DEPENDENCIES.json').read_bytes())
  for row in dependencies['members']:
   data=(BASE/'frozen/runtime277'/row['source']).read_bytes();assert sha(data)==row['sha256']
   p=package/row['target'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  for name in ['qf_d_finite_positive_operational_config_v6.py','qf_d_operational_diagnostic_v1.py']:
   shutil.copyfile(HERE/'runtime'/name,package/name)
  shutil.copyfile(HERE/'runtime/qf_d_operational_source_carrier_v1.py',package/'qf_d_operational_source_carrier_v1.py')
  p=package/'fixture_worker.py';p.write_bytes(new)
  module=ModuleType('fixture_worker');module.__file__=str(p);sys.modules[module.__name__]=module
  module.VERSION=next(n.value.value for n in nt.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))
  module.Path=Path;module.json=json;module.threading=threading;module.now_iso=lambda:datetime.now(timezone.utc).isoformat()
  module.atomic_write_json=lambda path,value:Path(path).write_text(json.dumps(value)) # scratch-only original IO seam
  module.retry_request=lambda fn,*args,**kwargs:fn() # one synthetic reply, no transport/retry
  code=compile(new,str(p),'exec',dont_inherit=True);cc=next(c for c in code.co_consts if type(c) is CodeType and c.co_name=='LocalWorker')
  module.LocalWorker=type('LocalWorker',(),{'__module__':module.__name__})
  chosen=['__init__','claim_task','execute_task','_claim_context_for_task','_write_active_task_state','_research_d_atomic_active_state']
  for name in chosen:setattr(module.LocalWorker,name,FunctionType(next(c for c in cc.co_consts if type(c) is CodeType and c.co_name==name),vars(module),name))
  sys.path.insert(0,str(package));carrier=importlib.import_module('qf_d_operational_source_carrier_v1');pin=sha((package/'qf_d_operational_source_carrier_v1.py').read_bytes())
  carrier.contextmanager_dependencies()
  denied=[];terminal={'reads':0,'fn':None}
  def audit(event,args):
   if event=='open' and not isinstance(args[0],int) and Path(args[0]).name=='active.json' and not(isinstance(args[2],int) and args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)):
    terminal['reads']+=1
    if terminal['reads']==2 and terminal['fn'] is not None:
     fn=terminal['fn'];terminal['fn']=None;fn()
   if event.startswith(('socket.','subprocess.','sqlite3.')) or event in ('ctypes.dlopen','os.system'):
    denied.append(event);raise AssertionError('no external/native effect')
  sys.addaudithook(audit)
  def setup(extra=None):
   w=object.__new__(module.LocalWorker);w.node_id='local-01';w._runtime_instance_id='synthetic-generation';w._runtime_source_hash=sha(new)
   w._research_d_state_lock=threading.RLock();w._instance_lock_handle=SimpleNamespace(closed=False);w._active_task_state_path=package/'active.json'
   w.config={};w._current_claim_context={};w._fixture_warnings=[];w.logger=SimpleNamespace(info=lambda *a:None,warning=lambda *a:w._fixture_warnings.append(a))
   w.load_valve=SimpleNamespace(current_mode=SimpleNamespace(value='ISOLATED'))
   w._write_runtime_identity=lambda *a:None;w._record_hub_http_success=lambda *a:None;w._record_hub_http_failure=lambda *a:None
   task={'task_id':'synthetic-probe','task_type':'system_observability','task_risk_class':'OBSERVABILITY_READ_ONLY','target_node':w.node_id,'require_worker_version':module.VERSION,
    'params':{'D_operational_source_diagnostic':carrier.SELECTOR,'D_source_diagnostic_schema':carrier.SCHEMA,'worker_source_sha256':w._runtime_source_hash,'read_only':True,'no_model_call':True,'deploy_forbidden':True,'live_forbidden':True}}
   task.update(extra or {})
   response={'status':'claimed','task':task,'claim_id':'synthetic-claim','lease_token':'SYNTHETIC_ONLY_NEVER_REAL','worker_generation':w._runtime_instance_id,
    'lease_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat()}
   w.client=SimpleNamespace(post=lambda path,body:response)
   if w._active_task_state_path.exists():w._active_task_state_path.unlink()
   return w,task,response
  w,t,response=setup();assert not {'status','claimed_by','lease_fencing_required'}&set(t)
  got=w.claim_task();assert got is t and w._d_source_claim_v2[5] is None,(got is t,getattr(w,'_d_source_claim_v2',('MISSING',))[-1],w._fixture_warnings)
  before={p:p.read_bytes() for p in package.rglob('*') if p.is_file() and p.name!='active.json'}
  result=w.execute_task(got);assert result['status']=='success',result
  assert result['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY'
  assert not {'status','claimed_by','lease_fencing_required'}&set(t)
  assert before=={p:p.read_bytes() for p in package.rglob('*') if p.is_file() and p.name!='active.json'}
  ok('actual_claim_task_whole_CodeType_to_whole_execute_task_fixed_probe_no_ledger_field_fabrication')
  assert carrier.run(w,t,pin)['details']['predicate']=='REPLAY';ok('same_claim_source_probe_not_repeated')
  w,t,response=setup({'status':'running','claimed_by':'local-01','lease_fencing_required':True});assert w.claim_task() is t
  assert w.execute_task(t)['status']=='success';ok('present_matching_ledger_fields_remain_accepted')
  for label,value,code in [('status','pending','CLAIM_STATUS_CONFLICT'),('claimed_by','other','CLAIM_OWNER_CONFLICT'),('lease_fencing_required',False,'CLAIM_FENCE_CONFLICT')]:
   w,t,response=setup({label:value});assert w.claim_task() is t
   result=w.execute_task(t);assert result['details']['predicate']==code and result['details']['source_probe'] is None,result
   ok('present_conflicting_'+label+'_refused_before_probe')
  for label,value,code in [('status',None,'CLAIM_STATUS_CONFLICT'),('claimed_by',None,'CLAIM_OWNER_CONFLICT'),('lease_fencing_required',None,'CLAIM_FENCE_CONFLICT')]:
   w,t,response=setup({label:value});w.claim_task();result=w.execute_task(t);assert result['details']['predicate']==code,result
   ok('present_null_'+label+'_not_absent')
  mutations=[('context',lambda w,t,r:w._current_claim_context.update(claim_id='other'),'CLAIM_CONTEXT'),
   ('generation',lambda w,t,r:setattr(w,'_runtime_instance_id','other'),'CLAIM_GENERATION'),
   ('body',lambda w,t,r:t.update(created_at='changed'),'CLAIM_RECEIPT_BODY'),
   ('target',lambda w,t,r:t.update(target_node='other'),'CLAIM_TARGET'),
   ('risk',lambda w,t,r:t.update(task_risk_class='other'),'CLAIM_RISK'),
   ('expiry',lambda w,t,r:t.update(lease_expires_at='invalid'),'CLAIM_EXPIRY'),
   ('lease',lambda w,t,r:t.update(lease_expires_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()),'LEASE'),
   ('token',lambda w,t,r:t.update(lease_token=''),'CLAIM_TOKEN'),
   ('receipt_missing',lambda w,t,r:delattr(w,'_d_source_claim_v2'),'CLAIM_RECEIPT')]
  for label,mutate,code in mutations:
   w,t,response=setup();w.claim_task();mutate(w,t,response);result=w.execute_task(t)
   assert result['details']['predicate']==code and result['details']['source_probe'] is None,result
   ok('refused_'+label+'_before_probe')
  w,t,response=setup();w.claim_task();carrier.capture_claim(w,t,response,pin)
  assert w._d_source_claim_v2[5]=='CLAIM_PRODUCER'
  assert w.execute_task(t)['details']['predicate']=='CLAIM_PRODUCER';ok('direct_forged_capture_without_original_claim_frame_refused')
  w,t,response=setup();response['lease_expires_at']='invalid';w.claim_task()
  assert w.execute_task(t)['details']['predicate']=='CLAIM_EXPIRY';ok('malformed_root_lease_diagnostic_no_claim_retry')
  w,t,response=setup();w.claim_task();w._research_d_io=False
  result=w.execute_task(t);assert result['summary']=='D_source_carrier_unadopted_parent_required';ok('nonNone_false_IO_parent_guard_retained')
  for label,mutate in [('adoption',lambda w,t:setattr(w,'_research_d_io',object())),
   ('context',lambda w,t:w._current_claim_context.update(claim_id='changed')),
   ('generation',lambda w,t:setattr(w,'_runtime_instance_id','changed')),
   ('instance_lock',lambda w,t:setattr(w._instance_lock_handle,'closed',True)),
   ('active_state',lambda w,t:w._active_task_state_path.write_text('{}')),
   ('task_body',lambda w,t:t.update(created_at='changed'))]:
   w,t,response=setup();w.claim_task();w.config['current_task']=t['task_id'];w._write_active_task_state(t,'RUNNING')
   terminal['reads']=0;terminal['fn']=lambda w=w,t=t,f=mutate:f(w,t)
   result=carrier.run(w,t,pin)
   assert result['status']=='failed' and result['details']['stage']=='TERMINAL' and result['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY',(label,result)
   ok('terminal_'+label+'_change_after_probe_refused')
  import contextlib,functools
  for cls,name in [(contextlib._GeneratorContextManager,'__enter__'),(contextlib._GeneratorContextManager,'__exit__'),(contextlib._GeneratorContextManagerBase,'__init__')]:
   original=getattr(cls,name);setattr(cls,name,lambda *a:None)
   try:
    try:carrier.contextmanager_dependencies()
    except carrier.Refused as e:assert e.code=='LOADED_SOURCE'
    else:raise AssertionError('mutable manager method accepted')
   finally:setattr(cls,name,original)
   ok('stdlib_manager_'+name+'_same_class_replacement_refused')
  contextlib.next=lambda *a:None
  try:
   try:carrier.contextmanager_dependencies()
   except carrier.Refused as e:assert e.code=='LOADED_SOURCE'
   else:raise AssertionError('context namespace next shadow accepted')
  finally:del contextlib.next
  ok('stdlib_manager_builtin_global_shadow_refused')
  contextlib._GeneratorContextManager.extra_dispatch=lambda *a:None
  try:
   try:carrier.contextmanager_dependencies()
   except carrier.Refused as e:assert e.code=='LOADED_SOURCE'
   else:raise AssertionError('context class extra member accepted')
  finally:del contextlib._GeneratorContextManager.extra_dispatch
  ok('stdlib_manager_extra_class_member_refused')
  original=functools.update_wrapper;functools.update_wrapper=lambda *a,**k:None
  try:
   try:carrier.contextmanager_dependencies()
   except carrier.Refused as e:assert e.code=='LOADED_SOURCE'
   else:raise AssertionError('wraps dependency accepted')
  finally:functools.update_wrapper=original
  ok('stdlib_wraps_actual_dependency_replacement_refused')
  assert 'SYNTHETIC_ONLY_NEVER_REAL' not in json.dumps(result)
  for value in (object(),False,0):
   w,t,response=setup();w._research_d_io=value
   touched=[]
   if type(value) is object:
    w._research_d_io=SimpleNamespace(preserve_received_lease=lambda payload:touched.append(payload) or payload)
   returned=w.claim_task();assert returned is t and not w._active_task_state_path.exists() and not touched
   assert set(w._current_claim_context)=={'task_id','claim_id','lease_token','worker_generation'}
   result=w.execute_task(t);assert result['summary']=='D_source_carrier_unadopted_parent_required' and w.config=={} and not touched
   assert result['details']['schema']==carrier.SCHEMA and result['details']['predicate']=='CUSTODY' and result['details']['source_probe'] is None
   ok('nonNone_'+type(value).__name__+'_before_original_CLAIMED_writer_then_original_held')
  w,t,response=setup();t['params']={};t['task_type']='system_observability'
  touched=[];w._research_d_io=SimpleNamespace(preserve_received_lease=lambda payload:touched.append(payload) or payload)
  assert w.claim_task() is t and len(touched)==1 and w._active_task_state_path.exists()
  assert not hasattr(w,'_d_source_claim_v2');ok('unrelated_claim_original_IO_callback_preserved')
  assert not denied
 print(json.dumps({'schema':'source_carrier_r7_cache_enabled_author_cases_v1','tests':len(cases),'cases':cases,'actual188_fragments_received':True,'actual188_whole_source_or_claim_context_received':False,'fixture':'Actual188 claim/state fragments + known full186 dispatch, synthetic response and scratch atomic writer/no transport','native':False,'adopt':False,'Provider':False,'production':False,'old7801_or7754_changed':False},indent=2))
if __name__=='__main__':main()
