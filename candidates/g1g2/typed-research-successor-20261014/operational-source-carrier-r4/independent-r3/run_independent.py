"""Five grouped parent/custody checks; reuse R2 graph review, no61 rerun."""
import ast,hashlib,importlib.util,json,sys,tempfile,types,threading
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.dont_write_bytecode=True
BASE=Path(__file__).absolute().parent.parent;C=BASE/'operational-source-carrier-r3';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='4e0ba688289547f01247a4122426d13151bf935ab10ae8537890e5b2af220d0f'
rows=json.loads(raw)['files'];checked=[]
for row in rows:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row.get('git_blob_sha1',row.get('git_blob'));checked.append(dict(row,match=True))
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
builder=load('independent_carrier_builder_r3',C/'runtime/build_source_carrier_delta.py')
carrier=load('independent_carrier_r3',C/'runtime/qf_d_operational_source_carrier_v1.py')
old=(BASE/'frozen/base230/actual186-maintenance/local_worker_client.py').read_bytes();new=builder.assemble(old,hashlib.sha256(old).hexdigest())
tree=ast.parse(new);cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker');exe=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='execute_task')
before=next(n for n in exe.body if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="self.config['current_task']")
parent_if=next(n for n in exe.body if isinstance(n,ast.If) and any(isinstance(c,ast.Return) for c in n.body))
assert parent_if.lineno<before.lineno
basefuncs={n.name:ast.dump(n,include_attributes=False) for n in next(n for n in ast.parse(old).body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker').body if isinstance(n,ast.FunctionDef)}
newfuncs={n.name:ast.dump(n,include_attributes=False) for n in cls.body if isinstance(n,ast.FunctionDef)}
assert all(newfuncs[n]==v for n,v in basefuncs.items() if n!='execute_task')
groups=[];active=[];mutation={'path':None,'worker':None,'armed':False}
def audit(event,args):
 if event in ('subprocess.Popen','socket.connect','os.system','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('independent_native_or_external_forbidden')
 if event=='open' and mutation['armed'] and not isinstance(args[0],int) and Path(args[0])==mutation['path']:
  mutation['armed']=False;mutation['worker']._research_d_io=object()
sys.addaudithook(audit)
class ParentReached(BaseException):pass
with tempfile.TemporaryDirectory(prefix='source-parent-delta-') as td:
 pkg=Path(td).absolute();path=pkg/'fixture_worker.py';path.write_bytes(new)
 m=types.ModuleType('independent_actual_worker_fixture');m.__file__=str(path);sys.modules[m.__name__]=m
 m.VERSION=next(n.value.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))
 full=compile(new,str(path),'exec',dont_inherit=True);code=next(v for v in full.co_consts if isinstance(v,types.CodeType) and v.co_name=='LocalWorker')
 m.LocalWorker=type('LocalWorker',(),{'__module__':m.__name__})
 for name in ('__init__','execute_task','_claim_context_for_task','_write_active_task_state'):
  setattr(m.LocalWorker,name,types.FunctionType(next(c for c in code.co_consts if isinstance(c,types.CodeType) and c.co_name==name),vars(m),name))
 def setup():
  w=object.__new__(m.LocalWorker);w.node_id='local-01';w._runtime_instance_id='SYNTHETIC';w._runtime_source_hash=hashlib.sha256(new).hexdigest();w._research_d_state_lock=threading.RLock();w._instance_lock_handle=types.SimpleNamespace(closed=False)
  t={'task_id':'readonly-source','task_type':'system_observability','target_node':'local-01','claimed_by':'local-01','status':'claimed','task_risk_class':'OBSERVABILITY_READ_ONLY','lease_fencing_required':True,'claim_id':'SYNTHETIC-CLAIM','lease_token':'SYNTHETIC-NOT-REAL','worker_generation':w._runtime_instance_id,'lease_expires_at':(datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat(),'require_worker_version':m.VERSION,'params':{'D_operational_source_diagnostic':carrier.SELECTOR}}
  w.config={'current_task':'prior-marker'};w._current_claim_context={k:t[k] for k in ('task_id','claim_id','lease_token','worker_generation')};w._active_task_state_path=pkg/'active.json'
  return w,t
 def spy(w):
  def reached(*a,**k):active.append('ORIGINAL_PARENT_POINT_REACHED');raise ParentReached()
  w._write_active_task_state=reached
 for label,value in [('object',object()),('False',False),('zero',0)]:
  w,t=setup();w._research_d_io=value;spy(w);prior=len(active);out=w.execute_task(t)
  assert out['status']=='failed' and out['summary']=='D_source_carrier_unadopted_parent_required' and w.config['current_task']=='prior-marker' and len(active)==prior
  groups.append(dict(name='pre_parent_nonNone_'+label,status='PASS',parent_writer_calls=0,current_task_unchanged=True))
 for label,has in [('absent',False),('None',True)]:
  w,t=setup()
  if has:w._research_d_io=None
  spy(w)
  try:w.execute_task(t)
  except ParentReached:assert w.config['current_task']==t['task_id']
  else:raise AssertionError(label)
 # An unrelated task still reaches original parent point even with IO False.
 w,t=setup();w._research_d_io=False;t['params']={};spy(w)
 try:w.execute_task(t)
 except ParentReached:pass
 else:raise AssertionError('unrelated_path_altered')
 groups.append(dict(name='absent_None_and_unrelated_parent_semantics_preserved',status='PASS',Native_called=False))
 w,t=setup();w.config['current_task']=t['task_id'];w._active_task_state_path.write_text(json.dumps({'phase':'RUNNING','node_id':w.node_id,'runtime_instance_id':w._runtime_instance_id,'task_id':t['task_id'],'task':t}))
 first=carrier.custody(w,t,w._runtime_source_hash,datetime.now(timezone.utc));assert len(first)==64
 failed_source=BASE/'operational-source-carrier-r3-initial-failed/runtime/qf_d_operational_source_carrier_v1.py'
 failed_raw=failed_source.read_bytes();failed_code=compile(failed_raw,str(failed_source),'exec',dont_inherit=True)
 old_custody=types.FunctionType(next(x for x in failed_code.co_consts if isinstance(x,types.CodeType) and x.co_name=='custody'),vars(carrier))
 mutation.update(path=w._active_task_state_path,worker=w,armed=True)
 old_result=old_custody(w,t,w._runtime_source_hash,datetime.now(timezone.utc))
 assert len(old_result)==64 and mutation['armed'] is False and w._research_d_io is not None
 w._research_d_io=None;mutation['armed']=True
 try:carrier.custody(w,t,w._runtime_source_hash,datetime.now(timezone.utc))
 except carrier.Refused as exc:assert exc.code=='CUSTODY' and mutation['armed'] is False
 else:raise AssertionError('terminal_active_read_adoption_race_not_refused')
 groups.append(dict(name='IO_adoption_during_terminal_active_read_refused',status='PASS',first_custody_passed=True,actual_active_read_used=True,initial_failed_custody_CE_reproduced=True,failed_source_sha256=hashlib.sha256(failed_raw).hexdigest()))
author=json.loads((C/'verification/AUTHOR_RESULTS.json').read_text());assert author['tests']==29
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=checked,author_record_cases=29,author_full61_not_rerun=True),indent=2)+'\n')
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='independent_source_carrier_parent_delta_r3',groups=groups,count=len(groups),original_other_Worker_method_AST_unchanged=True,parent_guard_before_current_task=True,actual61_reused_from_R2=True,native=False,Windows=False,API=False,Provider=False,production=False,source_candidate_edits=False),indent=2)+'\n')
print(json.dumps(dict(independent_groups=len(groups),manifest_sha256=hashlib.sha256(raw).hexdigest(),author29_record_hash_verified=True)))
