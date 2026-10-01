"""Package local candidates and evidence. No deployment or registration."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def record(path):
    raw=path.read_bytes()
    return {'path':str(path.relative_to(HERE)),'sha256':sha(raw),'bytes':len(raw)}

sources={}
patches=[]
for name in ['paired_program_runtime.py','research_program_controller.py']:
    before=HERE/'live/10_scripts'/name
    after=HERE/'candidate/10_scripts'/name
    a,b=before.read_text(),after.read_text()
    ast.parse(a);ast.parse(b)
    sources['10_scripts/'+name]={'preimage':record(before),'candidate':record(after)}
    patches.extend(difflib.unified_diff(a.splitlines(True),b.splitlines(True),
        fromfile='a/10_scripts/'+name,tofile='b/10_scripts/'+name))
api=json.loads((HERE/'api-edges.json').read_bytes())
edge=next(f for f in api['functions'] if f['name']=='claim_task_atomically')
before=edge['source']
after=(HERE/'candidate/api/claim_task_atomically.py').read_text()
ast.parse(after)
fragment=list(difflib.unified_diff(before.splitlines(True),after.splitlines(True),
    fromfile='a/06_services/cloud-hub-api/main.py',tofile='b/06_services/cloud-hub-api/main.py'))
for line in fragment:
    match=re.match(r'@@ -(\d+),(\d+) \+(\d+),(\d+) @@(.*)',line)
    if match:
        a,ac,b,bc,tail=match.groups()
        line=f'@@ -{int(a)+edge["start"]-1},{ac} +{int(b)+edge["start"]-1},{bc} @@{tail}\n'
    patches.append(line)
sources['06_services/cloud-hub-api/main.py']={
    'scope':'claim_task_atomically function only; preserve all other functions',
    'full_file_preimage_sha256':api['sha256'],'function_start':edge['start'],
    'function_preimage_sha256':sha(before.encode()),
    'function_candidate':record(HERE/'candidate/api/claim_task_atomically.py')}
with (HERE/'changes.patch').open('x') as f:f.write(''.join(patches))
runs={}
for mode in ['live','candidate']:
    paths=sorted((HERE/'verification').glob('*-'+mode+'/result.json'))
    path=paths[-1];result=json.loads(path.read_bytes())
    assert result['tests_run']==59, result
    assert result['errors']==0, result
    assert result['failures']==(6 if mode=='live' else 0), result
    runs[mode]={'result':record(path),'log':record(path.with_name('tests.log')),
                'tests':result['tests_run'],'failures':result['failures'],
                'resource_limits':result['resource_limits']}
facts=json.loads((HERE/'final-live-facts.json').read_bytes())
assert facts['actual_paired_economic_task_rows']==0
assert facts['frozen_semantic_task_rows']==0
for name in ['paired_program_runtime.py','research_program_controller.py']:
    assert facts['current_source_hashes']['10_scripts/'+name]==sources['10_scripts/'+name]['preimage']['sha256']
assert facts['api_claim_function']['sha256']==sha(before.encode())
manifest={'schema':'qf_paired_hub_candidate_delivery_v1','at':datetime.now(timezone.utc).isoformat(),
 'status':'READY_FOR_MAIN_INTEGRATION','deployed':False,'formal_acceptance':False,
 'all_writes_local_hub_only':True,'no_real_economic_execution':True,
 'sources':sources,'patch':record(HERE/'changes.patch'),'verification':runs,
 'facts':record(HERE/'final-live-facts.json'),'report':record(HERE/'DELIVERY.md'),
 'reproduction':{'cwd':str(HERE.parent),'live':'python3 -B hub/test_closure.py',
                 'candidate':'env QF_TEST_VARIANT=candidate python3 -B hub/test_closure.py'},
 'test_source':record(HERE/'test_closure.py'),
 'producer_attestation':record(HERE/'live/10_scripts/producer_attestation.py'),
 'frozen_fixture_source':{'path':str(HERE.parent.parent/'research-operating-20260913/hub-paired/test_hub_paired.py'),
   'sha256':sha((HERE.parent.parent/'research-operating-20260913/hub-paired/test_hub_paired.py').read_bytes())},
 'unchanged_faces':['qf_paired_calibration.py','paired_research_contract.py','safe_task_ingestion.py',
   'worker_dispatch_gate.py','Worker','preflight task families','capacity','acceptor tools','frozen histories'],
 'api_test_boundary':'Actual function bodies and producer_attestation; synthetic auth/HTTP context and claim-reply cache adapters, not live transport acceptance'}
with (HERE/'integration-manifest.json').open('x') as f:json.dump(manifest,f,indent=2)
print(json.dumps(manifest,indent=2))
