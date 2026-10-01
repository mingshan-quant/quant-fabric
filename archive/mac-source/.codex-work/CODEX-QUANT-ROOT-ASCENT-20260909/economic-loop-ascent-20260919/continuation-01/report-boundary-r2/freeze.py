"""Freeze and verify only this new candidate package."""
import ast,hashlib,json
from pathlib import Path
D=Path(__file__).resolve().parent
def main():
    names=['README.md','migrate_0003.py','main_owned.py','prepare_local.py','test_r2.py',
           'test-results.json','plan.json','source-native-readonly.json','freeze.py']
    names += [str(p.relative_to(D)) for folder in ('preimage','candidate','fixture','test_support')
              for p in (D/folder).rglob('*') if p.is_file()]
    for name in names:
        if name.endswith('.py'):ast.parse((D/name).read_bytes(),filename=name)
    result=json.loads((D/'test-results.json').read_bytes())
    assert result['tests']==26 and not result['errors'] and not result['failures']
    assert (D/'candidate/operating_report.py').read_bytes()==(D/'fixture/10_scripts/operating_report.py').read_bytes()
    value={'schema':'renderer_r2_exact_migration_builder_package_v1',
           'status':'FROZEN_MAIN_QUALIFICATION_PENDING_NOT_ACCEPTED','hub_writes_by_sidecar':0,'sends':0,
           'files':[{'path':n,'sha256':hashlib.sha256((D/n).read_bytes()).hexdigest(),
                     'bytes':(D/n).stat().st_size} for n in sorted(names)]}
    raw=(json.dumps(value,indent=2,sort_keys=True)+'\n').encode();p=D/'MANIFEST.json'
    if p.exists():assert p.read_bytes()==raw,'FROZEN_PACKAGE_DIFFERENT'
    else:
        with p.open('xb') as stream:stream.write(raw)
    print(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),'files':len(names),
                     'candidate_sha256':result['candidate_sha256'],
                     'plan_sha256':hashlib.sha256((D/'plan.json').read_bytes()).hexdigest()}))
if __name__=='__main__':main()
