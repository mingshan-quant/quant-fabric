"""One readable evidence entry; private research input bytes stay on their owner."""
import hashlib
import json
from context import B,REMOTE,save,stage_files

names=['DELIVERY.md','ACCEPTANCE-DELTA.md','OWNER_CONTINUATION.txt','frozen/delivery-manifest.json',
       'frozen-receipt.json','runtime/verified-live-chain.json','worker-sidecar/recovery118/README.md',
       'worker-sidecar/recovery118/RECOVERY_MANIFEST.json','governance-sidecar/registry-consumer-followup.json']
parts=['CODEX-QUANT-ROOT-ASCENT-20260909 | SOP-2.13 | PRIVATE DOWNLOAD\n',
       'Builder delivery only. Qualified independent acceptance and conditional economic continuation remain outstanding.\n',
       'Hub authoritative frozen entry: '+REMOTE+'/frozen/delivery-manifest.json\n',
       'No secret, private input body or protected economic outcome is included. Raw proof/test/source references are in the manifest.\n']
for name in names:
    raw=(B/name).read_bytes()
    parts.append('\n===== '+name+' | SOURCE_SHA256 '+hashlib.sha256(raw).hexdigest()+' =====\n'+raw.decode()+'\n')
raw=''.join(parts).encode();p=B/'cloud-delivery/BUILDER_EVIDENCE.txt';p.parent.mkdir(exist_ok=True)
if p.exists():assert p.read_bytes()==raw
else:
    with p.open('xb') as f:f.write(raw)
receipt=save('cloud-delivery/local-entry.json',{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
          'source_entries':names,'protected_input_embedded':False,'independent_acceptance':False})
stage_files([p,receipt,B/'build_cloud_entry.py',B/'governance-sidecar/registry-consumer-followup.json'])
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}))
