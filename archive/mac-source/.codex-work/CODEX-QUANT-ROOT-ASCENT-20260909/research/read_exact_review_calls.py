"""Read four previously denied calls; do not execute or resubmit them."""
import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import signal
import socket
import sqlite3
import sys

signal.alarm(20)
sys.dont_write_bytecode = True
ROOT = Path('/opt/quant-fabric')
assert socket.gethostname() == 'cloud-hub-01'
HOME = ROOT / '09_configs/hermes'
RUNTIME = (ROOT / '06_services/hermes/hermes-agent').resolve()
SID = '20260909_205429_a32ebe'
query = (ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/HERMES_REVIEW_QUERY_MAIN.txt').read_bytes()
assert hashlib.sha256(query).hexdigest() == '904e55b5c15a872e4824056f0961e4417ffa0234423125a32fd73973c04d91e6'
sys.path.insert(0, str(RUNTIME))
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    from agent import redact
redact._mask_token = lambda value: '[REDACTED]'
redact._mask_token_nonreusable = lambda value: '[REDACTED]'


def clean(value):
    value = redact.redact_sensitive_text(value, force=True, redact_url_credentials=True)
    value = re.sub(r'https?://[^\s<>\x22\x27]+', '[URL_REDACTED]', value)
    value = re.sub(r'(?i)((?:api_?key|authorization|password|secret|token)\s*[:=]\s*)([^\s,;]+)', r'\1[REDACTED]', value)
    if len(value) > 10000:
        raise ValueError('call_size_bound')
    return value


c = sqlite3.connect((HOME / 'state.db').as_uri() + '?mode=ro', uri=True, timeout=2)
c.row_factory = sqlite3.Row
c.execute('PRAGMA query_only=ON')
assert c.execute("SELECT 1 FROM messages WHERE session_id=? AND role='user' AND (content=? OR trim(content)=?) LIMIT 1", (SID, query.decode(), query.decode().strip())).fetchone()
calls = {}
for row in c.execute("SELECT id,tool_calls FROM messages WHERE session_id=? AND role='assistant' AND tool_calls IS NOT NULL LIMIT 20", (SID,)):
    for call in json.loads(row['tool_calls'] or '[]'):
        function = call.get('function', {})
        args = function.get('arguments', {})
        args = json.loads(args) if isinstance(args, str) else args
        calls[call.get('id')] = (row['id'], function.get('name'), args)
items = []
for mid in (92113, 92116, 92120, 92124):
    row = c.execute("SELECT id,tool_call_id,tool_name,content FROM messages WHERE session_id=? AND id=? AND role='tool'", (SID, mid)).fetchone()
    assert row
    message_id, name, args = calls[row['tool_call_id']]
    assert name == row['tool_name']
    result, _ = json.JSONDecoder().raw_decode(row['content'].lstrip())
    raw = json.dumps(args, sort_keys=True, ensure_ascii=False)
    items.append({'result_message_id': mid, 'call_message_id': message_id, 'tool': name,
                  'arguments_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                  'arguments_redacted': clean(raw), 'error': clean(result['error']),
                  'executed_by_probe': False})
c.close()
print(json.dumps({'observed_at': datetime.now(timezone.utc).isoformat(), 'session_id': SID,
                  'calls': items, 'hub_writes': 0, 'model_calls': 0, 'approval_changes': 0}, indent=2))
