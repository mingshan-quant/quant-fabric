"""Freeze only appended refresh artifacts; preserve the prior sidecar manifest."""
import hashlib
import json
from pathlib import Path
B=Path(__file__).resolve().parent
target=B/'acceptance-entrypoint-refresh.manifest.json'
rows=[]
for p in sorted(B.glob('acceptance-entrypoint-refresh.*')):
    if p==target:continue
    assert p.is_file() and not p.is_symlink(),p
    raw=p.read_bytes();rows.append({'path':p.name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
old=hashlib.sha256((B/'manifest.json').read_bytes()).hexdigest()
assert old=='dd1983255d709b97db94835b16680f7e6828562068b8c31cab2ef3d62325ba0f'
obj={'schema':'bounded_entrypoint_refresh_manifest_v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
     'prior_sidecar_manifest_sha256':old,'publication':'LOCAL_ONLY_NO_HUB_WRITES',
     'files':rows,'acceptance_granted_by_builder':False}
raw=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
if target.exists():assert target.read_bytes()==raw
else:
    with target.open('xb') as f:f.write(raw)
print(json.dumps({'files':len(rows),'manifest_sha256':hashlib.sha256(raw).hexdigest()}))
