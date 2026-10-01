"""Fetch exact frozen Hub bytes and prepare a readable evidence-reference bundle."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from context import B, REMOTE, SSH, save

NAMES = ('DELIVERY.md', 'ACCEPTANCE-DELTA.md', 'delivery-facts.json',
         'delivery-manifest.json', 'remaining-conditions.json', 'final-deployment-identity.json')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    target = B / 'cloud-delivery/frozen-readback'
    target.mkdir(parents=True, exist_ok=True)
    scp = ['scp'] + SSH[1:-1] + [SSH[-1] + ':' + REMOTE + '/frozen/' + n for n in NAMES] + [str(target)]
    subprocess.run(scp, check=True, capture_output=True, timeout=90)
    subprocess.run(['scp'] + SSH[1:-1] + [SSH[-1] + ':' + REMOTE + '/frozen-receipt.json', str(B/'frozen-receipt.json')],
                   check=True, capture_output=True, timeout=30)
    receipt = json.loads((B/'frozen-receipt.json').read_bytes())
    assert sha((target/'delivery-manifest.json').read_bytes()) == receipt['manifest']['sha256']
    assert sha((target/'delivery-facts.json').read_bytes()) == receipt['delivery']['sha256']
    manifest = json.loads((target/'delivery-manifest.json').read_bytes())
    expected = {Path(r['path']).name:r['sha256'] for r in manifest['files'] if Path(r['path']).parent.as_posix()==REMOTE+'/frozen'}
    for n in NAMES:
        if n != 'delivery-manifest.json':
            assert sha((target/n).read_bytes()) == expected[n]
    paths = [target/n for n in NAMES] + [B/'frozen-receipt.json', B/'LEARNING.md', B/'OWNER_SCOPE_NOTE.txt',
        B/'private-publication/hub-publication.json', B/'private-publication/hub-anonymous-probe.json',
        B/'worker115-live-postactivation-rollback-dry-run.json']
    files = [{'relative_path':str(p.relative_to(B)), 'sha256':sha(p.read_bytes()),
              'bytes':p.stat().st_size, 'utf8':p.read_text()} for p in paths]
    body = {'schema':'qf_readable_frozen_evidence_reference_bundle_v1',
            'mission':B.parent.name,'frozen_manifest_sha256':receipt['manifest']['sha256'],
            'scope':'Complete UTF-8 documents below; executable sources, full raw tests, preimages and original economic archives are referenced by exact Hub path/hash, not all duplicated here',
            'independent_acceptance':False,'files':files}
    p=save('cloud-delivery/BUILDER_EVIDENCE.txt',body)
    save('cloud-delivery/local-bundle-identity.json',{'at':datetime.now(timezone.utc).isoformat(),
          'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size,'files':len(files),
          'frozen_manifest':receipt['manifest']})
    print(json.dumps({'bundle':str(p),'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())}))


if __name__=='__main__':
    main()
