import json
import subprocess
import sys
import unittest


class InstalledBoundaryTests(unittest.TestCase):
    def run_isolated(self, body):
        header = """
import httpx, json, tempfile, socket
from pathlib import Path
from unittest.mock import patch
from outbound_budget import BudgetGuard
directory=tempfile.TemporaryDirectory()
guard=BudgetGuard(Path(directory.name), 'test-marker')
payload={'model':'deepseek-flash','max_tokens':8192,'messages':[{'role':'user','content':'test-marker'}]}
seen=[]
"""
        value = subprocess.run([sys.executable, "-c", header + body],
                               text=True, capture_output=True, timeout=10)
        self.assertEqual(value.returncode, 0, value.stderr)
        return json.loads(value.stdout)

    def test_redirect_rechecks_actual_single_request(self):
        value = self.run_isolated("""
def handle(transport, request):
 seen.append(str(request.url))
 return httpx.Response(307, headers={'location':'https://other.example/chat/completions'})
guard.install()
with patch.object(httpx.HTTPTransport, 'handle_request', handle):
 try:
  with httpx.Client(follow_redirects=True, trust_env=False) as client:
   client.post('https://api.deepseek.com/chat/completions', json=payload)
 except RuntimeError: pass
print(json.dumps({'sent':guard.sent,'transport_requests':len(seen)}))
""")
        self.assertEqual(value, {"sent": 1, "transport_requests": 1})

    def test_post_validation_request_hook_is_now_pre_validation(self):
        value = self.run_isolated("""
def mutate(request):
 value=json.loads(request.content); value['max_tokens']=384000
 request._content=json.dumps(value).encode(); request.stream=httpx.ByteStream(request._content)
def handle(transport, request):
 seen.append(str(request.url)); return httpx.Response(200,json={})
guard.install()
with patch.object(httpx.HTTPTransport, 'handle_request', handle):
 try:
  with httpx.Client(event_hooks={'request':[mutate]},trust_env=False) as client:
   client.post('https://api.deepseek.com/chat/completions',json=payload)
 except RuntimeError: pass
print(json.dumps({'sent':guard.sent,'transport_requests':len(seen)}))
""")
        self.assertEqual(value, {"sent": 0, "transport_requests": 0})

    def test_preconnected_socket_write_denied(self):
        value = self.run_isolated("""
left,right=socket.socketpair()
guard.install()
blocked=False
try: left.sendall(b'x')
except RuntimeError: blocked=True
left.close();right.close()
print(json.dumps({'blocked':blocked,'sent':guard.sent}))
""")
        self.assertEqual(value, {"blocked": True, "sent": 0})

    def test_installed_hermes_shared_transport_once(self):
        value = self.run_isolated("""
import sys
sys.path.insert(0, '/opt/quant-fabric/06_services/hermes/hermes-agent')
from agent import process_bootstrap
inner=httpx.HTTPTransport()
view=process_bootstrap._shared_transport_cls()(inner)
def handle(transport, request):
 seen.append(str(request.url)); return httpx.Response(200,json={})
guard.install()
with patch.object(httpx.HTTPTransport, 'handle_request', handle):
 with httpx.Client(transport=view,trust_env=False) as client:
  client.post('https://api.deepseek.com/chat/completions',json=payload)
  try: client.post('https://api.deepseek.com/chat/completions',json=payload)
  except RuntimeError: pass
print(json.dumps({'sent':guard.sent,'transport_requests':len(seen)}))
""")
        self.assertEqual(value, {"sent": 1, "transport_requests": 1})

    def test_shared_wrapper_with_foreign_inner_denied(self):
        value = self.run_isolated("""
import sys
sys.path.insert(0, '/opt/quant-fabric/06_services/hermes/hermes-agent')
from agent import process_bootstrap
inner=httpx.MockTransport(lambda req: httpx.Response(200,json={}))
view=process_bootstrap._shared_transport_cls()(inner)
guard.install()
with httpx.Client(transport=view,trust_env=False) as client:
 try: client.post('https://api.deepseek.com/chat/completions',json=payload)
 except RuntimeError: pass
print(json.dumps({'sent':guard.sent}))
""")
        self.assertEqual(value, {"sent": 0})


if __name__ == "__main__":
    unittest.main()
