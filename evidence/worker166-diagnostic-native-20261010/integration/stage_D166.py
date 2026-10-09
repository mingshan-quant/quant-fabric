"""Create-only staging for the independently reviewed exact D observation."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

BASE=Path(__file__).resolve().parent/'worker166-d-once-bound'
target='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker166-d-once'
names=('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json')
review=json.loads((BASE/'REVIEW.json').read_bytes())
assert review['verdict']=='QUALIFIED_EXACT_WORKER166_D_READONLY_ONCE' and review['blocking_findings']==[]
files=[]
for name in names:
    path=BASE/name
    assert not path.is_symlink()
    raw=path.read_bytes();assert len(raw)<50000
    digest=hashlib.sha256(raw).hexdigest()
    if name!='REVIEW.json':assert review['files'][name]==digest
    files.append({'name':name,'sha256':digest,'data':base64.b64encode(raw).decode()})
code=r'''
import base64,hashlib,json,os,pathlib,sys
os.umask(0o077)
root=pathlib.Path(sys.argv[1]);root.mkdir(mode=0o700,exist_ok=True)
assert root.resolve()==root and root.stat().st_mode&0o077==0
rows=[]
allowed=('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json')
for row in json.load(sys.stdin):
    assert row['name'] in allowed
    raw=base64.b64decode(row['data'],validate=True)
    assert len(raw)<50000 and hashlib.sha256(raw).hexdigest()==row['sha256']
    p=root/row['name']
    if p.exists():assert not p.is_symlink() and p.read_bytes()==raw
    else:
        with os.fdopen(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600),'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
    rows.append({'name':row['name'],'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
print(json.dumps({'target':str(root),'files':rows,'task_dispatched':False}))
'''
command='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)+' '+shlex.quote(target)
result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',command],input=json.dumps(files).encode(),capture_output=True,timeout=40)
if result.returncode:
    print(result.stderr.decode()[-1500:]);raise SystemExit(result.returncode)
value=json.loads(result.stdout)
with (BASE/'HUB_STAGING.json').open('x') as stream:json.dump(value,stream,indent=2)
print(json.dumps(value))
