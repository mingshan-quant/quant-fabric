"""Create local evidence identities and patch, never publish or deploy."""
import ast
import datetime
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BASE=Path(__file__).resolve().parent
def identity(p):
    raw=p.read_bytes()
    return {'path':str(p.relative_to(BASE)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
result=subprocess.run([sys.executable,'-B',str(BASE/'test_operations.py')],capture_output=True,text=True)
test={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':result.returncode,
      'stdout':result.stdout,'stderr':result.stderr,'test_source':identity(BASE/'test_operations.py')}
assert result.returncode==0,test
with (BASE/'local-tests.json').open('x') as f:json.dump(test,f,ensure_ascii=False,indent=2)
patch=[];changes=[]
native=json.loads((BASE/'native-validation-integrated.json').read_bytes())
assert native['tests']['failures']==native['tests']['errors']==0
assert native['production_sources_unchanged'] is True
assert native['same_process_comparison']['old_event_identities_preserved'] is True
for p in sorted((BASE/'candidate/10_scripts').glob('*.py')):
    rel=p.relative_to(BASE/'candidate');before=BASE/'preimage'/rel
    ast.parse(p.read_text())
    assert native['candidate_source_hashes'][p.stem]==identity(p)['sha256'],p
    changes.append({'target':'/opt/quant-fabric/'+str(rel),'preimage':identity(before),'candidate':identity(p)})
    patch.extend(difflib.unified_diff(before.read_text().splitlines(True),p.read_text().splitlines(True),
        fromfile='a/'+str(rel),tofile='b/'+str(rel)))
with (BASE/'operations.patch').open('x') as f:f.write(''.join(patch))
files=['MISSION.received.md','SOP.received.md']
intake=[{'path':str(BASE.parent/n),'sha256':hashlib.sha256((BASE.parent/n).read_bytes()).hexdigest()} for n in files]
manifest={'schema':'operations_sidecar_delivery_v1','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1','continuation':'CONTINUATION-01',
    'status':'READY_FOR_MAIN_INTEGRATION_NOT_DEPLOYED','scope':'operations/','intake':intake,
    'changes':changes,'evidence':[identity(BASE/n) for n in ['README.md','operations.patch','test_operations.py',
        'local-tests.json','native-validation-integrated.json','source-inspection.json','reader-inspection.json',
        'query-plan-probe.json','optional-cleanup-audit.json','program-bindings.json',
        'historical-program-links.json','historical-program-links-more.json',
        'controller-query-probe.json','programcontroller-perf.patch','controller_query_probe.py',
        'observer-cron-proof.json','supply-reader-inspection.json','supply-consumer-inspection.json']],
    'optional_controller_patch':{'target':'/opt/quant-fabric/10_scripts/research_program_controller.py',
        'preimage':identity(BASE/'preimage/10_scripts/research_program_controller.py'),
        'patch':identity(BASE/'programcontroller-perf.patch'),
        'candidate_sha256':json.loads((BASE/'controller-query-probe.json').read_bytes())['candidate_source_sha256'],
        'scope':'Two full-history scan hints only; keep floor-bounded supply query indexed'},
    'production_deployment':False,'production_deletion':False,'economic_experiments_dispatched':0,
    'independent_acceptance':'NOT_PERFORMED_BY_BUILDER','next_consumer':'Main CONTINUATION-01 integrator'}
with (BASE/'delivery-manifest.json').open('x') as f:json.dump(manifest,f,ensure_ascii=False,indent=2)
print(json.dumps(identity(BASE/'delivery-manifest.json'),indent=2))
