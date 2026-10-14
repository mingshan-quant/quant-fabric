"""Same-class dispatch replacements; inert bodies only, no native/CP writes."""
import contextlib,io,json,runpy
from contextlib import redirect_stdout
from pathlib import Path
HERE=Path(__file__).absolute().parent
with redirect_stdout(io.StringIO()) as output:e=runpy.run_path(str(HERE/'loaded_decorators.py'))
assert json.loads(output.getvalue())['tests']==29
from qf_typed_migration_r2 import loaded,current,io as typed_io
cases=[]
def reject(name,fn):
    try:fn()
    except ValueError:cases.append({'name':name,'status':'EXPECTED_REJECTION'})
    else:raise AssertionError(name+'_accepted')
for klass,name in ((contextlib._GeneratorContextManager,'__enter__'),
                   (contextlib._GeneratorContextManager,'__exit__'),
                   (contextlib._GeneratorContextManagerBase,'__init__'),
                   (contextlib._GeneratorContextManagerBase,'_recreate_cm'),
                   (contextlib.ContextDecorator,'__call__'),
                   (contextlib.ContextDecorator,'_recreate_cm'),
                   (contextlib.AbstractContextManager,'__enter__')):
    original=vars(klass)[name]
    try:
        setattr(klass,name,lambda *args,**kwargs:None)
        reject(klass.__name__+'.'+name+'_context_helper_refuses',loaded.contextmanager_source)
        reject(klass.__name__+'.'+name+'_actual_current_refuses',current.sources)
        reject(klass.__name__+'.'+name+'_actual_IO_refuses',typed_io.sources)
    finally:setattr(klass,name,original)
original=contextlib._GeneratorContextManagerBase.__init__
prior=original.__defaults__
try:
    original.__defaults__=(None,)
    reject('same_original_constructor_defaults_changed',current.sources)
finally:original.__defaults__=prior
try:
    contextlib._GeneratorContextManager.__getattribute__=lambda self,key:None
    reject('injected_manager_dispatch_member',current.sources)
finally:del contextlib._GeneratorContextManager.__getattribute__
for checker in (loaded.contextmanager_source,current.sources,typed_io.sources):
    checker();cases.append({'name':'restored_'+checker.__module__+'.'+checker.__name__,'status':'PASS'})
print(json.dumps(dict(schema='stdlib_contextmanager_dispatch_author_r4',tests=len(cases),cases=cases,
 source_only=True,original_application_top_imports=False,CP_writes=False,native=False,Provider=False,
 independent_review=False),indent=2))
