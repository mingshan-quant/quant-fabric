"""Finite execution control-flow fixture; native/API/resource boundaries doubled.

Actual source transaction code and pure finite counters are called. This does
not qualify the real Worker, native filesystem, grant or physical sample.
"""
import contextlib,copy,hashlib,json,sys,types
from datetime import datetime,timezone
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).absolute().parent
sys.path[:0]=[str(HERE.parent/'runtime'),str(HERE.parents[1]/'typed-engine-isolation-r1/runtime')]
base=types.ModuleType('qf_research_d_io');base.ResearchDIO=type('ResearchDIO',(),{})
base.c=types.SimpleNamespace(instant=datetime.fromisoformat,
 encoded=lambda x:json.dumps(x,sort_keys=True).encode(),
 digest=lambda x:hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest(),
 v2=types.SimpleNamespace(business_window=lambda at:{'start':'FIXTURE_SAME06_DAY'}))
base.input_identity=lambda task:base.c.digest(task['params'])
live=types.ModuleType('qf_research_d_live');live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(),{});live.LocalStorageOwner=type('LocalStorageOwner',(),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=live.LocalStorageOwner
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
from qf_typed_migration_r2 import finite_execution as f,parent_effects,contract
from qf_typed_migration_r2 import loaded
from qf_typed_engine_r1.source import need
ActualWindow=f.Window
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def refuses(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError,RuntimeError):passed(name)
 else:raise AssertionError(name+'_unexpected_allow')
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('fixture_external_effect_forbidden')
sys.addaudithook(audit)
order=[];state={'scope_sha256':'b'*64,'reservations':{}};head='old-head'
now=datetime.now(timezone.utc).isoformat()
task={'task_id':'FIXTURE-ONLY','claim_id':'claim','worker_generation':'gen',
 'task_type':'freqtrade_min_backtest','params':{'freqtrade_version':'2026.8'}}
request={'task_id':task['task_id'],'input_sha256':base.input_identity(task),
 'persistent_growth_bound_bytes':128*1024**2,'peak_bound_bytes':128*1024**2,'bounds_basis':'allocated_bytes_upper_bound'}
class CP:
 path=Path(r'D:\quant-fabric\CP')
 def load(self):return copy.deepcopy(state),head
 def save_sample(self,sample):state['latest_sample']={'sha256':base.c.digest(sample)};order.append('SAVE_SAMPLE')
 def reserve(self,req,decide):
  value=decide(copy.deepcopy(state));assert value['original_sample_sha256']==state['latest_sample']['sha256']
  assert value['admission_allowed'] is True
  state['reservations'][task['task_id']]={'request':req,'status':'RESERVED'};order.append('RESERVED')
  return {'replay':False}
 def mark_started(self,tid):state['reservations'][tid]['status']='STARTED';order.append('STARTED')
class IO:
 def __init__(self):
  self.worker=types.SimpleNamespace();self.worker._research_d_io=self
  self.scope={'persistent_roots':[r'D:\quant-fabric']};self.scope_hash='b'*64;self.binding={}
  self.checkpoint=CP();self.active=None;self._task=None
  self.owner=types.SimpleNamespace(request=lambda t:request,bounds_cover=lambda *a:True)
 def validate_current(self):order.append('SOURCE_CUSTODY')
 def _validate_task(self,t):need(t['params']['freqtrade_version']=='2026.8','fixture_version')
 @contextlib.contextmanager
 def _guard(self):yield {'claim_id':'claim','generation':'gen'}
 def paths(self,*a):return {'task':Path(r'D:\quant-fabric\task')}
 def layout(self,p):return {k:Path(r'D:\quant-fabric\task') for k in
  ('user_data_path','strategies_path','data_path','backtest_results_path','logs_path','reports_path')}
io=IO()
pre_usage=dict(business_day='FIXTURE',scope_sha256=io.scope_hash,volume_id='FIXTURE_VOLUME',
 volume=dict(volume_id='FIXTURE_VOLUME',capacity_bytes=100000000000,allocation_unit_bytes=4096),
 current_stock_lower_bytes=100,current_stock_upper_bytes=100,source_sample_sha256='PRE_DOUBLE',observed_at=now)
acquired={'schema':'typed_original_resource_acquisition_r3','stage':'COMPLETE','state':copy.deepcopy(state),
 'head':head,'at':now,'native':{},'usage':pre_usage,'day':{},'canonical':{},'owned':{},'queues':{}}
f.resources.acquire=lambda worker:(order.append('ACTUAL_ACQUIRE_BOUNDARY_DOUBLE') or copy.deepcopy(acquired))
f.resources.project=lambda *a,**k:{'retained':'SOURCE_BOUNDARY_DOUBLE'}
f.decision.project=lambda *a:dict(task_id=task['task_id'],input_sha256=request['input_sha256'],
 numeric_conditions_met=True,admission_allowed=False)
f.allocation_unit=lambda:4096
class Auth:
 def check(self):return True
 def close(self):order.append('CLOSE_AUTH')
f.storage_authorization.prepare=lambda *a:(order.append('ORIGINAL_API_BOUNDARY_DOUBLE') or Auth())
class Window:
 def __init__(self,io,t,plan,auth,before):
  self.io=io;self.effects=parent_effects.ParentEffects(io.worker,io,t,plan)
  self.closed=False;self.failed=None;self.auth=auth;self.post=None
  order.append('C_CUSTODY_BOUNDARY_DOUBLE')
 def check(self):need(not self.closed and self.failed is None,'fixture_window_closed')
 def budget_check(self):self.check();order.append('ADDITIONAL_DAY_CHARGE_BOUNDARY_DOUBLE')
 def bind_CP_writers(self):order.append('BOUND_ORIGINAL_CP_WRITER_HOOKS')
 def metadata(self,path,n):
  for _ in range(n):self.effects.occupy('metadata',path,512*1024)
  order.append('PREACCOUNT_METADATA')
 def mkdir(self,path):
  need(state['reservations'][task['task_id']]['status']=='STARTED','fixture_mkdir_before_STARTED')
  self.effects.occupy('directory',path);order.append('FINITE_MKDIR')
 def failure(self,error):self.failed=error;self.effects.close_failure(error);order.append('RETAIN_FAILURE')
 def close(self):self.closed=True;self.auth.close();order.append('CLOSE_WINDOW')
f.Window=Window
# Loaded implementation qualification is a declared seam in this transaction
# ordering fixture; original private CodeTypes/instance shadows have separate
# source-definition tests. This seam grants no actual source eligibility.
loaded.module=lambda module:module
loaded.instance=lambda value,*args:value
module=types.ModuleType('qf_d_day_charge');module.__file__='DECLARED_SOURCE_BOUNDARY_DOUBLE'
def reserve(*args):order.append('ORIGINAL_DAY_PENDING_RESERVE');return {'refund':False}
module.reserve=reserve;sys.modules['qf_d_day_charge']=module
f.checked_function=lambda *a:None
from qf_typed_migration_r2 import day_usage
post_usage=dict(pre_usage,daily_net_growth_upper_bytes=10,current_stock_upper_bytes=110,source_sample_sha256='POST_DOUBLE')
day_usage.capture=lambda *a:copy.deepcopy(post_usage)
with f.execution(io,task) as value:
 assert value['admission_allowed'] is True and value['execution_eligible'] is False
 order.append('CONTROLLED_CHILD_BOUNDARY_DOUBLE')
assert order.index('ORIGINAL_DAY_PENDING_RESERVE')<order.index('SAVE_SAMPLE')<order.index('RESERVED')<order.index('STARTED')<order.index('FINITE_MKDIR')<order.index('CONTROLLED_CHILD_BOUNDARY_DOUBLE')
assert io.active is None and io._task is None and state['reservations'][task['task_id']]['status']=='STARTED'
passed('source_real_finite_order_day_reserve_sample_RESERVED_STARTED_before_task_dirs')
passed('normal_return_keeps_original_STARTED_until_genuine_ACK_settlement')
assert io._typed_last_physical_receipt['interval_growth_upper_bytes']==10
passed('post_source_receipt_uses_pre_lower_post_upper_not_upper_difference')
for name,change in [('positive_interval_above_reservation',dict(current_stock_upper_bytes=1000)),
 ('daily_actual_overshoot',dict(daily_net_growth_upper_bytes=2_000_000_001)),
 ('post_volume_changed',dict(volume_id='WRONG')),
 ('post_business_day_changed',dict(business_day='WRONG')),
 ('post_unknown_allocation',dict(current_stock_upper_bytes=None))]:
 refuses(name,lambda ch=change:f.post_effect(pre_usage,dict(post_usage,**ch),io.scope_hash,'FIXTURE',100))
assert f.post_effect(pre_usage,dict(post_usage,current_stock_upper_bytes=90),io.scope_hash,'FIXTURE',100)['interval_growth_upper_bytes']==0
passed('negative_interval_is_no_refund_and_old_charge_retained')
# A second attempt is not given an empty CP or reset charge by execution.
state['reservations']={};acquired['state']=copy.deepcopy(state)
error=RuntimeError('SYNTHETIC_CHILD_FAILURE')
try:
 with f.execution(io,task):raise error
except RuntimeError as seen:assert seen is error
else:raise AssertionError('failure_lost')
assert state['reservations'][task['task_id']]['status']=='STARTED' and io.active is None and io._task is None
passed('first_child_failure_identity_retained_no_refund_or_replay')
assert io._typed_first_failure['stage']=='PARENT_CHILD' and io._typed_first_failure['engine_started'] is None
assert io._typed_first_failure['predicate']=='UNMAPPED' and io._typed_first_failure['raw_error_exported'] is False
passed('child_unknown_not_engine_false_and_no_arbitrary_error_text_export')
# Use real counter code for finite aggregate/payload/name/state failures.
plan=contract.parent_plan(task,io.scope_hash,'FIXTURE');io._task=task
counter=parent_effects.ParentEffects(io.worker,io,task,plan)
refuses('metadata_payload_above512KiB_refused_before_effect',lambda:counter.occupy('metadata',CP.path,512*1024+1))
refuses('failed_counter_sticks_on_following_effect',lambda:counter.occupy('file',CP.path,1))
new=parent_effects.ParentEffects(io.worker,io,task,plan);new.closed=True
refuses('closed_parent_window_refuses_new_data',lambda:new.occupy('file',CP.path,1))
new=parent_effects.ParentEffects(io.worker,io,task,plan)
refuses('C_payload_fallback_refused',lambda:new.occupy('file',Path(r'C:\other'),1))
# Too-small original request fails before day reserve or mkdir.
state['reservations']={};acquired['state']=copy.deepcopy(state);io._task=None
request['persistent_growth_bound_bytes']=1;before=len(order)
refuses('request_insufficient_for_plan_and_CP_metadata_no_writes',lambda:f.execution(io,task).__enter__())
assert 'ORIGINAL_DAY_PENDING_RESERVE' not in order[before:] and 'FINITE_MKDIR' not in order[before:]
passed('insufficient_positive_request_keeps_old_CP_untouched')
# New original128MiB ceiling is checked before any acquisition/native read.
request['persistent_growth_bound_bytes']=128*1024**2+1
before=len(order);io._task=None
refuses('signed128MiB_source_ceiling_refuses_before_acquire',lambda:f.execution(io,task).__enter__())
assert 'ACTUAL_ACQUIRE_BOUNDARY_DOUBLE' not in order[before:] and 'ORIGINAL_DAY_PENDING_RESERVE' not in order[before:]
passed('over_source_ceiling_no_native_or_CP_day_call')
# Cleanup owns only its two installed bound methods. A foreign instance shadow
# is retained as a refusal, never erased while claiming original restoration.
cp=types.SimpleNamespace();hook=types.MethodType(lambda actual:None,cp);cp.immutable=hook
window=object.__new__(ActualWindow);window.io=types.SimpleNamespace(checkpoint=cp)
window.original_writers={'immutable':object()};window.writer_hooks={'immutable':hook}
window.closed=False;window.auth=Auth();window.C=types.SimpleNamespace(close=lambda:None)
window.close();assert 'immutable' not in vars(cp)
passed('cleanup_removes_only_own_CP_instance_hook')
foreign=lambda *args:None;cp.immutable=foreign;window.closed=False
refuses('cleanup_foreign_CP_shadow_refuses',window.close)
assert cp.immutable is foreign
passed('cleanup_does_not_delete_foreign_CP_method_or_hide_failure')
print(json.dumps({'schema':'typed_finite_parent_author_control_flow_r1','tests':len(cases),'cases':cases,
 'boundaries':['resources.acquire and wire numeric decision are doubles','authenticated API grant/claim is a double','C physical window and native directory/data writes are doubles','loaded implementation qualification is a declared seam; tested separately','CP fixture tracks source transaction order; real CP constructor/methods are verified separately in CP forward review'],
 'Windows':False,'native':False,'actual_resources':False,'actual_grant':False,'Provider':False,
 'production_writes':False,'qualification':'AUTHOR_SOURCE_CONTROL_FLOW_ONLY'},indent=2))
