import contextlib,copy,hashlib,io,json,runpy,sys,types
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;C=B/'typed-ft8-parent-forward-r3';O=Path(__file__).absolute().parent
mr=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(mr).hexdigest()=='cc80986ab90376c09295c8bad7f5bcd5680ea57cd5b90d4323999438a471a0b3';manifest=json.loads(mr);rows=[]
for row in manifest['members']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
assert len(rows)==86 and sum(r['bytes'] for r in rows)==1101642
with contextlib.redirect_stdout(io.StringIO()) as out:e=runpy.run_path(str(C/'verification/loaded_decorators.py'))
author=json.loads(out.getvalue());assert author['tests']==29;(O/'AUTHOR_DECORATOR_REPLAY.json').write_text(out.getvalue());original=e['e'];graph=e['graph'];base=e['base'];current=e['current'];typed=e['typed_io'];loaded=e['loaded'];cases=[]
def passed(name,cond=True):assert cond,name;cases.append({'name':name,'status':'PASS'})
def reject(name,call):
 try:call()
 except ValueError:passed(name)
 else:raise AssertionError(name)
original_fn=graph.scoped_import
for name,value in [('genuine_context_on_ordinary',contextlib.contextmanager(original_fn)),('plain_wrapped_None',original_fn)]:
 try:
  graph.scoped_import=value
  if name=='plain_wrapped_None':value.__wrapped__=None
  reject('oldCE_loaded_'+name,lambda:loaded.module(graph))
 finally:
  graph.scoped_import=original_fn
  if name=='plain_wrapped_None':del value.__wrapped__
fn=base.ResearchDIO._validate_task
for name,checker in [('current',current.sources),('typed',typed.sources)]:
 try:base.ResearchDIO._validate_task=contextlib.contextmanager(fn);reject('oldCE_'+name+'_ordinary_base_wrapped',checker)
 finally:base.ResearchDIO._validate_task=fn
passed('restored_current_actual_declared_contexts',current.sources() is e['live'])
passed('restored_typed_actual_declared_contexts',typed.sources() is e['live'])
wrapper=base.ResearchDIO.execution;inner=wrapper.__wrapped__;saved_code=wrapper.__code__;saved_defaults=wrapper.__defaults__
for name,mutate,restore in [('extra_wrapper_attribute',lambda:setattr(wrapper,'arbitrary',1),lambda:delattr(wrapper,'arbitrary')),('ordinary_inner_wrapped_None',lambda:setattr(inner,'__wrapped__',None),lambda:delattr(inner,'__wrapped__')),('helper_extra_default',lambda:setattr(wrapper,'__defaults__',(None,)),lambda:setattr(wrapper,'__defaults__',saved_defaults))]:
 try:mutate();reject(name,current.sources)
 finally:restore()
# Exact helper dependency class identity alone does not seal its dispatch bodies.
klass=contextlib._GeneratorContextManager;enter=klass.__enter__
try:
 klass.__enter__=lambda self:'SYNTHETIC_UNQUALIFIED_ENTER'
 current.sources();loaded.contextmanager_source()
 @contextlib.contextmanager
 def inert_generator():yield 'ORIGINAL_VALUE'
 manager=inert_generator();value=manager.__enter__()
 passed('changed_generator_class_method_still_qualified_CE',value=='SYNTHETIC_UNQUALIFIED_ENTER')
 cases[-1]['status']='COUNTEREXAMPLE';cases[-1]['original_stdlib_source_unchanged']=True;cases[-1]['actual_stdlib_pointer_and_helper_code_unchanged']=True
finally:klass.__enter__=enter
passed('restored_contextmanager_class_and_current',current.sources() is e['live'])
(O/'SOURCE_READBACK.json').write_text(json.dumps({'manifest_sha256':hashlib.sha256(mr).hexdigest(),'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'rows':rows},indent=2)+'\n')
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps({'schema':'independent_typed_decorator_forward_r3','cases':cases,'tests':len(cases),'old_four_CEs_refused':True,'new_stdlib_dependency_CEs':1,'native':False,'application_constructor':False,'original_CP_context_entered':False,'production':False,'candidate_source_changed':False},indent=2)+'\n')
print(json.dumps({'old_four_CEs_refused':True,'new_dependency_CE':1,'tests':len(cases)}))
