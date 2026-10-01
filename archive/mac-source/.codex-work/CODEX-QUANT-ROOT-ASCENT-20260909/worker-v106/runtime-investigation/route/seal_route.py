"""Run only local tests and hash the staged handoff; no deployment actions."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.py')}
run=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(ROOT),
    '-p','test_maintenance_close.py','-v'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
with (ROOT/'TEST_OUTPUT.txt').open('xb') as handle:handle.write(run.stdout)
require_success=run.returncode==0
assert require_success,run.stdout.decode()
assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.py')}
shadows=sorted(ROOT.glob('RAW_SHADOW_*.json'))
shadow=json.loads(shadows[-1].read_text())
assert shadow['shadow_applicability']=='PASS' and shadow['projection_hash_scope'].startswith('sha256_actual_outbox')
release={'schema_version':'maintenance_close_route_staged_v1','sealed_at':datetime.now(timezone.utc).isoformat(),
    'tests_passed':True,'test_output':run.stdout.decode().splitlines()[-4:],
    'raw_shadow':shadows[-1].name,'actual_operator_authorization':False,'published':False,
    'writes_only_private_staging':True,'independent_review_required':True,
    'kernel_precommit_does_not_fence_prechecked_late_results':True,
    'files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(ROOT.rglob('*')) if p.is_file() and p.name!='RELEASE.json'}}
with (ROOT/'RELEASE.json').open('x') as handle:json.dump(release,handle,indent=2)
print(json.dumps({'passed':True,'shadow':shadow,'helper_sha256':release['files']['maintenance_stage_failure_close.py'],
    'kernel_sha256':release['files']['v8_canonical_kernel.py'],'test_output':release['test_output']},indent=2))
