"""Real HTTPX serialization/late hooks; forbidden transport never invoked."""
import subprocess
import sys
from pathlib import Path
import unittest

RUNTIME=Path(__file__).resolve().parents[1]/'runtime'
PROGRAM=r'''
import hashlib,json,tempfile,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import httpx
import offpeak_send_once as g
temp=tempfile.TemporaryDirectory();root=Path(temp.name).resolve();state=root/'state';state.mkdir(mode=0o700)
g.ROOT=root;g.STATE=state
binding=dict(schema='main_governance_qualification_20261009_v1',authorization_scope='CURRENT_HERMES_RECEIVING_RESOURCE_DECISION_ONLY',currency='CNY',provider='deepseek',model='deepseek-flash',owner_cap_micro_cny=1600000,available_micro_cny=1600000,maximum_physical_api=8,concurrency=1,auto_retry=False,auto_recovery=0,expires_utc=g.EXPIRES.isoformat(),main_verdict='VERIFIED_APPLICABLE_EXISTING_OWNER_APPROVAL_CNY_ACCOUNT_RUNTIME')
for key in ('authorization','cny_account','runtime','resource_binding'):
 p=root/key;p.write_bytes(b'SYNTHETIC_NO_ACCEPTANCE');p.chmod(0o600)
 binding[key]=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
g.OWNER_SOURCE_SHA=binding['authorization']['sha256']
calls=[]
def forbidden(*a,**k):calls.append(1);raise AssertionError('TRANSPORT_MUST_NOT_RUN')
httpx.Client._send_single_request=forbidden
guard=g.BudgetGuard(state,'MARKER',binding,inspect_only=True);guard.wall=lambda:g.START
client=httpx.Client(timeout=30,transport=httpx.HTTPTransport(retries=0))
if sys.argv[2]=='mutate':
 def hook(request):
  value=json.loads(request.read());value['messages'][0]['name']='ADDED_AFTER_SERIALIZATION'
  request._content=json.dumps(value).encode()
 client.event_hooks['request']=[hook]
guard.install()
body=dict(model='deepseek-flash',tools=[],max_tokens=8192,messages=[dict(role='system',content='SYNTHETIC'),dict(role='user',content='MARKER')])
reason=None
try:client.post('https://api.deepseek.com/chat/completions',json=body)
except g.old.BudgetInspectionComplete:reason='INSPECTED_FINAL_WIRE'
except Exception as error:reason=str(error)
assert calls==[] and guard.sent==0
if sys.argv[2]=='normal':
 assert reason=='INSPECTED_FINAL_WIRE',reason
 assert (state/'inspect-request.json').exists()
else:
 assert reason=='byte_bpe_bound:names_images_history_or_reasoning',reason
 assert not (state/'inspect-request.json').exists()
print(json.dumps(dict(mode=sys.argv[2],terminal=reason,physical_transport_calls=len(calls),guard_sent=guard.sent)))
'''


class FinalWire(unittest.TestCase):
    def test_real_httpx_final_wire(self):
        result=subprocess.run([sys.executable,'-I','-B','-c',PROGRAM,str(RUNTIME),'normal'],
            capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('"physical_transport_calls": 0',result.stdout)

    def test_post_serialization_hook_drift_is_rejected(self):
        result=subprocess.run([sys.executable,'-I','-B','-c',PROGRAM,str(RUNTIME),'mutate'],
            capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('names_images_history_or_reasoning',result.stdout)


if __name__=='__main__':unittest.main()
