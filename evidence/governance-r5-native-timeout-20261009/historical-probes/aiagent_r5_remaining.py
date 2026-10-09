"""One actual installed AIAgent construction; fixture wire capture, no business session."""
import errno, hashlib, importlib.metadata, json, os, platform, socket, sqlite3, sys, traceback
from pathlib import Path
from datetime import datetime, timezone
B=Path(sys.argv[1]); MODE=sys.argv[2]; R=B/'runs'/MODE; H=R/'home'; S=R/'state'
INSTALL=Path(os.environ['INSTALLED_HERMES'])
sys.path[:0]=[str(B/'closure/runtime'),str(INSTALL),os.environ['INSTALLED_SITE']]
assert Path.home()==H and os.environ['HERMES_HOME']==str(H)
assert os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET_NS']
for p in ('/opt/quant-fabric/09_configs/hermes','/opt/quant-fabric/14_ledgers',
          '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745'):
    assert not Path(p).exists()
assert not (INSTALL/'.env').exists()
sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
try:sock.sendto(b'ISOLATED',('192.0.2.1',9))
except OSError as e:
    net_errno=e.errno
    assert net_errno in (errno.ENETUNREACH,errno.EACCES,errno.EPERM)
else:raise AssertionError('unexpected_network_route')
finally:sock.close()
try:fd=os.open(INSTALL/'run_agent.py',os.O_WRONLY)
except OSError as e:
    write_errno=e.errno
    assert write_errno in (errno.EROFS,errno.EACCES,errno.EPERM)
else:
    os.close(fd);raise AssertionError('installed_source_writable')
import httpx, openai
import peak_send_once as g
import sdk_once_policy as policy
import approval_contract as authority
assert authority.AMENDED_OWNER_SHA256 is None and authority.REVIEWED_SEND_QUALIFICATION_SHA256 is None
policy.sources(INSTALL)
request='ISOLATED DEPENDENCY AND WIRE SHAPE FIXTURE. Reply with ISOLATED only. Not a governance decision.'
expected=request+'\nGOVERNANCE_REQUEST_SHA256:'+hashlib.sha256(request.encode()).hexdigest()
result={'scope':'ACTUAL_INSTALLED_AIAgent_FIXTURE_CONSTRUCTION_AND_FINAL_WIRE_ONLY',
    'constructed':False,'wire_reached':False,'wire_profile_passed':False,'policy_applied':False,
    'provider_calls':0,'paid_calls':0,'business_session':False,'real_inspect_request':False,
    'financial_boolean_doubled':False,'future_approval_pins':[None,None],
    'network_errno':net_errno,'readonly_errno':write_errno,
    'net_ns':os.readlink('/proc/self/ns/net'),'parent_net_ns':os.environ['PARENT_NET_NS'],
    'config_origin':'PRIVATE_SYNTHETIC_NOT_PRODUCTION','home':str(H),'state':str(S),
    'Hermes_signature':False,'Registry_signature':False}
class Captured(BaseException):pass
agent=None
timeout_binding=None
class WireOnly(g.BudgetGuard):
    # Reuse unchanged installed final-hook checks, never construct business/financial state.
    def __init__(self):
        g.old.BudgetGuard.__init__(self,S,'ISOLATED_FIXTURE',maximum=1,inspect_only=False)
    def reserve(self,request):
        result['wire_reached']=True
        raw=request.read()
        assert len(raw)<=131072
        (S/'fixture-final-wire.json').write_bytes(raw)
        body=json.loads(raw)
        transport=agent.client._client._transport_for_url(request.url) if agent is not None else None
        result['wire']={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
            'method':request.method,'scheme':request.url.scheme,'host':request.url.host,'path':request.url.path,
            'fields':sorted(body),'message_roles':[m.get('role') for m in body.get('messages',[])],
            'message_fields':[sorted(m) for m in body.get('messages',[])],
            'max_tokens':body.get('max_tokens'),'stream':body.get('stream'),
            'transport_class':type(transport).__name__,'transport_module':type(transport).__module__,
            'timeout':request.extensions.get('timeout')}
        try:
            assert request.method=='POST' and request.url.scheme=='https' and request.url.host=='api.deepseek.com'
            assert request.url.path in ('/chat/completions','/v1/chat/completions') and not request.url.query
            g.wire(raw,expected)
            policy.validate(agent)
            assert set(request.extensions.get('timeout',{}))==set(policy.TIMEOUT_KEYS)
            assert all(type(v) in (int,float) and 0<v<=timeout_binding.bound
                       for v in request.extensions['timeout'].values())
            timeout_binding.validate(agent)
            result['wire_profile_passed']=True
        except Exception as e:
            result['wire_validation_error']={'type':type(e).__name__,'message':str(e)}
        raise Captured()
guard=WireOnly()
guard.install()
stage='import'
try:
    from hermes_cli.config import load_config_readonly
    timeout_binding=policy.RequestTimeoutBinding(load_config_readonly)
    result['bound']=timeout_binding.bound
    from run_agent import AIAgent
    result['actual_import']=AIAgent.__module__
    result['loaded_config_model']=load_config_readonly().get('model')
    stage='construct'
    agent=AIAgent(model='deepseek-flash',provider='deepseek',requested_provider='deepseek',
        api_key='ISOLATED_DUMMY_NOT_CREDENTIAL',base_url='https://api.deepseek.com',
        enabled_toolsets=[],max_iterations=1,max_tokens=8192,run_budget_seconds=35,
        platform='cli',cwd=str(R),reasoning_config={'effort':'high'},
        load_soul_identity=True,skip_background_review=True,quiet_mode=True)
    result['constructed']=True
    result['initial_policy']={'sdk_retries':agent.client.max_retries,
        'hermes_attempts':agent._api_max_retries,'tools_count':len(agent.tools),
        'auto_recovery':agent._auto_recovery_cycles}
    stage='policy'
    policy.apply(agent);result['policy_applied']=True
    result['initial_timeout_shape']={'sdk_type':type(agent.client.timeout).__name__,
        'sdk_value':agent.client.timeout.as_dict() if isinstance(agent.client.timeout,httpx.Timeout) else agent.client.timeout,
        'kwargs_type':type(agent._client_kwargs.get('timeout')).__name__,
        'kwargs_value':agent._client_kwargs['timeout'].as_dict() if isinstance(agent._client_kwargs.get('timeout'),httpx.Timeout) else agent._client_kwargs.get('timeout')}
    timeout_binding.narrow_client(agent)
    result['client_before']={'timeout':agent.client.timeout.as_dict(),
                            'rebuild_timeout':agent._client_kwargs['timeout'].as_dict()}
    if MODE=='env-drift':
        os.environ['HERMES_STREAM_READ_TIMEOUT']='600'
    elif MODE=='config-drift':
        import yaml
        config=yaml.safe_load((H/'config.yaml').read_text())
        config['providers']={'deepseek':{'request_timeout_seconds':400}}
        (H/'config.yaml').write_text(yaml.safe_dump(config))
    elif MODE=='client-drift':
        agent.client.timeout=httpx.Timeout(600)
    elif MODE=='rebuild':
        previous=agent.client
        agent.client=agent._create_openai_client(dict(agent._client_kwargs),reason='ISOLATED_R5_REBUILD',shared=True)
        result['rebuilt_new_client']=agent.client is not previous
        assert result['rebuilt_new_client']
        previous.close()
        timeout_binding.validate(agent)
    if MODE=='nonstream':
        agent._disable_streaming=True
    result['mode']=MODE
    result['process_timeout_env']={k:os.environ.get(k) for k in policy.TIMEOUT_ENV}
    stage='conversation'
    value=agent.run_conversation(expected,task_id='ISOLATED_R5_COMPATIBILITY_NOT_REAL_RECEIVER')
    result['conversation_returned_before_capture']=True
    result['return_type']=type(value).__name__
except Captured:
    result['capture_stop']=True
except BaseException as e:
    result['failure']={'stage':stage,'type':type(e).__name__,'message':str(e),
        'traceback':traceback.format_exc(limit=12)}
finally:
    if agent is not None:
        try:agent.close()
        except BaseException as e:result['close_failure']={'type':type(e).__name__,'message':str(e)}
    result['versions']={'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,
        **{x:importlib.metadata.version(x) for x in ('openai','httpx','httpcore','python-dotenv')}}
    result['loaded_source']={name:{'path':m.__file__,'sha256':hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()}
        for name,m in list(sys.modules.items()) if getattr(m,'__file__',None)
        and str(m.__file__).startswith(str(INSTALL)) and '/venv/' not in str(m.__file__)
        and str(m.__file__).endswith('.py') and Path(m.__file__).is_file()}
    negative=MODE in ('conflict','env-drift','config-drift','client-drift')
    if negative:
        err=result.get('failure') or result.get('wire_validation_error') or {}
        expected={'conflict':'timeout_config_bound','env-drift':'timeout_environment_drift',
                  'config-drift':'timeout_config_drift','client-drift':'timeout_client_drift'}[MODE]
        result['pass']=expected in err.get('message','') and not result['wire_profile_passed']
        result['expected_rejection']=expected
    else:
        result['pass']=all(result[k] for k in ('constructed','policy_applied','wire_reached','wire_profile_passed')) and 'close_failure' not in result
        if MODE=='nonstream':result['pass']=result['pass'] and result['wire']['stream'] is False
        else:result['pass']=result['pass'] and result['wire']['stream'] is True
    result['qualification']='INSTALLED_AIAgent_FINAL_WIRE_CAPTURE_NOT_PROVIDER_OR_BUSINESS_SESSION'
    result['R4_original_unchanged']=True
    result['completed_utc']=datetime.now(timezone.utc).isoformat()
    (R/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('pass','constructed','policy_applied','wire_reached','wire_profile_passed','provider_calls')}))
raise SystemExit(0 if result['pass'] else 2)

