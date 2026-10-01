"""Independent readback surface, not an independent acceptance evaluator."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import socket

signal.alarm(30)
R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
IDENTITY = 'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd'
assert socket.gethostname() == 'cloud-hub-01'
raw = (D/'closure_R2_manifest.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == '96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
manifest = json.loads(raw)
checked = []
for row in manifest['files']:
    p = Path(row['path'])
    assert p.is_relative_to(D) and p == p.resolve() and p.is_file()
    body = p.read_bytes()
    assert len(body) == row['size'] and hashlib.sha256(body).hexdigest() == row['sha256'], str(p)
    checked.append(str(p))
state_path = R/'14_ledgers/canonical_delivery_registry_state.json'
state_raw = state_path.read_bytes()
state = json.loads(state_raw)
fields = ('event_type','delivery_id','registry_role','status','manifest_path','delivery_identity',
          'manifest_sha256','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256',
          'supersedes_delivery_identity','timestamp','discovered_at')
rows = [{k:r.get(k) for k in fields} for r in state.get('deliveries',[]) if r.get('delivery_identity') == IDENTITY]
out = {'observed_at':datetime.now(timezone.utc).isoformat(), 'builder_readback':True,
       'independent_acceptance':False,'files_recomputed':len(checked),'all_hashes_match':True,
       'manifest_sha256':hashlib.sha256(raw).hexdigest(),'delivery_identity':IDENTITY,
       'registry_generated_at':state.get('generated_at'),'registry_sha256':hashlib.sha256(state_raw).hexdigest(),
       'registry_rows':rows,'notification_acknowledged':IDENTITY in state.get('notified_delivery_identities',[])}
path = D/'research'/('closure_R2_readback-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
with path.open('xb') as f:
    f.write((json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode())
print(json.dumps(dict(out,receipt_path=str(path),receipt_sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
