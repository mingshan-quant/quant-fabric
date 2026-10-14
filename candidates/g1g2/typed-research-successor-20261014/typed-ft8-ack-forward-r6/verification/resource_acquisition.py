"""Call real acquisition control flow; native/API/CP reads are declared doubles.

This catches successful producer/consumer schema drift without pretending that
one completed fixture is actual current resource or canonical qualification.
"""
import contextlib,copy,json,sys,threading,types
from datetime import datetime,timezone
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).absolute().parent
sys.path[:0]=[str(HERE.parent/'runtime'),str(HERE.parents[1]/'typed-engine-isolation-r1/runtime')]
base=types.ModuleType('qf_research_d_io');base.ResearchDIO=type('ResearchDIO',(),{})
base.c=types.SimpleNamespace(instant=datetime.fromisoformat,digest=lambda x:'d'*64)
base.input_identity=lambda t:'a'*64
live=types.ModuleType('qf_research_d_live');live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=type('LocalStorageOwner',(),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(owner.LocalStorageOwner,),{});live.LocalStorageOwner=owner.LocalStorageOwner
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
from qf_typed_migration_r2 import resources as r,decision
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('external_effect_forbidden')
sys.addaudithook(audit)
state={'reservations':{},'scope_sha256':'b'*64};head='SYNTHETIC_HEAD';recovery={'status':'SYNTHETIC_BOUNDARY'}
@contextlib.contextmanager
def custody(*a):yield None
class CP:
 def load(self):return copy.deepcopy(state),head
 def recovery(self):return copy.deepcopy(recovery)
io=live.LiveResearchDIO();io._task=None;io.scope_hash='b'*64;io.checkpoint=CP()
io.owner=types.SimpleNamespace(observation_guard=custody,guard=custody)
worker=types.SimpleNamespace(_research_d_io=io,_research_d_state_lock=threading.RLock(),
 node_id='SYNTHETIC_NODE',_runtime_instance_id='SYNTHETIC_GEN',_runtime_source_hash='c'*64)
io.worker=worker
order=[];r.typed_io.sources=lambda:order.append('SOURCE_BOUNDARY_DOUBLE')
r.original_reads=lambda *a:order.append('ORIGINAL_READ_BINDINGS_DOUBLE')
r.read_source=lambda *a:b'';r.checked_class=lambda *a:None
native=types.ModuleType('qf_d_resource_producer');native.native_memory_and_D=lambda:{'SYNTHETIC_NATIVE':True}
day=types.ModuleType('qf_d_day_charge');day.FIELD='owned_positive_allocation_day_charge_v1'
day.recovery_observation=lambda cp:{'SYNTHETIC_DAY':True}
sys.modules.update(qf_d_resource_producer=native,qf_d_day_charge=day)
package=sys.modules['qf_typed_migration_r2']
def module(name,**values):
 m=types.ModuleType('qf_typed_migration_r2.'+name);m.__dict__.update(values)
 sys.modules[m.__name__]=m;setattr(package,name,m);return m
usage=module('day_usage',capture=lambda *a:{'SYNTHETIC_USAGE':True})
queues=module('owned_domain',capture=lambda *a:{'SYNTHETIC_QUEUE':True})
job=module('compute',observe=lambda *a:{'SYNTHETIC_JOB':True})
canonical=module('canonical_port',PATH='/api/task/D-canonical-inventory',join=lambda *a,**kw:{'SYNTHETIC_CANONICAL':True})
requests=[];worker.client=types.SimpleNamespace(post=lambda path,body:(requests.append((path,copy.deepcopy(body))) or {}))
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
value=r.acquire(worker)
assert value['stage']=='COMPLETE' and value['schema']=='typed_original_resource_acquisition_r3'
assert set(requests[-1][1])=={'node_id','worker_generation','runtime_source_hash','retained_task_ids'}
passed('real_acquire_success_matches_r3_consumer_and_original_v1_request')
r.project=lambda *a,**kw:dict(active_compute_processes=0,d_project_net_growth_bytes=10,
 d_retained_growth_reservation_bytes=20,temporary_peak_bytes=30,d_free_bytes=100*1024**3,business_day='SYNTHETIC_DAY')
value['day']={'owned_day_reserved_bytes':20};value['usage']={'source_sample_sha256':'d'*64}
task={'task_id':'SYNTHETIC_TASK','params':{}}
request=dict(task_id=task['task_id'],input_sha256='a'*64,bounds_basis='allocated_bytes_upper_bound',
 persistent_growth_bound_bytes=300*1024**2,peak_bound_bytes=400*1024**2)
result=decision.project(worker,io,task,request,value)
assert result['numeric_conditions_met'] is True and result['admission_allowed'] is False
passed('real_numeric_consumer_receives_success_schema_without_authority')
old=canonical.join
def unknown(*a,**kw):raise ValueError('SYNTHETIC_CANONICAL_OLD_UNKNOWN')
canonical.join=unknown
value=r.acquire(worker)
assert value['stage']=='CANONICAL' and value['status']=='UNKNOWN' and value['old_charge_released'] is False
passed('canonical_UNKNOWN_failure_stays_CANONICAL_no_zero_no_refund')
canonical.join=old
def changed(*a,**kw):
 global head
 head='CHANGED';return {'SYNTHETIC_CANONICAL':True}
canonical.join=changed
value=r.acquire(worker)
assert value['stage']=='CANONICAL' and value['status']=='UNKNOWN'
passed('post_canonical_checkpoint_head_drift_refuses')
head='SYNTHETIC_HEAD';canonical.join=old
class Busy:
 def acquire(self,**kw):return False
worker._research_d_state_lock=Busy()
value=r.acquire(worker)
assert value['stage']=='IO' and value['status']=='UNKNOWN'
passed('busy_state_lock_refuses_without_native_API_or_new_task')
print(json.dumps(dict(schema='typed_resource_acquire_control_flow_author_r1',tests=len(cases),cases=cases,
 actual_acquire_function=True,source_native_API_CP_boundaries_doubled=True,
 application_initializers=False,native=False,Provider=False,production=False,grant=False,
 qualification='AUTHOR_SOURCE_CONTROL_FLOW_ONLY'),indent=2))
