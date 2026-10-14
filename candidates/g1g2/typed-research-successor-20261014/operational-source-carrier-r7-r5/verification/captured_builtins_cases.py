"""Same CodeType/globals with hidden captured builtins must refuse."""
import contextlib,functools,hashlib,json,sys
from pathlib import Path
from types import FunctionType
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_d_operational_source_carrier_v1 as c
cases=[];calls=[]
def forged(fn,module):
 before=vars(module)['__builtins__'];fake=dict(before)
 fake['exec']=lambda *a,**kw:calls.append('FOREIGN_EXEC')
 vars(module)['__builtins__']=fake
 try:return FunctionType(fn.__code__,vars(module),fn.__name__,fn.__defaults__,fn.__closure__)
 finally:vars(module)['__builtins__']=before
def main():
 pin=hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest()
 for cls,name in ((c.FixedSourceLoader,'exec_module'),(c.FixedSourceFinder,'find_spec')):
  fn=vars(cls)[name];replacement=forged(fn,c)
  assert replacement.__code__ is fn.__code__ and replacement.__globals__ is fn.__globals__ and replacement.__builtins__ is not fn.__builtins__
  setattr(cls,name,replacement)
  try:c.qualify(c,pin)
  except c.Refused as e:assert e.code=='IMPORT_IDENTITY'
  else:raise AssertionError(name+'_captured_fake_accepted')
  finally:setattr(cls,name,fn)
  cases.append(name+'_captured_builtins_refused_before_foreign_callback')
 fn=c.encoded;c.encoded=forged(fn,c)
 try:c.qualify(c,pin)
 except c.Refused as e:assert e.code=='LOADED_SOURCE'
 else:raise AssertionError('same-class function captured builtins accepted')
 finally:c.encoded=fn
 cases.append('same_generic_source_function_captured_builtins_refused')
 cls=contextlib._GeneratorContextManagerBase;fn=cls.__init__;cls.__init__=forged(fn,contextlib)
 try:c.contextmanager_dependencies()
 except c.Refused as e:assert e.code=='LOADED_SOURCE'
 else:raise AssertionError('context captured builtins accepted')
 finally:cls.__init__=fn
 cases.append('contextmanager_actual_helper_captured_builtins_refused')
 fn=functools.wraps;functools.wraps=forged(fn,functools)
 try:c.contextmanager_dependencies()
 except c.Refused as e:assert e.code=='LOADED_SOURCE'
 else:raise AssertionError('wraps captured builtins accepted')
 finally:functools.wraps=fn
 cases.append('functools_actual_helper_captured_builtins_refused')
 c.qualify(c,pin);c.contextmanager_dependencies();assert not calls
 print(json.dumps({'schema':'fixed_loader_captured_builtins_cases_r7_r3','tests':len(cases),'cases':cases,'foreign_callback_executed':False,'production':False,'native':False},indent=2))
if __name__=='__main__':main()
