"""Fresh exact deployment/preimage identities; no evaluation or ledger mutation."""
import hashlib
import json
from context import B, REMOTE, run, save


def main():
    expected = {}
    for name in ('report-evolution-plan.json', 'paired-hub-plan.json',
                 'compatibility-source-publication/plan.json'):
        for row in json.loads((B / name).read_bytes())['files']:
            expected[row['target']] = row['after_sha256']
    package = B / 'publication115/worker-v115'
    manifest = json.loads((package / 'local-worker-client_windows_v1_v115_manifest.json').read_bytes())
    for row in manifest['files']:
        expected['11_packages/local-worker-client_windows_v1/' + row['path']] = row['sha256']
    for src, dest in [('local-worker-client_windows_v1_v115.zip', 'local-worker-client_windows_v1.zip'),
                      ('local-worker-client_windows_v1_v115_manifest.json', 'local-worker-client_windows_v1_manifest.json')]:
        expected['11_packages/' + dest] = hashlib.sha256((package / src).read_bytes()).hexdigest()
    result = run('BASE=' + repr(REMOTE) + '\nEXPECTED=' + repr(expected) + r'''
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
R=Path('/opt/quant-fabric');B=Path(BASE);D=B.parent
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
rows=[]
for name,expected in EXPECTED.items():
 row=ref(R/name);row['expected_sha256']=expected;row['matches']=row['sha256']==expected;rows.append(row)
old=[]
for rel,digest in [('continuation-20260913/frozen/delivery-manifest.json','05e841fd4816a733159673d522dbdf12c2cd5c6ec2ee1e38bfb78f55126d9f1b'),
 ('integrated-20260912/frozen/delivery-manifest.json','7d06d9cc7150ea4d83405df7d3cea0a1efb0807a5d5c3c053df24853ed75664e')]:
 row=ref(D/rel);row['matches']=row['sha256']==digest;old.append(row)
preimages=[]
for base in (B/'preimage',B/'compatibility-source-publication/preimage',
 B/'publication114/transaction-113-to-114/preimage113',B/'publication115/transaction-114-to-115/preimage114'):
 if base.is_dir():
  preimages.extend(ref(p) for p in sorted(base.rglob('*')) if p.is_file() and not p.is_symlink())
transactions=[]
for d in (B/'publication114/transaction-113-to-114',B/'publication115/transaction-114-to-115'):
 transactions.extend(ref(p) for p in sorted(d.glob('*.json')) if p.is_file())
print(json.dumps({'at':datetime.now(timezone.utc).isoformat(),'deployed':rows,
 'all_deployed_pins_match':all(r['matches'] for r in rows),'old_frozen_packages':old,
 'old_frozen_packages_unchanged':all(r['matches'] for r in old),'preimages':preimages,
 'transactions':transactions,'windows_direct_write':False}))
''', 120)
    save('final-deployment-identity.json', result)
    assert result['all_deployed_pins_match'] and result['old_frozen_packages_unchanged']
    print(json.dumps({'deployed_pins':len(result['deployed']),'preimages':len(result['preimages']),
                      'all_match':True,'old_frozen_unchanged':True}))


if __name__ == '__main__':
    main()
