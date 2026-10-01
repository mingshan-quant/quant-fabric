"""Finalize precommit field binding before freezing the Builder target."""
import hashlib
import io
import json
import subprocess
import tarfile
from context import B,D,PY,SSH

original=json.loads((B/'research-install-plan.json').read_text())
plan={name:{'before':p['after'],'after':hashlib.sha256((B/'source/10_scripts'/name).read_bytes()).hexdigest()} for name,p in original.items()}
path=B/'research-install-plan-r2.json'
with path.open('x') as f:json.dump(plan,f,indent=2)
names=['research-install-plan-r2.json','deploy_research_remote.py','test_blind_contract.py']+['source/10_scripts/'+name for name in plan]
archive=io.BytesIO()
with tarfile.open(fileobj=archive,mode='w') as tar:
    for name in names:tar.add(B/name,arcname='integrated-20260912/'+name,recursive=False)
subprocess.run(SSH+['tar -xf - --no-same-owner -C '+D],input=archive.getvalue(),check=True,timeout=30)
test=subprocess.run(SSH+[PY+' -B '+D+'/integrated-20260912/test_blind_contract.py'],text=True,capture_output=True,timeout=60)
with (B/'contract-tests-r2.json').open('x') as f:json.dump({'rc':test.returncode,'stdout':test.stdout,'stderr':test.stderr},f,indent=2)
assert test.returncode==0,test.stderr
p=subprocess.run(SSH+[PY+' -B '+D+'/integrated-20260912/deploy_research_remote.py --r2'],text=True,capture_output=True,timeout=120)
print(p.stdout);print(p.stderr)
if p.returncode:raise SystemExit(p.returncode)
with (B/'research-deployment-r2.json').open('x') as f:f.write(p.stdout)
