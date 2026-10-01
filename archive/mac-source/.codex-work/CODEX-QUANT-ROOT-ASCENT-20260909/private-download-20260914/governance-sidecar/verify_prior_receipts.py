"""Recompute the two public acceptance artifact hashes without signing-key access."""
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save
CODE=r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');p=R/'14_ledgers/canonical_delivery_registry_state.json';raw=p.read_bytes();reg=json.loads(raw)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'registry_sha256':hashlib.sha256(raw).hexdigest(),'receipts':[],'signature_reverification':'NOT_PERFORMED_NO_SIGNING_MATERIAL_ACCESSED'}
for r in reg['deliveries']:
 if r.get('delivery_id') not in ['QF-20260913-PAIRED-LIVE-PREFLIGHT-CLOSURE-R1','QF-20260913-LIVE-PREFLIGHT-KNOWLEDGE-APPENDIX']:continue
 ap=Path(r['acceptance_evidence_path']);ap.relative_to(R/'15_hub_acceptance');assert ap.is_file() and not ap.is_symlink() and ap.stat().st_size<250000
 ar=ap.read_bytes();sha=hashlib.sha256(ar).hexdigest();assert sha==r['acceptance_evidence_sha256'];a=json.loads(ar)
 out['receipts'].append({'delivery_id':r['delivery_id'],'path':str(ap),'sha256':sha,'bytes':len(ar),'registry_hash_match':True,'artifact':{k:v for k,v in a.items() if k not in ['signature','hmac','hmac_sha256']},'registry_decision':r['canonical_decision'],'canonical_accepted':r['canonical_accepted'],'event_id':r['event_id'],'reviewed_at':r['reviewed_at'],'consumed_at':r['recorded_at']})
assert len(out['receipts'])==2
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
    result=run(CODE,25)
    save('governance-sidecar/verified-prior-receipts.json',result)
    print(json.dumps({'at':result['at'],'receipts':[{'delivery_id':r['delivery_id'],'sha256':r['sha256'],'hash_match':r['registry_hash_match']} for r in result['receipts']]}))
