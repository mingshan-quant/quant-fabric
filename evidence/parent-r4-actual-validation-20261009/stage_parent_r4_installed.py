"""Create-only staging of one fixed no-network verification closure."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

B=Path(__file__).resolve().parent
C=B/'cloud-parent-r4'
target='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/parent-r4-installed'
files=[]
for p in sorted(C.rglob('*')):
    if p.is_dir():continue
    if p.is_symlink():raise ValueError('symlink')
    raw=p.read_bytes()
    files.append({'path':'closure/'+str(p.relative_to(C)),'data':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()})
p=B/'verify_parent_r4_installed.py'; raw=p.read_bytes()
files.append({'path':p.name,'data':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()})
p=B/'main-repair02-conditional-binding/registration-input-closure/historical-parent-selection.NOT_ISSUED.json';raw=p.read_bytes()
files.append({'path':'historical-parent-selection.json','data':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()})
if len(files)!=21 or sum(len(base64.b64decode(x['data'])) for x in files)>500000:raise ValueError('closure_bound')
code='''import base64,hashlib,json,os,pathlib,sys
os.umask(0o077); root=pathlib.Path(sys.argv[1]); root.mkdir(mode=0o700,exist_ok=True)
if root.resolve()!=root or root.stat().st_mode&0o077:raise ValueError('root')
out=[]
for row in json.load(sys.stdin):
 rel=pathlib.PurePosixPath(row['path'])
 if rel.is_absolute() or '..' in rel.parts:raise ValueError('path')
 p=root/rel; p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 raw=base64.b64decode(row['data'],validate=True)
 if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('hash')
 created=False
 if p.exists():
  if p.is_symlink() or p.read_bytes()!=raw:raise ValueError('conflict')
 else:
  with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
  created=True
 out.append({'path':row['path'],'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'created':created})
fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY);os.fsync(fd);os.close(fd)
print(json.dumps({'root':str(root),'files':out,'production_deployment':False}))
'''
cmd='/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -c '+shlex.quote(code)+' '+shlex.quote(target)
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','cloud-hub-01',cmd],input=json.dumps(files).encode(),capture_output=True,timeout=40,check=True)
result=json.loads(p.stdout); result['observed_utc']=datetime.now(timezone.utc).isoformat()
with (B/'parent-r4-installed-staging.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'files':len(result['files']),'root':result['root'],'all_readback_match':True}))

