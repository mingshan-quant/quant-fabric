"""Build only a local reference from verified official bytes, preserving production pins."""
import copy
import hashlib
import json
from pathlib import Path
import tarfile
from verify_official_npm import B, freeze, sha

C=B.parent
result=json.loads((B/'actual-official-verification.json').read_bytes())
if result['all_official_matches'] is not True:raise ValueError('official verification incomplete')
oldraw=(C/'worker127-diagnostic/qf_research_profile_pins.json').read_bytes()
pins=json.loads(oldraw)
official={p['name']:p for p in result['results']}
changes=[]
for item in pins['packages']:
    public=official[item['name']]
    for row in public['files']:
        if not row['official_match']:raise ValueError('unverified observed file')
        expected=item['files'][row['path']]
        if expected!=row['official_sha256']:
            if row['path']!='package.json':raise ValueError('unexpected executable change requires new review')
            changes.append({'name':item['name'],'path':row['path'],'old':expected,'new':row['official_sha256']})
            item['files'][row['path']]=row['official_sha256']
    if any(c['name']==item['name'] for c in changes):
        tarball=B/'official'/item['name'].split('/')[1]/public['version']/'package.tgz'
        if sha(tarball.read_bytes())!=public['tarball_sha256']:raise ValueError('official tarball drift')
        root=B/'isolated-runtime/node_modules'/item['name']
        with tarfile.open(tarball,'r:gz') as t:
            members=[m for m in t.getmembers() if m.isfile()]
            for m in members:
                rel=Path(m.name).relative_to('package')
                if '..' in rel.parts:raise ValueError('tar scope')
                dst=root/rel
                if dst.is_symlink() or not dst.resolve().is_relative_to((B/'isolated-runtime').resolve()):raise ValueError('isolated path')
                dst.parent.mkdir(parents=True,exist_ok=True)
                # Owned isolated clone only; never alter cached or deployed sources.
                dst.write_bytes(t.extractfile(m).read())
if len(changes)!=4:raise ValueError('expected exact four metadata changes')
guardraw=(C/'worker127-diagnostic/qf_research_profile_guard.mjs').read_bytes()
freeze(B/'guard/qf_research_profile_guard.mjs',guardraw)
pinraw=(json.dumps(pins,indent=2,ensure_ascii=False)+'\n').encode()
freeze(B/'guard/qf_research_profile_pins.json',pinraw)
source=C/'worker127-integration-tests/test_official_runtime.mjs'
original=source.read_bytes()
adapted=original.decode().replace('../worker127-diagnostic/','../guard/').encode()
if original.decode().count('../worker127-diagnostic/')!=3:raise ValueError('fixture shape changed')
freeze(B/'fixture/test_official_runtime.mjs',adapted)
receipt={'status':'LOCAL_OFFICIAL_METADATA_SUCCESSOR_READY_FOR_BEHAVIOR_TEST',
         'actual_audit_sha256':sha((B/'actual127-audit.received.json').read_bytes()),
         'official_verification_sha256':sha((B/'actual-official-verification.json').read_bytes()),
         'original_pins_sha256':sha(oldraw),'candidate_pins_sha256':sha(pinraw),
         'guard_sha256':sha(guardraw),'changes':changes,
         'fixture_source_sha256':sha(original),'fixture_adapted_sha256':sha(adapted),
         'fixture_change':'only three relative guard/pins paths; anchor supplied explicitly',
         'production_changes':False,'activation':False,'model_calls':0,
         'coverage':'16 audited packages; additional transitive Mac dependencies are not asserted Windows-identical'}
raw=(json.dumps(receipt,indent=2)+'\n').encode();freeze(B/'fixture-preparation.json',raw)
print(json.dumps({'receipt_sha256':sha(raw),**receipt},indent=2))
