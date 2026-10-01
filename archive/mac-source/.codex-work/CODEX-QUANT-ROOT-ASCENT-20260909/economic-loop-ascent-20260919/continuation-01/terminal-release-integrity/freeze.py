"""Local candidate freeze. Does not deploy, submit ledger entries, or fabricate raw."""
import difflib
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
REL=Path('06_services/cloud-hub-api/main.py')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
p0=json.loads((B/'p0.json').read_text())
custody=json.loads((B/'custody-p0.json').read_text())
tests=json.loads((B/'test-results.json').read_text())
assert tests['errors']==tests['failures']==0
def save(name,value):
    raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode() if not isinstance(value,bytes) else value
    path=B/name;path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():assert path.read_bytes()==raw,str(path)
    else:
        with path.open('xb') as handle:handle.write(raw)
    return {'path':str(path.relative_to(B)),'sha256':sha(path),'bytes':len(raw)}

first,second=(r['payload'] for r in p0['commits'])
original='/opt/quant-fabric/03_evidence/inbox/'+second['stored_as']
surviving=p0['files'][original]['text'].encode()
assert hashlib.sha256(surviving).hexdigest()==second['content_sha256']
raw_ref=save('custody/4062-'+second['content_sha256']+'.json',surviving)
correction={'event':'engineering_evidence','evidence_type':'terminal_release_custody_correction',
    'event_id':'terminal-release-collision-4061-4062-20260919',
    'status':'CANDIDATE_NOT_PUBLISHED','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
    'batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1','continuation':'CONTINUATION-01',
    'fact_cutoff':custody['at'],'affected_path':original,
    'affected_index_records':[{'commit_seq':row['commit_seq'],'content_sha256':row['payload']['content_sha256'],
        'commit_sha256':row['payload']['_v8_commit_sha256'],'stored_as':row['payload']['stored_as']} for row in p0['commits']],
    'first_raw_status':'RAW_NOT_RECOVERED_IN_BOUNDED_SEARCH','first_raw_reconstructed':False,
    'second_raw_snapshot':raw_ref,'current_file_matches_commit':4062,
    'supersede_scope':'Correct path-to-content interpretation only; preserve both original index rows and all release history.',
    'prohibited_inference':'The surviving4062 file is NOT valid raw evidence for4061.',
    'recovery_rule':'Use only exact located raw whose SHA256 matches4061; never fabricate from index/task summaries.',
    'economic_evidence':False,'independent_acceptance':'NOT_PERFORMED',
    'next_consumer':'Main integrator, then existing Hermes engineering custody/independent acceptance path',
    'evidence_refs':{name:sha(B/name) for name in ('p0.json','source-p0.json','custody-p0.json','custody-conventions-p0.json','test-results.json')}}
save('correction-candidate.json',correction)
diff=''.join(difflib.unified_diff((B/'preimage'/REL).read_text().splitlines(True),(B/'candidate'/REL).read_text().splitlines(True),fromfile='a/'+str(REL),tofile='b/'+str(REL)))
save('producer.patch',diff.encode())
manifest={'schema_version':'terminal_release_integrity_builder_candidate_v1',
    'status':'STAGED_NOT_DEPLOYED','preimage_sha256':sha(B/'preimage'/REL),'candidate_sha256':sha(B/'candidate'/REL),
    'tests':tests['tests'],'independent_acceptance':False,'hub_writes':False,
    'changed_remote_surface_candidate':str(REL),'files':{str(p.relative_to(B)):{'sha256':sha(p),'bytes':p.stat().st_size}
        for p in sorted(B.rglob('*')) if p.is_file() and p.name!='MANIFEST.json'}}
save('MANIFEST.json',manifest)
print(json.dumps({'candidate_sha256':manifest['candidate_sha256'],'manifest_sha256':sha(B/'MANIFEST.json'),
                  'patch_sha256':sha(B/'producer.patch'),'tests':tests['tests'],'first_raw':correction['first_raw_status']},indent=2))
