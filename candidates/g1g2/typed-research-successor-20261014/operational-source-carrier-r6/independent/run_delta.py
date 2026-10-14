import ast,copy,hashlib,json,runpy,sys
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;B=O.parent;C=B/'operational-source-carrier-r6';P=B/'operational-source-carrier-r5'
sha=lambda b:hashlib.sha256(b).hexdigest()
raw=(C/'MANIFEST.json').read_bytes();assert sha(raw)=='a826a39d994ef305ea8da428d4e5843a798a1678bc4cae40e710f527d64338c0'
m=json.loads(raw);rows=[]
for r in m['files']:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and sha(b)==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1'];rows.append(dict(r,match=True))
assert len(rows)==25 and sum(r['bytes'] for r in rows)==158937
for name in ['qf_d_operational_source_carrier_v1.py','qf_d_operational_diagnostic_v1.py','qf_d_finite_positive_operational_config_v6.py']:
 assert (C/'runtime'/name).read_bytes()==(P/'runtime'/name).read_bytes()
cases=[]
def passed(name,**extra):cases.append(dict(name=name,status='PASS',**extra))
def check(f):
 setup=f['setup'];carrier=f['carrier'];pin=f['pin'];delta=env['delta'];new=f['new'];old=f['oldcomposed']
 # Public production assembly remains unavailable to this synthetic full-source fixture.
 try:delta.assemble(old,sha(old))
 except ValueError as e:assert str(e)=='source_carrier:ACTUAL188_PREIMAGE_REQUIRED'
 else:raise AssertionError('public fixture accepted')
 passed('public_assemble_rejects_fixture_preimage')
 before=ast.parse(old);after=ast.parse(new)
 def bodies(t):return {n.name:ast.dump(n,include_attributes=False) for n in next(c for c in t.body if isinstance(c,ast.ClassDef) and c.name=='LocalWorker').body if isinstance(n,ast.FunctionDef)}
 bd=bodies(before);ad=bodies(after);assert [k for k in bd if bd[k]!=ad[k]]==['claim_task','execute_task']
 passed('only_two_original_methods_change')
 cls=next(c for c in after.body if isinstance(c,ast.ClassDef) and c.name=='LocalWorker');claim=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='claim_task')
 guarded=[n for n in ast.walk(claim) if isinstance(n,ast.With) and ast.unparse(n.items[0].context_expr)=='self._research_d_state_lock' and n.body and isinstance(n.body[0],ast.If) and ast.unparse(n.body[0].test)=="getattr(self, '_research_d_io', None) is not None"]
 assert len(guarded)==1;block=guarded[0].body
 assert ast.unparse(block[0].body[0])=='return task' and ast.unparse(block[1])=="self._write_active_task_state(task, 'CLAIMED')" and ast.unparse(block[-1])=='return task'
 passed('cold_guard_and_claim_writer_under_same_original_RLock_before_capture')
 for label,value in [('absent','ABSENT'),('None',None)]:
  w,t,r=setup()
  if label=='None':w._research_d_io=value
  got=w.claim_task();assert got is t and w._d_source_claim_v2[5] is None
  assert w._active_task_state_path.exists() and set(w._current_claim_context)=={'task_id','claim_id','lease_token','worker_generation'}
  assert not {'status','claimed_by','lease_fencing_required'}&set(t)
  v=w.execute_task(got);assert v['status']=='success' and v['details']['source_probe']['status']=='SOURCE_CHECKS_ONLY'
  assert carrier.run(w,t,pin)['details']['predicate']=='REPLAY'
  assert not {'status','claimed_by','lease_fencing_required'}&set(t)
  passed('cold_'+label+'_whole_claim_to_execute_source_probe_and_sameclaim_replay_refusal')
 for label,value in [('object',object()),('False',False),('zero',0)]:
  w,t,r=setup();events=[];count=[];orig=w.client.post
  w.client.post=lambda p,b:count.append(p) or orig(p,b)
  class ExistingIO:
   def preserve_received_lease(self,payload):events.append(payload);return payload
  w._research_d_io=ExistingIO() if label=='object' else value
  got=w.claim_task();context=copy.deepcopy(w._current_claim_context);claimedbody=copy.deepcopy(t)
  assert got is t and len(count)==1 and not events and not w._active_task_state_path.exists() and not hasattr(w,'_d_source_claim_v2')
  assert set(context)=={'task_id','claim_id','lease_token','worker_generation'} and all(context[k]==t[k] for k in context)
  v=w.execute_task(got);d=v['details'];assert v['status']=='failed' and w.config=={} and t==claimedbody and w._current_claim_context==context and not events and not w._active_task_state_path.exists()
  assert d['schema']==carrier.SCHEMA and d['stage']==d['predicate']=='CUSTODY' and d['source_probe'] is None and d['first_failure_preserved'] is True
  assert d['D_initialization_effect_attempted'] is False and d['raw_error_exported'] is False and d['automatic_retry'] is False
  assert 'SYNTHETIC_ONLY_NEVER_REAL' not in json.dumps(v) and len(count)==1
  passed('nonNone_'+label+'_no_CLAIMED_callback_no_RUNNING_write_context_retained_finite_held')
  # Reverting IO cannot retroactively create a source-sealed receipt or rerun the claim.
  w._research_d_io=None;v=w.execute_task(got)
  assert v['status']=='failed' and v['details']['source_probe'] is None and v['details']['predicate']=='CLAIM_RECEIPT' and len(count)==1 and not events
  passed('restore_'+label+'_cold_does_not_reconstruct_proof_or_reclaim')
 w,t,r=setup();t['params']={};events=[]
 class GenericIO:
  def preserve_received_lease(self,payload):events.append(payload['phase']);return payload
 w._research_d_io=GenericIO();assert w.claim_task() is t and events==['CLAIMED'] and w._active_task_state_path.exists() and not hasattr(w,'_d_source_claim_v2')
 passed('generic_claim_original_existingIO_callback_preserved')
 for label,mutate in [('context',lambda w,t:w._current_claim_context.update(claim_id='different')),('body',lambda w,t:t.update(created_at='different')),('sourcepin',lambda w,t:t['params'].update(worker_source_sha256='0'*64))]:
  w,t,r=setup();w.claim_task();mutate(w,t);v=w.execute_task(t);assert v['status']=='failed' and v['details']['source_probe'] is None
  passed('cold_'+label+'_drift_rejects_before_probe')
 w,t,r=setup();w.claim_task();v=w.execute_task(copy.deepcopy(t));assert v['status']=='failed' and v['details']['source_probe'] is None and v['details']['predicate']=='CLAIM_RECEIPT'
 passed('copied_task_same_fields_cannot_consume_exact_object_receipt')
 w,t,r=setup();w.claim_task();del w._d_source_claim_v2;v=w.execute_task(t);assert v['status']=='failed' and v['details']['predicate']=='CLAIM_RECEIPT' and v['details']['source_probe'] is None
 passed('restart_missing_ephemeral_receipt_refuses_without_recovery_fabrication')
 assert not f['denied']
 # The pure caller's identity remains the exact generated fixture bytes, not the old worker or a future release.
 params=delta.caller(new,sha(new),'qf-r10r2-D-source-diagnostic-review-001')['params'];assert len(params)==7 and params['worker_source_sha256']==sha(new)
 passed('pure_caller_exact_new_source_seven_fields')

# Reuse only the source-backed fixture construction, stop before all 43 author cases.
path=C/'verification/run.py';env=runpy.run_path(str(path),run_name='review_fixture_definitions')
tree=ast.parse(path.read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
withnode=next(n for n in fn.body if isinstance(n,ast.With));idx=next(i for i,n in enumerate(withnode.body) if isinstance(n,ast.FunctionDef) and n.name=='setup')
withnode.body=withnode.body[:idx+1]+ast.parse('review_checks(locals())').body
fn.body=fn.body[:fn.body.index(withnode)+1]
env['review_checks']=check
exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),str(path),'exec'),env)
env['main']()
assert len(cases)==18
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=sha(raw),files=25,bytes=158937,rows=rows),indent=2)+'\n')
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='source_carrier_R6_independent_delta_v1',actual_utc=datetime.now(timezone.utc).isoformat(),tests=len(cases),cases=cases,author43_replayed=False,fixture_setup_only=True,prior_carrier_probe_stdlib_code_byte_exact=True,native=False,real188_whole_source_received=False,synthetic_response=True,scratch_atomic_writer=True,source_edits=False,production=False),indent=2)+'\n')
print(json.dumps(dict(tests=len(cases),status='PASS',author43_replayed=False)))
