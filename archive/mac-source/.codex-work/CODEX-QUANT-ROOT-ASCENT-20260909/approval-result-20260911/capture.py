"""Retrieve one existing native review; never execute its tools or grant consent."""
import datetime
import hashlib
import json
from pathlib import Path
import socket
import sqlite3

assert socket.gethostname() == 'cloud-hub-01'
R = Path('/opt/quant-fabric')
B = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
A = B / 'approval-visible-20260911-061405'
sid = '20260911_142423_3d852b'
out = {'cutoff': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'session_id': sid,
       'host': socket.gethostname(), 'files': {}, 'builder_role': 'RESULT_CUSTODY_ONLY'}
for rel in ('launch_started.json', 'native_session_receipt.json', 'launch_end.json'):
    p = A / rel
    raw = p.read_bytes()
    out['files'][str(p)] = {'sha256': hashlib.sha256(raw).hexdigest(), 'value': json.loads(raw)}
out['root'] = json.loads((R/'00_root_seed/current_root_package.json').read_text())
out['mission_sha256'] = hashlib.sha256((B/'MISSION.md').read_bytes()).hexdigest()
db = sqlite3.connect((R/'09_configs/hermes/state.db').as_uri()+'?mode=ro', uri=True)
db.row_factory = sqlite3.Row
db.execute('PRAGMA query_only=ON')
out['session'] = dict(db.execute('SELECT id,source,model,started_at,ended_at,end_reason,message_count,tool_call_count FROM sessions WHERE id=?', (sid,)).fetchone())
out['messages'] = []
for row in db.execute('SELECT id,role,tool_name,tool_call_id,content,tool_calls FROM messages WHERE session_id=? ORDER BY id', (sid,)):
    x = dict(row)
    raw = json.dumps(x, ensure_ascii=False)
    assert not any(marker in raw.lower() for marker in ('access_token', 'refresh_token', 'client_secret', 'password=', 'bearer '))
    out['messages'].append(x)
request = (A/'REVIEW_CHECKLIST.md').read_text()
out['exact_request_sessions'] = [dict(r) for r in db.execute('SELECT id,session_id FROM messages WHERE role=? AND content=?', ('user', request))]
db.close()
hashes = {
 'R2': '96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469',
 'R3': 'ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24',
 'claim_repair': 'afe502da2e97a83a1ed3da988838fed352f35b5ab0161514135ad23c1c45f311',
 'monitor_daily': 'eee54e6e79435fafffc68aebe3220778678e6efa37c2d11590bc23c2c11485ea',
 'offline_collaboration': '23331d9a66e838494b4067d33f1bac598779804bb9e5e36bc626d76eb53cdcd4'}
registry = json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_text())
fields = ('delivery_identity','status','registry_role','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256','accepted_at','canonical_decision')
out['registry'] = {scope: [{k: r.get(k) for k in fields} for r in registry.get('deliveries', []) if r.get('manifest_sha256') == h] for scope,h in hashes.items()}
out['scope_hashes'] = hashes
out['attempt_files'] = sorted(p.name for p in A.iterdir() if p.is_file())
out['knowledge_index'] = json.loads((B/'knowledge/delivery-checkpoint.json').read_text())
out['publication'] = json.loads((B/'knowledge/publication.json').read_text())
print(json.dumps(out, ensure_ascii=False, indent=2))
