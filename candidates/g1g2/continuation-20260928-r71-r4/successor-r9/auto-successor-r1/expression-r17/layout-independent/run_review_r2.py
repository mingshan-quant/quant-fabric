"""Reverify only the same three independent cases; preserve all R1 evidence."""
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PYTHON='/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
old_names=['REVIEW.md','test_layout_independent.py','tests.stdout.txt','tests.stderr.txt','evidence.json','actual_capture.json']
paths=[ROOT/name for name in ('proposal_layout_candidate.py','test_proposal_layout_candidate.py','probe_actual_layout.py')]
paths+=[HERE/name for name in old_names]+[HERE/'test_layout_independent_r2.py']
def hashes():
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
before=hashes()
result=subprocess.run([PYTHON,'-B',str(HERE/'test_layout_independent_r2.py')],
    capture_output=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},timeout=20)
(HERE/'tests_r2.stdout.txt').write_bytes(result.stdout)
(HERE/'tests_r2.stderr.txt').write_bytes(result.stderr)
after=hashes()
original=(HERE/'test_layout_independent.py').read_text()
derived=(HERE/'test_layout_independent_r2.py').read_text()
assert derived==original.replace('    @unittest.expectedFailure\n','')
assert before==after
record={'at_utc':datetime.now(timezone.utc).isoformat(),
    'role':'TARGETED_TECHNICAL_R2_NOT_HERMES_ACCEPTANCE','status':'P2_TECHNICALLY_CLOSED' if result.returncode==0 else 'TEST_FAILURE',
    'tests_summary':result.stderr.decode().strip().splitlines()[-3:],
    'returncode':result.returncode,'hashes_before':before,'hashes_after':after,'inputs_unchanged':before==after,
    'old_suite_and_evidence_unchanged':True,'only_suite_change':'remove expectedFailure on fixed order-preservation case',
    'economic_computation':False,'native_calls':0,'model_calls':0,'signatures':0,'Root_writes':0,
    'formal_replay_authorized':False}
(HERE/'evidence_r2.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
sys.exit(result.returncode)
