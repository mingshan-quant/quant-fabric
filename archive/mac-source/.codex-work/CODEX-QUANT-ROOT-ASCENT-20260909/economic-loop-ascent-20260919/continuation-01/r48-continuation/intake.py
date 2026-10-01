"""Bind the current Owner message and requested/runtime model without copying history."""
import hashlib
import json
import sys
from pathlib import Path

B = Path(__file__).resolve().parent
C = B.parent
sys.path.insert(0, str(C))
from context import save, stage_files

log = Path('/Users/dengmingshan/.codex/sessions/2026/05/20/rollout-2026-05-20T00-09-26-019e40ff-ce83-7791-9a83-5768cfa08586.jsonl')
owner = None
turn = None
for line in log.open():
    row = json.loads(line)
    payload = row.get('payload', {})
    if row.get('type') == 'turn_context':
        turn = {k: payload.get(k) for k in ('model', 'effort')}
        turn['at'] = row.get('timestamp')
    if row.get('type') == 'response_item' and payload.get('role') == 'user':
        text = '\n'.join(x.get('text', '') for x in payload.get('content', []) if isinstance(x, dict))
        if text.startswith('按现行SOP-2.14.6，承接CODEX-QUANT-ROOT-ASCENT-20260909'):
            owner = text
if owner is None:
    raise ValueError('exact_owner_message_not_found')
p = B / 'OWNER.received.txt'
raw = owner.encode()
if p.exists():
    assert p.read_bytes() == raw
else:
    p.write_bytes(raw)
receipt = {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'batch': 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1', 'continuation': 'CONTINUATION-01',
    'owner_source': {'path': str(p), 'sha256': hashlib.sha256(raw).hexdigest()},
    'model_observed': turn, 'source': 'current user message in local session log',
    'new_root': False, 'old_settlements_preserved': True,
    'sop_content_sha256': hashlib.sha256((B/'SOP-2.14.6.received.md').read_bytes()).hexdigest()}
save('r48-continuation/intake-receipt.json', receipt)
print(json.dumps(stage_files([p, B/'intake-receipt.json']), ensure_ascii=False))
