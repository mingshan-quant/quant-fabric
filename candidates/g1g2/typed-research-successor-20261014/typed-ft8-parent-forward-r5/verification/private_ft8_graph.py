"""Definition/namespace-only FT8 import counterexample; no application execution."""
import ast,builtins,contextlib,copy,hashlib,json,sys,types,time
from pathlib import Path
from io import BytesIO,StringIO
HERE=Path(__file__).absolute().parent;ROOT=HERE.parents[1]
sys.dont_write_bytecode=True;sys.path[:0]=[str(HERE.parent/'runtime'),str(ROOT/'typed-engine-isolation-r1/runtime')]
fixed=ROOT/'frozen/runtime277/actual186-maintenance'
base=types.ModuleType('qf_research_d_io');base.__file__=str(fixed/'qf_research_d_io.py')
live=types.ModuleType('qf_research_d_live');live.__file__=str(fixed/'qf_research_d_live.py')
owner=types.ModuleType('qf_research_d_owner');owner.__file__=str(fixed/'qf_research_d_owner.py')
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
from qf_typed_engine_r1.source import need,nested
for m in (base,live,owner):m.contextmanager=contextlib.contextmanager
base_code=compile(Path(base.__file__).read_bytes(),base.__file__,'exec',dont_inherit=True)
owner_code=compile(Path(owner.__file__).read_bytes(),owner.__file__,'exec',dont_inherit=True)
live_code=compile(Path(live.__file__).read_bytes(),live.__file__,'exec',dont_inherit=True)
base.ResearchDIO=builtins.__build_class__(types.FunctionType(nested(base_code,'ResearchDIO'),vars(base)),'ResearchDIO')
base.input_identity=types.FunctionType(nested(base_code,'input_identity'),vars(base))
base.TASK_TYPES={'freqtrade_min_backtest','freqtrade_backtest_min','freqtrade_backtest'}
owner.LocalStorageOwner=builtins.__build_class__(types.FunctionType(nested(owner_code,'LocalStorageOwner'),vars(owner)),'LocalStorageOwner')
live.LocalStorageOwner=owner.LocalStorageOwner;live.ResearchDIO=base.ResearchDIO
live.OnDemandStorageOwner=builtins.__build_class__(types.FunctionType(nested(live_code,'OnDemandStorageOwner'),vars(live)),'OnDemandStorageOwner',owner.LocalStorageOwner)
live.LiveResearchDIO=builtins.__build_class__(types.FunctionType(nested(live_code,'LiveResearchDIO'),vars(live)),'LiveResearchDIO',base.ResearchDIO)
from qf_typed_migration_r2 import ft8_private as graph,native_source
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def refuses(name,fn):
 try:fn()
 except (ValueError,TypeError,KeyError,ImportError):passed(name)
 else:raise AssertionError(name+'_unexpected_allow')
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('external_effect_forbidden')
sys.addaudithook(audit)
# The actual public module's source contains no validator and the import fails.
assert not hasattr(base,'validate_derived_strategy_filename')
refuses('real_current2bc_public_import_missing_validator',lambda:exec('from qf_research_d_io import validate_derived_strategy_filename',{}))
view=graph.scoped_import('qf_research_d_io',fromlist=('validate_derived_strategy_filename',))
assert view is not base and view.ResearchDIO is base.ResearchDIO and view.input_identity is base.input_identity
assert view.validate_derived_strategy_filename is graph.validation.filename
assert not hasattr(base,'validate_derived_strategy_filename') and sys.modules['qf_research_d_io'] is base
passed('private_four_symbol_view_keeps_real_current_class_and_public_module_unchanged')
for name,sha in graph.SOURCES.items():
 path,raw=graph.source(name)
 assert hashlib.sha256(raw).hexdigest()==sha
 passed('fixed_source_'+name)
# Execute definitions only (no original top imports or application constructors).
name='qf_d_ft2026_8_storage';path,raw=graph.source(name);code=compile(raw,str(path),'exec',dont_inherit=True)
module=types.ModuleType('DECLARED_PRIVATE_DEFINITION_FIXTURE');module.__file__=str(path)
module.__dict__['__builtins__']={'__import__':graph.scoped_import}
module.BytesIO=BytesIO;module.StringIO=StringIO
for node in ast.parse(raw).body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
  try:value=native_source.literal(node.value)
  except (ValueError,TypeError):continue
  vars(module)[node.targets[0].id]=value
for node in ast.parse(raw).body:
 if isinstance(node,ast.FunctionDef):
  fn=types.FunctionType(nested(code,node.name),vars(module))
  fn.__defaults__=tuple(native_source.literal(x) for x in node.args.defaults) or None
  fn.__kwdefaults__={a.arg:native_source.literal(v) for a,v in zip(node.args.kwonlyargs,node.args.kw_defaults) if v is not None} or None
  vars(module)[node.name]=fn
 elif isinstance(node,ast.ClassDef):
  bases=tuple(vars(module)[b.id] for b in node.bases)
  vars(module)[node.name]=builtins.__build_class__(types.FunctionType(nested(code,node.name),vars(module)),node.name,*bases)
assert graph.recheck(name,module) is module;passed('whole_original_FT8_storage_definition_bodies_rechecked_without_constructor')
old=module.ControlledExport.context;module.ControlledExport.context=lambda self:None
refuses('private_export_admission_context_body_changed_refused',lambda:graph.recheck(name,module))
module.ControlledExport.context=old
old=module.BoundedBytes.__init__;module.BoundedBytes.__init__=lambda self,*a:None
refuses('private_memory_export_bound_constructor_body_changed_refused',lambda:graph.recheck(name,module))
module.BoundedBytes.__init__=old
old=module.PINS;module.PINS={}
refuses('private_vendor_pin_dictionary_changed_refused',lambda:graph.recheck(name,module));module.PINS=old
old=module.prepare.__kwdefaults__;module.prepare.__kwdefaults__={}
refuses('private_original_prepare_defaults_changed_refused',lambda:graph.recheck(name,module));module.prepare.__kwdefaults__=old
refuses('no_arbitrary_helper_name_bridge',lambda:graph.source('arbitrary_module'))
from qf_typed_migration_r2 import ft8_continuation as parent
channel_path=ROOT/'frozen/bootstrap451/candidate/runtime/qf_d_export_pipe_channel.py'
channel_code=compile(channel_path.read_bytes(),str(channel_path),'exec',dont_inherit=True)
channel=types.ModuleType('DECLARED_CHANNEL_DEFINITIONS');channel.__file__=str(channel_path);channel.time=time
channel.Receiver=builtins.__build_class__(types.FunctionType(nested(channel_code,'Receiver'),vars(channel)),'Receiver')
raw=parent.SOURCE_PATH.read_bytes();code=compile(raw,str(parent.SOURCE_PATH),'exec',dont_inherit=True)
consumer=types.ModuleType('DECLARED_PARENT_DEFINITIONS');consumer.__file__=str(parent.SOURCE_PATH)
consumer.__dict__['__builtins__']={'__import__':parent.private_import};consumer.time=time;consumer.channel=channel
for node in ast.parse(raw).body:
 if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
  try:value=native_source.literal(node.value)
  except (ValueError,TypeError):continue
  vars(consumer)[node.targets[0].id]=value
 elif isinstance(node,ast.FunctionDef):
  fn=types.FunctionType(nested(code,node.name),vars(consumer))
  fn.__defaults__=tuple(native_source.literal(x) for x in node.args.defaults) or None
  fn.__kwdefaults__={a.arg:native_source.literal(v) for a,v in zip(node.args.kwonlyargs,node.args.kw_defaults) if v is not None} or None
  vars(consumer)[node.name]=fn
 elif isinstance(node,ast.ClassDef):
  bases=(channel.Receiver,) if node.name=='AuditReceiver' else ()
  vars(consumer)[node.name]=builtins.__build_class__(types.FunctionType(nested(code,node.name),vars(consumer)),node.name,*bases)
graph.recheck('private_e93_continuation',consumer,fixed_source=(parent.SOURCE_PATH,raw),importer=parent.private_import)
passed('exact_original_parent_all_methods_and_pipe_receiver_base_rechecked_without_app_init')
old=consumer.Precharge.commit;consumer.Precharge.commit=lambda *a:None
refuses('original_parent_precharge_export_body_changed_refuses',lambda:graph.recheck(
 'private_e93_continuation',consumer,fixed_source=(parent.SOURCE_PATH,raw),importer=parent.private_import))
consumer.Precharge.commit=old
original=consumer.audit_native_write;key=('private_e93_continuation','audit_native_write')
namespace=dict(vars(graph));namespace.update(_counted_original=original,_counted_key=key)
wrapper=types.FunctionType(graph._counted_native_write.__code__,namespace,'audit_native_write')
graph._ACCOUNTED[key]=(original,wrapper);consumer.audit_native_write=wrapper
graph.recheck('private_e93_continuation',consumer,fixed_source=(parent.SOURCE_PATH,raw),importer=parent.private_import)
passed('only_fixed_source_accounting_wrapper_preserves_exact_native_original')
consumer.audit_native_write=lambda *a:None
refuses('accounting_wrapper_replaced_refuses',lambda:graph.recheck(
 'private_e93_continuation',consumer,fixed_source=(parent.SOURCE_PATH,raw),importer=parent.private_import))
consumer.audit_native_write=wrapper
child=types.ModuleType('DECLARED_CHILD_POINTER_DOUBLE')
original_loader=graph.load;graph.load=lambda name:child
jobs=types.SimpleNamespace();parent._JOBS=jobs;consumer.jobs=jobs
consumer.child=parent.ChildEntry(child);consumer.ResearchDIO=base.ResearchDIO;consumer.input_identity=base.input_identity
assert parent.recheck(consumer,jobs) is consumer
passed('original_parent_Job_IO_child_pointer_and_whole_CodeTypes_qualified')
consumer.child.original=object()
refuses('cached_child_proxy_target_changed_refuses',lambda:parent.recheck(consumer,jobs))
consumer.child.original=child
old=consumer.jobs;consumer.jobs=object()
refuses('cached_private_Job_module_changed_refuses',lambda:parent.recheck(consumer,jobs));consumer.jobs=old
graph.load=original_loader
from qf_typed_migration_r2 import loaded
loaded.module(graph);passed('private_loader_bodies_rechecked_with_declared_cache_state')
old=graph.scoped_import;graph.scoped_import=lambda *args:None
refuses('private_import_bridge_body_replacement_refuses',lambda:loaded.module(graph))
graph.scoped_import=old
print(json.dumps({'schema':'current2bc_private_FT8_graph_author_v1','tests':len(cases),'cases':cases,
 'original_application_top_imports_executed':False,'constructors_executed':False,'native':False,'API':False,
 'Provider':False,'public_module_replaced':False,'actual_FT_execution':False,'grant_issued':False},indent=2))
