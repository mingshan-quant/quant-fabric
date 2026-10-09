"""Installed OpenAI/HTTPX narrow test; fake provider in OS network isolation only."""
import errno,hashlib,importlib.metadata,io,json,os,platform,socket,sqlite3,sys,time
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime,timezone
from unittest import mock

B=Path(sys.argv[1]);MODE=sys.argv[2]
RUN=B/'runs'/MODE
HOME=RUN/'home';STATE=RUN/'state'
assert Path.home()==HOME and os.environ['HERMES_HOME']==str(HOME)
assert str(B).startswith('/opt/quant-fabric/04_reports/')
assert os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET_NS']
assert not Path('/opt/quant-fabric/09_configs/hermes').exists()
assert not Path('/opt/quant-fabric/14_ledgers').exists()
assert not Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/offpeak-owner-0745').exists()
sys.path[:0]=[str(B/'closure/runtime'),os.environ['INSTALLED_SITE']]
import openai,httpx,httpcore,dotenv
import peak_send_once as g
import approval_contract as authority
import sdk_once_policy as policy

def sha(raw):return hashlib.sha256(raw).hexdigest()
versions={'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,
          **{name:importlib.metadata.version(name) for name in ('openai','httpx','httpcore','python-dotenv')}}
assert versions['python']=='3.11.15' and versions['sqlite']=='3.53.1'
assert versions['openai']=='2.24.0' and versions['httpx']=='0.28.1' and versions['python-dotenv']=='1.2.2'
assert authority.AMENDED_OWNER_SHA256 is None and authority.REVIEWED_SEND_QUALIFICATION_SHA256 is None
# OS-level route-negative probe happens before the Python guard exists.
sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sock.settimeout(.1)
try:
    sock.sendto(b'ISOLATED_TEST',('192.0.2.1',9))
except OSError as exc:
    network_errno=exc.errno
    assert network_errno in (errno.ENETUNREACH,errno.EPERM,errno.EACCES)
else:raise AssertionError('NETWORK_NAMESPACE_UNEXPECTED_ROUTE')
finally:sock.close()
readonly_errno=None
try:fd=os.open(str(B/'closure/runtime/approval_contract.py'),os.O_WRONLY)
except OSError as exc:readonly_errno=exc.errno
else:
    os.close(fd);raise AssertionError('CANDIDATE_MOUNT_WRITABLE')
assert readonly_errno in (errno.EROFS,errno.EACCES,errno.EPERM)
g.ROOT=RUN;g.STATE=STATE
owner=(B/'closure/tests/fixtures/current-owner.json').read_bytes()
request=b'ISOLATED COMPATIBILITY FIXTURE. No governance decision, no real state.'
binding={'schema':'main_governance_qualification_20261009_v2',
         'authorization_scope':'CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',
         'receiver_task_id':authority.RECEIVER,'currency':'CNY','provider':'deepseek','model':'deepseek-flash',
         'main_verdict':'VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME',
         'automatic_retry':False,'auto_recovery':0,'concurrency':1,'request_sha256':sha(request),'final_wire_sha256':None}
for name,raw in {'authorization':owner,'cny_account':b'{"existing_cny_balance_covers_1_60":true,"currencies":["CNY"]}',
                 'runtime':b'ISOLATED_NOT_RUNTIME_QUALIFICATION','resource_binding':b'ISOLATED_NOT_GRANT'}.items():
    path=RUN/name;path.write_bytes(raw);path.chmod(0o600);binding[name]={'path':str(path),'sha256':sha(raw)}
bindingraw=json.dumps(binding,sort_keys=True).encode()
for name,raw in [('qualification-r4.json',bindingraw),('HERMES_GOVERNANCE_REQUEST.md',request)]:
    path=STATE/name;path.write_bytes(raw);path.chmod(0o600)
guard=g.BudgetGuard(STATE,request,bindingraw)
original_financial=dict(guard.financial)
assert original_financial['provider_send_permitted'] is False
assert original_financial['owner_cap_micro_cny']==1600000 and original_financial['reserved_micro_cny']==2162688
calls=[];wire=[];final_hooks=[]
transport=httpx.HTTPTransport(retries=1 if MODE=='httpx-retry-rejected' else 0)
def fake_handle(transport_self,req):
    calls.append(1);wire.append(req.read())
    if MODE=='connect-error':raise httpx.ConnectError('ISOLATED_PROVIDER_DOUBLE',request=req)
    if MODE=='http500':
        return httpx.Response(500,request=req,stream=httpx.ByteStream(b'{"error":{"message":"ISOLATED"}}'),headers={'content-type':'application/json'})
    if MODE=='truncated-sse':
        payload=b'data: {"id":"fake","object":"chat.completion.chunk","created":0,"model":"deepseek-flash","choices":[{"index":0,"delta":{"content":"ISOLATED"},"finish_reason":null}]}\n\n'
        return httpx.Response(200,request=req,stream=httpx.ByteStream(payload),headers={'content-type':'text/event-stream'})
    payload=json.dumps({'id':'isolated','object':'chat.completion','created':0,'model':'deepseek-flash',
        'choices':[{'index':0,'message':{'role':'assistant','content':'ISOLATED_NOT_HERMES_DECISION'},
                    'finish_reason':'length' if MODE=='length' else 'stop'}]}).encode()
    return httpx.Response(200,request=req,stream=httpx.ByteStream(payload),headers={'content-type':'application/json'})

def mutation(req):
    if MODE=='final-hook-mutation':
        body=json.loads(req.content);body['messages'][1]['content']='CHANGED_AFTER_SDK_SERIALIZATION'
        req._content=json.dumps(body).encode();req.stream=httpx.ByteStream(req._content)

client=httpx.Client(transport=transport,timeout=30,trust_env=False,event_hooks={'request':[mutation]})
sdk=openai.OpenAI(api_key='ISOLATED_DUMMY_NOT_CREDENTIAL',base_url='https://api.deepseek.com',
                  max_retries=1 if MODE=='sdk-retry-rejected' else 0,http_client=client)
# Hermes retry fields are an interface fixture; real installed six source pins are checked outside.
agent=SimpleNamespace(_api_max_retries=10,_auto_recovery_cycles=2,_fallback_chain=['unused'],
      _fallback_model='unused',_credential_pool=None,_client_kwargs={'max_retries':sdk.max_retries},
      client=sdk,tools=[])
policy_rejected=False
try:policy.apply(agent)
except ValueError:
    assert MODE=='sdk-retry-rejected';policy_rejected=True
guard.policy_check=lambda:policy.validate(agent)
seam=MODE in ('success','connect-error','http500','length','truncated-sse','final-hook-mutation')
if seam:
    # Only an in-memory financial boolean is doubled to reach a FAKE transport.
    # No approval/cap/hash/pin is changed, and no business run_native is called.
    guard.financial=dict(original_financial,provider_send_permitted=True)
    guard.start_execution()
orig_reserve=guard.reserve
def tracked(req):
    final_hooks.append({'wire_sha256':sha(req.read()),'bytes':len(req.read())})
    return orig_reserve(req)
guard.reserve=tracked
errors=[];observation=None;second_refused=None;restart_refused=None
def once():
    value=sdk.chat.completions.create(model='deepseek-flash',max_tokens=8192,
        messages=[{'role':'system','content':'ISOLATED_TEST'},{'role':'user','content':guard.expected_user}],
        tools=[],stream=MODE=='truncated-sse')
    if MODE=='truncated-sse':list(value)
    return value
with mock.patch.object(httpx.HTTPTransport,'handle_request',fake_handle):
    if not policy_rejected:
        guard.install()
        try:once()
        except Exception as exc:errors.append(type(exc).__name__)
        if MODE in ('success','connect-error','http500','length','truncated-sse'):
            assert calls==[1] and guard.sent==1
            reservation=(STATE/'physical-send-reservation.json').read_bytes()
            try:once()
            except Exception:second_refused=True
            else:raise AssertionError('SECOND_REQUEST_ACCEPTED')
            assert calls==[1] and (STATE/'physical-send-reservation.json').read_bytes()==reservation
            row=json.loads(reservation)
            assert row['refund'] is False and row['actual_charge_micro_cny'] is None
            assert row['charge_status']=='UNKNOWN_NOT_REFUNDABLE'
            new=g.BudgetGuard(STATE,request,bindingraw)
            new.financial=dict(original_financial,provider_send_permitted=True)
            try:new.start_execution()
            except RuntimeError:restart_refused=True
            else:raise AssertionError('RESTART_REFILLED_SESSION')
        else:
            assert not calls and guard.sent==0 and not (STATE/'physical-send-reservation.json').exists()
        if (STATE/'provider-observation.json').exists():
            observation=json.loads((STATE/'provider-observation.json').read_bytes())
        if MODE=='success':assert observation['complete_provider_stop'] is True
        if MODE in ('length','truncated-sse','http500'):
            assert observation['complete_provider_stop'] is False
            assert g.terminal_qualified({'completed':True,'failed':False,'turn_exit_reason':'completed'},observation) is False
sdk.close()
assert authority.AMENDED_OWNER_SHA256 is None and authority.REVIEWED_SEND_QUALIFICATION_SHA256 is None
assert authority.CURRENT_OWNER_SHA256==sha(owner)
result={'mode':MODE,'passed':True,'versions':versions,'loaded':{m.__name__:m.__file__ for m in (openai,httpx,httpcore,dotenv)},
        'python_executable':sys.executable,'python_prefix':sys.prefix,
        'network_namespace':os.readlink('/proc/self/ns/net'),'parent_network_namespace':os.environ['PARENT_NET_NS'],
        'native_network_errno':network_errno,'readonly_write_open_errno':readonly_errno,
        'production_home_state_not_mounted':True,'home':str(HOME),'state':str(STATE),
        'current_160_financial':original_financial,'financial_boolean_doubled_for_fake_transport_only':seam,
        'future_approval_pin':authority.AMENDED_OWNER_SHA256,'future_qualification_pin':authority.REVIEWED_SEND_QUALIFICATION_SHA256,
        'httpx_final_reserve_hooks':final_hooks,'fake_transport_calls':len(calls),'provider_network_calls':0,
        'physical_reservations_in_fixture':guard.sent,'errors':errors,'policy_rejected':policy_rejected,
        'second_send_refused':second_refused,'restart_session_refused':restart_refused,
        'provider_observation_fixture':observation,'hermes_AIAgent_initialized':False,
        'real_business_inspect_executed':False,'Hermes_signature':False,'Registry_signature':False,
        'remaining_scope':'Installed OpenAI/HTTPX only; Hermes policy object fixture plus separate source pins, not actual Hermes business startup',
        'completed_utc':datetime.now(timezone.utc).isoformat()}
(RUN/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'mode':MODE,'passed':True,'fake_transport_calls':len(calls),'provider_calls':0}))

