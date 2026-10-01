"""Record deterministic correction tests without rewriting initial R3 evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
result=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(HERE),'-p','test_*.py','-v'],capture_output=True,text=True)
record={'time':datetime.now(timezone.utc).isoformat(),'kind':'BUILDER_REGRESSION_NOT_ACCEPTANCE','returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr}
target=HERE/'correction-tests.json'
if target.exists():raise RuntimeError('CORRECTION_TEST_RECEIPT_EXISTS')
target.write_text(json.dumps(record,indent=2)+'\n')
assert result.returncode==0
names=['candidate/mission_live_facts.py','candidate/observer_knowledge_projection.py','test_live_facts.py','test_projection_integration.py','test_review_regressions.py','correction-tests.json','deploy_correction.py']
pins={n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in names}
out=HERE/'correction-pins.json';out.write_text(json.dumps(pins,sort_keys=True,indent=2)+'\n')
print(json.dumps({'pins_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'tests_sha256':pins['correction-tests.json'],'candidate':{k:v for k,v in pins.items() if k.startswith('candidate/')}}))
