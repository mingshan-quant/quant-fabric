"""Assemble local immutable handoff metadata and a three-file diff; never deploy."""
import datetime
import difflib
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
sha=lambda raw:hashlib.sha256(raw).hexdigest()
verification=B/'verification/20260913T142615977988Z/result.json'
tests=json.loads(verification.read_bytes())
assert tests['passed'] and tests['tests']==19
files=[];diff=[]
for name in ('reporting_snapshot.py','reporting_dimensions.py','operating_report.py'):
    rel='10_scripts/'+name;old=(B/'preimage'/rel).read_bytes();new=(B/'candidate'/rel).read_bytes()
    compile(new,str(B/'candidate'/rel),'exec')
    assert sha(new)==tests['files']['candidate/'+rel]['sha256']
    files.append({'production_path':'/opt/quant-fabric/'+rel,'preimage':'preimage/'+rel,
        'candidate':'candidate/'+rel,'before_sha256':sha(old),'after_sha256':sha(new),
        'restore_requires_current_sha256':sha(new)})
    diff.extend(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),
                                   fromfile='a/'+rel,tofile='b/'+rel))
raw=''.join(diff).encode()
payload={'schema_version':'report_candidate_handoff_v1','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913',
    'status':'BUILDER_CANDIDATE_NOT_DEPLOYED_NOT_ACCEPTED','files':files,
    'patch_sha256':sha(raw),'deployment_and_rollback_contract':'DELIVERY.md',
    'delivery_sha256':sha((B/'DELIVERY.md').read_bytes()),
    'test_result':str(verification.relative_to(B)),'test_result_sha256':sha(verification.read_bytes()),
    'evidence':{p.name:sha(p.read_bytes()) for p in sorted(B.glob('fresh-*.json'))},
    'unchanged_faces':['Worker','paired Hub contract/runtime/controller/gates','daily/evolution schedules',
        'native sender','owner attention gate','sealed reports','economic grants/outcomes'],
    'production_writes':False,'models_or_qq':False,'protected_outcome_reads':False}
for name,data in [('changes.patch',raw),('integration-manifest.json',(json.dumps(payload,indent=2)+'\n').encode())]:
    with (B/name).open('xb') as stream:stream.write(data)
print(json.dumps(payload,indent=2))
