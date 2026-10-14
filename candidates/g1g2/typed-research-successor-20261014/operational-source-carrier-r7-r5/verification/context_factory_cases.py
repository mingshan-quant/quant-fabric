import contextlib,hashlib,json,sys,tempfile
from pathlib import Path
from types import ModuleType
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_d_operational_source_carrier_v1 as c
cases=[];calls=[]
def main():
 original=contextlib.contextmanager
 def foreign(fn):calls.append('FOREIGN_FACTORY');return original(fn)
 contextlib.contextmanager=foreign
 try:
  try:c.contextmanager_dependencies()
  except c.Refused as e:assert e.code=='LOADED_SOURCE'
  else:raise AssertionError('factory accepted')
  assert not calls
 finally:contextlib.contextmanager=original
 cases.append('foreign_factory_refused_before_cold_graph_or_factory_callback')
 with tempfile.TemporaryDirectory() as t:
  for decorator in ('contextmanager','contextlib.contextmanager'):
   name='synthetic_factory_binding_'+str(len(cases));p=Path(t)/(name+'.py')
   raw=('from contextlib import contextmanager\nimport contextlib\n@'+decorator+'\ndef owned():\n yield 1\n').encode();p.write_bytes(raw)
   m=ModuleType(name);m.__file__=str(p);sys.modules[name]=m;exec(compile(raw,str(p),'exec'),vars(m))
   c.qualify(m,hashlib.sha256(raw).hexdigest())
   if decorator=='contextmanager':m.contextmanager=foreign
   else:
    fake=ModuleType('fake_context');fake.contextmanager=foreign;m.contextlib=fake
   try:c.qualify(m,hashlib.sha256(raw).hexdigest())
   except c.Refused as e:assert e.code=='LOADED_SOURCE'
   else:raise AssertionError('AST decorator alias accepted')
   finally:sys.modules.pop(name,None)
   cases.append('AST_'+decorator+'_alias_must_be_actual_qualified_factory')
 assert not calls;c.contextmanager_dependencies()
 print(json.dumps({'schema':'source_carrier_actual_context_factory_cases_r7_r5','tests':len(cases),'cases':cases,'foreign_factory_executed':False,'native':False,'production':False},indent=2))
if __name__=='__main__':main()
