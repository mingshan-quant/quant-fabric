"""Freeze this local migration package; never accesses Hub."""
import hashlib
import json
from pathlib import Path

D=Path(__file__).resolve().parent

def main():
    names=['README.md','main_owned.py','migrate_report.py','prepare.py','freeze.py',
           'capture_readonly.py','p0.json','test_migration.py','test-results.json']
    names += [str(p.relative_to(D)) for base in ('package','fixture')
              for p in (D/base).rglob('*') if p.is_file()]
    assert (D/'migrate_report.py').read_bytes()==(D/'package/migrate_report.py').read_bytes()
    tests=json.loads((D/'test-results.json').read_bytes())
    assert tests['tests']==17 and not tests['errors'] and not tests['failures']
    value={'schema':'scoped_report_migration_builder_manifest_v1',
           'status':'FROZEN_FOR_MAIN_QUALIFICATION_NOT_ACCEPTED',
           'hub_writes_by_sidecar':False,'channel_sends_by_sidecar':0,
           'files':[{'path':name,'sha256':hashlib.sha256((D/name).read_bytes()).hexdigest(),
                     'bytes':(D/name).stat().st_size} for name in sorted(names)]}
    raw=(json.dumps(value,indent=2,sort_keys=True)+'\n').encode()
    p=D/'MANIFEST.json'
    if p.exists():assert p.read_bytes()==raw,'FROZEN_MANIFEST_DIFFERENT'
    else:
        with p.open('xb') as stream:stream.write(raw)
    print(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),'files':len(names),
                      'plan_sha256':hashlib.sha256((D/'package/plan.json').read_bytes()).hexdigest(),
                      'migration_sha256':hashlib.sha256((D/'package/migrate_report.py').read_bytes()).hexdigest()}))

if __name__=='__main__':main()
