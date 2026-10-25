#!/usr/bin/env python3
"""One-shot loopback receiver for the Google OAuth desktop flow (Hub side).

Pair with an SSH local forward from the owner's machine (same SSH as usual):
    ssh -L 18090:localhost:18090 <user>@<hub>
Then open the printed AUTH_URL in that machine's browser. The loopback
callback lands here via the tunnel, the OAuth state is verified, and the
official skill exchange (setup.py --auth-code) stores the token. Nothing is
printed from exchange output. --auth-only verifies the saved token without
running the historical consumer/publisher chain. The original setup CLI still
receives the one-use code in its argv; use only the original trusted host.
"""
import argparse, base64, datetime, hashlib, json, os, secrets, subprocess, sys, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from qf_knowledge_publication.runtime import PYTHON as PUBLICATION_PY

ROOT = Path('/opt/quant-fabric'); HERMES = ROOT/'09_configs/hermes'
PENDING = HERMES/'google_oauth_pending.json'; CLIENT = HERMES/'google_client_secret.json'
SETUP = HERMES/'skills/productivity/google-workspace/scripts/setup.py'
TOKEN = HERMES/'google_token.json'
PY = '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
SCOPE = 'https://www.googleapis.com/auth/drive'
CONSUMER_CMD = [PUBLICATION_PY, '-B', '-m', 'qf_knowledge_publication.consumer']
CONSUMER_CWD = '/opt/quant-fabric/10_scripts'
PUBLISH_CMD = [PUBLICATION_PY, '/opt/quant-fabric/10_scripts/publish_research_recovery_revision.py']
PUBLISH_CWD = '/opt/quant-fabric'
VERIFY_CMD = [PUBLICATION_PY, '/opt/quant-fabric/10_scripts/verify_drive_knowledge_scope.py']
VERIFY_CWD = '/opt/quant-fabric'
RECEIPT = Path('/opt/quant-fabric/04_reports/knowledge_publication_20260916/post-auth-chain-receipt.json')


def run_post_auth_chain(runner=None, receipt_path=None):
    """On a real consent: publish the pending tracks without further manual steps.

    Steps (each bounded, results recorded to a receipt): the mission knowledge
    consumer (track A) and the original-identity research-recovery publisher
    (track B, rev N from the local doc). Failures keep the token saved and are
    recorded for the existing chain; nothing prints secrets.
    """
    runner = runner or subprocess.run
    receipt_path = Path(receipt_path) if receipt_path else RECEIPT
    steps = []
    for name, cmd, cwd, timeout in (
            ('knowledge_consumer', CONSUMER_CMD, CONSUMER_CWD, 90),
            ('recovery_revision_publisher', PUBLISH_CMD, PUBLISH_CWD, 180),
            ('drive_scope_verify', VERIFY_CMD, VERIFY_CWD, 120)):
        entry = {'step': name}
        try:
            proc = runner(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, timeout=timeout)
            entry['returncode'] = proc.returncode
            out = (proc.stdout or '').strip()
            payload = {}
            try:
                payload = json.loads(out.splitlines()[-1]) if out else {}
            except Exception:
                payload = {}
            entry['result_status'] = payload.get('status') or payload.get('outcome')
            if name == 'knowledge_consumer':
                verified = payload.get('status') == 'VERIFIED' and payload.get('readback_verified') is True
            elif name == 'recovery_revision_publisher':
                verified = payload.get('outcome') in {'UPDATED', 'DEDUP_NOOP'} and payload.get('readback_verified') is True
            else:
                verified = payload.get('status') == 'DRIVE_SCOPE_VERIFIED' and payload.get('read_verified') is True
            entry['ok'] = proc.returncode == 0 and verified
        except Exception as exc:
            entry['ok'] = False
            entry['error'] = type(exc).__name__
        steps.append(entry)
    summary = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'steps': steps,
               'status': 'COMPLETED' if all(x.get('ok') for x in steps) else 'PARTIAL'}
    try:
        tmp = receipt_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
        os.replace(tmp, receipt_path)
    except Exception:
        pass
    return summary


def prepare(port):
    cid = json.loads(CLIENT.read_text())['installed']['client_id']
    verifier = secrets.token_urlsafe(96)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_hex(32)
    redirect = f'http://localhost:{port}'
    PENDING.write_text(json.dumps({'state': state, 'code_verifier': verifier, 'redirect_uri': redirect}, indent=2))
    url = 'https://accounts.google.com/o/oauth2/auth?' + urllib.parse.urlencode({
        'response_type': 'code', 'client_id': cid, 'redirect_uri': redirect, 'scope': SCOPE,
        'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256',
        'access_type': 'offline', 'prompt': 'consent'})
    return url, state, redirect


def verify_token():
    """Read-only liveness check of the freshly stored token (no secrets printed)."""
    try:
        tok = json.loads(TOKEN.read_text())
        at = tok.get('token') or ''
        if not at: return False
        req = urllib.request.Request('https://www.googleapis.com/drive/v3/about?fields=user',
                                     headers={'Authorization': 'Bearer ' + at})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except Exception:
        return False


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(parsed.query)
        if parsed.path == '/ping':
            self._page(200, 'pong（接收端在线；此请求不消耗授权机会）'); return
        if parsed.path not in ('', '/'):
            self._page(404, '路径不存在'); return
        code = (q.get('code') or [''])[0]; state = (q.get('state') or [''])[0]; error = (q.get('error') or [''])[0]
        if not q:
            self._page(200, 'OAuth 接收端等待中：请从授权链接完成同意后自动回到本页。'); return
        if error:
            self._page(400, '授权被拒绝；未输出授权响应细节。'); self.server.result = ('error', None); return
        if not code:
            self._page(400, '缺少 code；未消耗授权机会，可继续用原链接重试。'); return
        if state != self.server.expected_state:
            self._page(400, 'state 校验失败；未消耗授权机会（请使用唯一有效链接重试）。'); return
        try:
            proc = subprocess.run([PY, str(SETUP), '--auth-code', code], capture_output=True, text=True, timeout=240, cwd=str(ROOT))
        except Exception:
            # TimeoutExpired/CalledProcessError may contain argv, including the
            # one-use code. Never let their text reach the HTTPServer traceback.
            self._page(500, '兑换未完成；请由 Hub 核对脱敏状态，不重复兑换未知结果。')
            self.server.result = ('exchange_failed', None); return
        if proc.returncode == 0 and verify_token():
            if getattr(self.server, 'auth_only', False):
                self._page(200, '授权完成：令牌已保存并通过只读验证；未执行知识消费、历史修订发布或发布后校验。')
                self.server.result = ('ok_auth_only', None); return
            chain = run_post_auth_chain()
            if chain.get('status') == 'COMPLETED':
                self._page(200, '授权完成：令牌已验证，待发修订已发布并读回。可关闭本页并结束 SSH 隧道。')
            else:
                self._page(200, '授权完成：令牌已验证；发布链已尝试（部分待 Hub 接续复核）。可关闭本页并结束 SSH 隧道。')
            self.server.result = ('ok', None)
        elif proc.returncode == 0:
            auth_only = getattr(self.server, 'auth_only', False)
            self._page(502 if auth_only else 200, '令牌已保存，但即时验证未通过（请通知 Hub 复核）。')
            self.server.result = ('auth_unverified' if auth_only else 'ok_unverified', None)
        else:
            self._page(500, '兑换失败；请由 Hub 核对脱敏状态。'); self.server.result = ('exchange_failed', None)
    def _page(self, status, text):
        body = ('<!doctype html><meta charset="utf-8"><body style="font-family:sans-serif;padding:2em"><h2>' + text + '</h2></body>').encode()
        self.send_response(status); self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store'); self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a):
        pass


def pending_auth_url(port):
    """Reuse an existing pending session when its redirect matches the port."""
    try:
        d = json.loads(PENDING.read_text())
        if (d.get('state') and d.get('code_verifier')
                and d.get('redirect_uri') == f'http://localhost:{port}'):
            cid = json.loads(CLIENT.read_text())['installed']['client_id']
            challenge = base64.urlsafe_b64encode(hashlib.sha256(d['code_verifier'].encode()).digest()).rstrip(b'=').decode()
            url = 'https://accounts.google.com/o/oauth2/auth?' + urllib.parse.urlencode({
                'response_type': 'code', 'client_id': cid, 'redirect_uri': d['redirect_uri'], 'scope': SCOPE,
                'state': d['state'], 'code_challenge': challenge, 'code_challenge_method': 'S256',
                'access_type': 'offline', 'prompt': 'consent'})
            return url, d['state'], d['redirect_uri']
    except Exception:
        pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=18090)
    ap.add_argument('--prepare-only', action='store_true')
    ap.add_argument('--auth-only', action='store_true',
                    help='save/verify the original credential only; do not run any post-auth publication chain')
    ap.add_argument('--fresh', action='store_true', help='force a new state/PKCE instead of reusing pending')
    ap.add_argument('--timeout', type=int, default=900)
    a = ap.parse_args()
    reused = None if a.fresh else pending_auth_url(a.port)
    if reused is not None:
        url, state, redirect = reused
    else:
        url, state, redirect = prepare(a.port)
    print('AUTH_URL:'); print(url); print('REDIRECT:', redirect); print('STATE_TAIL:', state[-8:]); sys.stdout.flush()
    if a.prepare_only:
        return 0
    server = HTTPServer(('127.0.0.1', a.port), H)
    server.expected_state = state; server.result = None; server.timeout = 5; server.auth_only = a.auth_only
    deadline = time.time() + a.timeout
    while time.time() < deadline:
        server.handle_request()
        if server.result:
            kind, detail = server.result
            print('RESULT:', kind)  # Details may contain provider/setup secrets.
            return 0 if kind.startswith('ok') else (2 if kind == 'state_mismatch' else 3)
    print('RESULT: timeout'); return 4


if __name__ == '__main__':
    raise SystemExit(main())
