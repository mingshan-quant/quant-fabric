"""Original reviewer counterexamples, qualified definitions only, no native/API."""
import contextlib,io,json,runpy,types
from contextlib import redirect_stdout
from pathlib import Path
HERE=Path(__file__).absolute().parent
with redirect_stdout(io.StringIO()) as output:
    e=runpy.run_path(str(HERE/'private_ft8_graph.py'))
assert json.loads(output.getvalue())['tests']==24
from qf_typed_migration_r2 import current,io as typed_io,loaded,finite_execution
cases=[]
def allow(name,fn):
    fn();cases.append({'name':name,'status':'PASS'})
def reject(name,fn):
    try:fn()
    except ValueError as error:
        cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':str(error)})
    else:raise AssertionError(name+'_accepted')
graph=e['graph'];base=e['base'];live=e['live'];owner=e['owner']
allow('actual_fixed_private_module',lambda:loaded.module(graph))
allow('actual_public_current_with_AST_declared_contexts',current.sources)
allow('actual_public_IO_with_AST_declared_contexts',typed_io.sources)
allow('private_declared_contextmanager_execution',lambda:loaded.module(finite_execution))
original=graph.scoped_import
try:
    graph.scoped_import=contextlib.contextmanager(original)
    reject('review_CE_ordinary_private_genuine_contextmanager',lambda:loaded.module(graph))
finally:graph.scoped_import=original
try:
    original.__wrapped__=None
    reject('review_CE_ordinary_private_wrapped_null',lambda:loaded.module(graph))
finally:del original.__wrapped__
original=base.ResearchDIO._validate_task
for checker in (current.sources,typed_io.sources):
    try:
        base.ResearchDIO._validate_task=contextlib.contextmanager(original)
        reject('review_CE_'+checker.__module__+'_ordinary_base_contextmanager',checker)
    finally:base.ResearchDIO._validate_task=original
    try:
        original.__wrapped__=None
        reject(checker.__module__+'_ordinary_base_wrapped_null',checker)
    finally:del original.__wrapped__
original=live.LiveResearchDIO.__init__
try:
    original.__wrapped__=None
    for checker in (current.sources,typed_io.sources):reject(checker.__module__+'_ordinary_live_wrapped_null',checker)
finally:del original.__wrapped__
# The wrapper is accepted only at the source declaration, and every mutable
# call boundary is independently checked. No wrapped generator is entered.
original=base.ResearchDIO.execution
try:
    base.ResearchDIO.execution=original.__wrapped__
    reject('declared_context_missing_wrapper',current.sources)
finally:base.ResearchDIO.execution=original
try:
    original.__defaults__=(None,)
    reject('wrapper_defaults_changed',current.sources)
finally:original.__defaults__=None
try:
    original.__kwdefaults__={'unexpected':None}
    reject('wrapper_kwdefaults_changed',current.sources)
finally:original.__kwdefaults__=None
inner=original.__wrapped__
try:
    inner.__wrapped__=None
    reject('nested_inner_wrapped_null',current.sources)
finally:del inner.__wrapped__
try:
    original.__wrapped__=None
    reject('wrapper_pointer_null_changed',current.sources)
finally:original.__wrapped__=inner
try:
    original.__closure__[0].cell_contents=lambda:None
    reject('wrapper_closure_pointer_changed',current.sources)
finally:original.__closure__[0].cell_contents=inner
try:
    base.contextmanager=lambda fn:fn
    reject('source_AST_decorator_binding_changed',current.sources)
finally:base.contextmanager=contextlib.contextmanager
stdlib=contextlib.contextmanager
try:
    contextlib.contextmanager=lambda fn:stdlib(fn)
    reject('stdlib_contextmanager_pointer_changed',current.sources)
finally:contextlib.contextmanager=stdlib
try:
    stdlib.__defaults__=(None,)
    reject('stdlib_contextmanager_defaults_changed',current.sources)
finally:stdlib.__defaults__=None
helper_code=original.__code__
try:
    original.__code__=contextlib.contextmanager(lambda:None).__code__.replace(co_name='changed_helper')
    reject('wrapper_helper_code_changed',current.sources)
finally:original.__code__=helper_code
try:
    fake=types.FunctionType(helper_code,{},closure=original.__closure__)
    functools_local=__import__('functools');functools_local.update_wrapper(fake,inner)
    base.ResearchDIO.execution=fake
    reject('wrapper_helper_globals_changed',current.sources)
finally:base.ResearchDIO.execution=original
inner_defaults=inner.__defaults__
try:
    inner.__defaults__=(None,)
    reject('inner_source_defaults_changed',current.sources)
finally:inner.__defaults__=inner_defaults
original_class=contextlib._GeneratorContextManager
try:
    contextlib._GeneratorContextManager=type('FakeGeneratorContext',(),{})
    reject('stdlib_helper_generator_dependency_changed',current.sources)
finally:contextlib._GeneratorContextManager=original_class
import functools
wrapper_defaults=functools.wraps.__defaults__
try:
    functools.wraps.__defaults__=((),())
    reject('stdlib_wraps_defaults_changed',current.sources)
finally:functools.wraps.__defaults__=wrapper_defaults
allow('restored_public_current',current.sources)
allow('restored_public_IO',typed_io.sources)
allow('restored_private_graph',lambda:loaded.module(graph))
print(json.dumps({'schema':'typed_loaded_AST_decorator_author_r3','tests':len(cases),'cases':cases,
 'original_reviewer_CEs_reused':4,'definition_fixture_cases_reused':24,
 'original_application_top_imports':False,'native':False,'API':False,'Provider':False,
 'Windows':False,'new_authority':False,'independent_review':False},indent=2))
