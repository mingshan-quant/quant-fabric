"""Persist supplement-only patch, test output and exact input identities."""
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PYTHON='/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
old=ROOT/'candidate/10_scripts/research_development_supply.py'
new=HERE/'candidate/research_development_supply.py'
capture=sorted(HERE.glob('actual-predecessor-*.json'))[-1]
data=json.loads(capture.read_bytes())
paths=[old,new,HERE/'probe_v5_predecessor.py',HERE/'test_v5_predecessor.py',capture]
paths+=sorted((ROOT/'candidate/10_scripts').glob('*.py'))
paths=list(dict.fromkeys(paths))
def hashes():
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
before=hashes()
stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
proc=subprocess.run([PYTHON,'-B',str(HERE/'test_v5_predecessor.py')],cwd=ROOT,
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,timeout=30)
after=hashes()
(HERE/('tests-'+stamp+'.stdout.txt')).write_bytes(proc.stdout)
(HERE/('tests-'+stamp+'.stderr.txt')).write_bytes(proc.stderr)
patch=''.join(difflib.unified_diff(old.read_text().splitlines(keepends=True),
    new.read_text().splitlines(keepends=True),
    fromfile='a/candidate/10_scripts/research_development_supply.py',
    tofile='b/supplement-v5/candidate/research_development_supply.py'))
(HERE/'v5-auth.patch').write_text(patch)
removed=[x for x in patch.splitlines() if x.startswith('-') and not x.startswith('---')]
added=[x for x in patch.splitlines() if x.startswith('+') and not x.startswith('+++')]
assert len(removed)==1 and len(added)==2, 'UNEXPECTED_PATCH_SCOPE'
assert before==after, 'INPUT_DRIFT_DURING_TEST'
assert before[str(old.relative_to(ROOT))]==data['original_source_sha256'], 'CAPTURE_BASELINE_DRIFT'
assert before[str(new.relative_to(ROOT))]==data['patched_source_sha256'], 'CAPTURE_PATCH_DRIFT'
assert all(x['direct_helper']['accepted']==(x['mutation']=='unchanged')
    for x in data['matrix']['patched'])
record={'at_utc':datetime.now(timezone.utc).isoformat(),
    'role':'BOUNDED_TECHNICAL_SUPPLEMENT_NOT_HERMES_ACCEPTANCE',
    'status':'SUPPLEMENT_PATCH_VERIFIED_NOT_DEPLOYED' if proc.returncode==0 else 'TEST_FAILURE',
    'capture':str(capture.relative_to(ROOT)),'capture_lookup_disclosure':data['lookup_disclosure'],
    'actual_hub_matrix':data['matrix'],'python':PYTHON,'tests_returncode':proc.returncode,
    'tests_summary':proc.stderr.decode().strip().splitlines()[-3:],
    'tests_stdout':'tests-'+stamp+'.stdout.txt','tests_stderr':'tests-'+stamp+'.stderr.txt',
    'patch':'v5-auth.patch','patch_changed_lines':{'removed':len(removed),'added':len(added)},
    'hashes_before':before,'hashes_after':after,'inputs_unchanged':before==after,
    'only_manual_implementation_change':'second verify_material_predecessor schema set adds v5',
    'legacy_EXECUTION_FAILURE_correction_branch':'unchanged; AST and branch fixtures verified',
    'legacy_correction_fixture_disclosure':'planning_rounds and received_proposal doubled only for synthetic legacy correction cases',
    'local_actual_replay_disclosure':'exact captured task/canonical/evidence bytes; decision reference re-rooted only for fixture custody',
    'restart_scope':'fresh process helper/archival replay, not live consumer restart or dispatch',
    'native_or_paid_calls':0,'dispatches':0,'signatures':0,'production_writes':0,
    'protected_oos_read':False,'writes_confined_to':'expression-r17/supplement-v5',
    'original_R17_acceptance':'user-reported ACCEPTED_WITH_NOTES; unchanged, not extended by this supplement'}
(HERE/('verification-'+stamp+'.json')).write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({'status':record['status'],'tests':record['tests_summary'],
    'verification':'verification-'+stamp+'.json','patch_lines':record['patch_changed_lines'],
    'inputs_unchanged':before==after}))
sys.exit(proc.returncode)

if False:
    raise AssertionError('No native entry point or production action is present.')
