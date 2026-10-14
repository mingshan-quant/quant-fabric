"""Exact-source carrier tests in a scratch package, never actual187/native."""
import ast
import copy
from datetime import datetime,timezone,timedelta
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from types import ModuleType,SimpleNamespace,CodeType,FunctionType
import ctypes

HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE/'runtime'))
import build_source_carrier_delta as delta
def sha(raw):return hashlib.sha256(raw).hexdigest()
cases=[]
def passed(name):cases.append(name)
def main():
 original=(BASE/'frozen/base230/actual186-maintenance/local_worker_client.py').read_bytes()
 new=delta.assemble(original,sha(original))
 assert new.count(delta.MODULE.encode())==1
 assert delta.assemble.__module__=='build_source_carrier_delta'
 oldtree=ast.parse(original);newtree=ast.parse(new)
 oldclass=next(n for n in oldtree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
 newclass=next(n for n in newtree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker')
 oldmethods={n.name:ast.dump(n,include_attributes=False) for n in oldclass.body if isinstance(n,ast.FunctionDef)}
 newmethods={n.name:ast.dump(n,include_attributes=False) for n in newclass.body if isinstance(n,ast.FunctionDef)}
 assert all(newmethods[n]==v for n,v in oldmethods.items() if n!='execute_task')
 passed('exact_known_original_Worker_only_fixed_selector_inserted_other_methods_preserved')
 for label,raw,pin in [('replay',new,sha(new)),('preimage',original,'0'*64),('wrong_anchor',original.replace(b'normalized_type = str(task_type)',b'normalized_type = repr(task_type)'),None)]:
  try:delta.assemble(raw,pin or sha(raw))
  except ValueError:passed('assembly_reject_'+label)
  else:raise AssertionError(label)
 with tempfile.TemporaryDirectory(prefix='source-carrier-') as tmp:
  package=Path(tmp).resolve()
  deps=json.loads((BASE/'operational-diagnostic-r1/metadata/SOURCE_DEPENDENCIES.json').read_bytes())
  for row in deps['members']:
   raw=(BASE/'frozen/runtime277'/row['source']).read_bytes();assert sha(raw)==row['sha256']
   target=package/row['target'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
  for name in ('qf_d_finite_positive_operational_config_v6.py','qf_d_operational_diagnostic_v1.py'):
   shutil.copyfile(BASE/'operational-diagnostic-r1/runtime'/name,package/name)
  shutil.copyfile(HERE/'runtime/qf_d_operational_source_carrier_v1.py',package/'qf_d_operational_source_carrier_v1.py')
  (package/'fixture_worker.py').write_bytes(new)
  module=ModuleType('fixture_worker');module.__file__=str(package/'fixture_worker.py');sys.modules[module.__name__]=module
  module.VERSION=next(n.value.value for n in newtree.body if isinstance(n,ast.Assign)
   and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))
  chosen={'__init__','execute_task','_claim_context_for_task','_write_active_task_state'}
  full=compile(new,module.__file__,'exec',dont_inherit=True)
  cc=next(c for c in full.co_consts if type(c) is CodeType and c.co_name=='LocalWorker')
  module.LocalWorker=type('LocalWorker',(),{'__module__':module.__name__})
  for name in chosen:
   code=next(c for c in cc.co_consts if type(c) is CodeType and c.co_name==name)
   setattr(module.LocalWorker,name,FunctionType(code,vars(module),name))
  sys.path.insert(0,str(package))
  carrier=importlib.import_module('qf_d_operational_source_carrier_v1')
  carrier_pin=sha((package/'qf_d_operational_source_carrier_v1.py').read_bytes())
  denied=[];opens=[];terminal_mutation={'fn':None,'reads':0}
  def no_native(event,args):
   if (event=='open' and not isinstance(args[0],int) and Path(args[0]).name=='active.json'
       and not (isinstance(args[2],int) and args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))):
    terminal_mutation['reads']+=1
    if terminal_mutation['fn'] is not None and terminal_mutation['reads']==2:
     fn=terminal_mutation['fn'];terminal_mutation['fn']=None;fn()
   if event=='open' and getattr(carrier._audit,'state',None) is not None and not carrier._audit.state.get('checking'):
    p=Path(args[0]) if not isinstance(args[0],int) else None
    if p is not None:opens.append({'basename':p.name,'within_package':p.absolute().is_relative_to(package),'within_python':p.absolute().is_relative_to(Path(sys.base_prefix).resolve()),'exists':p.exists()})
   if event in ('subprocess.Popen','socket.connect','os.system','ctypes.dlopen'):
    denied.append(event);raise RuntimeError('test_external_or_native_effect_denied')
  sys.addaudithook(no_native)
  # Execute the new early guard through the whole original execute_task CodeType.
  # A non-None IO must return before config/RUNNING/logger or any parent callback.
  for value in (object(),False,0):
   w=object.__new__(module.LocalWorker);w._research_d_io=value;w.config={}
   r=w.execute_task({'task_id':'synthetic-early-guard','task_type':'system_observability',
    'params':{'D_operational_source_diagnostic':'probe'}})
   assert r['summary']=='D_source_carrier_unadopted_parent_required' and w.config=={}
   passed('original_execute_task_rejects_nonNone_IO_before_parent_'+type(value).__name__)
  def setup():
   worker=object.__new__(module.LocalWorker)
   worker.node_id='local-01';worker._runtime_instance_id='synthetic-generation';worker._runtime_source_hash=sha(new)
   worker._instance_lock_handle=SimpleNamespace(closed=False);worker._research_d_state_lock=threading.RLock()
   task={'task_id':'synthetic-source-only','task_type':'system_observability','target_node':'local-01',
    'claimed_by':'local-01','status':'claimed','task_risk_class':'OBSERVABILITY_READ_ONLY','lease_fencing_required':True,
    'claim_id':'synthetic-claim','lease_token':'SYNTHETIC_NEVER_REAL','worker_generation':worker._runtime_instance_id,
    'lease_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat(),
    'require_worker_version':module.VERSION,'params':{'D_operational_source_diagnostic':carrier.SELECTOR,
     'D_source_diagnostic_schema':carrier.SCHEMA,'worker_source_sha256':worker._runtime_source_hash,
     'read_only':True,'no_model_call':True,'deploy_forbidden':True,'live_forbidden':True}}
   worker.config={'current_task':task['task_id']}
   worker._current_claim_context={k:task[k] for k in ('task_id','claim_id','lease_token','worker_generation')}
   worker._active_task_state_path=package/'active.json'
   worker._active_task_state_path.write_text(json.dumps({'node_id':worker.node_id,'runtime_instance_id':worker._runtime_instance_id,
    'phase':'RUNNING','task_id':task['task_id'],'task':task}))
   return worker,task
  worker,task=setup();before={p:p.read_bytes() for p in package.rglob('*') if p.is_file()}
  result=carrier.run(worker,task,carrier_pin)
  assert result['status']=='success',(result,opens[-5:])
  assert result['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY'
  assert before=={p:p.read_bytes() for p in package.rglob('*') if p.is_file()}
  passed('real61_dependency_d42_probe_via_original_bound_custody_methods_no_effect')
  again=carrier.run(worker,task,carrier_pin);assert again['details']['predicate']=='REPLAY';passed('same_claim_consumed_even_source_only_no_repeat')
  worker_none,task_none=setup();worker_none._research_d_io=None
  assert carrier.run(worker_none,task_none,carrier_pin)['status']=='success'
  passed('cold_absent_and_explicit_None_IO_same_source_only_semantics')
  mutations=[('arbitrary_command',lambda w,t:t['params'].update(command='secret')),
   ('wrong_selector',lambda w,t:t['params'].update(D_operational_source_diagnostic='adopt')),
   ('research_type',lambda w,t:t.update(task_type='freqtrade_min_backtest')),
   ('node',lambda w,t:t.update(target_node='other')),
   ('context',lambda w,t:w._current_claim_context.update(claim_id='other')),
   ('expired',lambda w,t:t.update(lease_expires_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat())),
   ('fence',lambda w,t:t.update(lease_fencing_required=False)),
   ('source_pin',lambda w,t:t['params'].update(worker_source_sha256='0'*64)),
   ('active_state',lambda w,t:w._active_task_state_path.write_text('{}')),
   ('bound_shadow',lambda w,t:setattr(w,'_claim_context_for_task',lambda *a:{})),
   ('instance_lock',lambda w,t:setattr(w._instance_lock_handle,'closed',True))]
  for label,mutate in mutations:
   worker,task=setup();mutate(worker,task);r=carrier.run(worker,task,carrier_pin)
   assert r['status']=='failed' and not r['details']['admission_issued'] and 'secret' not in json.dumps(r),label
   passed('refused_'+label)
  worker,task=setup();m=sys.modules['qf_d_finite_positive_operational_config_v6'];original_probe=m.diagnose_source
  m.diagnose_source=lambda:{'status':'fake'}
  r=carrier.run(worker,task,carrier_pin);assert r['details']['predicate']=='LOADED_SOURCE';passed('fixed_method_replaced_refused_before_call')
  m.diagnose_source=original_probe
  worker,task=setup()
  def forged_wrapper():return {'schema':'bounded_operational_source_probe_v1','status':'SOURCE_CHECKS_ONLY',
   'source_sha256':carrier.PINS[m.__name__],'D_initialization_effect_attempted':False}
  forged_wrapper.__wrapped__=original_probe;m.diagnose_source=forged_wrapper
  r=carrier.run(worker,task,carrier_pin);assert r['details']['predicate']=='LOADED_SOURCE';passed('ordinary_probe_forged_wrapped_pointer_refused_before_call')
  m.diagnose_source=original_probe
  worker,task=setup();file=package/'qf_d_positive_control_config_actual186_v2.py';raw=file.read_bytes();file.write_bytes(raw+b'\n')
  r=carrier.run(worker,task,carrier_pin);assert r['details']['predicate']=='SOURCE_FILE';passed('original_config_file_pin_changed_refused')
  file.write_bytes(raw)
  for label,mutate in [('terminal_state',lambda w,t:w._active_task_state_path.write_text('{}')),
    ('terminal_generation',lambda w,t:setattr(w,'_runtime_instance_id','changed')),
    ('terminal_lease',lambda w,t:t.update(lease_expires_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat())),
    ('terminal_adoption',lambda w,t:setattr(w,'_research_d_io',object()))]:
   worker,task=setup();terminal_mutation['reads']=0;terminal_mutation['fn']=lambda w=worker,t=task,fn=mutate:fn(w,t)
   r=carrier.run(worker,task,carrier_pin)
   assert r['status']=='failed' and r['details']['stage']=='TERMINAL' and r['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY',r
   passed('refused_'+label+'_after_real_source_probe')
  worker,task=setup();positive=m.positive;old_methods=positive.methods
  positive.methods=SimpleNamespace(code_member=lambda *a:None)
  r=carrier.run(worker,task,carrier_pin)
  assert r['status']=='failed' and r['details']['source_probe']['details']['stage']=='SOURCE_IDENTITY',r
  assert r['details']['source_probe']['details']['predicate']=='actual_original_C_config_body_required'
  assert r['details']['source_probe']['details']['first_failure_preserved'] is True
  positive.methods=old_methods;passed('fixed_d42_inner_first_source_predicate_preserved_without_adopt')
  worker,task=setup();original_mono=carrier.time.monotonic;counter={'calls':0}
  def terminal_late():
   counter['calls']+=1
   return 0.0 if counter['calls']<=2 else 11.0
  carrier.time.monotonic=terminal_late
  r=carrier.run(worker,task,carrier_pin)
  carrier.time.monotonic=original_mono
  assert r['status']=='failed' and r['details']['predicate']=='DEADLINE',r
  passed('late_terminal_read_cannot_escape_complete_call_deadline')
  assert not denied,denied
  result={'schema':'operational_source_fixed_carrier_author_results_v1','status':'PASS','cases':cases,'tests':len(cases),
   'known_Worker_fixture_source_sha256':sha(original),'carrier_sha256':carrier_pin,
   'actual187_full_source_received':False,'fixture':'Exact known original186 method CodeTypes + inert state/lock, real61 source graph; not Windows constructor/claim',
   'actual_d42_source_probe':True,'Windows':False,'native_pages':False,'adopt':False,'API':False,
   'Provider':False,'production':False,'old_7754_changed':False}
  print(json.dumps(result,sort_keys=True,indent=2))
if __name__=='__main__':main()
