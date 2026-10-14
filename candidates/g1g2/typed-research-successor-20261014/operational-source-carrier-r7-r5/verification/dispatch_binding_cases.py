import hashlib,json,sys,types
from pathlib import Path
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_d_operational_source_carrier_v1 as c
cases=[]
def refused(name,change,restore):
 change()
 try:c.qualify(c,hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest())
 except c.Refused as e:assert e.code=='IMPORT_IDENTITY'
 else:raise AssertionError(name+'_accepted')
 finally:restore()
 cases.append(name)
def main():
 c.qualify(c,hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest())
 for cls in (c.FixedSourceLoader,c.FixedSourceFinder):
  old=cls.__getattribute__
  def foreign(self,key):raise AssertionError('foreign dispatch reached')
  refused(cls.__name__+'_foreign_getattribute_rejected',lambda:setattr(cls,'__getattribute__',foreign),lambda:delattr(cls,'__getattribute__'))
  refused(cls.__name__+'_extra_member_rejected',lambda:setattr(cls,'foreign',lambda:None),lambda:delattr(cls,'foreign'))
  method=cls.__init__;old_defaults=method.__defaults__
  refused(cls.__name__+'_changed_defaults_rejected',lambda:setattr(method,'__defaults__',(None,)),lambda:setattr(method,'__defaults__',old_defaults))
  refused(cls.__name__+'_wrapped_metadata_rejected',lambda:setattr(method,'__wrapped__',method),lambda:delattr(method,'__wrapped__'))
 loader=c.FixedSourceLoader('known',Path('/synthetic-only'), '0'*64)
 loader.exec_module=lambda module:None
 try:c.fixed_import_instance(loader,c.FixedSourceLoader,('name','path','sha'))
 except c.Refused as e:assert e.code=='IMPORT_IDENTITY'
 else:raise AssertionError('instance callback accepted')
 cases.append('loader_instance_dispatch_shadow_rejected')
 finder=c.FixedSourceFinder(Path('/synthetic-only'));finder.find_spec=lambda *a:None
 try:c.fixed_import_instance(finder,c.FixedSourceFinder,('package','thread'))
 except c.Refused as e:assert e.code=='IMPORT_IDENTITY'
 else:raise AssertionError('finder instance callback accepted')
 cases.append('finder_instance_dispatch_shadow_rejected')
 c.qualify(c,hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest())
 print(json.dumps({'schema':'source_carrier_r7_r2_dispatch_binding_cases','tests':len(cases),'cases':cases,'foreign_callback_executed':False,'source_only':True},indent=2))
if __name__=='__main__':main()
