"""Publishable, readable evidence index; no secrets or economic outcomes."""
from datetime import datetime, timezone
import hashlib
import json
from context import B, REMOTE

receipt=json.loads((B/'frozen-receipt.json').read_bytes())
sections=[
    ('Builder outcome','DELIVERY.md'),
    ('Original-standard acceptance navigation','ACCEPTANCE-DELTA.md'),
    ('Frozen manifest','frozen/delivery-manifest.json'),
    ('Scoped diagnosis correction','claim-revalidation.json'),
    ('Actual Windows original engineering evidence','runtime-proof/worker-original-evidence.json'),
    ('Original evidence / synthetic recomputation check','runtime-proof/worker-proof-verified.json'),
    ('Post-activation recovery scope','worker/post-activation-recovery/README.md'),
    ('Registry discovery, not acceptance','frozen-receipt.json'),
]
parts=['# Paired Engineering Readiness / Same Mission\n',
       'Mission: CODEX-QUANT-ROOT-ASCENT-20260909\n',
       'Builder: OpenAI Codex; independent Hermes verdict/consumption PENDING.\n',
       'READY_FOR_GOVERNANCE; economic evidence increment=0; no new allocation or REOPEN.\n',
       'Worker116 actually consumed the private frozen input quality-only, executed a fixed fictitious fixture and returned its original evidence. Recovery-only read back the same output without recalculation.\n',
       'Hub entry: '+REMOTE+'/frozen/\n',
       'Frozen manifest SHA256: '+receipt['manifest']['sha256']+'\n',
       'This is a readable private knowledge publication, not a second canonical ledger. All original source and rollback references remain on the guarded Hub.\n']
for title,name in sections:
    p=B/name;raw=p.read_bytes()
    parts.extend(['\n## '+title+'\n', 'Source: '+REMOTE+'/'+name+'\n',
                  'SHA256: '+hashlib.sha256(raw).hexdigest()+'\n',raw.decode('utf-8'),'\n'])
raw='\n'.join(parts).encode('utf-8')
p=B/'cloud-delivery/BUILDER_EVIDENCE.txt';p.parent.mkdir(exist_ok=True)
with p.open('xb') as out:out.write(raw)
print(json.dumps({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
                  'manifest':receipt['manifest'],'created_at':datetime.now(timezone.utc).isoformat()}))
