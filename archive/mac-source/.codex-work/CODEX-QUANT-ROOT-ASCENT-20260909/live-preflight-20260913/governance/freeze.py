"""Freeze only this local read-only sidecar; no remote publication."""
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
rows=[]
for p in sorted(B.iterdir()):
    if p.name=='manifest.json':continue
    assert p.is_file() and not p.is_symlink(),p
    raw=p.read_bytes()
    rows.append({'path':p.name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
manifest={'schema':'local_governance_sidecar_manifest_v1',
          'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'live-preflight-20260913',
          'scope':'read-only governance evidence; no dispatch or Acceptance',
          'remote_publication_performed':False,'files':rows}
raw=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
p=B/'manifest.json'
if p.exists():assert p.read_bytes()==raw,p
else:
    with p.open('xb') as f:f.write(raw)
print(json.dumps({'path':str(p),'files':len(rows),'sha256':hashlib.sha256(raw).hexdigest()}))
