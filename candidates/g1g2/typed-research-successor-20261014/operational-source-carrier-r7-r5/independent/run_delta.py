import ast,builtins,contextlib,hashlib,json,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;B=O.parent;C=B/'operational-source-carrier-r7-r5'
sys.path.insert(0,str(C/'runtime'))
import qf_d_operational_source_carrier_v1 as c
M='0863161a2d2965b4382285d11d8c14bfa57b7ff18ee0e0a0be17d7792801c36c'
def readback():
 raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
 m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
 for r in rows:
  z=(C/r['path']).read_bytes()
  assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256']
  assert hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==r['git_blob_sha1']
 assert len(rows)==57 and sum(r['bytes'] for r in rows)==240058
 return {'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'manifest_sha256':M,'all_size_sha_gitblob_match':True}
before=readback();cases=[];events=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def reject(name,call):
 try:call()
 except c.Refused as e:assert e.code=='LOADED_SOURCE';passed(name)
 else:raise AssertionError(name+'_accepted')
original=contextlib.contextmanager
c.contextmanager_dependencies();passed('actual_source_factory_and_manager_dependencies_qualify')
def foreign(fn):events.append('FOREIGN_FACTORY');return original(fn)
contextlib.contextmanager=foreign
try:
 reject('foreign_factory_rejected_without_callback',c.contextmanager_dependencies)
 prior=tuple(sys.meta_path)
 reject('cold_graph_factory_rejected_before_finder_or_import',lambda:c.import_fixed_sources(C/'runtime'))
 assert tuple(sys.meta_path)==prior
finally:contextlib.contextmanager=original
assert not events
for attr,bad in [('__defaults__',(None,)),('__kwdefaults__',{'fn':None})]:
 old=getattr(original,attr);setattr(original,attr,bad)
 try:reject('factory_'+attr+'_drift_rejected',c.contextmanager_dependencies)
 finally:setattr(original,attr,old)
original.__wrapped__=original
try:reject('factory_foreign_plainmetadata_rejected',c.contextmanager_dependencies)
finally:del original.__wrapped__
real=c.__builtins__;fake=dict(vars(builtins),isinstance=lambda *a:False)
contextlib.__builtins__=fake
forged=types.FunctionType(original.__code__,vars(contextlib),original.__name__,original.__defaults__,original.__closure__)
contextlib.__builtins__=real
contextlib.contextmanager=forged
try:reject('factory_actual_captured_builtins_pointer_rejected',c.contextmanager_dependencies)
finally:contextlib.contextmanager=original
with tempfile.TemporaryDirectory() as d:
 for i,deco in enumerate(('contextmanager','contextlib.contextmanager')):
  name='review_factory_delta_'+str(i);p=Path(d)/(name+'.py')
  raw=('from contextlib import contextmanager\nimport contextlib\n@'+deco+'\ndef owned():\n yield 1\n').encode();p.write_bytes(raw)
  m=types.ModuleType(name);m.__file__=str(p);sys.modules[name]=m
  try:
   exec(compile(raw,str(p),'exec'),vars(m));pin=hashlib.sha256(raw).hexdigest()
   c.qualify(m,pin)
   with m.owned() as value:assert value==1
   passed('actual_'+deco+'_alias_and_real_wrapper_positive')
   if i==0:m.contextmanager=foreign
   else:
    alias=types.ModuleType('review_foreign_contextlib');alias.contextmanager=original;m.contextlib=alias
   reject('same_wrapper_with_'+deco+'_rolebinding_drift_rejected',lambda:c.qualify(m,pin))
  finally:sys.modules.pop(name,None)
assert not events;passed('all_foreign_factory_callbacks_absent')
path='runtime/qf_d_operational_source_carrier_v1.py'
def bodies(directory):
 return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse((directory/path).read_bytes()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
a=bodies(B/'operational-source-carrier-r7-r4');z=bodies(C)
changed=sorted(k for k in a.keys()|z.keys() if a.get(k)!=z.get(k))
assert changed==['contextmanager_dependencies','function','import_fixed_sources']
passed('only_three_factory_rolebinding_functions_changed_from_reviewed_r4')
c.qualify(c,hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest());passed('restored_actual_carrier_source_qualifies')
after=readback();assert before==after
result={'schema':'independent_source_carrier_factory_delta_r7_r5','actual_utc':datetime.now(timezone.utc).isoformat(),'status':'PASS','checks':len(cases),'cases':cases,'ast_changed_functions':changed,'foreign_callbacks':events,'native':False,'production':False,'source_changed':False,'scratch_only':True}
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps({'before':before,'after':after},indent=2)+'\n')
print(json.dumps({'status':'PASS','checks':len(cases)}))
