"""Source-only 7754 diagnostic review. No Worker entry/effect/native is executed."""
import ast
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import FunctionType, SimpleNamespace

sys.dont_write_bytecode=True
BASE=Path('/workspace/typed-research-successor-20261014')
NEW=BASE/'operational-diagnostic-r1'
sys.path.insert(0,str(NEW/'runtime'))
import qf_d_operational_diagnostic_v1 as diagnostic
cases=[]
def passed(name):cases.append({'case':name,'status':'PASS'})
def sha(raw):return hashlib.sha256(raw).hexdigest()

reception=json.loads((BASE/'inputs/actual7754-ff854e2/RECEPTION.json').read_bytes())
for row in reception['files']:
    raw=(BASE/'inputs/actual7754-ff854e2'/row['path']).read_bytes()
    assert len(raw)==row['bytes'] and sha(raw)==row['sha256']
    assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==row['git_blob_sha1']
passed('ACTUAL7754_12_ORIGINAL_BYTE_IDENTITIES_READ_ONLY')

dependencies=json.loads((NEW/'metadata/SOURCE_DEPENDENCIES.json').read_bytes())
effects_denied=[]
def audit(event,args):
    if event in ('subprocess.Popen','socket.connect','os.system','os.exec','ctypes.dlopen'):
        effects_denied.append(event)
        raise RuntimeError('source_probe_native_or_external_effect_denied')

# Import ctypes before audit: loading its stdlib implementation is not a Windows
# native effect. No WinDLL/function is called; later dlopen is denied.
import ctypes
with tempfile.TemporaryDirectory(prefix='operational-source-closure-') as tmp:
    directory=Path(tmp).resolve()
    for row in dependencies['members']:
        raw=(BASE/'frozen/runtime277'/row['source']).read_bytes()
        assert len(raw)==row['size_bytes'] and sha(raw)==row['sha256']
        target=directory/row['target'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    for name in ('qf_d_finite_positive_operational_config_v6.py','qf_d_operational_diagnostic_v1.py'):
        shutil.copyfile(NEW/'runtime'/name,directory/name)
    sys.path.insert(0,str(directory));sys.addaudithook(audit)
    actual=importlib.import_module('qf_d_finite_positive_operational_config_v6')
    positive=actual.positive
    assert actual.source_identity()==sha((NEW/'runtime/qf_d_finite_positive_operational_config_v6.py').read_bytes())
    before={p:p.read_bytes() for p in directory.rglob('*') if p.is_file()}
    probe=actual.diagnose_source()
    assert probe['status']=='SOURCE_CHECKS_ONLY' and probe['D_initialization_effect_attempted'] is False
    assert not probe['admission_issued'] and not probe['execution_eligible']
    assert before=={p:p.read_bytes() for p in directory.rglob('*') if p.is_file()}
    assert not effects_denied
    passed('REAL_61_DEPENDENCY_LOAD_CODE_AST_PROBE_NO_WORKER_OR_EFFECT')

    codes=actual.CONFIG_CODES
    old_raw=(BASE/'frozen/runtime277/candidate/runtime/d_finite_existing_slots_r1/qf_d_finite_positive_operational_config_v5.py').read_bytes()
    literal={n.args[1].value for n in ast.walk(ast.parse(old_raw)) if isinstance(n,ast.Call)
        and isinstance(n.func,ast.Name) and n.func.id=='need' and len(n.args)>1
        and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is str}
    assert literal==codes and len(codes)==34
    for code in codes:
        error=ValueError('D_positive_bootstrap:config_v2:'+code)
        result=actual.held_result(error)
        assert result['details']['source_layer']=='CONFIG_ADAPTER' and result['details']['predicate']==code
    passed('ALL34_ORIGINAL_CONFIG_CODES_EXACT_FINITE_MAPPING')
    secret=ValueError('D_positive_bootstrap:config_v2:SECRET_PATH_TOKEN_ARGV')
    result=actual.held_result(secret)
    assert 'SECRET' not in json.dumps(result) and result['details']['predicate']=='UNMAPPED'
    assert result['details']['stage']=='UNAVAILABLE' and result['details']['effect_boundary_entered'] is None
    passed('UNKNOWN_CONFIG_SUFFIX_AND_MISSING_PROOF_NOT_EXPORTED_OR_ZERO')

    new_run=next(n for n in ast.parse((NEW/'runtime/qf_d_finite_positive_operational_config_v6.py').read_bytes()).body
                 if isinstance(n,ast.FunctionDef) and n.name=='run')
    def wrapper(entry_factory):
        namespace={'diagnostic':diagnostic,'source_identity':lambda:None,'positive':positive,
                   'FunctionType':FunctionType,'_entry_body':entry_factory}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[deepcopy(new_run)],type_ignores=[])),'exact_new_run_source','exec'),namespace)
        return namespace['run']
    def inert_entry(recorder,primary,cleanup_inner,cleanup_outer):
        class Inner:
            def __enter__(self):return self
            def __exit__(self,*a):
                if cleanup_inner is not None:raise cleanup_inner
        class Outer:
            def __enter__(self):return self
            def __exit__(self,*a):
                if cleanup_outer is not None:raise cleanup_outer
        def package(*a):
            if primary is not None:raise primary
        fn=ast.parse('def entry(worker,task):\n    with outer():\n        with inner():\n            stage.package(worker,task)\n    return None\n').body[0]
        namespace={'outer':Outer,'inner':Inner,'stage':SimpleNamespace(package=package),'_diagnostic_recorder':recorder}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)],type_ignores=[])),'inert_nested_custody','exec'),namespace)
        return namespace['entry']
    for name,error in [('REGULAR_FIRST',ValueError('INERT_PRIMARY')),('FALSEY_FIRST',type('FalseyFirst',(ValueError,),{'__bool__':lambda self:False})('INERT_PRIMARY'))]:
        run=wrapper(lambda r,error=error:inert_entry(r,error,OSError('INNER_CLEANUP'),OSError('OUTER_CLEANUP')))
        worker=SimpleNamespace();task={'task_id':'SYNTHETIC'}
        try:run(worker,task)
        except BaseException as observed:
            assert observed is error and diagnostic.valid(observed).stage=='PACKAGE'
            assert getattr(observed,positive.FAILURE_FIELD).preserved is True
            passed('NESTED_CLEANUP_PRESERVES_'+name+'_WITH_REAL_POSITIVE_RUN')
        else:raise AssertionError('failure accepted')

    # The ORIGINAL positive.run's selected primary takes precedence over the
    # recorder's different escaping exception. Constructor/CP effects are not run.
    for mode in ('CAPTURE','PHASE'):
        primary=ValueError('INERT_ORIGINAL_CHOSEN');escaping=OSError('INERT_ESCAPING_CLEANUP')
        worker=SimpleNamespace();task={'task_id':'SYNTHETIC'}
        if mode=='CAPTURE':
            capture=object.__new__(positive.authority.Capture);capture.task=task;capture.first_error=primary
            setattr(worker,positive.authority.FIELD,capture)
        else:
            phase=object.__new__(positive.PositivePhase);phase.task=task;phase.first_error=primary
            setattr(worker,'_d_positive_bootstrap_phase',phase)
            completion=object.__new__(positive.Completion);completion.phase=phase
            setattr(worker,'_d_positive_bootstrap_completion',completion)
        def entry_factory(recorder):
            def entry(worker,task):
                recorder.capture(escaping,'CLEANUP');raise escaping
            return entry
        try:wrapper(entry_factory)(worker,task)
        except BaseException as observed:
            assert observed is primary
            proof=diagnostic.valid(primary);assert proof is not None and proof.stage=='UNAVAILABLE'
            assert getattr(primary,positive.FAILURE_FIELD).preserved is True
            if mode=='PHASE':assert not hasattr(worker,'_d_positive_bootstrap_completion')
            passed('ORIGINAL_'+mode+'_PRIMARY_NOT_OVERRIDDEN_NO_FALSE_ORIGIN_STAGE')
        else:raise AssertionError('failure accepted')

    cleanup=OSError('INERT_CLEANUP_ONLY')
    run=wrapper(lambda r:inert_entry(r,None,cleanup,OSError('SECOND_CLEANUP')))
    try:run(SimpleNamespace(),{'task_id':'SYNTHETIC'})
    except BaseException as observed:
        assert observed is cleanup and diagnostic.valid(cleanup).stage=='CLEANUP'
        passed('CLEANUP_ONLY_FIRST_PRESERVED')
    else:raise AssertionError('cleanup accepted')

    @contextmanager
    def custody():yield None
    fn=ast.parse('def entry():\n    with custody():\n        pass\n    phase.pins()\n    return None\n').body[0]
    recorder=diagnostic.Recorder();terminal=ValueError('INERT_TERMINAL')
    def terminal_refuse():raise terminal
    namespace={'custody':custody,'phase':SimpleNamespace(pins=terminal_refuse),'_diagnostic_recorder':recorder}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)],type_ignores=[])),'terminal_stage_fixture','exec'),namespace)
    try:namespace['entry']()
    except ValueError:pass
    assert diagnostic.valid(terminal).stage=='TERMINAL'
    passed('POST_CUSTODY_SOURCE_FAILURE_IS_TERMINAL_NOT_SELECTOR')

    fn=ast.parse('def entry():\n    with custody():\n        result = _initialize_then_configure(phase,disk,changed)\n    return result\n').body[0]
    error=OSError('INERT_BEFORE_REAL_D_WRITE');recorder=diagnostic.Recorder()
    def initialize(*a):raise error
    namespace={'custody':custody,'phase':None,'disk':{},'changed':b'','_initialize_then_configure':initialize,'_diagnostic_recorder':recorder}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)],type_ignores=[])),'effect_boundary_fixture','exec'),namespace)
    try:namespace['entry']()
    except OSError:pass
    value=actual.held_result(error)['details']
    assert value['effect_boundary_entered'] is True and value['D_initialization_effect_attempted'] is None
    assert value['stage']=='INITIALIZE_CONFIGURE'
    passed('SOURCE_CALL_BOUNDARY_NOT_ACTUAL_PHYSICAL_D_PROOF')

print(json.dumps({'schema':'independent_operational_diagnostic_source_checks_r1','cases':cases,
 'native_effect_executed':False,'actual_worker_run':False,'production_changed':False,
 'boundary_doubles':['nested custody/lock contexts','package failure only','original typed phase/capture allocated by __new__ without constructor','inert initializer'],
 'actual_source_checks':['61 original hashes/read-only imports','new source_identity/diagnose_source','original positive.run function','34 source literal codes'],
 'historical7754_unchanged':True},indent=2))
