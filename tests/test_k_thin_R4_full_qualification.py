"""Actual six RUN517 modules through full entry source-check, owned tempFS.

Only host/euid/external entry marker and local physical root are fixtures.
Original modules/functions/defaults/Loader/profile checks run without stubs.
No live Scope/Registry/task/business function may execute; no key/network/write.
"""
from pathlib import Path
import ast
import contextlib
import hashlib
import importlib
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tempfile
from unittest.mock import patch

W=Path(__file__).resolve().parents[1]
D=W/'tools/root_ops/owned_governed_thin_bridge/r4'
O=D.parent
R=O.parent
_stage=tempfile.TemporaryDirectory(prefix='R4-frozen-Source-rebuild-')
_builder_path=W/'tools/source_build/owned_v2/rebuild_k_published_RUN101.py'
_bs=importlib.util.spec_from_file_location('_R4_ci_Source_rebuild',_builder_path)
_b=importlib.util.module_from_spec(_bs);_bs.loader.exec_module(_b)
BASE=Path(_stage.name).resolve()/'prepared'
_b.rebuild(W,BASE)
shutil.copyfile(BASE/'RUN/profile.json',BASE/'profile.json')
SOURCE=D/'generated/observer_owned_governed_entry.Source.py'
raw=SOURCE.read_bytes()
profile=json.loads((BASE/'profile.json').read_bytes())
rows=[];denials=[];business=[]
with tempfile.TemporaryDirectory(prefix='actual-six-sourcecheck-')as temporary:
    root=Path(temporary).resolve()
    shutil.copytree(BASE,root,dirs_exist_ok=True)
    spec=importlib.util.spec_from_file_location('owned_r4_entry',SOURCE)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    own=root/m.ENTRY_REL;own.parent.mkdir(parents=True);own.write_bytes(raw)
    main=root/m.MAIN_REF['path'];main.parent.mkdir(parents=True)
    shutil.copyfile(W/'runtime/api/main.py',main)
    original=root/m.ORIGINAL_REL;original.parent.mkdir(parents=True)
    shutil.copyfile(W/'runtime/hub/observer_candidate_bridge.py',original)
    m.ROOT=root;m.__file__=str(own);m._QF_VERIFIED_SOURCE_SHA=hashlib.sha256(raw).hexdigest()
    staged_profile=root/m.PROFILE_REL
    staged_profile.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(BASE/'profile.json',staged_profile)
    loader_spec=importlib.util.spec_from_file_location('_actual_sourcecheck_profile_loader',root/profile['source_directory']/'research_run_profile.py')
    loader=importlib.util.module_from_spec(loader_spec);loader_spec.loader.exec_module(loader)
    os.environ.pop('QF_ROOT',None)
    def audit(event,args):
        if event=='open':
            path,mode,flags=args
            if type(path)in(str,bytes)and os.fsdecode(path).rsplit('/',1)[-1]in{'.env','canonical_delivery_acceptance.key','worker_node_credentials.json'}:
                denials.append('SECRET');raise PermissionError('SECRET_DENIED')
            if type(mode)is str and any(c in mode for c in 'wax+')or type(flags)is int and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
                denials.append('WRITE');raise PermissionError('WRITE_DENIED')
        if event.startswith(('socket.','subprocess.'))or event in{'os.system','os.exec','os.posix_spawn'}:
            denials.append('NETWORK_CHILD');raise PermissionError('NETWORK_CHILD_DENIED')
    def trace(frame,event,arg):
        if event=='call' and frame.f_globals.get('__name__')in{'research_deterministic_grant','research_program_controller','safe_task_ingestion'} and frame.f_code.co_name in{'delegation','observer_candidate','ingest_tasks','issue','register','observe','activate_next'}:
            business.append(frame.f_code.co_name);raise PermissionError('BUSINESS_FUNCTION_FORBIDDEN')
    sys.addaudithook(audit);sys.setprofile(trace)
    loader.install(root,profile,profile['profiles']['control'])
    loaded=importlib.import_module('qf_typed_migration_r2.loaded')
    controller=importlib.import_module('research_program_controller')
    gate=importlib.import_module('worker_dispatch_gate')
    with patch.object(os,'geteuid',return_value=0),patch.object(socket,'gethostname',return_value='cloud-hub-01'):
        output=io.StringIO()
        with patch.object(sys,'argv',[str(own),'--source-check']),contextlib.redirect_stdout(output):
            assert m.main()==0
        value=json.loads(output.getvalue())
        assert value['status']=='SOURCE_QUALIFIED_NO_LIVE_SCOPE_OR_TASK_CALL'
        rows.append('actual_complete_qualified_sources_and_main_sourcecheck_all_six')
        def refuses(label,mutation):
            restore=mutation()
            try:
                try:m.qualified_sources()
                except ValueError as error:rows.append(label+':'+str(error))
                else:raise AssertionError(label+' accepted')
            finally:restore()
        def attr(obj,name,value):
            before=getattr(obj,name);setattr(obj,name,value)
            return lambda:setattr(obj,name,before)
        refuses('wrong_controller_root_default',lambda:attr(controller.validate_registered_task,'__defaults__',(Path('/wrong'),)))
        refuses('same_value_different_default_object',lambda:attr(controller.validate_registered_task,'__defaults__',(Path('/opt/quant-fabric'),)))
        refuses('wrong_controller_root_global',lambda:attr(controller,'ROOT',Path('/wrong')))
        refuses('wrong_kw_default',lambda:attr(controller.validate_registered_task,'__kwdefaults__',{'allow_materialized':True}))
        wrong=list(gate.evaluate_worker_dispatch.__defaults__);wrong[4]=Path('/wrong')
        refuses('wrong_gate_path_default',lambda:attr(gate.evaluate_worker_dispatch,'__defaults__',tuple(wrong)))
        wrong=list(gate.evaluate_worker_dispatch.__defaults__);wrong[2]=True
        refuses('wrong_gate_other_default',lambda:attr(gate.evaluate_worker_dispatch,'__defaults__',tuple(wrong)))
        refuses('later_unrelated_body_still_checked',lambda:attr(controller.observer_candidate,'__code__',(lambda:None).__code__))
        refuses('wrapped_root_default',lambda:attr(controller.admission_guard.__wrapped__,'__defaults__',(Path('/wrong'),)))
        def wrong_context_code():
            captured=None
            def changed(*args,**kwargs):return captured
            return changed.__code__
        refuses('contextmanager_wrapper_body',lambda:attr(controller.admission_guard,'__code__',wrong_context_code()))
        output=io.StringIO()
        with patch.object(sys,'argv',[str(own),'--source-check']),contextlib.redirect_stdout(output):assert m.main()==0
        rows.append('complete_sourcecheck_still_passes_after_restoration')
    assert not denials and not business
    sys.setprofile(None)
print(json.dumps({'schema':'actual_complete_RUN517_R4_sourcecheck_default_compatibility_local_v1',
    'checks':rows,'passed':len(rows),'denials':denials,'business_function_calls':business,
    'metadata':'EXPLICIT_LOCAL_HOST_UID_ENTRY_MARKER_AND_PHYSICAL_ROOT_FIXTURES',
    'module_function_or_Loader_stubs':False,'Root_or_native_authority_proven':False},sort_keys=True))
