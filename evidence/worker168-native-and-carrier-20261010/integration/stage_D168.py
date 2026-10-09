"""Create-only exact reviewed 168 D-readonly staging; no dispatch."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

B=Path(__file__).resolve().parent/'worker168-readonly-diagnostic/caller-bound'
target='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-d-once'
names=('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json')
sha=lambda b:hashlib.sha256(b).hexdigest()
r=json.loads((B/'REVIEW.json').read_bytes())
assert r['verdict']=='QUALIFIED_EXACT_WORKER168_D_READONLY_ONCE' and not r['blocking_findings']
rows=[]
for name in names:
 p=B/name;assert p.is_file() and not p.is_symlink()
 raw=p.read_bytes();assert len(raw)<50000
 if name!='REVIEW.json':assert r['files'][name]==sha(raw)
 rows.append({'name':name,'sha256':sha(raw),'data':base64.b64encode(raw).decode()})
code=r'''import base64,hashlib,json,os,pathlib,sys
os.umask(0o077);root=pathlib.Path(sys.argv[1]);root.mkdir(mode=0o700,exist_ok=True)
assert root.resolve()==root and root.stat().st_mode&0o077==0
out=[]
for r in json.load(sys.stdin):
 assert r['name'] in ('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json')
 raw=base64.b64decode(r['data'],validate=True);assert len(raw)<50000 and hashlib.sha256(raw).hexdigest()==r['sha256']
 p=root/r['name']
 if p.exists():assert not p.is_symlink() and p.read_bytes()==raw
 else:
  with os.fdopen(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600),'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 out.append({'name':r['name'],'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
print(json.dumps({'target':str(root),'files':out,'task_dispatched':False}))
'''
cmd='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)+' '+shlex.quote(target)
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',cmd],input=json.dumps(rows).encode(),capture_output=True,timeout=45)
if p.returncode:print(p.stderr.decode()[-1000:]);raise SystemExit(p.returncode)
v=json.loads(p.stdout)
with (B/'HUB_STAGING.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
print(json.dumps(v));print('review_sha256='+sha((B/'REVIEW.json').read_bytes()))

