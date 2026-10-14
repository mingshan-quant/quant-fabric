"""Actual original DIO/Live/MetadataCheckpoint constructors on scratch only.

Policy/runtime/owner/Windows filesystem and resource values are explicit doubles.
Original checkpoint constructor, read/load/recovery and Live constructor are
actual full-source CodeTypes. No production path/application import/native/API.
"""
import ast,builtins,contextlib,copy,hashlib,importlib,json,os,re,stat,sys,tempfile,time,types
from datetime import datetime,timezone
from pathlib import Path,PureWindowsPath
sys.dont_write_bytecode=True
HERE=Path(__file__).absolute().parent;DELTA=HERE.parent
R3=DELTA.parent/'resource-producer-r3';ROOT=DELTA.parents[1]
sys.path.insert(0,str(R3/'runtime'))
fixed=ROOT/'frozen/runtime277/actual186-maintenance'
modules={}
def module(name,path):
 m=types.ModuleType(name);m.__file__=str(path);modules[name]=m;sys.modules[name]=m
 return m
base=module('qf_research_d_io',fixed/'qf_research_d_io.py')
owner=module('qf_research_d_owner',fixed/'qf_research_d_owner.py');owner.LocalStorageOwner=type('LocalStorageOwner',(),{})
live=module('qf_research_d_live',fixed/'qf_research_d_live.py')
live.LiveResearchDIO=type('LiveResearchDIO',(),{});live.OnDemandStorageOwner=type('OnDemandStorageOwner',(),{})
cp=module('qf_d_storage.checkpoint',fixed/'qf_d_storage/checkpoint.py')
meta=module('qf_d_terminal_metadata',fixed/'qf_d_terminal_metadata.py')
resource=module('qf_d_resource_producer',fixed/'qf_d_resource_producer.py')
day=module('qf_d_day_charge',fixed/'qf_d_day_charge.py')
consumer=module('qf_d_storage.consumer',fixed/'qf_d_storage/consumer.py')
from qf_typed_engine_r1.source import need,nested,SourceRefusal
from qf_typed_migration_r2 import native_source
import qf_typed_migration_r2
qf_typed_migration_r2.__path__.insert(0,str(DELTA/'runtime/qf_typed_migration_r2'))
from qf_typed_migration_r2 import resources,current
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def refuses(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError,AttributeError):passed(name)
 else:raise AssertionError(name+'_unexpected_allow')
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('offline_external_effect_forbidden')
sys.addaudithook(audit)
# Source definitions, not whole application module execution.
codes={}
common=dict(Path=Path,PureWindowsPath=PureWindowsPath,contextmanager=contextlib.contextmanager,
 deepcopy=copy.deepcopy,datetime=datetime,timezone=timezone,os=os,re=re,stat=stat,time=time,
 json=json,hashlib=hashlib)
for name,m in modules.items():
 raw=Path(m.__file__).read_bytes();code=compile(raw,m.__file__,'exec',dont_inherit=True);codes[name]=code
 vars(m).update(common)
 for n in ast.parse(raw).body:
  if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
   try:value=native_source.literal(n.value)
   except (ValueError,TypeError):continue
   vars(m)[n.targets[0].id]=value
 for n in ast.parse(raw).body:
  if isinstance(n,ast.FunctionDef):
   fn=types.FunctionType(nested(code,n.name),vars(m))
   try:
    fn.__defaults__=tuple(native_source.literal(x) for x in n.args.defaults) or None
    fn.__kwdefaults__={a.arg:native_source.literal(x) for a,x in zip(n.args.kwonlyargs,n.args.kw_defaults) if x is not None} or None
   except (ValueError,TypeError):pass
   vars(m)[n.name]=fn
# Consumer helpers are source-bound except scope validation, whose original
# Windows pure scope dependency is independently qualified in the R3 tests.
consumer.scope_identity=lambda scope:hashlib.sha256(json.dumps(scope,sort_keys=True).encode()).hexdigest()
cp.require=consumer.require;cp.digest=consumer.digest;cp.encoded=consumer.encoded;cp.scope_identity=consumer.scope_identity
cp.Checkpoint=builtins.__build_class__(types.FunctionType(nested(codes[cp.__name__],'Checkpoint'),vars(cp)),'Checkpoint')
meta.Checkpoint=cp.Checkpoint;meta.c=consumer;meta.decode=cp.decode;meta.plain=cp.plain
meta.MetadataCheckpoint=builtins.__build_class__(types.FunctionType(nested(codes[meta.__name__],'MetadataCheckpoint'),vars(meta)),'MetadataCheckpoint',cp.Checkpoint)
base.c=consumer;base.Checkpoint=cp.Checkpoint;base.plain=cp.plain;base.utc=lambda:datetime.now(timezone.utc).isoformat()
base.ResearchDIO=builtins.__build_class__(types.FunctionType(nested(codes[base.__name__],'ResearchDIO'),vars(base)),'ResearchDIO')
live.ResearchDIO=base.ResearchDIO;live.MetadataCheckpoint=meta.MetadataCheckpoint
live.LocalStorageOwner=owner.LocalStorageOwner
live.LiveResearchDIO=builtins.__build_class__(types.FunctionType(nested(codes[live.__name__],'LiveResearchDIO'),vars(live)),'LiveResearchDIO',base.ResearchDIO)
current.original_io=base;current.live=live;current.owner=owner
assert live.LiveResearchDIO.__init__.__code__==nested(codes[live.__name__],'LiveResearchDIO','__init__')
assert base.ResearchDIO.__init__.__code__==nested(codes[base.__name__],'ResearchDIO','__init__')
with tempfile.TemporaryDirectory(prefix='typed-CP-source-only-') as temp:
 root=Path(temp).absolute()
 scope={'project_id':'SYNTHETIC_CP_CONSTRUCTOR_ONLY','persistent_roots':[rf'D:\quant-fabric\root{i}' for i in range(11)]}
 mapped={}
 class Filesystem:
  def path(self,value):return mapped[str(value)]
  def check(self,value):return self.path(value)
 for value in scope['persistent_roots']:
  target=root/str(len(mapped));target.mkdir();mapped[value]=target
 binding=dict(scope=scope,scope_sha256=consumer.scope_identity(scope),
  owner_source_sha256=base.OWNER_SOURCE_SHA256,base_worker_sha256=base.BASE_WORKER_SHA256,
  policy_source='SYNTHETIC_POLICY_BOUNDARY',policy_sha256='a'*64,source='SYNTHETIC_BINDING',
  adopted_at='2026-10-14T00:00:00+00:00',runtime={'version':'2026.8','source':'SYNTHETIC_RUNTIME',
  'identity_sha256':'b'*64})
 for key,value in zip(('artifact_root','task_root','temp_root','evidence_root','checkpoint_root'),scope['persistent_roots']):binding[key]=value
 o=types.SimpleNamespace(scope=scope,policy_sha256='a'*64,verify_runtime=lambda runtime:True)
 worker=types.SimpleNamespace(_claim_context_for_task=lambda task:None)
 actual=live.LiveResearchDIO(worker,binding,consumer.digest(binding),o,_filesystem=Filesystem())
 assert type(actual.checkpoint) is meta.MetadataCheckpoint
 assert actual.checkpoint.read.__func__ is cp.Checkpoint.read and actual.checkpoint.load.__func__ is cp.Checkpoint.load
 assert actual.checkpoint.recovery.__func__ is cp.Checkpoint.recovery
 passed('actual2bc_base_and_e824_live_constructor_produces_original_MetadataCheckpoint')
 # Original current R3 predicate mechanically rejects the actual constructor result.
 assert type(actual.checkpoint) is not cp.Checkpoint
 passed('source_CE_old_R3_exact_base_type_rejects_real_current_constructor')
 resources.original_reads(actual,resource,day)
 passed('forward_actual_metadata_class_base_and_inherited_read_methods_qualified')
 empty,head=actual.checkpoint.load()
 assert head is None
 refuses('actual_original_missing_head_not_synthesized_complete',lambda:need(head is not None,'resource_actual_CP_head_required_not_empty'))
 # Only a synthetic exact immutable state/head is created in scratch. This is
 # not a production CP initialization and not supplied to produce/acquire.
 state={'scope_sha256':actual.scope_hash,'sequence':1,'reservations':{}}
 state_raw=consumer.encoded(state);state_name='state-'+consumer.digest(state)+'.json'
 (actual.checkpoint.path/state_name).write_bytes(state_raw)
 ref={'path':state_name,'sha256':consumer.digest(state)}
 (actual.checkpoint.path/'checkpoint.json').write_bytes(consumer.encoded(ref))
 assert actual.checkpoint.load()==(state,consumer.digest(ref))
 recovered=actual.checkpoint.recovery();assert recovered['reservations']=={} and recovered['auto_replay'] is False
 passed('actual_original_MetadataCheckpoint_inherited_load_and_recovery_read_scratch')
 original=actual.checkpoint
 actual.checkpoint=cp.Checkpoint(original.path,scope,original.guard)
 refuses('plain_base_CP_not_whitelisted_as_current_live_metadata',lambda:resources.original_reads(actual,resource,day))
 actual.checkpoint=original
 old=meta.Checkpoint;meta.Checkpoint=type('OtherCheckpoint',(),{})
 refuses('metadata_declared_base_pointer_changed_refused',lambda:resources.original_reads(actual,resource,day));meta.Checkpoint=old
 old=live.MetadataCheckpoint;live.MetadataCheckpoint=type('OtherMetadata',(),{})
 refuses('actual_live_constructor_MetadataCheckpoint_pointer_changed_refused',lambda:resources.original_reads(actual,resource,day));live.MetadataCheckpoint=old
 old=cp.Checkpoint.load;cp.Checkpoint.load=lambda self:({},'fake')
 refuses('inherited_checkpoint_load_body_changed_refused',lambda:resources.original_reads(actual,resource,day));cp.Checkpoint.load=old
 # Independent reviewer CE: unchanged class/file with an instance shadow.
 for name in ('read','load','recovery'):
  setattr(actual.checkpoint,name,lambda *a,**k:({},'fake'))
  refuses('instance_'+name+'_shadow_refused',lambda:resources.original_reads(actual,resource,day))
  delattr(actual.checkpoint,name)
  setattr(actual.checkpoint,name,types.MethodType(lambda *a,**k:({},'fake'),actual.checkpoint))
  refuses('instance_'+name+'_wrong_MethodType_function_refused',lambda:resources.original_reads(actual,resource,day))
  delattr(actual.checkpoint,name)
 other=object.__new__(meta.MetadataCheckpoint)
 actual.checkpoint.load=types.MethodType(cp.Checkpoint.load,other)
 refuses('instance_bound_original_method_wrong_self_refused',lambda:resources.original_reads(actual,resource,day))
 delattr(actual.checkpoint,'load')
 actual.checkpoint.load=types.MethodType(cp.Checkpoint.load,actual.checkpoint)
 resources.original_reads(actual,resource,day)
 passed('identical_original_bound_method_behavior_retained')
 delattr(actual.checkpoint,'load')
 old=meta.MetadataCheckpoint.ack;meta.MetadataCheckpoint.ack=lambda *a:None
 refuses('metadata_ACK_method_source_changed_refused',lambda:resources.original_reads(actual,resource,day));meta.MetadataCheckpoint.ack=old
 resources.original_reads(actual,resource,day)
 passed('terminal_original_CP_metadata_and_inherited_source_recheck')
print(json.dumps({'schema':'typed_resource_R3_MetadataCheckpoint_forward_author_v2','tests':len(cases),
 'cases':cases,'declared_doubles':['policy/owner/runtime source acceptance for constructor only','Windows filesystem maps D roots into isolated temporary directories','consumer.scope_identity pure fixture; R3 qualifies original v2 dependency separately'],
 'original_bodies':['ResearchDIO.__init__','LiveResearchDIO.__init__','Checkpoint.__init__','Checkpoint.read','Checkpoint.load','Checkpoint.recovery','MetadataCheckpoint complete class'],
 'scratch_removed':True,'production_CP_initialized':False,'Windows':False,'native':False,'API':False,'Provider':False,
 'grant_issued':False,'resource_qualification':False},indent=2))
