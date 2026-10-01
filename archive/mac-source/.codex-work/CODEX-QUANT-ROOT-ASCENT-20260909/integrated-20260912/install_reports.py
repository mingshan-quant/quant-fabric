"""Stage the reviewed report successor and execute the scoped CAS integration."""
import io
import json
import subprocess
import tarfile
from context import B,D,PY,SSH

buffer=io.BytesIO()
S=B/'knowledge-capacity/scope-candidate/final-label-correction'
with tarfile.open(fileobj=buffer,mode='w') as tar:
    for p in [B/'deploy_reports_remote.py',*[p for p in S.rglob('*') if p.is_file()]]:
        tar.add(p,arcname='integrated-20260912/'+str(p.relative_to(B)),recursive=False)
subprocess.run(SSH+['test "$(hostname)" = cloud-hub-01 && test ! -e '+D+'/integrated-20260912/report-deployment.json && tar -xf - --no-same-owner -C '+D],input=buffer.getvalue(),check=True,timeout=35)
p=subprocess.run(SSH+[PY+' -B '+D+'/integrated-20260912/deploy_reports_remote.py'],text=True,capture_output=True,timeout=200)
result={'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
target=B/'report-install-result-r2.json'
with target.open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps(result,ensure_ascii=False))
raise SystemExit(p.returncode)
