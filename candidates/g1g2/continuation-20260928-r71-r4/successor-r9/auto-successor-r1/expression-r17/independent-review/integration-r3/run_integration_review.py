"""Persist bounded integration evidence; no numeric re-run or operational action."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PYTHON='/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
RUN=HERE/'runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
RUN.mkdir(parents=True,exist_ok=False)
FILES=list((ROOT/'candidate/10_scripts').glob('*.py'))+list((ROOT/'source/10_scripts').glob('*.py'))
FILES += [ROOT/'evidence/context-20260930T090951Z.json',
    ROOT/'evidence/context-20260930T092107Z.json',ROOT/'test_request_transport.py',
    ROOT/'independent-review/NUMERICAL_REVIEW_R2.md',
    ROOT/'independent-review/runs/20260930T090713300358Z/run_evidence.json']
def hashes():return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in FILES}
def run(name,script):
    start=datetime.now(timezone.utc).isoformat()
    script_path=ROOT/script if script=='test_request_transport.py' else HERE/script
    result=subprocess.run([PYTHON,'-B',str(script_path)],cwd=ROOT,
        env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True)
    for suffix,body in (('stdout',result.stdout),('stderr',result.stderr)):
        (RUN/(name+'.'+suffix+'.txt')).write_text(body)
        (HERE/(name+'.'+suffix+'.txt')).write_text(body)
    return {'name':name,'started_at':start,'ended_at':datetime.now(timezone.utc).isoformat(),
        'returncode':result.returncode,'tail':result.stderr.strip().splitlines()[-3:]}
before=hashes()
with ThreadPoolExecutor(max_workers=2) as pool:
    jobs=[pool.submit(run,'integration','test_integration.py'),pool.submit(run,'transport','probe_transport.py'),
        pool.submit(run,'main-transport','test_request_transport.py')]
    results=[job.result() for job in jobs]
after=hashes()
transport=json.loads((HERE/'transport_probe.json').read_text())
unresolved=[]
resolved=['I2_CACHED_RENDERER_SCOPE'] if all(r['returncode']==0 for r in results) else []
if not all(r['returncode']==0 for r in results):unresolved.append('TEST_FAILURE_REQUIRES_INSPECTION')
if 'new_error' in transport:unresolved.insert(0,'I1_TRANSPORT_CAPACITY')
else:resolved.append('I1_TRANSPORT_CAPACITY')
evidence={'role':'INDEPENDENT_BOUNDED_TECHNICAL_REVIEW_NOT_HERMES',
    'scope':'expression migration v2 -> reopen v5 -> request2 -> publication renderer scope; policy10 snapshot',
    'verdict':('CHANGES_REQUIRED' if unresolved else 'NO_BLOCKER_IN_BOUNDED_OFFLINE_TESTS')+'_NOT_FORMAL_ACCEPTANCE','unresolved_findings':unresolved,
    'resolved_during_review':resolved,'review_revision':'integration-r3-rev2-full8feedback-I1-I2-reverification',
    'python':PYTHON,'runs':results,'run_archive':str(RUN),
    'hashes_before':before,'hashes_after':after,'inputs_unchanged':before==after,
    'transport':transport,'reused_numeric_result':'R2 original22/22 independent20/20; NOT rerun',
    'numeric_evidence':'independent-review/runs/20260930T090713300358Z/run_evidence.json',
    'implementation_or_production_modified':False,'paid_execution':False,'protected_oos_read':False,
    'hermes_signing_or_registry_write':False,'qq':False,
    'fixture_disclosure':{
        'transport':['verified_material','validator_inputs','strict_validate'],
        'migration':['parsed template readback lacks original raw bytes','signed_receipt dependency','loaded module provenance objects'],
        'reopen':['archive reconstruction and missing source bytes','accepted migration resolve fixture'],
        'signature':['official canonical_delivery_registry acceptance validator/root/manifest helpers'],
        'publication_cached':['renderer selector spy only; physical cached/historical/current files and checks run'],
    },'expectedFailures_mean_confirmed_counterexamples_not_PASS':True}
for dest in (HERE/'evidence.json',RUN/'evidence.json'):
    dest.write_text(json.dumps(evidence,indent=2)+'\n')
(RUN/'transport_probe.json').write_text(json.dumps(transport,indent=2)+'\n')
print(json.dumps({k:v for k,v in evidence.items() if k not in ('hashes_before','hashes_after')},indent=2))
sys.exit(0 if before==after and all(r['returncode']==0 for r in results) else 1)
