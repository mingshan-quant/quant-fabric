"""Actual handler with memory sockets and synthetic exchange/Google responses.

No listener, browser, credential read, token exchange or external API request.
"""
from contextlib import redirect_stdout, redirect_stderr
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"runtime/hub"))
spec = importlib.util.spec_from_file_location("oauth_auth_only_candidate", ROOT/"runtime/hub/google_oauth_loopback_receiver.py")
O = importlib.util.module_from_spec(spec); spec.loader.exec_module(O)
FAKE_CODE = "SYNTHETIC_CODE_NEVER_LOG"
FAKE_MATERIAL = "SYNTHETIC_TOKEN_STDOUT_STDERR_NEVER_LOG"
STATE = "SYNTHETIC_EXPECTED_STATE"


class MemorySocket:
    def __init__(self, path):
        self.input = io.BytesIO(("GET " + path + " HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n").encode())
        self.output = bytearray()
    def makefile(self, *args, **kwargs): return self.input
    def sendall(self, data): self.output.extend(data)


class OAuthAuthOnly(unittest.TestCase):
    def handle(self, *, auth_only=True, path=None, rc=0, verified=True, chain="COMPLETED", error=None):
        path = path or "/?" + urllib.parse.urlencode({"code":FAKE_CODE,"state":STATE})
        sock = MemorySocket(path)
        server = SimpleNamespace(expected_state=STATE, auth_only=auth_only, result=None)
        proc = SimpleNamespace(returncode=rc, stdout=FAKE_MATERIAL, stderr=FAKE_MATERIAL)
        output = io.StringIO()
        with patch.object(O.subprocess,"run",return_value=proc,side_effect=error) as exchange, \
             patch.object(O,"verify_token",return_value=verified) as verify, \
             patch.object(O,"run_post_auth_chain",return_value={"status":chain}) as publish, \
             redirect_stdout(output), redirect_stderr(output):
            O.H(sock,("127.0.0.1",12345),server)
        text = sock.output.decode() + output.getvalue() + str(server.result)
        self.assertNotIn(FAKE_CODE,text); self.assertNotIn(FAKE_MATERIAL,text)
        return server, bytes(sock.output), exchange, verify, publish

    def test_auth_only_verified_handler_never_runs_old_chain(self):
        server,response,exchange,verify,publish = self.handle()
        self.assertEqual(server.result,("ok_auth_only",None))
        self.assertTrue(response.startswith(b"HTTP/1.0 200"))
        publish.assert_not_called(); verify.assert_called_once_with()
        exchange.assert_called_once_with([O.PY,str(O.SETUP),"--auth-code",FAKE_CODE],
            capture_output=True,text=True,timeout=240,cwd=str(O.ROOT))
        self.assertIn(b"Cache-Control: no-store",response)
        self.assertIn(b"Referrer-Policy: no-referrer",response)

    def test_default_handler_retains_original_complete_chain(self):
        server,response,exchange,verify,publish = self.handle(auth_only=False)
        self.assertEqual(server.result,("ok",None)); publish.assert_called_once_with()
        self.assertIn("待发修订已发布并读回",response.decode())

    def test_default_handler_retains_partial_chain_success_status(self):
        server,response,exchange,verify,publish = self.handle(auth_only=False,chain="PARTIAL")
        self.assertEqual(server.result,("ok",None)); publish.assert_called_once_with()
        self.assertIn("部分待 Hub 接续复核",response.decode())

    def test_missing_auth_only_attribute_is_legacy_default(self):
        sock = MemorySocket("/?"+urllib.parse.urlencode({"code":FAKE_CODE,"state":STATE}))
        server = SimpleNamespace(expected_state=STATE,result=None)
        with patch.object(O.subprocess,"run",return_value=SimpleNamespace(returncode=0)), \
             patch.object(O,"verify_token",return_value=True), \
             patch.object(O,"run_post_auth_chain",return_value={"status":"COMPLETED"}) as publish:
            O.H(sock,("127.0.0.1",1),server)
        publish.assert_called_once_with(); self.assertEqual(server.result,("ok",None))

    def test_auth_only_unverified_is_failure_and_does_not_publish(self):
        server,response,exchange,verify,publish = self.handle(verified=False)
        self.assertEqual(server.result,("auth_unverified",None))
        self.assertTrue(response.startswith(b"HTTP/1.0 502")); publish.assert_not_called()
        exchange.assert_called_once(); verify.assert_called_once()

    def test_default_unverified_preserves_original_exit_kind_and_no_chain(self):
        server,response,exchange,verify,publish = self.handle(auth_only=False,verified=False)
        self.assertEqual(server.result,("ok_unverified",None))
        self.assertTrue(response.startswith(b"HTTP/1.0 200")); publish.assert_not_called()

    def test_failed_exchange_does_not_leak_output_or_run_verify_chain(self):
        for only in (False,True):
            with self.subTest(auth_only=only):
                server,response,exchange,verify,publish = self.handle(auth_only=only,rc=1)
                self.assertEqual(server.result,("exchange_failed",None))
                self.assertTrue(response.startswith(b"HTTP/1.0 500"))
                verify.assert_not_called(); publish.assert_not_called()

    def test_timeout_or_oserror_never_reaches_traceback_or_retry(self):
        errors = [subprocess.TimeoutExpired(["setup.py","--auth-code",FAKE_CODE],240,output=FAKE_MATERIAL,stderr=FAKE_MATERIAL),
                  RuntimeError(FAKE_CODE+FAKE_MATERIAL),OSError(FAKE_MATERIAL)]
        for err in errors:
            with self.subTest(error=type(err).__name__):
                server,response,exchange,verify,publish = self.handle(error=err)
                self.assertEqual(server.result,("exchange_failed",None)); exchange.assert_called_once()
                verify.assert_not_called(); publish.assert_not_called()
                self.assertNotIn(b"Traceback",response)

    def test_invalid_state_missing_code_ping_unknown_path_do_not_exchange(self):
        cases = [("/?code="+FAKE_CODE+"&state=WRONG",400), ("/?state="+STATE,400),
                 ("/ping",200),("/unknown?code="+FAKE_CODE,404),("/",200)]
        for path,status in cases:
            with self.subTest(path=path):
                server,response,exchange,verify,publish = self.handle(path=path)
                self.assertTrue(response.startswith(("HTTP/1.0 "+str(status)).encode()))
                self.assertIsNone(server.result); exchange.assert_not_called(); verify.assert_not_called(); publish.assert_not_called()

    def test_provider_error_has_no_echo_in_html_result_or_logs(self):
        server,response,exchange,verify,publish = self.handle(path="/?error="+urllib.parse.quote(FAKE_MATERIAL+"<script>"))
        self.assertEqual(server.result,("error",None)); exchange.assert_not_called()
        self.assertNotIn(b"<script>",response); publish.assert_not_called()

    def main(self, args=(), *, kind=None):
        created = []
        class Server:
            def __init__(self,address,handler): self.address=address; self.handler=handler; created.append(self)
            def handle_request(self): self.result=(kind or ("ok_auth_only" if self.auth_only else "ok"),FAKE_MATERIAL)
        capture = io.StringIO()
        with patch.object(O.sys,"argv",["receiver.py",*args]), \
             patch.object(O,"pending_auth_url",return_value=("SYNTHETIC_AUTH_URL",STATE,"http://localhost:18090")), \
             patch.object(O,"prepare",side_effect=AssertionError("no fresh credentials")), \
             patch.object(O,"HTTPServer",Server), patch.object(O.time,"time",return_value=0), \
             patch.object(O,"run_post_auth_chain",side_effect=AssertionError("main must not publish")), \
             redirect_stdout(capture), redirect_stderr(capture):
            code = O.main()
        self.assertNotIn(FAKE_MATERIAL,capture.getvalue())
        return code,created,capture.getvalue()

    def test_cli_flag_is_explicit_and_default_remains_false(self):
        for args, expected in (([],False),(["--auth-only"],True)):
            code,servers,text = self.main(args)
            self.assertEqual(code,0); self.assertIs(servers[0].auth_only,expected)
            self.assertEqual(servers[0].address,("127.0.0.1",18090))
            self.assertIs(servers[0].handler,O.H)

    def test_cli_auth_only_unverified_nonzero_and_legacy_unverified_zero(self):
        self.assertEqual(self.main(["--auth-only"],kind="auth_unverified")[0],3)
        self.assertEqual(self.main([],kind="ok_unverified")[0],0)
        self.assertEqual(self.main(["--auth-only"],kind="exchange_failed")[0],3)

    def test_prepare_only_auth_only_does_not_open_a_receiver(self):
        code,servers,text = self.main(["--prepare-only","--auth-only"])
        self.assertEqual(code,0); self.assertFalse(servers)

    def test_prepare_and_reuse_keep_original_pkce_state_scope_and_redirect(self):
        with tempfile.TemporaryDirectory() as temp:
            client,pending = Path(temp)/"synthetic_client.json",Path(temp)/"synthetic_pending.json"
            client.write_text(json.dumps({"installed":{"client_id":"SYNTHETIC_CLIENT_NOT_REAL"}}))
            with patch.object(O,"CLIENT",client),patch.object(O,"PENDING",pending), \
                 patch.object(O.secrets,"token_urlsafe",return_value="V"*128), \
                 patch.object(O.secrets,"token_hex",return_value="a"*64):
                first = O.prepare(18090); self.assertEqual(O.pending_auth_url(18090),first)
                self.assertIsNone(O.pending_auth_url(18091))
                q = urllib.parse.parse_qs(urllib.parse.urlparse(first[0]).query)
                self.assertEqual(q["scope"],["https://www.googleapis.com/auth/drive"])
                self.assertEqual(q["redirect_uri"],["http://localhost:18090"])
                self.assertEqual(q["code_challenge_method"],["S256"])
                self.assertEqual(q["code_challenge"],[base64.urlsafe_b64encode(hashlib.sha256(("V"*128).encode()).digest()).rstrip(b"=").decode()])
                self.assertEqual(q["state"],["a"*64]); self.assertEqual(q["access_type"],["offline"])
                d = json.loads(pending.read_bytes()); self.assertEqual(d["code_verifier"],"V"*128)

    def test_real_verify_function_uses_original_token_path_and_read_only_about(self):
        with tempfile.TemporaryDirectory() as temp:
            token = Path(temp)/"synthetic_token.json"; token.write_text(json.dumps({"token":FAKE_MATERIAL}))
            class Reply:
                status=200
                def __enter__(self): return self
                def __exit__(self,*args): return None
            with patch.object(O,"TOKEN",token),patch.object(O.urllib.request,"urlopen",return_value=Reply()) as request:
                self.assertTrue(O.verify_token())
                req = request.call_args.args[0]
                self.assertEqual(req.full_url,"https://www.googleapis.com/drive/v3/about?fields=user")
                self.assertEqual(req.get_method(),"GET"); self.assertIsNone(req.data)
                self.assertEqual(req.get_header("Authorization"),"Bearer "+FAKE_MATERIAL)
                self.assertEqual(request.call_args.kwargs,{"timeout":15})
            with patch.object(O,"TOKEN",token),patch.object(O.urllib.request,"urlopen",side_effect=RuntimeError(FAKE_MATERIAL)):
                self.assertFalse(O.verify_token())

    def test_original_post_auth_chain_is_three_bounded_steps_and_same_receipt(self):
        outputs = [dict(status="VERIFIED",readback_verified=True),dict(outcome="UPDATED",readback_verified=True),
                   dict(status="DRIVE_SCOPE_VERIFIED",read_verified=True)]
        calls = []
        def run(cmd,**kwargs):
            calls.append((cmd,kwargs)); return SimpleNamespace(returncode=0,stdout=json.dumps(outputs[len(calls)-1]))
        with tempfile.TemporaryDirectory() as temp:
            receipt = Path(temp)/"post_auth.json"; result = O.run_post_auth_chain(run,receipt)
            self.assertEqual(result["status"],"COMPLETED"); self.assertEqual(json.loads(receipt.read_bytes()),result)
        self.assertEqual([c[0] for c in calls],[O.CONSUMER_CMD,O.PUBLISH_CMD,O.VERIFY_CMD])
        self.assertEqual([c[1]["timeout"] for c in calls],[90,180,120])
        self.assertTrue(all(c[1]["stderr"] is subprocess.DEVNULL for c in calls))


if __name__ == "__main__": unittest.main()
