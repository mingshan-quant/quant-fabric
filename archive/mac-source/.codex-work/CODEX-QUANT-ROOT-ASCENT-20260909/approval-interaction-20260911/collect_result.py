"""Read only the new native session and bound registry; preserve receipts without adjudicating."""
import datetime,hashlib,json,sqlite3
from pathlib import Path
B=Path(__file__).resolve().parent
R=Path('/opt/quant-fabric');D=B.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
start=json.loads((B/'launch_started.json').read_text())
prompt=(B/'REVIEW_REQUEST_R1.md').read_text()
c=sqlite3.connect('file:/opt/quant-fabric/09_configs/hermes/state.db?mode=ro',uri=True)
c.row_factory=sqlite3.Row
matches=c.execute('SELECT DISTINCT session_id FROM messages WHERE id>? AND role=? AND content=?',
                  (start['message_watermark'],'user',prompt)).fetchall()
assert len(matches)==1,'NATIVE_SESSION_NOT_UNIQUELY_RECEIVED'
sid=matches[0][0]
messages=[dict(r) for r in c.execute('SELECT * FROM messages WHERE session_id=? ORDER BY id',(sid,))]
session=dict(c.execute('SELECT * FROM sessions WHERE id=?',(sid,)).fetchone())
end=json.loads((B/'launch_end.json').read_text()) if (B/'launch_end.json').exists() else None
man=json.loads((B/'supporting_manifest_r1.json').read_text())
registry=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_text())
fields=('delivery_identity','manifest_sha256','status','registry_role','canonical_accepted',
        'acceptance_evidence_path','acceptance_evidence_sha256','accepted_at','canonical_decision')
scopes={m['path']:[{k:r.get(k) for k in fields} for r in registry.get('deliveries',[])
          if r.get('manifest_sha256')==m['sha256']] for m in man['unchanged_mature_scopes']}
own=[]
if (B/'hermes-return').exists():
 for p in sorted((B/'hermes-return').rglob('*')):
  if p.is_file() and not p.is_symlink():
   own.append({'path':str(p.relative_to(B)),'sha256':sha(p),'bytes':p.stat().st_size})
record={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request_sha256':sha(B/'REVIEW_REQUEST_R1.md'),
 'session':session,'messages':messages,'launch_end':end,'registry_scopes':scopes,'hermes_files':own,
 'builder_custody_not_acceptance':True,'config_sha256':sha(R/'09_configs/hermes/config.yaml'),
 'scanner_sha256':sha(R/'09_configs/hermes/bin/tirith'),
 'mature_manifest_hashes':{p['path']:sha(D/p['path']) for p in man['unchanged_mature_scopes']}}
name='native-result-capture.json' if end else 'native-running-capture.json'
with (B/name).open('x') as f:json.dump(record,f,ensure_ascii=False,indent=2)
print(json.dumps({'path':str(B/name),'sha256':sha(B/name),'session_id':sid,
 'messages':len(messages),'launch_end':end,'hermes_files':own,'registry_scopes':scopes}))
