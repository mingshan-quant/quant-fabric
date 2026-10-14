import ast,copy,hashlib,json,sys,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;B=O.parent;C=B/'typed-ft8-pending-terminal-forward-r7-r3';cases=[]
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='1c2025d651ebbb3ff447746912e0a92da964e2c6a4d77411fb0cc7dd7fa768c7'
m=json.loads(raw)
for r in m['members']:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1']
assert len(m['members'])==115 and sum(r['bytes'] for r in m['members'])==1282362
def passed(name):cases.append(dict(name=name,status='PASS'))
def check(g):
 custody=g['custody'];p=g['p'];cp=g['cp'];target=g['target'];worker=g['worker'];owner=g['actual_owner'];consumer=g['c'];record=copy.deepcopy(cp.load()[0]['reservations']['TASK'])
 def enter():
  with custody.guard(target,'TASK') as value:return value
 def reject(name,call):
  try:call()
  except (ValueError,KeyError,TypeError,AttributeError):passed(name)
  else:raise AssertionError(name+'_accepted')
 reject('unchanged_public_metadata_guard_still_rejects_held',lambda:g['enter'](lambda:owner.metadata_guard('TASK')))
 before=cp.load();b=enter();assert cp.load()==before and b['generation']=='ORIGINAL_GEN' and b['consumer_generation']=='CURRENT_GEN' and b['metadata_only'] is True and b['new_execution_permission'] is False and b['live_lease_issued'] is False and b['original_numeric_reservation_retained'] is True
 passed('private_held_guard_original_generation_and_current_consumer_no_new_lease_or_CP_write')
 for name,obj,key,value in [('owner_io',owner,'io',object()),('owner_worker',owner,'worker',object()),('worker_IO',worker,'_research_d_io',object()),('owner_scope',owner,'scope_hash','0'*64),('active_task',target,'_task',{'task_id':'OTHER'}),('first_failure',target,'_typed_first_failure',{'failed':True})]:
  old=getattr(obj,key);setattr(obj,key,value);reject('entry_'+name+'_refuses',enter);setattr(obj,key,old)
 bound=owner._instance_owned;owner._instance_owned=types.MethodType(bound.__func__,types.SimpleNamespace(worker=worker))
 reject('original_instance_owner_wrong_bound_self_refuses',enter);del owner._instance_owned
 handle=worker._instance_lock_handle;worker._instance_lock_handle=None;reject('missing_original_handle_refuses',enter);worker._instance_lock_handle=handle
 for name,key,value in [('node','node_id','OTHER'),('source','_runtime_source_hash','e'*64)]:
  old=getattr(worker,key)
  def mutate(key=key,value=value):
   with custody.guard(target,'TASK'):setattr(worker,key,value)
  reject('yield_exit_'+name+'_identity_drift_refuses',mutate);setattr(worker,key,old)
 def close_handle():
  with custody.guard(target,'TASK'):handle.closed=True
 reject('yield_exit_same_handle_closed_refuses',close_handle);handle.closed=False
 def write_record():
  with custody.guard(target,'TASK'):
   state,head=cp.load();state['reservations']['TASK']['claim_id']='OTHER'
   cp.commit(state,head,g['original'],'SYNTHETIC_DISTINCT_RECORD_CHANGE')
 reject('yield_exit_claim_record_change_refuses',write_record)
 def restore():
  state,head=cp.load();state['reservations']['TASK']=copy.deepcopy(record);cp.commit(state,head,g['original'],'SYNTHETIC_DISTINCT_CASE_RESTORE')
 restore()
 for status in ('RESERVED','UNKNOWN_UNLISTED','ABANDONED'):
  state,head=cp.load();state['reservations']['TASK']['status']=status;cp.commit(state,head,g['original'],'SYNTHETIC_STATUS_CASE')
  reject('status_'+status+'_delegates_original_refusal',enter);restore()
 state,head=cp.load();state['reservations']['TASK']['status']='TERMINAL';cp.commit(state,head,g['original'],'SYNTHETIC_OLD_TERMINAL_CASE')
 oldb=enter();assert oldb['schema']=='original_ACK_metadata_finalizer_owner_r2' and oldb['generation']=='ORIGINAL_GEN'
 passed('old_TERMINAL_delegates_same_original_guard_not_forward_plan');restore()
 from qf_typed_migration_r2 import loaded
 guard=custody.guard;custody.guard=lambda *a:None
 try:reject('private_guard_shadow_fixed_source_qualifier_refuses',lambda:loaded.module(custody))
 finally:custody.guard=guard
 loaded.module(custody);passed('restored_exact_private_contextmanager_source_qualifies')
 assert cp.load()[0]['reservations']['TASK']==record
 # Ensure all affected direct consumer ports qualify the private helper before calling its guard.
 for name in ('resources','metadata_window','pending_checkpoint'):
  tree=ast.parse((C/f'runtime/qf_typed_migration_r2/{name}.py').read_bytes())
  guarded=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and ast.unparse(n.func)=='metadata_custody.guard']
  qualifications=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and ast.unparse(n)=='loaded.module(metadata_custody)']
  assert guarded and len(guarded)==len(qualifications)
  passed(name+'_private_guard_ports_each_fixed_source_qualified')
path=C/'verification/metadata_custody.py';tree=ast.parse(path.read_bytes());block=next(n for n in tree.body if isinstance(n,ast.With) and any(isinstance(x.context_expr,ast.Call) and ast.unparse(x.context_expr.func)=='tempfile.TemporaryDirectory' for x in n.items))
at=next(i for i,n in enumerate(block.body) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and ast.unparse(n.value.func)=='reject')
block.body=block.body[:at]+ast.parse('review_checks(globals())').body;tree.body=tree.body[:tree.body.index(block)+1]
g={'__file__':str(path),'__name__':'independent_custody_fixture','review_checks':check};exec(compile(ast.fix_missing_locations(tree),str(path),'exec'),g)
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='independent_held_metadata_custody_r7r3_delta',actual_utc=datetime.now(timezone.utc).isoformat(),checks=len(cases),cases=cases,original_e824_metadata_guard_and_instance_owner_CodeTypes=True,actual_private_source_qualifier=True,source_CP_on_scratch=True,scope_seams=['original inert lock handle object not native custody','original CP scope and constructor fixtures'],source_edits=False,native=False,production=False),indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=115,bytes=1282362,all_size_SHA_gitblob_match=True),indent=2)+'\n')
print(json.dumps(dict(status='PASS',independent_checks=len(cases))))
