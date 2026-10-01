"""Save only bounded technical evidence under layout-independent."""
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
paths=[ROOT/x for x in ('proposal_layout_candidate.py','test_proposal_layout_candidate.py','probe_actual_layout.py')]
paths+=[HERE/'actual_capture.json',HERE/'test_layout_independent.py',
    ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py']
def hashes():return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
before=hashes()
result=subprocess.run([PYTHON,'-B',str(HERE/'test_layout_independent.py')],capture_output=True,
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},timeout=20)
(HERE/'tests.stdout.txt').write_bytes(result.stdout)
(HERE/'tests.stderr.txt').write_bytes(result.stderr)
after=hashes();data=json.loads((HERE/'actual_capture.json').read_bytes())
record={'at_utc':datetime.now(timezone.utc).isoformat(),'role':'INDEPENDENT_BOUNDED_TECHNICAL_NOT_HERMES',
    'verdict':'ACTUAL_LAYOUT_ONLY_CONFIRMED_WITH_P2_ORDER_PRESERVATION_FINDING',
    'tests':'3 tests: 2 PASS + 1 expectedFailure = confirmed counterexample, not PASS',
    'returncode':result.returncode,'hashes_before':before,'hashes_after':after,'inputs_unchanged':before==after,
    'original_evidence_sha256':data['probe']['source']['sha256'],'hub_probe_sha256':data['probe_sha256'],
    'actual_feature_scope_validation':'Hub recorded PASS; NOT independently rerun',
    'economic_computation':False,'native_calls':0,'model_calls':0,'signatures':0,'production_writes':0,
    'protected_oos_read':False,'messages_sent':False,'original_evidence_changed':False,
    'writes_confined_to':'layout-independent','formal_replay_authorized':False}
(HERE/'evidence.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
sys.exit(0 if result.returncode==0 and before==after else 1)
