"""Stage exact Builder sources and inputs, without switching production."""
import io
import json
import subprocess
import tarfile
from context import B,D,PY,SSH

names=['source/10_scripts/blind_hypothesis_admission.py','source/10_scripts/safe_task_ingestion.py',
       'source/10_scripts/v81_information_gain_controller.py','research-context.json',
       'research_probe_remote.py','test_blind_contract.py']
buffer=io.BytesIO()
with tarfile.open(fileobj=buffer,mode='w') as tar:
    for name in names:tar.add(B/name,arcname='integrated-20260912/'+name,recursive=False)
subprocess.run(SSH+['test "$(hostname)" = cloud-hub-01 && tar -xf - --no-same-owner -C '+D],
               input=buffer.getvalue(),check=True,timeout=30)
for script in ('test_blind_contract.py','research_probe_remote.py'):
    p=subprocess.run(SSH+[PY+' -B '+D+'/integrated-20260912/'+script],text=True,capture_output=True,timeout=90)
    record={'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    target=B/(script+'.result.json')
    if target.exists():raise RuntimeError('existing test evidence must not be overwritten: '+str(target))
    target.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(record,ensure_ascii=False))
    if p.returncode:raise SystemExit(p.returncode)
