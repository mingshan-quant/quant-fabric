"""Independent pure marker/frame data review. Does not import Job parent."""
import ast, copy, hashlib, io, json, sys
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
sys.dont_write_bytecode=True
B=Path('/workspace/typed-research-successor-20261014')
C=B/'typed-ft9-job-consumer-r4';OUT=Path(__file__).parent
def sha(data):return hashlib.sha256(data).hexdigest()
def save(name,data):(OUT/name).write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
def integrity():
 raw=(C/'MANIFEST.json').read_bytes();assert sha(raw)=='82a182d41657b1c302e09aac217c6a3628e14e8a4c6ec194739b241b0724a070'
 m=json.loads(raw);assert len(m['files'])==18 and sum(x['bytes'] for x in m['files'])==129029
 for row in m['files']:
  data=(C/row['path']).read_bytes();assert len(data)==row['bytes'] and sha(data)==row['sha256']
  assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==row['gitblob']
 return m
manifest=integrity()
source=C/'verification/plain_contract.py';tree=ast.parse(source.read_bytes())
removed=[];body=[]
for n in tree.body:
 if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='write_text':removed.append(ast.unparse(n.value.func.value))
 else:body.append(n)
assert len(removed)==1;tree.body=body
env={'__file__':str(source),'__name__':'review_plain_author_replay'}
with redirect_stdout(io.StringIO()):exec(compile(tree,str(source),'exec'),env)
assert env['result']==json.loads((C/'AUTHOR_RESULTS.json').read_bytes())
save('AUTHOR_PURE_REPLAY.json',dict(status='PASS',tests=29,results=env['result'],instrumentation='Omitted only author frozen-output write_text; original pure data assertions and static AST checks retained',removed=removed))
m=env['m'];task=env['task'];identity=env['identity'];boundary=env['boundary'];state=env['state'];ctx=env['c'];window=env['w'];value=env['value'];raw=env['raw']
cases=[]
def reject(name,fn,code):
 try:fn()
 except ValueError as e:assert str(e)=='ft9_verifier_parent:'+code;cases.append(dict(case=name,predicate=code,status='REFUSED'))
 else:raise AssertionError(name)
def passcase(name):cases.append(dict(case=name,status='PASS'))
for kind in ('REFUSED','UNKNOWN','CANDIDATE_RETURNED'):
 occupied,marker=m.intent(state,boundary,task,identity);terminal=m.terminal(occupied,boundary,task,marker,{'state':kind})
 assert state['reservations'][task['task_id']].get(m.MARKER) is None
 assert terminal['reservations'][task['task_id']]['status']=='STARTED'
 assert terminal['reservations'][task['task_id']]['old_unknown_charge']==123
 assert terminal['reservations'][task['task_id']][m.MARKER]['old_charge_released'] is False
 passcase('terminal_'+kind+'_old_charge_and_STARTED_retained')
 reject('terminal_'+kind+'_repeat_terminal',lambda:m.terminal(terminal,boundary,task,marker,{'state':'UNKNOWN'}),'INTENT_CHANGED')
occupied,marker=m.intent(state,boundary,task,identity)
changed=copy.deepcopy(occupied);changed['reservations'][task['task_id']][m.MARKER]['identity']['request_sha256']='f'*64
reject('marker_identity_mutation_CAS',lambda:m.terminal(changed,boundary,task,marker,{'state':'UNKNOWN'}),'INTENT_CHANGED')
for key,newvalue in (('claim_id','newclaim'),('worker_generation','newgeneration')):
 newtask=dict(task);newtask[key]=newvalue
 reject('same_task_'+key+'_change',lambda:m.terminal(occupied,boundary,newtask,marker,{'state':'UNKNOWN'}),'CLAIM_CHANGED')
badboundary=dict(boundary);badboundary['task_id']='foreign-task'
reject('foreign_boundary_task',lambda:m.intent(state,badboundary,task,identity),'CLAIM_CHANGED')
reject('unsupported_terminal_status',lambda:m.terminal(occupied,boundary,task,marker,{'state':'SUCCESS'}),'TERMINAL_STATE')
reject('oversized_terminal_metadata',lambda:m.terminal(occupied,boundary,task,marker,{'state':'UNKNOWN','text':'x'*4096}),'TERMINAL_STATE')
req=json.loads(raw);req['window']=[1.0,2]
reject('float_seconds_not_integer',lambda:m.request(m.encoded(req),task,ctx,window),'WINDOW')
req=json.loads(raw);req['capsule_b64']=''
reject('empty_capsule_not_accepted',lambda:m.request(m.encoded(req),task,ctx,window),'CAPSULE')
req=json.loads(raw);req['context']['grant_sha256']='f'*64
reject('external_grant_context_mismatch',lambda:m.request(m.encoded(req),task,ctx,window),'REQUEST_CONTEXT')
for field in ('execution_eligible','resource_qualification','loaded_runtime_proven','archive_or_audit_authentication'):
 bad=copy.deepcopy(value);bad[field]=True
 reject('candidate_cannot_promote_'+field,lambda:m.output(m.encoded(bad)+b'\n',0,identity),'OUTPUT_FRAME')
bad=copy.deepcopy(value);bad['context']['claim_id']='different'
reject('child_context_wrong_claim',lambda:m.output(m.encoded(bad)+b'\n',0,identity),'OUTPUT_ASSOCIATION')
try:m.output(m.encoded(value)+b'\n'+m.encoded(value)+b'\n',0,identity)
except json.JSONDecodeError:passcase('concatenated_output_frames_reject')
else:raise AssertionError('concatenated output accepted')
failure=copy.deepcopy(env['failure']);failure['raw_error_exported']=True
reject('child_failure_cannot_export_raw',lambda:m.output(m.encoded(failure)+b'\n',2,identity),'OUTPUT_FRAME')
save('INDEPENDENT_DATA_RESULTS.json',dict(status='PASS',tests=len(cases),cases=cases,actual_utc=datetime.now(timezone.utc).isoformat(),Job_created=False,child_launched=False,application_imported=False,live_namespace_replaced=False))
integrity();assert not list(C.rglob('__pycache__'))
print(json.dumps(dict(status='PASS',author=29,independent=len(cases))))
