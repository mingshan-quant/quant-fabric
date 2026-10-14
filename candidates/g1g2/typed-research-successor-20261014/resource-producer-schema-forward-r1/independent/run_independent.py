import ast,contextlib,copy,hashlib,io,json,runpy,sys,threading,types
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;C=B/'resource-producer-schema-forward-r1';O=Path(__file__).absolute().parent;OLD=B/'typed-engine-migration-r2/resource-producer-r3-checkpoint-forward-r2/runtime/qf_typed_migration_r2/resources.py'
mraw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(mraw).hexdigest()=='650dd8a8016466f4121f019f5196ec723fcf7e4007cc3ee672cd81cf6e5bbbe5';manifest=json.loads(mraw);rows=[]
for row in manifest['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
new=(C/'runtime/qf_typed_migration_r2/resources.py').read_bytes();old=OLD.read_bytes();assert hashlib.sha256(old).hexdigest()=='b6da0d25b5bc39f401a820db68cc50ddfaa314c02698e542ec3fa7eb4cde5019';needle=b"return dict(schema='typed_original_resource_acquisition_r2',at=at,state=state,head=head,";assert old.count(needle)==1 and new==old.replace(needle,needle.replace(b'acquisition_r2',b'acquisition_r3'))
consumer=(C/'verification/decision_consumer_source.py.txt').read_bytes();assert consumer==(B/'typed-engine-migration-r2/runtime/qf_typed_migration_r2/decision.py').read_bytes()
with contextlib.redirect_stdout(io.StringIO()) as cap:e=runpy.run_path(str(C/'verification/resource_acquisition.py'))
author=json.loads(cap.getvalue());assert author['tests']==5; (O/'AUTHOR_REPLAY.json').write_text(cap.getvalue())
r=e['r'];worker=e['worker'];typedio=r.typed_io;saved_io=worker._research_d_io;canonical=e['canonical'];baselinejoin=canonical.join;baselineclock=r.time.monotonic;state=e['state'];CP=e['CP'];usage=e['usage'];usagecapture=usage.capture;cases=[]
def fresh():
 worker._research_d_io=saved_io;worker._research_d_state_lock=threading.RLock();saved_io._task=None;saved_io.checkpoint=CP();canonical.join=baselinejoin;usage.capture=usagecapture;r.time=types.SimpleNamespace(monotonic=baselineclock)
def passed(name,value,stage='COMPLETE'):
 assert value['schema']=='typed_original_resource_acquisition_r3' and value['stage']==stage and value['execution_eligible'] is False,name
 if stage!='COMPLETE':assert value['status']=='UNKNOWN' and value['old_charge_released'] is False and value['automatic_retry'] is False,name
 cases.append({'name':name,'status':'PASS'})
fn=next(n for n in ast.parse(consumer).body if isinstance(n,ast.FunctionDef) and n.name=='project');guard=fn.body[1];assert isinstance(guard,ast.Expr) and guard.value.args[1].value=='finite_actual_acquisition_required'
def consume_guard(value):exec(compile(ast.Module(body=[guard],type_ignores=[]),'<exact-decision-acquisition-guard>','exec'),{'need':r.need,'acquired':value})
fresh();v=r.acquire(worker);passed('actual_acquire_complete_matches_consumer',v);consume_guard(v)
oldfn=next(n for n in ast.parse(old).body if isinstance(n,ast.FunctionDef) and n.name=='acquire');env=dict(vars(r));exec(compile(ast.Module(body=[oldfn],type_ignores=[]),str(OLD),'exec'),env);before=env['acquire'](worker);assert before['stage']=='COMPLETE' and before['schema']=='typed_original_resource_acquisition_r2'
try:consume_guard(before)
except ValueError:cases.append({'name':'actual_old_complete_control_flow_is_consumer_rejected_CE','status':'PASS'})
else:raise AssertionError('oldschemaaccepted')
for name,val in [('absent',None),('nonlive',object())]:
 fresh();worker._research_d_io=val;v=r.acquire(worker);passed('IO_'+name+'_unknown_retained',v,'IO')
fresh()
class NoHead(CP):
 def load(self):return copy.deepcopy(state),None
saved_io.checkpoint=NoHead();passed('missing_CP_head_remains_CHECKPOINT_UNKNOWN',r.acquire(worker),'CHECKPOINT')
fresh()
def failedusage(*a):raise ValueError('SYNTHETIC_USAGE_UNKNOWN')
usage.capture=failedusage;passed('usage_unknown_remains_NATIVE_DAY_UNKNOWN',r.acquire(worker),'NATIVE_DAY')
fresh()
def drift(*a,**kw):saved_io._task={'synthetic_drift':True};return {'SYNTHETIC_CANONICAL':True}
canonical.join=drift;passed('terminal_task_drift_remains_CANONICAL_UNKNOWN',r.acquire(worker),'CANONICAL')
for name,start,end in [('over85',0,86),('rollback',100,99)]:
 fresh();ticks=iter([start,end]);r.time=types.SimpleNamespace(monotonic=lambda:next(ticks));passed('clock_'+name+'_unknown',r.acquire(worker),'CANONICAL')
fresh();value=r.acquire(worker);value['stage']='CANONICAL'
try:consume_guard(value)
except ValueError:cases.append({'name':'r3_label_cannot_make_nonCOMPLETE_consumer_eligible','status':'PASS'})
else:raise AssertionError('incompleteaccepted')
fresh()
(O/'SOURCE_READBACK.json').write_text(json.dumps({'manifest_sha256':hashlib.sha256(mraw).hexdigest(),'files':len(rows),'bytes':sum(x['bytes'] for x in rows),'rows':rows,'only_complete_return_literal_changed':True,'consumer_actual_source_equal':True},indent=2)+'\n')
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps({'schema':'resource_schema_literal_independent_r1','tests':len(cases),'cases':cases,'author_replay_tests':5,'acquire_actual_function':True,'native_API_source_CP_boundaries_declared_doubles':True,'native':False,'API':False,'production':False,'grant':False,'candidate_source_edits':False},indent=2)+'\n')
print(json.dumps({'status':'PASS','independent_tests':len(cases),'author_tests':5,'only_complete_literal_changed':True}))
