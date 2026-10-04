"""Versioned single-process SDK child inside original native capture. No scheduler.

Only a real admitted resource can invoke run_captured. Imports are source-pinned;
SDK startup is copied in shape from fixed native_governance_probe, not executed
at import/preflight. Provider finish is observed independently of SDK completed.
"""
import contextlib
import hashlib
import importlib.util
import importlib.machinery
import importlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(os.environ.get('QF_ROOT','/opt/quant-fabric')).resolve()
CAPTURE_SHA='7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
ENVIRONMENT_SHA='9e957a1effe14a0041050f7ca985fd8ba35d32340511c386387c9c61a395d5be'
CONFIG_SOURCE_SHA='398bee1c8ab2f8647b7967f0ae3ca57477ed4dc29e67023f858db4c5656aaace'
SDK_SHA='244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33'
BOOTSTRAP_SHA='32c754f552ad6e043267c6284e91677e2fa69d71e404e9c620c09ca51bb2da40'
ADAPTER_SHA='03c8a92c2949deb88950c78230b59b9d030a5ebdb441b85987612432d47877f1'
ENTRY_SHA='936fec50ba6d04fd453595c6191e06620cd087928360eaef16b19c698caea47d'
BRIDGE_SHA='8aea0ca93078885f3d84217526bb9db6c771ad76391a8686f75eeb64e67d3193'

def check(ok,why):
    if not ok:raise ValueError('sdk_executor:'+why)

def pinned(ref):
    p=(ROOT/ref['path']).resolve()
    check(p.is_relative_to(ROOT) and hashlib.sha256(p.read_bytes()).hexdigest()==ref['sha256'],'source_pin')
    return p

def load(name,ref):
    spec=importlib.util.spec_from_file_location(name,pinned(ref));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def bind_installation_sources(cfg):
    installation=(ROOT/cfg['installation']).resolve()
    for name,relative in [('run_agent','run_agent.py'),('agent','agent/__init__.py'),('agent.process_bootstrap','agent/process_bootstrap.py'),('hermes_cli','hermes_cli/__init__.py'),('hermes_cli.config','hermes_cli/config.py')]:
        expected=(installation/relative).resolve()
        check(expected.is_relative_to(installation),'installation_source_escape')
        refs=[r for r in cfg['installation_sources'] if (ROOT/r['path']).resolve()==expected]
        check(len(refs)==1,'installation_import_pin_missing')
        search=[str(installation)] if relative.endswith('/__init__.py') else [str(expected.parent)]
        spec=importlib.machinery.PathFinder.find_spec(name.split('.')[-1],search)
        check(spec is not None and spec.origin is not None and Path(spec.origin).resolve()==expected,'resolved_import_mismatch')
        loaded=sys.modules.get(name)
        if loaded is not None:
            check(getattr(loaded,'__file__',None) is not None and Path(loaded.__file__).resolve()==expected,'loaded_import_mismatch')
            if relative.endswith('/__init__.py'):
                check(tuple(Path(x).resolve() for x in getattr(loaded,'__path__',()))==(expected.parent,),'loaded_package_path_mismatch')
    return installation

def check_loaded(name,cfg):
    expected=(ROOT/cfg['installation']/({'run_agent':'run_agent.py','agent':'agent/__init__.py','hermes_cli':'hermes_cli/__init__.py','agent.process_bootstrap':'agent/process_bootstrap.py','hermes_cli.config':'hermes_cli/config.py'}[name])).resolve()
    module=sys.modules[name]
    check(Path(module.__file__).resolve()==expected,'loaded_import_mismatch')
    if name in ('agent','hermes_cli'):
        check(tuple(Path(x).resolve() for x in module.__path__)==(expected.parent,),'loaded_package_path_mismatch')
    matches=[r for r in cfg['installation_sources'] if (ROOT/r['path']).resolve()==expected]
    check(len(matches)==1,'installation_import_pin_missing');pinned(matches[0])

def fixed_installation_pins(cfg):
    installation=(ROOT/cfg['installation']).resolve()
    for relative,required in [('run_agent.py',SDK_SHA),('agent/process_bootstrap.py',BOOTSTRAP_SHA),('hermes_cli/config.py',CONFIG_SOURCE_SHA)]:
        expected=(installation/relative).resolve()
        refs=[r for r in cfg['installation_sources'] if (ROOT/r['path']).resolve()==expected]
        check(len(refs)==1 and refs[0]['sha256']==required,'fixed_actual_installation_pin')
        pinned(refs[0])
    expected=(ROOT/cfg['home']/'config.yaml').resolve()
    check((ROOT/cfg['config']['path']).resolve()==expected,'home_config_binding')
    refs=[r for r in cfg['installation_sources'] if (ROOT/r['path']).resolve()==expected]
    check(len(refs)==1 and refs[0]==cfg['config'],'home_config_source_binding');pinned(cfg['config'])

def environment():
    path=Path(__file__).with_name('environment_binding.py')
    check(hashlib.sha256(path.read_bytes()).hexdigest()==ENVIRONMENT_SHA,'environment_source_pin')
    spec=importlib.util.spec_from_file_location('_pinned_sdk_environment',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def configuration(grant):
    cfg=grant['sdk_executor'];check(cfg['version']=='0.21.5','version')
    for key in ('python','installation','home','state_dir'):
        p=(ROOT/cfg[key]).resolve();check(p.is_relative_to(ROOT),'path');check(p.exists() if key!='state_dir' else p.parent.exists(),'path_missing')
    check((ROOT/cfg['state_dir']).resolve().is_relative_to(ROOT/'04_reports'),'state_location')
    for ref in cfg['installation_sources']:pinned(ref)
    check(cfg['python_source']['path']==cfg['python'],'python_binding');pinned(cfg['python_source'])
    fixed_installation_pins(cfg)
    for key,sha in [('adapter',ADAPTER_SHA),('entry',ENTRY_SHA),('bridge',BRIDGE_SHA),('capture',CAPTURE_SHA)]:
        check(cfg[key]['sha256']==sha,'interface_pin');pinned(cfg[key])
    environment().validate(ROOT,cfg,pinned)
    check(any(x['path']==cfg['config']['path'] for x in cfg['installation_sources']),'config_source_missing')
    pinned(cfg['config']);pinned(cfg['wrapper']);check(cfg['reasoning_effort'] in ('high','max'),'reasoning')
    bind_installation_sources(cfg)
    return cfg

def preflight(request,grant):
    cfg=configuration(grant);bridge=load('_qualified_guard_bridge',cfg['bridge'])
    # Construct only; never install hooks, import Hermes, load credentials or send.
    bridge.make_guard(pinned(cfg['wrapper']),ROOT/cfg['state_dir'],'PREFLIGHT_ONLY',grant['limits'],lambda *a:None)
    check(grant['limits']['parallel']==1 and grant['limits']['maximum_tool_calls']==0,'limits')
    check(request['native_argv']==[environment().invocation(ROOT,cfg),str(Path(__file__).resolve()),'--child'],'argv_binding')
    return {'version':'0.21.5','method':'PROVIDER_BOUNDARY_INTERCEPTION','limits':grant['limits']}

def capture_args(C,request,grant,record):
    cfg=configuration(grant)
    return C.arguments(['run','--state-dir',str(ROOT/cfg['state_dir']), '--task-id',request['task_id'],'--source-id',request['source_id'],'--run-id',record['native_review_id'],'--attempt-id','only','--authorization-ref','engineering-grant:'+record['grant_ref']['sha256']+':'+record['acceptance_ref']['sha256'],'--timeout',str(grant['limits']['seconds']),'--max-bytes','1048576','--max-line','262144','--max-events','32','--',*request['native_argv']])

def capture_path(request,record):
    grant=json.loads((ROOT/record['grant_ref']['path']).read_text());cfg=configuration(grant)
    C=load('_pinned_original_capture',cfg['capture']);args=capture_args(C,request,grant,record)
    _,key=C.identity(args)
    return str(ROOT/cfg['state_dir']/key/C.sha(b'only')/'receipt.json')

def run_captured(C,request,grant,record,data,authorize):
    # Child performs the identical original-kernel CAS, not an IPC second ledger.
    preflight(request,grant);check(hashlib.sha256(Path(C.__file__).read_bytes()).hexdigest()==CAPTURE_SHA,'capture_pin')
    args=capture_args(C,request,grant,record)
    with C.locked_run(args) as (binding,key,run):
        attempt,manifest=C.reserve(args,binding,key,run)
        payload=C.encoded({'root':str(ROOT),'request_ref':record['request_ref'],'grant_ref':record['grant_ref'],'acceptance_ref':record['acceptance_ref'],'record':record,'executor_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
        check(len(payload)<=27000,'child_input_bound')
        manifest['input']={'bytes':len(payload),'sha256':C.sha(payload),'argv_sha256':C.sha(C.encoded(args.command))};C.write_json(attempt/'manifest.json',manifest)
        execution=C.execute(args,attempt,manifest,payload)
        C.write_json(attempt/'execution.json',execution);C.finalize(attempt,manifest,execution)
        p=attempt/'receipt.json';return {'path':str(p.relative_to(ROOT)),'sha256':C.sha(p.read_bytes())}

def provider_finish(body):
    """Observe final provider choices only; missing/conflicting/nonstop is failure."""
    check(len(body)<=1048576,'provider_observation_bound')
    text=body.decode('utf-8');objects=[]
    if text.lstrip().startswith('{'):objects=[json.loads(text)]
    else:
        for line in text.splitlines():
            if line.startswith('data:'):
                raw=line[5:].strip()
                if raw and raw!='[DONE]':objects.append(json.loads(raw))
    observed=[]
    for obj in objects:
        for choice in obj.get('choices',[]):
            if choice.get('finish_reason') is not None:observed.append(choice['finish_reason'])
    check(len(observed)==1 and type(observed[0]) is str,'provider_finish_missing_or_ambiguous')
    return observed[0]

def observe_provider(httpx,directory):
    original=httpx.Client._send_single_request;observations=[]
    def send(client,request):
        response=original(client,request) # Bridged guard has committed CAS first.
        chunks=[];size=0
        for chunk in response.iter_bytes():
            size+=len(chunk)
            if size>1048576:response.close();raise ValueError('sdk_executor:provider_observation_bound')
            chunks.append(chunk)
        body=b''.join(chunks);response._content=body
        reason=provider_finish(body);observations.append(reason)
        save(directory/'provider-observation.json',{'body_sha256':hashlib.sha256(body).hexdigest(),'body_bytes':len(body),'finish_reason':reason,'actual_cost':None,'actual_cost_status':'UNKNOWN'})
        return response
    httpx.Client._send_single_request=send
    return observations

def save(path,value):
    data=json.dumps(value,ensure_ascii=False).encode('utf-8')
    check(len(data)<=262144,'saved_result_bound')
    with path.open('xb') as h:h.write(data);h.flush();os.fsync(h.fileno())

def result_event(result,observations,session):
    check(type(result) is dict,'sdk_result_object')
    # Neither field is synthesized from the other. Absence remains None.
    reason=observations[0] if len(observations)==1 else None
    event={'type':'result','session_id':session,'completed':result.get('completed'),'failed':result.get('failed'),'finish_reason':reason,'turn_exit_reason':result.get('turn_exit_reason'),'actual_cost':None,'actual_cost_status':'UNKNOWN'}
    ok=(event['completed'] is True and event['failed'] is False and reason=='stop' and event['turn_exit_reason'] in ('completed','end_turn','stop','text_response(finish_reason=stop)'))
    return event,0 if ok else 2

class BoundedLog:
    def __init__(self,stream):self.stream=stream;self.bytes=0
    def write(self,value):
        size=len(value.encode('utf-8'));check(self.bytes+size<=262144,'sdk_output_bound')
        self.bytes+=size;return self.stream.write(value)
    def flush(self):self.stream.flush()

def run_sdk(AIAgent,limits,reasoning,data,marker,task_id,directory,root,grant_ref,acceptance_ref,observations,guard):
    # Keep SDK stdout away from native JSON parser; early and final files persist.
    with (directory/'sdk-output.log').open('x',encoding='utf-8') as log,contextlib.redirect_stdout(BoundedLog(log)):
        agent=AIAgent(model=limits['model'],provider='deepseek',requested_provider='deepseek',api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url='https://api.deepseek.com',enabled_toolsets=[],max_iterations=1,max_tokens=limits['output_tokens'],run_budget_seconds=limits['seconds'],platform='cli',cwd=str(root),reasoning_config={'effort':reasoning},load_soul_identity=True,skip_background_review=True,quiet_mode=True)
        try:
            check(not agent.tools and agent._api_max_retries<=3,'sdk_tools_retry')
            save(directory/'native-start.json',{'session_id':agent.session_id,'request_sha256':hashlib.sha256(data).hexdigest(),'limits':limits,'grant_ref':grant_ref,'acceptance_ref':acceptance_ref,'actual_cost':None})
            try:result=agent.run_conversation(data.decode('utf-8')+'\n'+marker,task_id=task_id)
            except Exception as exc:result={'completed':False,'failed':True,'turn_exit_reason':'exception','error_type':type(exc).__name__}
            save(directory/'native-result.json',{'session_id':agent.session_id,'result':result,'outbound_reservations':guard.sent,'grant_effective':False,'actual_cost':None,'actual_cost_status':'UNKNOWN'})
            event,code=result_event(result,observations,agent.session_id)
        finally:agent.close()
    return event,code

def child():
    global ROOT
    # No --execute escape hatch; this child requires a durable dispatch and grant.
    raw=sys.stdin.buffer.read(27001);check(len(raw)<=27000,'input_bound');v=json.loads(raw)
    check(Path(v['root']).resolve()==ROOT,'root_binding')
    check(v['executor_sha256']==hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'self_source')
    grant=json.loads((ROOT/v['grant_ref']['path']).read_text());cfg=configuration(grant)
    check(str(Path(__file__).resolve())==str(pinned(grant['executor_source'])),'executor_binding')
    A=load('engineering_adapter',cfg['adapter']);sys.modules['engineering_adapter']=A
    E=load('_qualified_runtime_entry',cfg['entry'])
    sys.modules['active_root_contract']=E.load('active_root_contract',ROOT,'10_scripts/active_root_contract.py',E.ROOT_LOADER_SHA)
    registry=E.load('_original_registry',ROOT,'10_scripts/canonical_delivery_registry.py',E.REGISTRY_SHA)
    kernel=E.load('_original_kernel',ROOT,'10_scripts/v8_canonical_kernel.py',A.KERNEL_SHA)
    C=load('_original_capture',cfg['capture']);engine=A.Adapter(ROOT,registry,kernel,C)
    request,grant,data,work,_=engine.resource(v['request_ref'],v['grant_ref'],v['acceptance_ref'],A.datetime.now(A.timezone.utc),True)
    record=A.latest(engine.history(),work);check(record['phase']=='DISPATCH_REQUESTED' and record['work']==v['record']['work'] and record['provider_calls']==0,'durable_dispatch_required')
    preflight(request,grant);env=environment();env.actual_child(ROOT,cfg,pinned);directory=Path.cwd();check(directory==Path(record['expected_capture_path']).parent if Path(record['expected_capture_path']).is_absolute() else directory==(ROOT/record['expected_capture_path']).parent,'capture_directory')
    bridge=load('_qualified_bridge',cfg['bridge']);marker='GOVERNANCE_REQUEST_SHA256:'+hashlib.sha256(data).hexdigest()
    guard=bridge.make_guard(pinned(cfg['wrapper']),directory,marker,grant['limits'],lambda *a:engine.outbound(work,*a));guard.install()
    installation=(ROOT/cfg['installation']).resolve();home=(ROOT/cfg['home']).resolve()
    os.environ['HERMES_HOME']=str(home);os.environ['HERMES_SESSION_SOURCE']='tool';sys.path.insert(0,str(installation))
    env.actual_child(ROOT,cfg,pinned) # Recheck after final installation sys.path.
    import httpx
    observations=observe_provider(httpx,directory)
    def initialize_config():
        # Observation is installed BEFORE any actual SDK/config imports.
        importlib.import_module('agent');check_loaded('agent',cfg)
        importlib.import_module('hermes_cli');check_loaded('hermes_cli',cfg)
        importlib.import_module('agent.process_bootstrap');check_loaded('agent.process_bootstrap',cfg)
        from dotenv import load_dotenv
        load_dotenv(home/'.env',override=False)
        module=importlib.import_module('hermes_cli.config');check_loaded('hermes_cli.config',cfg)
        runtime=importlib.import_module('run_agent');check_loaded('run_agent',cfg)
        for name in env.DEPENDENCIES:importlib.import_module(name)
        env.loaded_dependencies(ROOT,cfg,pinned)
        return module,module.load_config_readonly,runtime.AIAgent
    config,AIAgent=env.import_and_read_config(initialize_config,(ROOT/cfg['home']/'config.yaml').resolve(),cfg['config']['sha256'],(installation/'hermes_cli/config.py').resolve(),CONFIG_SOURCE_SHA)
    model=config['model'];model=(model.get('default') or model.get('model')) if isinstance(model,dict) else model
    check(model==grant['limits']['model'],'configured_model')
    event,code=run_sdk(AIAgent,grant['limits'],cfg['reasoning_effort'],data,marker,request['task_id'],directory,ROOT,v['grant_ref'],v['acceptance_ref'],observations,guard)
    print(json.dumps(event,ensure_ascii=False));return code

if __name__=='__main__':
    check(sys.argv[1:]==['--child'],'explicit_child_only')
    raise SystemExit(child())
