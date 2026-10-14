import builtins,hashlib,json,sys,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;C=O.parent/'operational-source-carrier-r7-r2';sys.path.insert(0,str(C/'runtime'))
import qf_d_operational_source_carrier_v1 as c
pin=hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest();events=[]
original=c.FixedSourceLoader.exec_module;real_namespace=c.__builtins__
def foreign_exec(code,globals,locals=None):
 events.append('FOREIGN_CAPTURED_BUILTIN_EXEC')
 return builtins.exec(code,globals,locals)
fake=dict(vars(builtins),exec=foreign_exec)
c.__builtins__=fake
forged=types.FunctionType(original.__code__,vars(c),original.__name__,original.__defaults__,original.__closure__)
c.__builtins__=real_namespace;c.FixedSourceLoader.exec_module=forged
assert forged.__builtins__ is fake and forged.__globals__ is vars(c) and c.__builtins__ is vars(builtins)
name='qf_d_operational_diagnostic_v1';module=types.ModuleType(name);sys.modules[name]=module
try:
 c.qualify(c,pin);c.fixed_import_classes()
 c.install_audit();c._audit.state={'roots':((C/'runtime').resolve(),Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
 try:
  loader=c.FixedSourceLoader(name,(C/'runtime'/f'{name}.py').resolve(),c.SOURCE_IMPORT_PINS[name])
  loader.exec_module(module)
  c.qualify(module,c.SOURCE_IMPORT_PINS[name]);c.qualify(c,pin)
 finally:c._audit.state=None
 assert events==['FOREIGN_CAPTURED_BUILTIN_EXEC']
 result={'schema':'independent_R7r2_captured_function_builtins_dispatch_CE','actual_utc':datetime.now(timezone.utc).isoformat(),'status':'COUNTEREXAMPLE','carrier_source_sha256':pin,'original_exec_module_CodeType_defaults_closure_globals_unchanged':True,'module_builtins_pointer_real':True,'forged_function_captured_builtins_pointer_fake':True,'fixed_class_and_source_before_after':'ACCEPTED','actual_dispatch_events':events,'pinned_loaded_diagnostic_module_qualified':True,'audit_active_during_original_loader_body':True,'scope':'Inert memory spy delegates original builtins.exec; no native/write/claim effects','source_file_changed':False,'actual7866_cause_proven':False,'native':False,'production':False}
finally:
 c.FixedSourceLoader.exec_module=original;c.__builtins__=real_namespace;c._audit.state=None;sys.modules.pop(name,None)
(O/'CAPTURED_BUILTINS_CE.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'status':result['status'],'CE':'function___builtins___dict_not_qualified'}))
