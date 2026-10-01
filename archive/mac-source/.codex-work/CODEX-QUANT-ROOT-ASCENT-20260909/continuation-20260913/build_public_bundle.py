"""Portable textual custody bundle; protected preimages stay on the Hub."""
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
sha=lambda raw:hashlib.sha256(raw).hexdigest()

def main():
    receipt=json.loads((B/'frozen-receipt.json').read_bytes())
    files={}
    for p in sorted((B/'frozen').rglob('*')):
        if p.is_file():
            raw=p.read_bytes()
            files[str(p.relative_to(B))]={'sha256':sha(raw),'bytes':len(raw),'content_utf8':raw.decode('utf-8')}
    for name in ['frozen-receipt.json','delivery-stage-receipt.json','worker-installation-gap.json',
                 'capacity/CAPACITY_DELIVERY.md','capacity/accounting-receipt.json',
                 'recovery/PROCEDURE.md','recovery/VERIFICATION.json','live-recovery-dry-run.json',
                 'research/preparation-successor/PREPARED-INPUT.json',
                 'research/preparation-successor/guarded-public-fetch-receipt.json']:
        raw=(B/name).read_bytes()
        files[name]={'sha256':sha(raw),'bytes':len(raw),'content_utf8':raw.decode('utf-8')}
    data={'mission':B.parent.name,'schema':'public_frozen_delivery_text_bundle_v1',
          'root_entry':'frozen/DELIVERY.md','manifest':receipt['manifest'],
          'independent_acceptance':False,'whole_mission_complete':False,
          'scope':'Exact frozen sources and selected evidence. Complete 46-reference execution evidence and protected recovery dependencies remain at their hash-bound Hub locations.',
          'files':files}
    raw=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode()
    for forbidden in (b'-----BEGIN OPENSSH PRIVATE KEY-----',b'-----BEGIN RSA PRIVATE KEY-----',b'-----BEGIN EC PRIVATE KEY-----'):
        assert forbidden not in raw
    with (B/'PUBLIC-DELIVERY.json').open('xb') as f:f.write(raw)
    info={'path':str(B/'PUBLIC-DELIVERY.json'),'sha256':sha(raw),'bytes':len(raw),'files':len(files)}
    with (B/'public-bundle-receipt.json').open('x') as f:json.dump(info,f,indent=2)
    print(json.dumps(info))

if __name__=='__main__':main()
