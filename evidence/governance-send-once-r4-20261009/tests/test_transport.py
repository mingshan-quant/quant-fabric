"""Real HTTPX final hook in isolated processes; fake transport, zero Provider."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
PROGRAM=r'''
import hashlib,json,tempfile,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]);import peak_send_once as g;import approval_contract as a;import httpx
from datetime import datetime,timezone
temp=tempfile.TemporaryDirectory();root=Path(temp.name).resolve();state=root/'state';state.mkdir(mode=0o700)
g.ROOT=root;g.STATE=state
owner=Path(sys.argv[2]).read_bytes();request_bytes=b'SYNTHETIC transport qualification only'
binding=dict(schema='main_governance_qualification_20261009_v2',authorization_scope='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',receiver_task_id=a.RECEIVER,currency='CNY',provider='deepseek',model='deepseek-flash',main_verdict='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME',automatic_retry=False,auto_recovery=0,concurrency=1,request_sha256=hashlib.sha256(request_bytes).hexdigest())
values=dict(authorization=owner,cny_account=json.dumps(dict(is_available=True,balance_infos=[dict(currency='CNY',total_balance='3.0')])).encode(),runtime=b'SYNTHETIC_NOT_ACCEPTANCE',resource_binding=b'SYNTHETIC_NOT_GRANT')
for key,raw in values.items():
 p=root/key;p.write_bytes(raw);p.chmod(0o600);binding[key]=dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest())
def save():
 raw=json.dumps(binding,sort_keys=True).encode()
 for name,value in [('qualification-r4.json',raw),('HERMES_GOVERNANCE_REQUEST.md',request_bytes)]:
  p=state/name;p.write_bytes(value);p.chmod(0o600)
 return raw
mode=sys.argv[3];calls=[]
def fake_transport(client,request):
 calls.append(1)
 if mode=='send-error':raise OSError('SYNTHETIC_AFTER_RESERVATION')
 return httpx.Response(200,request=request,stream=httpx.ByteStream(b'{"choices":[{"finish_reason":"stop"}]}'))
httpx.Client._send_single_request=fake_transport
client=httpx.Client(timeout=30,transport=httpx.HTTPTransport(retries=2 if mode=='retry' else 0))
guard=g.BudgetGuard(state,request_bytes,save(),inspect_only=mode=='inspect')
guard.wall=lambda:datetime(2026,10,9,2,0,tzinfo=timezone.utc);guard.policy_check=lambda:None
body=dict(model='deepseek-flash',max_tokens=8192,tools=[],messages=[dict(role='system',content='SYNTHETIC'),dict(role='user',content=guard.expected_user)])
request=client.build_request('POST','https://api.deepseek.com/chat/completions',json=body)
if mode in ('send-error','send-ok'):
 # Synthetic-only patches, NOT a real current/future approval or send review.
 value=json.loads(owner);value.update(total_fee_cap='2.17',physical_api_requests_max=1,amends_source_sha256=a.CURRENT_OWNER_SHA256,owner_response_verbatim='SYNTHETIC_NOT_OWNER')
 raw=json.dumps(value).encode();a.AMENDED_OWNER_SHA256=hashlib.sha256(raw).hexdigest();p=root/'authorization';p.write_bytes(raw)
 binding['authorization']['sha256']=a.AMENDED_OWNER_SHA256
 binding['final_wire_sha256']=hashlib.sha256(request.read()).hexdigest()
 raw=save();a.REVIEWED_SEND_QUALIFICATION_SHA256=hashlib.sha256(raw).hexdigest()
 guard=g.BudgetGuard(state,request_bytes,raw);guard.wall=lambda:datetime(2026,10,9,2,0,tzinfo=timezone.utc);guard.policy_check=lambda:None;guard.start_execution()
guard.install();reason=None
try:client.send(request)
except g.old.BudgetInspectionComplete:reason='INSPECTED'
except Exception as error:reason=type(error).__name__
if mode=='inspect':assert calls==[] and guard.sent==0 and (state/'final-wire.raw.json').read_bytes()==request.read()
elif mode in ('current','retry'):assert calls==[] and guard.sent==0 and not (state/'physical-send-reservation.json').exists()
else:
 assert calls==[1] and guard.sent==1
 before=(state/'physical-send-reservation.json').read_bytes()
 try:client.send(request)
 except RuntimeError:pass
 else:raise AssertionError('second send passed')
 assert calls==[1] and before==(state/'physical-send-reservation.json').read_bytes()
 if mode=='send-ok':assert json.loads((state/'provider-observation.json').read_text())['complete_provider_stop'] is True
print(json.dumps(dict(mode=mode,fake_transport_invocations=len(calls),actual_provider_calls=0,reserved_physical_requests=guard.sent,reason=reason)))
'''


class Transport(unittest.TestCase):
    def run_mode(self,mode):
        result=subprocess.run([sys.executable,'-I','-B','-c',PROGRAM,str(ROOT/'runtime'),
            str(ROOT/'tests/fixtures/current-owner.json'),mode],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('"actual_provider_calls": 0',result.stdout)
    def test_actual_httpx_current_cap_stops_before_transport(self):self.run_mode('current')
    def test_actual_httpx_inspect_preserves_complete_final_wire(self):self.run_mode('inspect')
    def test_actual_httpx_retry_transport_refused(self):self.run_mode('retry')
    def test_actual_httpx_send_exception_remains_spent(self):self.run_mode('send-error')
    def test_actual_httpx_complete_response_and_second_send_refused(self):self.run_mode('send-ok')


if __name__=='__main__':unittest.main(verbosity=2)
