"""Real typed pre-storage validation with fixed original engine pure bodies.

The active-state filesystem and authenticated HTTP response are explicit doubles.
No application module initializer, native API, database, grant or task is run.
"""
import copy,hashlib,json,os,stat,sys,tempfile,types
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).absolute().parent;ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE.parent/'runtime'),str(ROOT/'typed-engine-isolation-r1/runtime')]
base=types.ModuleType('qf_research_d_io');base.ResearchDIO=type('ResearchDIO',(),{})
base.c=types.SimpleNamespace(instant=datetime.fromisoformat)
live=types.ModuleType('qf_research_d_live');live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=type('LocalStorageOwner',(),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(owner.LocalStorageOwner,),{});live.LocalStorageOwner=owner.LocalStorageOwner
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
from qf_typed_engine_r1.source import nested
from qf_typed_migration_r2 import storage_authorization as s,loaded
path=ROOT/'frozen/bootstrap451/candidate/worker/qf_deterministic_preengine.py'
raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==s.binding.ENGINE_SHA
code=compile(raw,str(path),'exec',dont_inherit=True)
engine=types.ModuleType('qf_deterministic_preengine');engine.__file__=str(path)
engine.datetime=datetime;engine.timezone=timezone;engine.json=json;engine.hashlib=hashlib
engine.ENGINE2_LIMITS='deterministic_engine_limits_v2'
for name in ('require','digest','instant','_bound_engine2_limits'):
    vars(engine)[name]=types.FunctionType(nested(code,name),vars(engine),name)
sys.modules['qf_deterministic_preengine']=engine
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','ctypes.dlopen','sqlite3.connect'):
        raise AssertionError('fixture_external_effect_forbidden')
sys.addaudithook(audit)
now=datetime.now(timezone.utc);end=(now+timedelta(minutes=5)).isoformat()
ctx=dict(claim_id='SYNTHETIC_CLAIM',worker_generation='SYNTHETIC_GEN',lease_token='SYNTHETIC_NOT_REAL')
task=dict(task_id='SYNTHETIC_TASK',lease_expires_at=end,**ctx,
    params=dict(timeout_seconds=600,deterministic_grant={'SYNTHETIC_EXISTING_GRANT':True},
        deterministic_execution_inputs={'SYNTHETIC_INPUT':True},
        deterministic_resource_reservation=dict(output_bytes=128*1024**2,worker_seconds=600,model_calls=0)))
worker=types.SimpleNamespace(node_id='SYNTHETIC_NODE',_runtime_instance_id=ctx['worker_generation'],
    _runtime_source_hash='a'*64,config={'current_task':task['task_id']})
worker._claim_context_for_task=lambda tid:copy.deepcopy(ctx)
io=types.SimpleNamespace(_task=copy.deepcopy(task));worker._research_d_io=io
active=dict(phase='RUNNING',task=copy.deepcopy(task))
s.current.sources=lambda:None
# Fixed original owner reader and CP path guard run on a local scratch file.
# Original application module imports/constructors are never executed.
owner.__file__=str(ROOT/'frozen/runtime277/actual186-maintenance/qf_research_d_owner.py')
owner_code=compile(Path(owner.__file__).read_bytes(),owner.__file__,'exec',dont_inherit=True)
cp_path=ROOT/'frozen/runtime277/actual186-maintenance/qf_d_storage/checkpoint.py'
cp_code=compile(cp_path.read_bytes(),str(cp_path),'exec',dont_inherit=True)
plain_env=dict(stat=stat,require=engine.require)
owner.plain=types.FunctionType(nested(cp_code,'plain'),plain_env,'plain')
owner.Path=Path;owner.os=os;owner.c=types.SimpleNamespace(require=engine.require)
owner.read_plain=types.FunctionType(nested(owner_code,'read_plain'),vars(owner),'read_plain',(512*1024,))
scratch=tempfile.TemporaryDirectory(prefix='typed-auth-fixture-')
worker._active_task_state_path=Path(scratch.name)/'active.json'
reply=dict(schema_version='deterministic_preengine_readback_v1',allowed=True,new_lease=False,
    new_grant=False,canonical_write=False,task_id=task['task_id'],claim_id=ctx['claim_id'],
    worker_generation=ctx['worker_generation'],params_sha256=engine.digest(task['params']),
    grant=copy.deepcopy(task['params']['deterministic_grant']),checked_at=now.isoformat(),lease_expires_at=end)
reply['engine_limits']=dict(schema_version=engine.ENGINE2_LIMITS,task_id=task['task_id'],claim_id=ctx['claim_id'],
    worker_generation=ctx['worker_generation'],runtime_source_hash=worker._runtime_source_hash,
    params_sha256=reply['params_sha256'],grant=copy.deepcopy(reply['grant']),checked_at=reply['checked_at'],
    expires_at=end,ram_peak_bytes=1024**3,compute_slot_limit=1,job_compute_slots=1,helper_process_limit=7,
    job_active_process_limit=8,memory_accounting='windows_job_committed_bytes')
requests=[]
worker.client=types.SimpleNamespace(post=lambda path,body:(requests.append((path,copy.deepcopy(body))) or copy.deepcopy(reply)))
request=dict(persistent_growth_bound_bytes=120*1024**2)
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def prepare():
    worker._active_task_state_path.write_text(json.dumps(active))
    return s.prepare(worker,io,copy.deepcopy(task),copy.deepcopy(request))
def refuses(name,fn):
    try:fn()
    except (ValueError,KeyError,TypeError,AttributeError):passed(name)
    else:raise AssertionError(name+'_unexpected_allow')
value=prepare();assert value.check() is True
assert requests[-1][0]=='/api/task/deterministic-preengine' and set(requests[-1][1])=={
    'node_id','current_task','current_claim_id','lease_token','worker_generation','runtime_instance_id',
    'runtime_source_hash','params_sha256'}
passed('actual_storage_source_same_original_API_body_and_engine2_fixed_caps')
assert not hasattr(value,'_budget_raw') and not hasattr(value,'_callback')
passed('pre_storage_object_is_not_engine_launch_guard_or_new_grant')
value.close();refuses('closed_storage_authorization_refuses',value.check)
for key,bad in [('new_grant',True),('new_lease',True),('canonical_write',True),('allowed',False),
                ('params_sha256','b'*64),('claim_id','WRONG'),('worker_generation','WRONG')]:
    old=reply[key];reply[key]=bad
    refuses('API_'+key+'_changed_refuses',prepare);reply[key]=old
old=reply['engine_limits']['compute_slot_limit'];reply['engine_limits']['compute_slot_limit']=2
refuses('second_compute_slot_refuses',prepare);reply['engine_limits']['compute_slot_limit']=old
old=reply['engine_limits']['ram_peak_bytes'];reply['engine_limits']['ram_peak_bytes']=True
refuses('boolean_RAM_is_not_numeric_cap',prepare);reply['engine_limits']['ram_peak_bytes']=old
old=request['persistent_growth_bound_bytes'];request['persistent_growth_bound_bytes']=500*1024**2
before=len(requests);refuses('unsigned_D_growth_exceeds_signed_output_refuses_before_API',prepare)
assert len(requests)==before;request['persistent_growth_bound_bytes']=old
for changed in (False,True,1):
    prior=task['params']['deterministic_resource_reservation']['model_calls']
    task['params']['deterministic_resource_reservation']['model_calls']=changed
    active['task']=copy.deepcopy(task);io._task=copy.deepcopy(task)
    before=len(requests);refuses('model_calls_'+repr(changed)+'_not_exact_zero',prepare)
    assert len(requests)==before
    task['params']['deterministic_resource_reservation']['model_calls']=prior
    active['task']=copy.deepcopy(task);io._task=copy.deepcopy(task)
value=prepare();worker._runtime_source_hash='c'*64
refuses('live_source_identity_changed_refuses',value.check);worker._runtime_source_hash='a'*64
ctx['lease_token']='CHANGED';refuses('live_claim_token_changed_refuses',value.check);ctx['lease_token']='SYNTHETIC_NOT_REAL'
old=reply['checked_at'];reply['checked_at']=(now-timedelta(seconds=30)).isoformat()
reply['engine_limits']['checked_at']=reply['checked_at']
refuses('stale_API_readback_refuses',prepare);reply['checked_at']=old;reply['engine_limits']['checked_at']=old
value=prepare();value.check=lambda:True
refuses('same_class_authorization_instance_shadow_refuses',lambda:loaded.instance(value,s,'StorageAuthorization'))
scratch.cleanup()
print(json.dumps(dict(schema='typed_storage_authorization_author_r1',tests=len(cases),cases=cases,
    original_engine_pure_CodeTypes=True,original_owner_reader_on_scratch=True,authenticated_API_double=True,
    application_initializers=False,native=False,Provider=False,production=False,
    qualification='AUTHOR_SOURCE_VALIDATION_ONLY'),indent=2))
