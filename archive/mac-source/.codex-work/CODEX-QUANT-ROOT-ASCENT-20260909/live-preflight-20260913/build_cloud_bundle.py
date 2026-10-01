"""Readable scoped cloud navigation; raw canonical/credentials remain on Hub."""
from pathlib import Path
import hashlib
import json
from context import B, REMOTE, save

receipt=json.loads((B/'frozen-receipt.json').read_bytes())
names=['DELIVERY.md','ACCEPTANCE-DELTA.md','delivery-facts.json','delivery-manifest.json']
parts=['CODEX-QUANT-ROOT-ASCENT-20260909\nQF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913\n'
       'SCOPED BUILDER EVIDENCE, NOT INDEPENDENT ACCEPTANCE\n'
       'Hub frozen entry: '+REMOTE+'/frozen/\n'
       'Post-freeze discovery receipt: '+REMOTE+'/frozen-receipt.json\n'
       'Post-freeze knowledge receipts: /opt/quant-fabric/04_reports/'+B.parent.name+
       '/knowledge-closure-20260913-live-preflight/\n']
for name in names:
    raw=(B/'frozen'/name).read_bytes()
    if name=='delivery-manifest.json':assert hashlib.sha256(raw).hexdigest()==receipt['manifest']['sha256']
    if name=='delivery-facts.json':assert hashlib.sha256(raw).hexdigest()==receipt['delivery']['sha256']
    parts.append('\n===== '+name+' | SHA256 '+hashlib.sha256(raw).hexdigest()+' =====\n'+raw.decode())
parts.append('\n===== REGISTRY DISCOVERY RECEIPT, NOT HERMES CLAIM =====\n'+
             json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
raw=''.join(parts).encode('utf-8')
assert len(raw)<300000
for marker in (b'-----BEGIN PRIVATE KEY', b'-----BEGIN OPENSSH PRIVATE KEY', b'"lease_token":', b'"api_key":'):
    assert marker not in raw, 'Sensitive field cannot enter readable cloud bundle'
p=B/'cloud-delivery/BUILDER_EVIDENCE.txt';p.parent.mkdir(exist_ok=True)
if p.exists():assert p.read_bytes()==raw
else:
    with p.open('xb') as out:out.write(raw)
e={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'local_path':str(p),
   'scope':'PRIVATE_READABLE_BUILDER_NAVIGATION_AND_EXACT_MANIFEST; raw inputs remain authorized Hub references',
   'independent_acceptance':False,'whole_mission_complete':False}
save('cloud-delivery/bundle-build.json',e)
print(json.dumps(e))
