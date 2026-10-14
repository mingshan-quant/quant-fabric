"""Review frozen carrier in real61-source scratch fixture; no native effects."""
import ast,copy,hashlib,json,runpy,sys
from pathlib import Path
sys.dont_write_bytecode=True
BASE=Path(__file__).absolute().parent.parent
C=BASE/'operational-source-carrier-r1';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='2693e5b9461e39e4ecb5f31f6726bb901e2445f34bf0a727c157e249e269f327'
m=json.loads(raw);rows=[]
for r in m['files']:
 b=(C/r['path']).read_bytes();blob=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
 assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and blob==r.get('git_blob_sha1',r.get('git_blob'));rows.append(dict(r,match=True))
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=rows),indent=2)+'\n')
e=runpy.run_path(str(C/'verification/run.py'));results=[];author=[]
def terminal_fixture_review(*args,**kwargs):
 result=json.loads(args[0]);assert result['status']=='PASS' and result['tests']==19;author.append(result)
 # This callback runs while the author's isolated temp package still exists.
 # It modifies only transient loaded fixture bindings, never source bytes.
 caller=sys._getframe(1).f_locals
 carrier=caller['carrier'];setup=caller['setup'];pin=caller['carrier_pin'];module=caller['m'];original=module.diagnose_source
 called=[]
 def fake_source_probe():
  called.append('UNQUALIFIED_WRAPPER_CALLED')
  return {'schema':'bounded_operational_source_probe_v1','status':'SOURCE_CHECKS_ONLY',
   'source_sha256':carrier.PINS[module.__name__],'D_initialization_effect_attempted':False}
 fake_source_probe.__wrapped__=original
 module.diagnose_source=fake_source_probe
 worker,task=setup();value=carrier.run(worker,task,pin)
 assert value['status']=='success' and called==['UNQUALIFIED_WRAPPER_CALLED'],value
 results.append(dict(name='ARBITRARY_WRAPPER_BYPASSES_FIXED_DIAGNOSE_SOURCE',status='REPRODUCED',
  original_source_files_unchanged=True,original_wrapped_fn_CodeType_preserved=True,
  actual_unqualified_wrapper_called=True,carrier_reports_success=True,original_probe_called=False,
  carrier_response=value,boundaries=['known186 exact Worker method fixture','real61 graph source package','in-memory function wrapper only'],
  native=False,Provider=False,adopt=False))
 module.diagnose_source=original
 # Unknown request fields and False are strict pre-call failures.
 for label,mutate in [('arbitrary_path',lambda t:t['params'].update(path='/secret')),
 ('arbitrary_function',lambda t:t['params'].update(function='run')),
 ('false_readonly',lambda t:t['params'].update(read_only=False)),
 ('null_nomodel',lambda t:t['params'].update(no_model_call=None))]:
  worker,task=setup();mutate(task);v=carrier.run(worker,task,pin)
  assert v['status']=='failed' and v['details']['predicate']=='SELECTOR'
  results.append(dict(name=label,status='EXPECTED_REFUSAL'))
 # Unsupported field values are never accepted as command/adopt selectors.
 worker,task=setup();task['params']['D_operational_source_diagnostic']='original_finite_positive_operational_bootstrap_v6'
 v=carrier.run(worker,task,pin);assert v['status']=='failed' and v['details']['predicate']=='SELECTOR';results.append(dict(name='adopt_selector_refused',status='EXPECTED_REFUSAL'))
 # audit denies ordinary thread-local write/subprocess/network and permits only fixed bounded sources.
 carrier._audit.state={'roots':(caller['package'],Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
 try:
  for event,ea in [('open',(str(caller['package']/'new.txt'),'w',0)),('subprocess.Popen',()),('socket.connect',()),('os.mkdir',())]:
   try:carrier.audit(event,ea)
   except carrier.Refused as err:assert err.code=='EFFECT_FORBIDDEN'
   else:raise AssertionError(event)
   results.append(dict(name='audit_'+event,status='EXPECTED_REFUSAL'))
 finally:carrier._audit.state=None
e['main'].__globals__['print']=terminal_fixture_review
e['main']()
(OUT/'AUTHOR_REPLAY.json').write_text(json.dumps(author[0],indent=2)+'\n')
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='fixed_source_carrier_independent_cases_r1',cases=results,author_tests=19,Windows=False,native=False,Provider=False,API=False,production=False,candidate_source_edits=False),indent=2)+'\n')
print(json.dumps(dict(counterexamples=1,independent_cases=len(results),author_cases=19)))
