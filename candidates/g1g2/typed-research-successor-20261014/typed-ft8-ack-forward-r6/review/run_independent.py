import ast,contextlib,copy,hashlib,io,json,runpy,sys,tempfile,threading,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;B=O.parent;C=B/'typed-ft8-ack-forward-r6';P=B/'typed-ft8-parent-forward-r5'
sha=lambda x:hashlib.sha256(x).hexdigest()
raw=(C/'MANIFEST.json').read_bytes();assert sha(raw)=='f37011eb64708b3760bc10ba9454db74013b627b974b0b4e2453d73c64db3299';manifest=json.loads(raw)
rows=manifest.get('members',manifest.get('files'));assert isinstance(rows,list)
for r in rows:
 b=(C/r['path']).read_bytes();assert len(b)==r.get('bytes',r.get('size_bytes')) and sha(b)==r['sha256']
 assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1']
assert len(rows)==101 and sum((C/r['path']).stat().st_size for r in rows)==1171374
# Execute only original CP source fixture definitions. Skip its eight already reviewed cases.
path=C/'verification/cp_writer_binding.py';tree=ast.parse(path.read_bytes());at=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.With))
env={'__file__':str(path),'__name__':'review_CP_source_definitions'}
exec(compile(ast.fix_missing_locations(ast.Module(body=tree.body[:at],type_ignores=[])),str(path),'exec'),env)
from qf_typed_migration_r2 import metadata_window as m,contract,finite_execution
CPWindow=m.MetadataWindow
cpmod=env['cp'];meta=env['meta'];consumer=env['consumer'];cpmod.uuid=__import__('uuid')
cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def reject(name,call):
 try:call()
 except (ValueError,KeyError,TypeError,AttributeError):passed(name)
 else:raise AssertionError(name+'_accepted')
@contextlib.contextmanager
def guard(task_id):
 yield dict(task_id=task_id,claim_id='CLAIM',generation='GEN',scope_sha256=scope_sha,source='EXPLICIT_REVIEW_METADATA_BOUNDARY',metadata_only=True,new_execution_permission=False,live_lease_issued=False)
def setup(directory):
 global scope_sha
 scope=copy.deepcopy(env['scope']) if 'scope' in env else dict(project_id='SYNTHETIC_CP_CONSTRUCTOR_ONLY',persistent_roots=[rf'D:\quant-fabric\root{i}' for i in range(11)])
 scope_sha=consumer.scope_identity(scope);cp=meta.MetadataCheckpoint(directory,scope,lambda:guard('TASK'))
 state,head=cp.load();state['reservations']['TASK']=dict(status='STARTED',claim_id='CLAIM',generation='GEN',request=dict(input_sha256='a'*64),ack=None,settlement_custody=None)
 boundary=dict(task_id='TASK',claim_id='CLAIM',generation='GEN',scope_sha256=scope_sha,source='EXPLICIT_REVIEW_METADATA_BOUNDARY',metadata_only=True,new_execution_permission=False)
 cp.commit(state,head,boundary,'SYNTHETIC_INITIAL_HEAD')
 window=CPWindow.__new__(CPWindow);window.io=types.SimpleNamespace(checkpoint=cp);window.task_id='TASK';window.count=0;window.bytes=0;window.hooks={};window.original={};window.check=lambda:True
 window.bind();window.check_hooks()
 return cp,window,boundary
receipt=dict(original_hub_ack_verified=True,source='original_lifecycle.post_result',task_id='TASK',claim_id='CLAIM',worker_generation='GEN',input_sha256='a'*64,result_sha256='b'*64,result_status='success',finished_at='2026-10-14T00:00:00+00:00')
def stock(cp):return {p.name:p.read_bytes() for p in cp.path.iterdir() if p.is_file()}
with tempfile.TemporaryDirectory(prefix='independent-typed-ACK-') as temp:
 root=Path(temp)
 cp,w,boundary=setup(root/'main');oldhead=cp.load()[1];cp.save_original_success_ack('TASK',receipt,guard)
 record=cp.load()[0]['reservations']['TASK'];assert w.count==10 and record['status']=='STARTED' and record['settlement_custody'] and record['ack'] and cp.load()[1]!=oldhead
 passed('actual_original_two_ACK_custody_CAS_ten_effects_STARTED_charge_retained')
 before=stock(cp);count=w.count;cp.save_original_success_ack('TASK',receipt,guard);assert stock(cp)==before and w.count==count
 passed('exact_ACK_replay_zero_new_files_or_count')
 reject('conflicting_ACK_no_mutation',lambda:cp.save_original_success_ack('TASK',{**receipt,'result_sha256':'c'*64},guard));assert stock(cp)==before
 for key,value in [('claim_id','other'),('worker_generation','other'),('input_sha256','c'*64),('task_id','other')]:
  reject('wrong_'+key+'_ACK_no_write',lambda key=key,value=value:cp.save_original_success_ack('TASK',{**receipt,key:value},guard));assert stock(cp)==before
 for name in ['read','load','sync_directory','recovery']:
  original=getattr(cp,name);setattr(cp,name,lambda *a:None)
  reject('CP_'+name+'_shadow_rejects_before_original_effect',w.check_hooks);setattr(cp,name,original)
 original=cp.fault;cp.fault=lambda *a:None;reject('fault_callback_shadow_rejects',w.check_hooks);cp.fault=original
 original=cp.immutable;other=meta.MetadataCheckpoint(root/'other',cp.scope,lambda:guard('TASK'));cp.immutable=types.MethodType(original.__func__,other)
 reject('counted_hook_wrong_self_rejects',w.check_hooks);cp.immutable=original
 before=stock(cp);w.count=m.MAX_EFFECTS
 reject('full_effect_capacity_no_original_file',lambda:cp.immutable('x',{}));assert stock(cp)==before
 w.count=count
 reject('bool_size_is_not_integer_allowance',lambda:w.occupy(False));assert stock(cp)==before
 reject('oversize_record_no_original_file',lambda:cp.immutable('x',{'value':'z'*m.MAX_RECORD}));assert stock(cp)==before
 state,head=cp.load();before=stock(cp)
 reject('stale_CAS_preserves_exact_old_head_and_files',lambda:cp.commit(state,'0'*64,boundary,'SYNTHETIC_STALE'));assert stock(cp)==before and cp.load()[1]==head
 cp2,w2,b2=setup(root/'capacity_before');state,head=cp2.load();w2.count=m.MAX_EFFECTS-2;before=stock(cp2)
 reject('insufficient_capacity_before_intent_preserves_stock',lambda:cp2.commit(state,head,b2,'SYNTHETIC_TOO_FEW_SLOTS'));assert stock(cp2)==before and cp2.load()[1]==head
 cp3,w3,b3=setup(root/'capacity_pending');state,head=cp3.load();state['REVIEW_FIELD']=True;w3.count=m.MAX_EFFECTS-3
 reject('capacity_after_durable_pending_retains_uncertainty',lambda:cp3.commit(state,head,b3,'SYNTHETIC_STOP_AT_STATE_COUNTER'))
 assert (cp3.path/'pending.json').exists() and cp3.recovery()['pending'] is not None and cp3.load()[1]==head and cp3.load()[0]['reservations']['TASK']['status']=='STARTED'
 passed('interrupted_pending_old_head_and_STARTED_obligation_not_refunded')
 # Guard no longer changes execution or lease; missing actual resource facts are not supplied here.
 actor=types.SimpleNamespace(checkpoint=cp,worker=types.SimpleNamespace(node_id='NODE'))
 originalqual=m.qualify_metadata;originalmodule=m.loaded.module;m.qualify_metadata=lambda x:None;m.loaded.module=lambda x:None
 try:
  before=stock(cp);reject('terminal_promotion_unimplemented_before_any_new_write',lambda:m.settle(actor,'TASK'));assert stock(cp)==before
 finally:m.qualify_metadata=originalqual;m.loaded.module=originalmodule
 assert contract.MAX_METADATA_RECORDS==44 and m.MAX_EFFECTS==20 and m.RESERVATION==12*1024**2 and contract.MAX_REQUEST_GROWTH==128*1024**2 and contract.RESERVATION_BYTES==96*1024**2
 passed('44_initial_20_finalizer_same64_G96_signed128_no_new_allowance')
 # Exact observe_ack orchestration with declared Window/qualification seams;
 # original lifecycle ACK predicate and original Live/CP ACK writers execute.
 sys.path.insert(0,str(B/'frozen/runtime277/actual186-maintenance'))
 m.current.live.utc=lambda:datetime.now(timezone.utc).isoformat()
 m.current.live.c=consumer
 actualWindow=m.MetadataWindow;actualqual=m.qualify_metadata;actualmodule=m.loaded.module
 mode={'post_failure':False,'cleanup_failure':False};events=[]
 primary=RuntimeError('SYNTHETIC_POST_PHYSICAL_UNPROVEN');cleanup=RuntimeError('SYNTHETIC_CLEANUP_UNPROVEN')
 class WindowSeam:
  bind=CPWindow.bind
  def __init__(self,actor,task):self.count=10;self.failed=None;events.append('WINDOW')
  def post(self):
   events.append('POST')
   if mode['post_failure']:raise primary
   return {},{'schema':'EXPLICIT_REVIEW_PHYSICAL_SEAM_NOT_LIVE'}
  def close(self):
   events.append('CLOSE')
   if mode['cleanup_failure']:raise cleanup
 m.MetadataWindow=WindowSeam;m.qualify_metadata=lambda actor:None;m.loaded.module=lambda actor:None
 try:
  cp4,w4,b4=setup(root/'wrapper');del cp4.immutable;del cp4.commit
  actor=types.SimpleNamespace(checkpoint=cp4,worker=types.SimpleNamespace(node_id='NODE'),owner=types.SimpleNamespace(metadata_guard=guard))
  payload=dict(task_id='TASK',status='success',claim_id='CLAIM',worker_generation='GEN',node_id='NODE')
  reply=dict(status='received',task_id='TASK');before=stock(cp4)
  reject('actual_lifecycle_wrong_ACK_refuses_before_window_or_effect',lambda:m.observe_ack(actor,payload,dict(status='other',task_id='TASK')));assert stock(cp4)==before and events==[]
  reject('actual_wrapper_wrong_claim_refuses_before_window_or_effect',lambda:m.observe_ack(actor,{**payload,'claim_id':'other'},reply));assert stock(cp4)==before and events==[]
  m.observe_ack(actor,payload,reply);assert events==['WINDOW','POST','CLOSE'] and cp4.load()[0]['reservations']['TASK']['status']=='STARTED'
  passed('original_live_ACK_and_CP_writers_then_post_then_close_source_flow')
  before=stock(cp4);events.clear();m.observe_ack(actor,payload,reply);assert stock(cp4)==before and events==[]
  passed('observe_ACK_exact_replay_bypasses_new_window_and_writes')
  reject('observe_ACK_replay_changed_payload_refuses_no_effect',lambda:m.observe_ack(actor,{**payload,'finished':'changed'},reply));assert stock(cp4)==before and events==[]
  cp5,w5,b5=setup(root/'post_failure');del cp5.immutable;del cp5.commit
  actor=types.SimpleNamespace(checkpoint=cp5,worker=types.SimpleNamespace(node_id='NODE'),owner=types.SimpleNamespace(metadata_guard=guard))
  mode.update(post_failure=True,cleanup_failure=True);events.clear()
  try:m.observe_ack(actor,payload,reply)
  except RuntimeError as error:assert error is primary
  else:raise AssertionError('post failure vanished')
  record=cp5.load()[0]['reservations']['TASK'];assert record['ack'] and record['settlement_custody'] and record['status']=='STARTED' and actor._typed_first_failure['old_charge_released'] is False and actor._typed_first_failure['engine_started'] is None
  passed('post_physical_failure_preserved_over_cleanup_ACK_custody_and_STARTED_retained')
 finally:m.MetadataWindow=actualWindow;m.qualify_metadata=actualqual;m.loaded.module=actualmodule
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='independent_typed_ACK_custody_delta_r6',tests=len(cases),cases=cases,actual_utc=datetime.now(timezone.utc).isoformat(),actual_original_CP_ACK_custody_writers=True,seams=['physical/native/current claim/C-window/loaded qualification explicit counter seam','synthetic original owner metadata boundary','settle qualifier seam; actual pre-write refusal body used'],scratch_only=True,native=False,production=False,source_edits=False),indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=sha(raw),files=101,bytes=1171374,all_size_SHA_gitblob_match=True),indent=2)+'\n')
print(json.dumps(dict(status='PASS',independent_checks=len(cases))))
