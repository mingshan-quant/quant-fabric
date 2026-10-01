"""Bounded read-only acceptance evidence capture; no signer or policy mutation."""
import datetime
import hashlib
import json
from pathlib import Path
import signal
import sqlite3
import socket

signal.alarm(40)
assert socket.gethostname() == 'cloud-hub-01'
R = Path('/opt/quant-fabric')
D = R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': {}}
def read(p):
    raw = p.read_bytes()
    out['files'][str(p)] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    return json.loads(raw)

out['mission_sha256'] = hashlib.sha256((D/'MISSION.md').read_bytes()).hexdigest()
out['root'] = read(R/'00_root_seed/current_root_package.json')
state = read(R/'14_ledgers/canonical_delivery_registry_state.json')
out['deliveries'] = []
for relative in ('closure_R2_manifest.json', 'r3/operating_delivery_manifest.json'):
    p = D / relative
    m = read(p)
    files = []
    for f in m['files']:
        path = Path(f['path'])
        try:
            b = path.read_bytes()
            h = hashlib.sha256(b).hexdigest()
            files.append({'path': str(path), 'expected': f['sha256'], 'actual': h, 'match': h == f['sha256']})
        except OSError as e:
            files.append({'path': str(path), 'error': type(e).__name__, 'match': False})
    h = out['files'][str(p)]['sha256']
    rows = [r for r in state.get('deliveries', []) if r.get('manifest_sha256') == h]
    out['deliveries'].append({'manifest': str(p), 'sha256': h, 'file_checks': files,
        'registry': [{k: r.get(k) for k in ('delivery_identity','status','registry_role','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256','accepted_at','canonical_decision')} for r in rows]})
    for r in rows:
        path = r.get('acceptance_evidence_path')
        if path:
            out.setdefault('acceptance_receipts', []).append(read(Path(path)))

out['hermes_report'] = read(R/'04_reports/r2r3_accept_health_20260910.json')
db = sqlite3.connect((R/'09_configs/hermes/state.db').as_uri()+'?mode=ro', uri=True, timeout=2)
db.row_factory = sqlite3.Row
db.execute('PRAGMA query_only=ON')
out['session_columns'] = [r['name'] for r in db.execute('PRAGMA table_info(sessions)')]
hits = list(db.execute("SELECT id,session_id,role,tool_name,tool_call_id,length(content) AS bytes FROM messages WHERE id > 92124 AND content LIKE '%r2r3_accept_health_20260910%' ORDER BY id DESC LIMIT 30"))
out['hits'] = [dict(r) for r in hits]
sids = sorted(set(r['session_id'] for r in hits))
out['sessions'] = []
for sid in sids:
    cols = [c for c in ('id','source','model','started_at','ended_at','end_reason') if c in out['session_columns']]
    info = dict(db.execute('SELECT '+','.join(cols)+' FROM sessions WHERE id=?',(sid,)).fetchone())
    selected = list(db.execute("SELECT id,role,tool_name,tool_call_id,content,tool_calls FROM messages WHERE session_id=? AND id>=? ORDER BY id LIMIT 120",(sid,min(r['id'] for r in hits if r['session_id']==sid)-25)))
    safe = []
    for row in selected:
        x = dict(row)
        content = x.pop('content') or ''
        calls = x.pop('tool_calls') or ''
        x.update(content_sha256=hashlib.sha256(content.encode()).hexdigest(),content_bytes=len(content.encode()))
        if row['role'] == 'tool':
            # Mission-scoped command results only. No config/env/session-wide raw export.
            if len(content) < 60000 and not any(w in content.lower() for w in ('access_token','refresh_token','api_key','bearer ','client_secret','password=')):
                x['content'] = content
            else:
                x['raw_withheld'] = 'size_or_secret_marker'
        if calls:
            parsed = json.loads(calls)
            x['calls'] = []
            for call in parsed:
                fn = call.get('function', {})
                args = fn.get('arguments', '')
                if not isinstance(args,str): args=json.dumps(args,ensure_ascii=False)
                record = {'id':call.get('id'),'name':fn.get('name'),'args_sha256':hashlib.sha256(args.encode()).hexdigest()}
                if len(args)<16000 and not any(w in args.lower() for w in ('access_token','refresh_token','api_key','bearer ','client_secret','password=')):
                    record['arguments'] = args
                x['calls'].append(record)
        safe.append(x)
    out['sessions'].append({'metadata':info,'messages':safe})
db.close()
print(json.dumps(out,ensure_ascii=False,indent=2))
