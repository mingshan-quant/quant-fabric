"""One fixed source-only diagnostic, under the original claimed Worker custody.

No configurable module/function/path/command, adoption, native page or window.
Original parent RUNNING/result lifecycle remains in execute_task.
"""
import ast
import builtins
import contextlib
import dis
import functools
import _functools
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time
from types import FunctionType, MethodType

SELECTOR = 'original_finite_positive_config_v6_source_only_v1'
SCHEMA = 'bounded_operational_source_carrier_v1'
PINS = {
 'qf_d_finite_positive_operational_config_v6': '3f27b9abff0aa718b921a43ca7ecec63f0d24d72690e2791c4526da640813ca1',
 'qf_d_operational_diagnostic_v1': '4d845829be76e2754906daf7bce81241e94384e5d9276f07245c06f339c5956c',
 'qf_d_finite_positive_operational_bootstrap_v6': '016a06fa4ce87bbc40ae8b180aa015d9b58421d6494938961060dc659f71d2ef',
 'qf_d_positive_control_config_actual186_v2': '36961b986c221bab24649af6c433fcdd213c4e046177ce676e8757670c7111d4'}
PARAMS = {'D_operational_source_diagnostic','D_source_diagnostic_schema','worker_source_sha256',
 'read_only','no_model_call','deploy_forbidden','live_forbidden'}
MAX_FILE = 2 * 1024 * 1024
MAX_READ = 16 * 1024 * 1024
MAX_REPLY = 16384
MAX_SECONDS = 10
CODES = frozenset(('SELECTOR', 'CLAIM', 'LEASE', 'WORKER_SOURCE', 'CUSTODY',
 'ACTIVE_STATE', 'LOADED_SOURCE', 'SOURCE_FILE', 'SOURCE_BOUND', 'EFFECT_FORBIDDEN',
 'REPLAY', 'CALL_LIMIT', 'RESPONSE', 'DEADLINE', 'CLOCK', 'UNMAPPED',
 'CLAIM_TASK_SHAPE','CLAIM_RESPONSE','CLAIM_PRODUCER','CLAIM_RECEIPT',
 'CLAIM_RECEIPT_BODY','CLAIM_STATUS_CONFLICT','CLAIM_FENCE_CONFLICT',
 'CLAIM_OWNER_CONFLICT','CLAIM_TARGET','CLAIM_RISK','CLAIM_GENERATION',
 'CLAIM_TASK_ID','CLAIM_ID','CLAIM_TOKEN','CLAIM_CONTEXT','CLAIM_EXPIRY'))
STAGES = frozenset(('SELECTOR','CUSTODY','SOURCE_IDENTITY','SOURCE_DIAGNOSE','TERMINAL'))
_audit = threading.local()
_hook_installed = False
_hook_lock = threading.Lock()
_SEAL = object()

class Refused(ValueError):
 def __init__(self, code):
  self.code=code if code in CODES else 'UNMAPPED'
  super().__init__(self.code)

def need(value, code):
 if not value: raise Refused(code)

def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def shape(s):return(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink)
def read(path):
 path=Path(path)
 need(path.is_absolute() and path.resolve(strict=True)==path,'SOURCE_FILE')
 before=path.lstat()
 need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=MAX_FILE
  and not(getattr(before,'st_file_attributes',0)&1024),'SOURCE_FILE')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_CLOEXEC',0)|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'SOURCE_FILE')
  raw=f.read(MAX_FILE+1)
  need(len(raw)==before.st_size and shape(os.fstat(f.fileno()))==shape(before),'SOURCE_FILE')
 need(shape(path.lstat())==shape(before),'SOURCE_FILE')
 return raw

def code_member(code, name):
 values=[v for v in code.co_consts if type(v) is type(code) and v.co_name==name]
 need(len(values)==1,'LOADED_SOURCE');return values[0]

def stdlib_builtin_bindings(code,module):
 need(vars(module).get('__builtins__') is vars(builtins),'LOADED_SOURCE')
 for instruction in dis.get_instructions(code):
  if instruction.opname=='LOAD_GLOBAL' and hasattr(builtins,instruction.argval):
   need(instruction.argval not in vars(module),'LOADED_SOURCE')
 for nested in code.co_consts:
  if type(nested) is type(code):stdlib_builtin_bindings(nested,module)

def contextmanager_dependencies():
 """Qualify the dispatch actually reached by the stdlib helper.

 A class pointer alone does not prove its mutable methods. These are the exact
 source-declared manager bodies/base pointers, not a version-name allowlist.
 """
 raw=read(Path(contextlib.__file__));tree=ast.parse(raw)
 compiled=compile(raw,str(Path(contextlib.__file__)),'exec',dont_inherit=True)
 names=('AbstractContextManager','ContextDecorator','_GeneratorContextManagerBase','_GeneratorContextManager')
 for name in names:
  nodes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name]
  need(len(nodes)==1,'LOADED_SOURCE');node=nodes[0];cls=getattr(contextlib,name,None)
  need(type(cls) in (type,type(contextlib.AbstractContextManager))
   and type(cls).__call__ is type.__call__ and cls.__new__ is object.__new__,'LOADED_SOURCE')
  expected=[]
  for base in node.bases:
   if isinstance(base,ast.Name):expected.append(object if base.id=='object' else getattr(contextlib,base.id,None))
   elif isinstance(base,ast.Attribute) and isinstance(base.value,ast.Name):
    expected.append(getattr(getattr(contextlib,base.value.id,None),base.attr,None))
   else:raise Refused('LOADED_SOURCE')
  need(cls.__bases__==tuple(expected or [object]),'LOADED_SOURCE')
  cc=code_member(compiled,name)
  members={m.name for m in node.body if isinstance(m,ast.FunctionDef)}|{'__module__','__doc__'}
  for assignment in node.body:
   if isinstance(assignment,ast.Assign):
    members.update(t.id for t in assignment.targets if isinstance(t,ast.Name))
  if cls.__bases__==(object,) or name=='AbstractContextManager':members|={'__dict__','__weakref__'}
  if name in ('AbstractContextManager','_GeneratorContextManager'):
   members|={'__abstractmethods__','_abc_impl'}
   need(cls.__abstractmethods__==(frozenset({'__exit__'}) if name=='AbstractContextManager' else frozenset()),'LOADED_SOURCE')
  for metadata in ('__firstlineno__','__static_attributes__'):
   if metadata in vars(cls):members.add(metadata)
  need(set(vars(cls))==members,'LOADED_SOURCE')
  for method in node.body:
   if not isinstance(method,ast.FunctionDef):continue
   fn=vars(cls).get(method.name)
   if type(fn) in (classmethod,staticmethod):fn=fn.__func__
   need(type(fn) is FunctionType and not hasattr(fn,'__wrapped__')
    and fn.__code__==code_member(cc,method.name) and fn.__globals__ is vars(contextlib)
    and fn.__defaults__ is None and fn.__kwdefaults__ is None
    and (fn.__closure__ is None or fn.__code__.co_freevars==('__class__',)
     and len(fn.__closure__)==1 and fn.__closure__[0].cell_contents is cls),'LOADED_SOURCE')
   stdlib_builtin_bindings(fn.__code__,contextlib)
 need(contextlib._GeneratorContextManager.__init__ is contextlib._GeneratorContextManagerBase.__init__,'LOADED_SOURCE')
 fraw=read(Path(functools.__file__));ftree=ast.parse(fraw)
 fcode=compile(fraw,str(Path(functools.__file__)),'exec',dont_inherit=True)
 defaults=[]
 for name in ('WRAPPER_ASSIGNMENTS','WRAPPER_UPDATES'):
  nodes=[n for n in ftree.body if isinstance(n,ast.Assign)
   and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
  need(len(nodes)==1,'LOADED_SOURCE');value=ast.literal_eval(nodes[0].value)
  need(getattr(functools,name,None)==value,'LOADED_SOURCE');defaults.append(value)
 for name in ('wraps','update_wrapper'):
  fn=getattr(functools,name,None)
  need(type(fn) is FunctionType and not hasattr(fn,'__wrapped__')
   and fn.__code__==code_member(fcode,name) and fn.__globals__ is vars(functools)
   and fn.__defaults__==tuple(defaults) and fn.__kwdefaults__ is None,'LOADED_SOURCE')
  stdlib_builtin_bindings(fn.__code__,functools)
 need(contextlib.wraps is functools.wraps and functools.partial is _functools.partial,'LOADED_SOURCE')
 stdlib_builtin_bindings(code_member(compiled,'contextmanager'),contextlib)
 return compiled

def function(fn, code, module, decorators=()):
 if type(fn) in (classmethod,staticmethod):fn=fn.__func__
 allowed_context = list(decorators) in (['contextmanager'],['contextlib.contextmanager'])
 if allowed_context:
  # Verify the function that would actually be invoked, not just a claimed
  # __wrapped__ body. This exact stdlib wrapper closes over one original func.
  stdcode=contextmanager_dependencies()
  wrapper=code_member(code_member(stdcode,'contextmanager'),'helper')
  need(type(fn) is FunctionType and fn.__code__==wrapper
   and fn.__globals__ is vars(contextlib) and type(fn.__closure__) is tuple
   and len(fn.__closure__)==1 and fn.__defaults__ is None and fn.__kwdefaults__ is None,'LOADED_SOURCE')
  original=fn.__closure__[0].cell_contents
  need(getattr(fn,'__wrapped__',None) is original and not hasattr(original,'__wrapped__'),'LOADED_SOURCE')
  fn=original
 else:
  need(not hasattr(fn,'__wrapped__'),'LOADED_SOURCE')
 need(type(fn) is FunctionType and fn.__code__==code and fn.__globals__ is vars(module),'LOADED_SOURCE')

def qualify(module, expected_sha):
 need(sys.modules.get(module.__name__) is module,'LOADED_SOURCE')
 raw=read(Path(module.__file__))
 need(hashlib.sha256(raw).hexdigest()==expected_sha,'SOURCE_FILE')
 code=compile(raw,str(Path(module.__file__)),'exec',dont_inherit=True)
 for node in ast.parse(raw).body:
  if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
   function(vars(module).get(node.name),code_member(code,node.name),module,
    [ast.unparse(d) for d in node.decorator_list])
  elif isinstance(node,ast.ClassDef):
   cls=vars(module).get(node.name);need(type(cls) is type,'LOADED_SOURCE')
   cc=code_member(code,node.name)
   for method in node.body:
    if isinstance(method,(ast.FunctionDef,ast.AsyncFunctionDef)):
     function(vars(cls).get(method.name),code_member(cc,method.name),module,
      [ast.unparse(d) for d in method.decorator_list])
 return raw

def audit(event,args):
 state=getattr(_audit,'state',None)
 if state is None or state.get('checking'):return
 if event.startswith(('socket.','subprocess.','sqlite3.')) or event in {
  'os.system','os.posix_spawn','os.fork','os.exec','ctypes.dlopen','ctypes.call_function',
  'os.remove','os.rename','os.mkdir','os.rmdir','os.link','os.symlink','os.truncate','os.chmod','os.chown'}:
  raise Refused('EFFECT_FORBIDDEN')
 if event!='open':return
 path,mode,flags=args
 need(not(isinstance(mode,str) and any(c in mode for c in 'wax+'))
  and not(isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)),'EFFECT_FORBIDDEN')
 if isinstance(path,int):return
 state['checking']=True
 try:
  p=Path(path).absolute();s=p.stat()
  fixed_zone = p in {Path('/usr/share/zoneinfo/Asia/Shanghai'),Path('/usr/lib/zoneinfo/Asia/Shanghai')}
  need((any(p.is_relative_to(root) for root in state['roots']) or fixed_zone) and p.resolve(strict=True)==p
   and stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=MAX_FILE,'SOURCE_BOUND')
  if p not in state['files']:
   state['files'].add(p);state['bytes']+=s.st_size
   need(len(state['files'])<=160 and state['bytes']<=MAX_READ,'SOURCE_BOUND')
 finally:state['checking']=False

def install_audit():
 global _hook_installed
 with _hook_lock:
  if not _hook_installed:sys.addaudithook(audit);_hook_installed=True

def claim_fields(worker,task,when):
 """Lease-bearing public task shape; absent ledger-only fields are not invented.

 Acceptance additionally requires the sealed original claim_task response proof
 below. A present ledger field must agree, including explicit null/False.
 """
 need(type(task) is dict and type(task.get('params')) is dict,'CLAIM_TASK_SHAPE')
 need(task.get('task_risk_class')=='OBSERVABILITY_READ_ONLY','CLAIM_RISK')
 need(type(worker.node_id) is str and task.get('target_node')==worker.node_id,'CLAIM_TARGET')
 need(task.get('worker_generation')==worker._runtime_instance_id,'CLAIM_GENERATION')
 for key,code in (('task_id','CLAIM_TASK_ID'),('claim_id','CLAIM_ID'),
                  ('lease_token','CLAIM_TOKEN'),('worker_generation','CLAIM_GENERATION')):
  need(type(task.get(key)) is str and 0<len(task[key])<=512,code)
 context=getattr(worker,'_current_claim_context',None)
 need(type(context) is dict and set(context)=={'task_id','claim_id','lease_token','worker_generation'}
  and all(context[key]==task[key] for key in context),'CLAIM_CONTEXT')
 need(worker._claim_context_for_task(task['task_id'])==context,'CLAIM_CONTEXT')
 for key,allowed,code in (
  ('status',('claimed','running'),'CLAIM_STATUS_CONFLICT'),
  ('claimed_by',(worker.node_id,),'CLAIM_OWNER_CONFLICT')):
  need(key not in task or type(task[key]) is str and task[key] in allowed,code)
 need('lease_fencing_required' not in task or task['lease_fencing_required'] is True,'CLAIM_FENCE_CONFLICT')
 need(type(task.get('lease_expires_at')) is str and len(task['lease_expires_at'])<=64,'CLAIM_EXPIRY')
 try:expiry=datetime.fromisoformat(task['lease_expires_at'].replace('Z','+00:00'))
 except (ValueError,TypeError):raise Refused('CLAIM_EXPIRY') from None
 need(expiry.tzinfo is not None and when<expiry,'LEASE')
 body=encoded(task);need(len(body)<=MAX_REPLY,'CLAIM_TASK_SHAPE')
 return hashlib.sha256(body).hexdigest(),hashlib.sha256(encoded(context)).hexdigest()

def claim_worker_source(worker,source_pin):
 module=sys.modules.get(type(worker).__module__)
 need(module is not None and type(worker) is getattr(module,'LocalWorker',None),'WORKER_SOURCE')
 raw=read(Path(module.__file__))
 need(hashlib.sha256(raw).hexdigest()==source_pin==worker._runtime_source_hash,'WORKER_SOURCE')
 cc=code_member(compile(raw,str(Path(module.__file__)),'exec',dont_inherit=True),'LocalWorker')
 for name in ('__init__','claim_task','execute_task','_claim_context_for_task','_write_active_task_state',
              '_research_d_atomic_active_state'):
  fn=getattr(worker,name,None)
  need(type(fn) is MethodType and fn.__self__ is worker
   and fn.__func__ is vars(type(worker)).get(name),'WORKER_SOURCE')
  function(fn.__func__,code_member(cc,name),module)
 return module,cc

def capture_claim(worker,task,response,carrier_sha256):
 """Fixed selector only: retain an in-memory proof from original claim_task.

 No source probe or adoption. Failures stay bounded in memory for the original
 execute_task carrier to report; claim transport is not replaced or retried.
 """
 lock=None;acquired=False;started=time.monotonic()
 try:
  params=task.get('params') if type(task) is dict else None
  need(type(params) is dict and set(params)==PARAMS and params['D_operational_source_diagnostic']==SELECTOR
   and params['D_source_diagnostic_schema']==SCHEMA
   and all(params[k] is True for k in ('read_only','no_model_call','deploy_forbidden','live_forbidden')),'SELECTOR')
  need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
  lock=worker._research_d_state_lock;need(type(lock) is type(threading.RLock()),'CUSTODY')
  acquired=lock.acquire(blocking=False);need(acquired,'CUSTODY')
  qualify(sys.modules[__name__],carrier_sha256)
  module,cc=claim_worker_source(worker,params['worker_source_sha256'])
  frame=sys._getframe(1)
  need(frame.f_code==code_member(cc,'claim_task') and frame.f_globals is vars(module)
   and frame.f_locals.get('self') is worker and frame.f_locals.get('task') is task
   and frame.f_locals.get('resp') is response,'CLAIM_PRODUCER')
  need(type(response) is dict and response.get('status')=='claimed'
   and response.get('task') is task,'CLAIM_RESPONSE')
  need(all(type(response.get(k)) is str and response[k]==task.get(k)
   for k in ('claim_id','lease_token','worker_generation','lease_expires_at')),'CLAIM_RESPONSE')
  when=datetime.now(timezone.utc);body,context=claim_fields(worker,task,when)
  active=json.loads(read(worker._active_task_state_path))
  need(active.get('phase')=='CLAIMED' and active.get('node_id')==worker.node_id
   and active.get('runtime_instance_id')==worker._runtime_instance_id
   and active.get('task_id')==task['task_id'] and active.get('task')==task,'ACTIVE_STATE')
  need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  worker._d_source_claim_v2=(_SEAL,task,body,context,params['worker_source_sha256'],None)
 except Exception as error:
  code=error.code if type(error) is Refused else 'UNMAPPED'
  worker._d_source_claim_v2=(_SEAL,task,None,None,None,code)
 finally:
  if acquired:lock.release()

def custody(worker,task,source_pin,when):
 module,_=claim_worker_source(worker,source_pin)
 body,context=claim_fields(worker,task,when)
 need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
 receipt=getattr(worker,'_d_source_claim_v2',None)
 need(type(receipt) is tuple and len(receipt)==6 and receipt[0] is _SEAL and receipt[1] is task,'CLAIM_RECEIPT')
 if receipt[5] is not None:raise Refused(receipt[5])
 need(receipt[2]==body and receipt[3]==context and receipt[4]==source_pin,'CLAIM_RECEIPT_BODY')
 need(worker.config.get('current_task')==task['task_id']
  and getattr(worker,'_instance_lock_handle',None) is not None
  and getattr(worker._instance_lock_handle,'closed',True) is False,'CUSTODY')
 need(task.get('require_worker_version')==getattr(module,'VERSION',None),'WORKER_SOURCE')
 active=read(worker._active_task_state_path)
 value=json.loads(active)
 need(value.get('phase')=='RUNNING' and value.get('node_id')==worker.node_id
  and value.get('runtime_instance_id')==worker._runtime_instance_id
  and value.get('task_id')==task['task_id'] and value.get('task')==task,'ACTIVE_STATE')
 need(getattr(worker,'_research_d_io',None) is None,'CUSTODY')
 last_body,last_context=claim_fields(worker,task,when)
 need((last_body,last_context)==(body,context) and receipt is worker._d_source_claim_v2,'CLAIM_RECEIPT_BODY')
 need(worker.config.get('current_task')==task['task_id']
  and getattr(worker._instance_lock_handle,'closed',True) is False,'CUSTODY')
 return hashlib.sha256(active).hexdigest()

def safe_probe(probe,module):
 need(type(probe) is dict,'RESPONSE')
 if probe.get('status')=='SOURCE_CHECKS_ONLY':
  need(probe.get('schema')=='bounded_operational_source_probe_v1'
   and probe.get('source_sha256')==PINS[module.__name__]
   and probe.get('D_initialization_effect_attempted') is False,'RESPONSE')
  return {'schema':probe['schema'],'status':'SOURCE_CHECKS_ONLY',
   'source_sha256':probe['source_sha256'],'D_initialization_effect_attempted':False}
 need(probe.get('status')=='failed' and type(probe.get('details')) is dict,'RESPONSE')
 d=probe['details'];need(d.get('schema')=='bounded_operational_positive_failure_v3','RESPONSE')
 need(d.get('source_layer') in ('CONFIG_ADAPTER','POSITIVE_SOURCE','UNAVAILABLE')
  and d.get('predicate') in set(module.CONFIG_CODES)|set(module.POSITIVE_CODES)|{'UNMAPPED'}
  and d.get('stage') in module.diagnostic.STAGES and d.get('raw_error_exported') is False
  and d.get('engine_started') is False and d.get('admission_issued') is False
  and d.get('effect_boundary_entered') is False
  and (d.get('D_initialization_effect_attempted') is False or d.get('D_initialization_effect_attempted') is None),'RESPONSE')
 keys=('schema','source_layer','predicate','stage','exception_class','first_failure_preserved',
  'effect_boundary_entered','D_initialization_effect_attempted','raw_error_exported','engine_started','admission_issued')
 return {'status':'failed','details':{k:d.get(k) for k in keys}}

def run(worker,task,carrier_sha256):
 stage='SELECTOR';started=time.monotonic();utc=datetime.now(timezone.utc)
 lock=None;acquired=False;source_result=None
 try:
  params=task.get('params')
  need(task.get('task_type') in ('system_observability','worker_system_observability')
   and type(params) is dict and set(params)==PARAMS
   and params['D_operational_source_diagnostic']==SELECTOR
   and params['D_source_diagnostic_schema']==SCHEMA
   and all(params[k] is True for k in ('read_only','no_model_call','deploy_forbidden','live_forbidden')),'SELECTOR')
  pin=params['worker_source_sha256'];need(type(pin) is str and len(pin)==64
   and all(c in '0123456789abcdef' for c in pin),'SELECTOR')
  stage='CUSTODY';lock=worker._research_d_state_lock
  need(type(lock) is type(threading.RLock()),'CUSTODY')
  acquired=lock.acquire(blocking=False);need(acquired,'CUSTODY')
  first=custody(worker,task,pin,utc)
  occupied=getattr(worker,'_d_operational_source_probe_v1',None)
  if occupied is None:occupied=(_SEAL,set());worker._d_operational_source_probe_v1=occupied
  need(type(occupied) is tuple and len(occupied)==2 and occupied[0] is _SEAL
   and type(occupied[1]) is set,'REPLAY')
  marker=(task['task_id'],task['claim_id']);need(marker not in occupied[1],'REPLAY')
  need(len(occupied[1])<128,'CALL_LIMIT');occupied[1].add(marker)
  stage='SOURCE_IDENTITY';install_audit()
  package=Path(sys.modules[type(worker).__module__].__file__).parent.resolve()
  _audit.state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
  try:
   qualify(sys.modules[__name__],carrier_sha256)
   module=importlib.import_module('qf_d_finite_positive_operational_config_v6')
   need(Path(module.__file__).parent.resolve()==package,'LOADED_SOURCE')
   for name,expected in PINS.items():
    m=sys.modules.get(name);need(m is not None and Path(m.__file__).parent.resolve()==package,'LOADED_SOURCE')
    qualify(m,expected)
   stage='SOURCE_DIAGNOSE'
   source_result=safe_probe(module.diagnose_source(),module)
   for name,expected in PINS.items():qualify(sys.modules[name],expected)
   qualify(sys.modules[__name__],carrier_sha256)
  finally:_audit.state=None
  stage='TERMINAL';now=datetime.now(timezone.utc)
  need(now>=utc,'CLOCK');need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  need(custody(worker,task,pin,now)==first,'ACTIVE_STATE')
  end=datetime.now(timezone.utc)
  need(end>=now,'CLOCK');need(time.monotonic()-started<=MAX_SECONDS,'DEADLINE')
  need(end<datetime.fromisoformat(task['lease_expires_at'].replace('Z','+00:00')),'LEASE')
  response={'status':'success' if source_result.get('status')=='SOURCE_CHECKS_ONLY' else 'failed',
   'summary':'D_operational_source_checks_only','details':{'schema':SCHEMA,'stage':'TERMINAL',
    'source_probe':source_result,'native_execution_proven':False,'engine_started':False,
    'admission_issued':False,'D_initialization_effect_attempted':False,
    'automatic_retry':False,'raw_error_exported':False,'failure_reason':'SOURCE_DIAGNOSTIC_ONLY'},'evidence_count':0}
  need(len(encoded(response))<=MAX_REPLY,'RESPONSE');return response
 except Exception as error:
  code=error.code if type(error) is Refused else 'UNMAPPED'
  return {'status':'failed','summary':'D_operational_source_carrier_held',
   'details':{'schema':SCHEMA,'stage':stage if stage in STAGES else 'CUSTODY','predicate':code,
    'failure_reason':'D_SOURCE_DIAGNOSTIC_'+code,'first_failure_preserved':True,
    'source_probe':source_result,'raw_error_exported':False,'engine_started':False,
    'admission_issued':False,'D_initialization_effect_attempted':False,'automatic_retry':False},'evidence_count':0}
 finally:
  _audit.state=None
  if acquired:lock.release()
