import hashlib,json,sys,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;C=O.parent/'operational-source-carrier-r7';sys.path.insert(0,str(C/'runtime'))
import qf_d_operational_source_carrier_v1 as c
pin=hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest();events=[]
original=c.FixedSourceLoader.exec_module
def foreign_dispatch(self,module):
 events.append('FOREIGN_EXEC_MODULE_CALLBACK')
 return original(self,module)
def injected_getattribute(self,name):
 if name=='exec_module':return types.MethodType(foreign_dispatch,self)
 return object.__getattribute__(self,name)
c.FixedSourceLoader.__getattribute__=injected_getattribute
name='qf_d_operational_diagnostic_v1';module=types.ModuleType(name);sys.modules[name]=module
try:
 c.qualify(c,pin) # Declared loader method bodies are unchanged; extra dispatch not checked.
 c.install_audit();c._audit.state={'roots':((C/'runtime').resolve(),Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
 try:
  loader=c.FixedSourceLoader(name,(C/'runtime'/f'{name}.py').resolve(),c.SOURCE_IMPORT_PINS[name])
  loader.exec_module(module)
  c.qualify(module,c.SOURCE_IMPORT_PINS[name]);c.qualify(c,pin)
 finally:c._audit.state=None
 assert events==['FOREIGN_EXEC_MODULE_CALLBACK'] and 'SEAL' in vars(module)
 result={'schema':'independent_fixed_loader_extra_dispatch_CE_r7','actual_utc':datetime.now(timezone.utc).isoformat(),'status':'COUNTEREXAMPLE','carrier_source_sha256':pin,'source_qualification_before_and_after':'ACCEPTED','original_declared_loader_exec_CodeType_unchanged':True,'extra_loader_getattribute_foreign_callback_invoked':events,'pinned_original_module_after_load_qualified':True,'no_source_file_changed':True,'spy_callback_effect':'INERT_MEMORY_EVENT_ONLY','audit_enabled_during_exact_original_loader_body':True,'native':False,'production':False,'not_actual7866_root_cause':True}
finally:
 del c.FixedSourceLoader.__getattribute__;c._audit.state=None;sys.modules.pop(name,None)
(O/'HELPER_DISPATCH_CE.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'status':result['status'],'CE':'unqualified_loader_dispatch_runs_despite_source_qualification'}))
