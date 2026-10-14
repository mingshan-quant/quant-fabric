"""Forward terminal function with actual original CP writers in isolated scratch.

Native/resource/window qualification is an explicit boundary double. The full
settle function, CP immutable/CAS/recovery and finite original effect counter
run as-is; after-write sampling order and failed-marker retention are observed.
"""
import contextlib,copy,io,json,runpy,tempfile,types
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).absolute().parent
with contextlib.redirect_stdout(io.StringIO()) as out:e=runpy.run_path(str(HERE/'cp_writer_binding.py'))
from qf_typed_migration_r2 import metadata_window as m,pending_checkpoint as p
from qf_typed_migration_r2 import metadata_custody as custody_seam
# Explicit synthetic owner seam inherited by this test; actual source guard
# is independently replayed in verification/metadata_custody.py.
custody_seam.guard=lambda actual,task:actual.owner.metadata_guard(task)
real_module_qualifier=m.loaded.module
m.loaded.module=lambda actual:True if actual is custody_seam else real_module_qualifier(actual)
meta=e['meta'];c=e['consumer'];resource=e['resource'];cases=[];e['cp'].uuid=__import__('uuid')
def passed(name):cases.append(dict(name=name,status='PASS'))
def reject(name,call):
 try:call()
 except (ValueError,KeyError,TypeError,AttributeError,RuntimeError):passed(name)
 else:raise AssertionError(name+'_accepted')
# All effect writer dependencies and hook CodeType/defaults/closures qualify
# through the original implementations; only physical/custody window is inert.
OriginalWindow=m.MetadataWindow
m.qualify_metadata=lambda *a:True
m.loaded.module=lambda *a:True
class ExplicitWindowBoundary(OriginalWindow):
 def __init__(self,target,task):
  self.io=target;self.task_id=task;self.worker=target.worker;self.count=10;self.bytes=0
  self.closed=False;self.failed=None;self.hooks={};self.original={};self.locked=False;self.C=None
  self.bind();self.check_hooks();events.append('WINDOW_BEFORE_WRITES')
 def check(self):
  if self.hooks:self.check_hooks()
  return True
 def post(self):
  state,_=self.io.checkpoint.load()
  assert state['reservations'][self.task_id]['status']==p.STATUS
  events.append('ACTUAL_POST_BOUNDARY_AFTER_COMMIT')
  if failure=='READ_UNPROVEN':raise ValueError('SYNTHETIC_AFTER_WRITE_READ_UNPROVEN')
  value=copy.deepcopy(usage)
  if failure=='OVERSHOOT':value['daily_net_growth_upper_bytes']=2_000_000_001
  interval=p.physical(self.io,self.task_id,state['reservations'][self.task_id],value)
  return value,interval
m.MetadataWindow=ExplicitWindowBoundary
with tempfile.TemporaryDirectory(prefix='typed-terminal-protocol-') as directory:
 scope_sha=c.scope_identity(e['scope']);now=datetime.now(timezone.utc).isoformat()
 @contextlib.contextmanager
 def owner(task):
  yield dict(task_id=task,claim_id='CLAIM',generation='GEN',scope_sha256=scope_sha,
   source='EXPLICIT_SYNTHETIC_METADATA_CUSTODY',metadata_only=True,new_execution_permission=False,live_lease_issued=False)
 def setup(name):
  cp=meta.MetadataCheckpoint(Path(directory)/name,e['scope'],lambda:owner('TASK'))
  before=dict(scope_sha256=scope_sha,business_day='2026-10-14',volume_id='SYNTHETIC_VOLUME',
   current_stock_lower_bytes=1000,current_stock_upper_bytes=1200,daily_net_growth_upper_bytes=200,
   observed_at=now,source_sample_sha256='a'*64)
  sample=dict(schema='typed_finite_project_pre_effect_sample_v3',scope_sha256=scope_sha,day_usage=before)
  sref=cp.immutable('sample',sample)
  request=dict(task_id='TASK',input_sha256='c'*64,persistent_growth_bound_bytes=107118592,peak_bound_bytes=134217728)
  decision=dict(schema='typed_finite_positive_storage_decision_r2',scope_sha256=scope_sha,
  request_growth_bound_bytes=request['persistent_growth_bound_bytes'],request_peak_bound_bytes=request['peak_bound_bytes'],
  admission_allowed=True,task_id='TASK',input_sha256='c'*64,original_sample_sha256=sref['sha256'],
   typed_metadata_effects=dict(schema=m.SCHEMA,max_effects=m.MAX_EFFECTS,max_record_bytes=m.MAX_RECORD,reservation_bytes=m.RESERVATION))
  dref=cp.immutable('decision',decision);state,head=cp.load()
  state['reservations']['TASK']=dict(status='STARTED',claim_id='CLAIM',generation='GEN',request=request,
   decision=dref,ack=None,settlement_custody=None)
  with owner('TASK') as b:cp.commit(state,head,b,'SYNTHETIC_START')
  receipt=dict(original_hub_ack_verified=True,source='original_lifecycle.post_result',task_id='TASK',claim_id='CLAIM',
   worker_generation='GEN',input_sha256='c'*64,result_sha256='e'*64,result_status='success',finished_at=now)
  cp.save_original_success_ack('TASK',receipt,owner)
  worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='d'*64)
  target=types.SimpleNamespace(worker=worker,checkpoint=cp,scope_hash=scope_sha,_typed_first_failure=None,
   owner=types.SimpleNamespace(metadata_guard=owner))
  return target,before
 target,usage=setup('success');events=[];failure=None
 value=m.settle(target,'TASK');r=target.checkpoint.load()[0]['reservations']['TASK']
 assert value['storage_settled'] is True and value['reservation_retained'] is True and r['status']==p.STATUS
 assert events==['WINDOW_BEFORE_WRITES','ACTUAL_POST_BOUNDARY_AFTER_COMMIT']
 assert resource.checkpoint_inventory(target.checkpoint.recovery())['checkpoint_growth_reservation_bytes']==107118592
 passed('full_settle_original_CAS_then_after_write_physical_then_completion_full_positive_hold')
 assert 'immutable' not in vars(target.checkpoint) and 'commit' not in vars(target.checkpoint)
 passed('original_CP_hooks_removed_after_qualified_terminal')
 events=[];files=set(target.checkpoint.path.iterdir());value=m.settle(target,'TASK')
 assert value['replay'] is True and not events and files==set(target.checkpoint.path.iterdir())
 passed('same_terminal_replay_no_new_native_or_CP_writer_call')
 old=target._typed_terminal_observations['TASK']['interval']['interval_growth_upper_bytes']
 target._typed_terminal_observations['TASK']['interval']['interval_growth_upper_bytes']=old+1
 reject('modified_terminal_cached_physical_projection_refuses',lambda:m.settle(target,'TASK'))
 for mode in ('READ_UNPROVEN','OVERSHOOT'):
  target,usage=setup(mode);failure=mode;events=[]
  reject('terminal_'+mode+'_failure_after_head_retains_provisional_hold',lambda:m.settle(target,'TASK'))
  assert target.checkpoint.load()[0]['reservations']['TASK']['status']==p.STATUS
  assert target._typed_first_failure['first_failure_preserved'] is True
  assert resource.checkpoint_inventory(target.checkpoint.recovery())['occupied_task_ids']==['TASK']
  prior=list(events);reject('terminal_'+mode+'_failed_placeholder_never_repeats_native',lambda:m.settle(target,'TASK'))
  assert events==prior and 'immutable' not in vars(target.checkpoint) and 'commit' not in vars(target.checkpoint)
 target,usage=setup('badcustody');failure=None;events=[]
 state,head=target.checkpoint.load();state['reservations']['TASK']['settlement_custody']['sha256']='0'*64
 with owner('TASK') as b:target.checkpoint.commit(state,head,b,'SYNTHETIC_BAD_CUSTODY')
 reject('original_ACK_custody_mismatch_before_terminal_marker',lambda:m.settle(target,'TASK'))
 assert target.checkpoint.load()[0]['reservations']['TASK']['status']=='STARTED'
 passed('bad_custody_preserves_started_not_terminal')
 # Concrete caller-path CE: fixed module/function bytes, but its literal
 # status changes after resource/window setup and before CP terminal commit.
 # Native/window m qualification remains an explicit boundary seam; the
 # pending helper qualifier is the actual fixed source/index implementation.
 import ast
 from qf_typed_engine_r1.source import nested
 from qf_typed_migration_r2 import loaded as real_loaded
 qualifier_code=compile(Path(real_loaded.__file__).read_bytes(),real_loaded.__file__,'exec',dont_inherit=True)
 real_qualifier=types.FunctionType(nested(qualifier_code,'module'),vars(real_loaded),'module')
 class Gate:
  def module(self,actual):
   if actual is p:return real_qualifier(p)
   if actual is custody_seam:return True
   return True # same declared physical/window module qualification seam
 m.loaded=Gate()
 original_fake_window=ExplicitWindowBoundary
 class LateSourceMutation(original_fake_window):
  def __init__(self,*a):
   super().__init__(*a)
   p.STATUS='TERMINAL'
 m.MetadataWindow=LateSourceMutation
 oldfile=HERE.parents[1]/'typed-ft8-pending-terminal-forward-r7/runtime/qf_typed_migration_r2/metadata_window.py'
 oldcode=compile(oldfile.read_bytes(),str(oldfile),'exec',dont_inherit=True)
 oldbody=types.FunctionType(nested(oldcode,'_settle'),vars(m),'_settle')
 original_status=p.STATUS
 p.STATUS='TYPED_TERMINAL_HELD_R7'
 target,usage=setup('old-status-CE');events=[];failure=None
 oldbody(target,'TASK')
 assert target.checkpoint.load()[0]['reservations']['TASK']['status']=='TERMINAL'
 assert resource.checkpoint_inventory(target.checkpoint.recovery())['occupied_task_ids']==[]
 passed('frozen_R7_late_pending_status_mutation_original_inventory_skip_CE_reproduced')
 p.STATUS='TYPED_TERMINAL_HELD_R7'
 target,usage=setup('new-status-rejection');events=[]
 reject('forward_pending_source_recheck_before_marker_refuses_late_status_change',lambda:m.settle(target,'TASK'))
 assert target.checkpoint.load()[0]['reservations']['TASK']['status']=='STARTED'
 assert 'immutable' not in vars(target.checkpoint) and 'commit' not in vars(target.checkpoint)
 passed('late_helper_status_change_no_terminal_file_or_reservation_release')
 p.STATUS='TYPED_TERMINAL_HELD_R7'
 m.MetadataWindow=ExplicitWindowBoundary
 target,usage=setup('qualified-helper');events=[]
 m.settle(target,'TASK')
 assert target.checkpoint.load()[0]['reservations']['TASK']['status']==p.STATUS
 passed('actual_pending_source_qualifier_success_path_composes_with_original_CP_terminal')
m.MetadataWindow=OriginalWindow
print(json.dumps(dict(schema='typed_terminal_protocol_original_CP_author_r7',tests=len(cases),cases=cases,
 original_CP_writers=True,full_settle_CodeType=True,native=False,Provider=False,API=False,production=False,
 seams=['actual metadata/custody native resource/C-window mocked; no effect qualification'],
 old_charge_released=False,actual_resource_or_grant=False,independent_review=False),indent=2))
