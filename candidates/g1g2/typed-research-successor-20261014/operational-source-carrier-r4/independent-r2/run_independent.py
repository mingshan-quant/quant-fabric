"""Wrapper delta and added terminal boundaries only, fixed source fixture."""
import ast,contextlib,copy,hashlib,json,runpy,sys,types
from pathlib import Path
sys.dont_write_bytecode=True
BASE=Path(__file__).absolute().parent.parent
C=BASE/'operational-source-carrier-r2';OLD=BASE/'operational-source-carrier-r1';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='c802d5ef58d0465dd1ffc3c22d33edfff334dccf2c35c2c857353e2b3fd60238'
m=json.loads(raw);rows=[]
for r in m['files']:
 b=(C/r['path']).read_bytes();blob=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
 assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and blob==r.get('git_blob_sha1',r.get('git_blob'));rows.append(dict(r,match=True))
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=rows),indent=2)+'\n')
oldast=ast.parse((OLD/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes());newast=ast.parse((C/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes())
functions=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
a,b=functions(oldast),functions(newast);assert set(a)==set(b) and [k for k in a if a[k]!=b[k]]==['function','qualify']
e=runpy.run_path(str(C/'verification/run.py'));author=[];cases=[]
def ok(name):cases.append(dict(name=name,status='PASS'))
def terminal_fixture_review(*args,**kwargs):
 result=json.loads(args[0]);assert result['status']=='PASS' and result['tests']==24;author.append(result)
 frame=sys._getframe(1).f_locals;carrier=frame['carrier'];setup=frame['setup'];pin=frame['carrier_pin'];module=frame['m'];original=module.diagnose_source
 called=[]
 def forged():
  called.append('UNQUALIFIED_WRAPPER_CALLED')
  return {'schema':'bounded_operational_source_probe_v1','status':'SOURCE_CHECKS_ONLY','source_sha256':carrier.PINS[module.__name__],'D_initialization_effect_attempted':False}
 forged.__wrapped__=original;module.diagnose_source=forged
 worker,task=setup();v=carrier.run(worker,task,pin)
 assert v['status']=='failed' and v['details']['predicate']=='LOADED_SOURCE' and not called
 ok('R1_exact_wrapper_CE_rejected_before_actual_call');module.diagnose_source=original
 worker,task=setup();v=carrier.run(worker,task,pin);assert v['status']=='success';ok('restored_real_source_probe_succeeds')
 repeated=carrier.run(worker,task,pin);assert repeated['details']['predicate']=='REPLAY';ok('success_same_claim_no_second_probe')
 # Test declaration-aware contextmanager qualification in isolation, not execution.
 source='from contextlib import contextmanager\n@contextmanager\ndef held():\n    yield 1\n'
 test=types.ModuleType('independent_context_fixture');exec(compile(source,'<declared-context-fixture>','exec',dont_inherit=True),vars(test))
 code=next(c for c in compile(source,'<declared-context-fixture>','exec',dont_inherit=True).co_consts if isinstance(c,types.CodeType) and c.co_name=='held')
 carrier.function(test.held,code,test,['contextmanager']);ok('declared_contextmanager_exact_stdlib_helper_allowed_without_call')
 def refused(name,fn):
  try:fn()
  except carrier.Refused as err:assert err.code=='LOADED_SOURCE';ok(name)
  else:raise AssertionError(name)
 wrapped=test.held
 def fake_ctx(*a,**kw):return wrapped(*a,**kw)
 fake_ctx.__wrapped__=wrapped.__wrapped__
 refused('context_wrapper_forged_original_pointer_refused',lambda:carrier.function(fake_ctx,code,test,['contextmanager']))
 refused('ordinary_function_cannot_claim_context_decoration',lambda:carrier.function(wrapped,code,test,[]))
 ordinary=wrapped.__wrapped__;carrier.function(ordinary,code,test,[]);ok('ordinary_original_body_allowed')
 prior=wrapped.__wrapped__;wrapped.__wrapped__=lambda:None
 refused('context_wrapped_attribute_differs_from_cell_refused',lambda:carrier.function(wrapped,code,test,['contextmanager']));wrapped.__wrapped__=prior
 prior_defaults=wrapped.__defaults__;wrapped.__defaults__=(False,)
 refused('context_wrapper_defaults_refused',lambda:carrier.function(wrapped,code,test,['contextmanager']));wrapped.__defaults__=prior_defaults
 refused('original_context_body_not_decorated_as_helper',lambda:carrier.function(ordinary,code,test,['contextmanager']))
 # Earlier failure consumes same marker; no native invocation on replay.
 worker,task=setup();module.diagnose_source=forged
 first=carrier.run(worker,task,pin);module.diagnose_source=original
 second=carrier.run(worker,task,pin);assert first['details']['predicate']=='LOADED_SOURCE' and second['details']['predicate']=='REPLAY'
 ok('failed_source_qualification_still_consumes_same_claim_marker')
 # Terminal mutation arrives only after a real successful source probe via read audit.
 tm=frame['terminal_mutation']
 for label,mutate in [('state',lambda w,t:w._active_task_state_path.write_text('{}')),
 ('generation',lambda w,t:setattr(w,'_runtime_instance_id','changed')),
 ('lease',lambda w,t:t.update(lease_expires_at='2000-01-01T00:00:00+00:00'))]:
  worker,task=setup();tm['reads']=0;tm['fn']=lambda w=worker,t=task,f=mutate:f(w,t)
  v=carrier.run(worker,task,pin);assert v['status']=='failed' and v['details']['stage']=='TERMINAL' and v['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY';ok('terminal_'+label+'_drift_after_real_source_probe')
 positive=module.positive;prior=positive.methods;positive.methods=types.SimpleNamespace(code_member=lambda *a:None)
 worker,task=setup();v=carrier.run(worker,task,pin);d=v['details']['source_probe']['details']
 assert d['stage']=='SOURCE_IDENTITY' and d['predicate']=='actual_original_C_config_body_required' and d['first_failure_preserved'] is True and d['raw_error_exported'] is False;ok('inner_fixed_d42_first_failure_preserved_without_adopt')
 positive.methods=prior
 assert not called
e['main'].__globals__['print']=terminal_fixture_review;e['main']()
(OUT/'AUTHOR_REPLAY.json').write_text(json.dumps(author[0],indent=2)+'\n')
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='fixed_source_carrier_wrapper_forward_r2',cases=cases,count=len(cases),AST_changed_functions=['function','qualify'],R1_exact_CE_now_refused=True,source_edits=False,known186_CodeType_fixture_only=True,actual187_full_received=False,native=False,Windows=False,Provider=False,API=False,production=False),indent=2)+'\n')
print(json.dumps(dict(author_cases=24,independent_cases=len(cases),R1_CE='REFUSED')))
