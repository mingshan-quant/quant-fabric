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
R3=DELTA;ROOT=DELTA.parent
sys.path[:0]=[str(R3/'runtime'),str(ROOT/'typed-engine-isolation-r1/runtime')]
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
 from qf_typed_migration_r2 import finite_execution as f
 target=object.__new__(f.Window);target.io=actual;target.original_writers={};target.writer_hooks={}
 def bind():
  target.original_writers={};target.writer_hooks={};target.bind_CP_writers()
 def unhook():
  for name,hook in target.writer_hooks.items():
   assert vars(actual.checkpoint).get(name) is hook
   delattr(actual.checkpoint,name)
 bind()
 assert type(actual.checkpoint.immutable) is types.MethodType and type(actual.checkpoint.commit) is types.MethodType
 unhook();passed('actual_MetadataCheckpoint_original_writer_dependencies_and_fault_callback_qualify')
 for name in ('sync_directory','read','load','owned'):
  setattr(actual.checkpoint,name,lambda *a:None)
  refuses('actual_CP_'+name+'_shadow_before_first_write_refuses',bind)
  delattr(actual.checkpoint,name)
 fault=actual.checkpoint.fault;actual.checkpoint.fault=lambda name:None
 refuses('foreign_fault_callback_even_noop_refuses',bind);actual.checkpoint.fault=fault
 old=cp.Checkpoint.owned
 fake=contextlib.contextmanager(lambda:None);fake.__wrapped__=old.__wrapped__
 cp.Checkpoint.owned=fake
 refuses('CP_context_wrapper_fake_inner_refuses',bind);cp.Checkpoint.owned=old
 bind();unhook();passed('terminal_original_CP_dependencies_restored_no_physical_write')
print(json.dumps(dict(schema='typed_CP_writer_binding_author_r1',tests=len(cases),cases=cases,
 original_MetadataCheckpoint_constructor=True,original_CP_read_write_method_CodeTypes=True,
 source_only_binding_no_writers_invoked=True,scratch_removed=True,native=False,API=False,Provider=False,
 production=False,actual_resource_or_grant=False,
 boundaries=['original Worker runtime policy owner accepted doubles for constructor','Windows paths map to isolated scratch','no native C or D window or filesystem effect qualified']),indent=2))
