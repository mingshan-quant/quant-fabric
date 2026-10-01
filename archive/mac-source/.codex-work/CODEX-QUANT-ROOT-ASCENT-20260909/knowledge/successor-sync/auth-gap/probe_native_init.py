#!/usr/bin/env python3
"""Offline native loader/resolver shape probe. All I/O writes/network denied."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import inspect_auth_shape as audit

BODY=r'''
import os,io,contextlib,signal,datetime,collections,ast,typing,logging,types,hashlib
signal.alarm(25)
identity()
root=Path('/opt/quant-fabric');home=root/'09_configs/hermes';runtime=root/'06_services/hermes/hermes-agent'
os.environ['HERMES_HOME']=str(home)
sys.path.insert(0,str(runtime.resolve()))
blocked=collections.Counter()
def guard(event,args):
    denied=False
    if event=='open':
        path,mode,flags=args
        denied=bool(isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if path==os.devnull: denied=False
    elif event=='os.mkdir':
        # Existing-directory mkdir is allowed to raise EEXIST: it cannot change a directory.
        denied=not Path(args[0]).is_dir()
    elif event.startswith('socket.') or event in {'subprocess.Popen','os.system','os.exec','os.posix_spawn',
        'os.chmod','os.chown','os.remove','os.unlink','os.rmdir','os.rename','os.link','os.symlink','os.truncate'}:
        denied=True
    if denied:
        blocked[event]+=1
        raise PermissionError('OFFLINE_AUDIT_DENIED')
sys.addaudithook(guard)
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host_identity_verified':True,
    'model_calls':0,'hub_writes':0,'network_permitted':False,'credential_values_retained':False}
stage='native_loader_import'
def fields(obj):
    return {k:{'present':k in obj,'nonempty':bool(obj.get(k))} for k in ['provider','default','model','base_url','api_key','api_mode','source']}
def runtime_shape(obj):
    return {'fields':fields(obj),'auth_key_is_native_placeholder':obj.get('api_key') in ('no-key-required','not-needed','dummy'),
        'key_matching_existing_environment_names':sorted(k for k in os.environ
        if k.endswith(('_API_KEY','_TOKEN')) and os.environ[k] and obj.get('api_key')==os.environ[k])}
try:
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
        from hermes_cli.env_loader import load_hermes_dotenv
        stage='native_dotenv_load'
        before=set(os.environ)
        paths=load_hermes_dotenv(project_env=runtime.resolve()/'.env')
        result['loaded_environment_file_paths']=[str(p) for p in paths]
        result['added_environment_key_names']=sorted(set(os.environ)-before)
        result['auth_key_presence_after_native_load']={k:bool(os.environ.get(k)) for k in ['DEEPSEEK_API_KEY','OPENAI_API_KEY','OPENROUTER_API_KEY']}
        result['home_still_expected']=os.environ.get('HERMES_HOME')==str(home)
        stage='native_config_load'
        from hermes_cli.config import load_config
        cfg=load_config();mcfg=cfg.get('model') or {}
        result['effective_model_fields']=fields(mcfg) if isinstance(mcfg,dict) else {'mapping':False}
        stage='native_gateway_resolver'
        from hermes_cli.runtime_provider import resolve_runtime_provider,resolve_requested_provider
        requested=resolve_requested_provider()
        result['gateway_requested_provider_matches_existing_env']=requested==os.environ.get('HERMES_INFERENCE_PROVIDER')
        gateway=resolve_runtime_provider()
        result['gateway_resolver_shape']=runtime_shape(gateway)
        stage='native_cli_startup_route'
        from hermes_cli.config import split_model_config_default
        from utils import base_url_host_matches,base_url_hostname,fast_safe_load
        source=(runtime/'cli.py').read_bytes()
        result['native_cli_source_sha256']=hashlib.sha256(source).hexdigest()
        assert result['native_cli_source_sha256']=='3b83554934147cb48048624d4ac69f5b6b9a61368b59e68f518e776890dd7b57'
        names={'_cli_config_defaults','_merge_file_config','load_cli_config','_mirror_config_to_env','_normalize_moa_model'}
        constants={'_TERMINAL_ENV_MAPPINGS','_AUXILIARY_TASK_ENV','_CWD_PLACEHOLDERS'}
        selected=[]
        for node in ast.parse(source).body:
            if isinstance(node,ast.FunctionDef) and node.name in names: selected.append(node)
            if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in node.targets): selected.append(node)
            if isinstance(node,ast.ClassDef) and node.name=='HermesCLI':
                selected.extend(n for n in node.body if isinstance(n,ast.FunctionDef) and n.name=='_init_model_and_provider')
        namespace={'os':os,'json':json,'Path':Path,'Dict':typing.Dict,'Any':typing.Any,'Optional':typing.Optional,
            'logger':logging.getLogger('offline-shape'),'_hermes_home':home,'__file__':str(runtime/'cli.py'),
            'fast_safe_load':fast_safe_load,'base_url_host_matches':base_url_host_matches,'base_url_hostname':base_url_hostname,
            '_split_model_config_default':split_model_config_default}
        exec(compile(ast.Module(body=selected,type_ignores=[]),str(runtime/'cli.py'),'exec'),namespace)
        namespace['CLI_CONFIG']=namespace['load_cli_config']()
        result['cli_config_model_fields']=fields(namespace['CLI_CONFIG']['model'])
        result['provider_request_is_synthesized_default']=(not isinstance(mcfg,dict) and namespace['CLI_CONFIG']['model'].get('provider')=='auto')
        obj=types.SimpleNamespace()
        namespace['_init_model_and_provider'](obj,None,None,None,None)
        result['cli_requested_provider_is_auto']=obj.requested_provider=='auto'
        result['cli_requested_provider_matches_gateway']=obj.requested_provider==requested
        result['cli_model_matches_existing_inference_model']=obj.model==os.environ.get('HERMES_INFERENCE_MODEL')
        stage='native_cli_resolver'
        cli=resolve_runtime_provider(requested=obj.requested_provider,explicit_api_key=obj._explicit_api_key,
            explicit_base_url=obj._explicit_base_url)
        result['cli_resolver_shape']=runtime_shape(cli)
        result['cli_gateway_resolver_same']={k:cli.get(k)==gateway.get(k) for k in ['provider','api_key','base_url','api_mode']}
        stage='native_cli_existing_provider_argument'
        fixed=types.SimpleNamespace()
        namespace['_init_model_and_provider'](fixed,None,requested,None,None)
        fixed_runtime=resolve_runtime_provider(requested=fixed.requested_provider,explicit_api_key=fixed._explicit_api_key,
            explicit_base_url=fixed._explicit_base_url)
        result['explicit_existing_provider_matches_gateway']=fixed.requested_provider==requested
        result['explicit_existing_provider_shape']=runtime_shape(fixed_runtime)
        result['explicit_existing_provider_gateway_same']={k:fixed_runtime.get(k)==gateway.get(k) for k in ['provider','api_key','base_url','api_mode']}
        result['explicit_existing_provider_model_unchanged']=fixed.model==obj.model
        stage='completed'
except Exception as exc:
    result['error_class']=type(exc).__name__
result['last_stage']=stage
result['blocked_effect_counts']=dict(blocked)
result['probe_scope']='Native initialization/credential resolution only; no AIAgent or inference call. Blocked effects can limit representativeness.'
print(json.dumps(result))
'''

if __name__=='__main__':
    prefix=audit.code().split(audit.PROBE)[0]
    p=subprocess.run(audit.SSH,input=prefix+BODY,text=True,capture_output=True,timeout=40)
    if p.returncode or len(p.stdout)>65536:
        print(json.dumps({'status':'OFFLINE_NATIVE_PROBE_FAILED','model_calls':0}));raise SystemExit(3)
    result=json.loads(p.stdout)
    audit.write_json(HERE/'native_init_shape.json',result)
    print(json.dumps(result,indent=2))
