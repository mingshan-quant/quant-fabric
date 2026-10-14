import ast,contextlib,copy,hashlib,io,json,runpy,sys,tempfile,types
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;C=B/'operational-source-carrier-r5';O=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='03adfde9b00ac794664c7adefd0c9f6a03ad4740a08e73a3c897541cd2f8495b';m=json.loads(raw);rows=[]
for row in m['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
assert len(rows)==23 and sum(r['bytes'] for r in rows)==142351
source=(C/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes();result=[];original_exit=tempfile.TemporaryDirectory.__exit__
def boundary(directory,*args):
 frame=sys._getframe(1)
 if 'carrier-source-only-' in directory.name and 'setup' in frame.f_locals:
  f=frame.f_locals;setup=f['setup'];carrier=f['carrier'];pin=f['pin'];module=f['module'];package=f['package']
  def passed(name,ok=True):assert ok,name;result.append({'name':name,'status':'PASS'})
  w,t,response=setup();events=[]
  class ExistingIO:
   def preserve_received_lease(self,payload):events.append(payload['phase']);return payload
  w._research_d_io=ExistingIO();w.claim_task()
  assert events==['CLAIMED'] and w._d_source_claim_v2[5]=='CUSTODY'
  result.append({'name':'warmIO_callback_runs_before_source_selector_cold_rejection','status':'COUNTEREXAMPLE','actual_claim_task_CodeType':True,'original_write_active_CodeType':True,'callback_phases':events,'sealed_proof_failure':'CUSTODY','actual_D_callback_effect':'UNPROVEN_NOT_EXECUTED','scratch_parent_write_only':True})
  for name,mutate,code in [('response_status',lambda r:r.update(status='pending'),'CLAIM_RECEIPT'),('risk_null',lambda r:r['task'].update(task_risk_class=None),'CLAIM_RISK'),('task_status_false',lambda r:r['task'].update(status=False),'CLAIM_STATUS_CONFLICT'),('fence_zero',lambda r:r['task'].update(lease_fencing_required=0),'CLAIM_FENCE_CONFLICT')]:
   w,t,r=setup();mutate(r);w.claim_task();v=w.execute_task(t);passed(name+'_refuses_before_probe',v['status']=='failed' and v['details']['source_probe'] is None)
  w,t,r=setup();original_post=w.client.post
  w.client.post=lambda path,body:{**r,'task':copy.deepcopy(t)}
  got=w.claim_task();passed('actual_return_object_retained_in_proof',got is not t and w._d_source_claim_v2[1] is got)
  v=w.execute_task(copy.deepcopy(got));passed('copied_task_cannot_consume_other_object_proof',v['details']['predicate']=='CLAIM_RECEIPT' and v['details']['source_probe'] is None)
  w,t,r=setup();w.claim_task();w.config['current_task']=t['task_id'];w._write_active_task_state(t,'RUNNING');proof=w._d_source_claim_v2
  # Tampering a memory tuple cannot become a new proof without the source seal.
  w._d_source_claim_v2=(object(),*proof[1:]);v=carrier.run(w,t,pin);passed('foreign_seal_refuses',v['details']['predicate']=='CLAIM_RECEIPT')
  # Reuse final author fixture's actual helper check for ordinary forged wrapper.
  config=sys.modules['qf_d_finite_positive_operational_config_v6'];fn=config.diagnose_source
  try:
   config.diagnose_source=contextlib.contextmanager(fn)
   try:carrier.qualify(config,carrier.PINS[config.__name__])
   except carrier.Refused:passed('ordinary_probe_real_context_wrapper_refused')
   else:raise AssertionError('ordinarywrappedaccepted')
  finally:config.diagnose_source=fn
 return original_exit(directory,*args)
tempfile.TemporaryDirectory.__exit__=boundary
try:
 with contextlib.redirect_stdout(io.StringIO()) as output:
  e=runpy.run_path(str(C/'verification/run.py'));e['main']()
finally:tempfile.TemporaryDirectory.__exit__=original_exit
author=json.loads(output.getvalue());assert author['tests']==39
(O/'AUTHOR_REPLAY.json').write_text(output.getvalue())
(O/'SOURCE_READBACK.json').write_text(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'rows':rows},indent=2)+'\n')
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps({'schema':'independent_source_claim_producer_r5','cases':result,'tests':len(result),'author_replay':39,'native':False,'real188_fullsource_or_original_response':False,'actualclaim_and_execute_CodeType_slices_fixture':True,'original_parent_atomic_writer_scratch_double':True,'source_edits':False,'production':False},indent=2)+'\n')
print(json.dumps({'tests':len(result),'counterexamples':sum(r['status']=='COUNTEREXAMPLE' for r in result),'author39_replay':True}))
