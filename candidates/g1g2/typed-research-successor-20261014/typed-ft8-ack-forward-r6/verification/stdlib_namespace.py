"""Actual standard dispatcher global lookup counterexamples; inert generators."""
import contextlib,functools,io,json,runpy,types
from contextlib import redirect_stdout
from pathlib import Path
HERE=Path(__file__).absolute().parent
with redirect_stdout(io.StringIO()) as output:e=runpy.run_path(str(HERE/'loaded_decorators.py'))
assert json.loads(output.getvalue())['tests']==29
from qf_typed_migration_r2 import loaded,current,io as typed_io
cases=[]
def reject(name,call):
    try:call()
    except ValueError:cases.append({'name':name,'status':'EXPECTED_REJECTION'})
    else:raise AssertionError(name+'_accepted')
for name,replacement in [('next',lambda value:'INERT'),('getattr',lambda *args:None),
                          ('RuntimeError',ValueError),('isinstance',lambda *args:False)]:
    assert name not in vars(contextlib)
    try:
        setattr(contextlib,name,replacement)
        reject('module_builtin_shadow_'+name+'_helper',loaded.contextmanager_source)
        reject('module_builtin_shadow_'+name+'_current',current.sources)
        reject('module_builtin_shadow_'+name+'_IO',typed_io.sources)
    finally:delattr(contextlib,name)
original=functools.partial
try:
    functools.partial=lambda *args,**kwargs:None
    reject('functools_wraps_partial_binding_changed',current.sources)
finally:functools.partial=original
# Same physical source, original CodeType, globals pointer and class remain.
# FunctionType captures the wrong builtin namespace during its creation.
original=contextlib._GeneratorContextManager.__enter__
old=contextlib.__dict__['__builtins__']
try:
    contextlib.__dict__['__builtins__']={'next':lambda value:'INERT'}
    counterfeit=types.FunctionType(original.__code__,vars(contextlib),'__enter__')
finally:contextlib.__dict__['__builtins__']=old
try:
    contextlib._GeneratorContextManager.__enter__=counterfeit
    reject('same_code_and_globals_counterfeit_builtins',current.sources)
finally:contextlib._GeneratorContextManager.__enter__=original
called=[]
def generator():
    called.append('ACTUAL_STANDARD_ENTER')
    yield 'ORIGINAL'
manager=contextlib.contextmanager(generator)()
assert manager.__enter__()=='ORIGINAL' and called==['ACTUAL_STANDARD_ENTER']
assert manager.__exit__(None,None,None) is False
cases.append({'name':'real_restored_standard_manager_enter_exit','status':'PASS'})
for check in (loaded.contextmanager_source,current.sources,typed_io.sources):
    check();cases.append({'name':'restored_'+check.__name__,'status':'PASS'})
print(json.dumps(dict(schema='stdlib_contextmanager_namespace_author_r5',tests=len(cases),cases=cases,
 inert_synthetic_generator_only=True,native=False,Provider=False,application_initializers=False,
 production=False,new_authority=False,independent_review=False),indent=2))
