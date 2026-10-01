"""Transfer the reviewed narrow changes and invoke the CAS deployment."""
import hashlib
import io
import json
import subprocess
import tarfile
from context import B,D,PY,SSH

sha=lambda b:hashlib.sha256(b).hexdigest()
source=B/'source/10_scripts'
context=json.loads((B/'context.json').read_text())
ingestion=(source/'safe_task_ingestion.py').read_bytes()
added=b"    if task_type == 'deepseek_harness_blind_hypothesis':\n        from blind_hypothesis_admission import validate_admission\n        validate_admission(rec, ROOT)\n"
assert ingestion.count(added)==1
plan={
    'blind_hypothesis_admission.py':{'before':None,'after':sha((source/'blind_hypothesis_admission.py').read_bytes())},
    'safe_task_ingestion.py':{'before':sha(ingestion.replace(added,b'')),'after':sha(ingestion)},
    'v81_information_gain_controller.py':{'before':context['files']['10_scripts/v81_information_gain_controller.py']['sha256'],
                                         'after':sha((source/'v81_information_gain_controller.py').read_bytes())}}
path=B/'research-install-plan.json'
content=(json.dumps(plan,indent=2)+'\n').encode()
if path.exists():assert path.read_bytes()==content
else:path.write_bytes(content)
names=['research-install-plan.json','deploy_research_remote.py']+['source/10_scripts/'+name for name in plan]
archive=io.BytesIO()
with tarfile.open(fileobj=archive,mode='w') as tar:
    for name in names:tar.add(B/name,arcname='integrated-20260912/'+name,recursive=False)
subprocess.run(SSH+['test "$(hostname)" = cloud-hub-01 && tar -xf - --no-same-owner -C '+D],input=archive.getvalue(),check=True,timeout=30)
p=subprocess.run(SSH+[PY+' -B '+D+'/integrated-20260912/deploy_research_remote.py'],text=True,capture_output=True,timeout=120)
print(p.stdout);print(p.stderr)
if p.returncode:raise SystemExit(p.returncode)
with (B/'research-deployment.json').open('x') as f:f.write(p.stdout)
