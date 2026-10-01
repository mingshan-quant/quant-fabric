"""Record offline tests locally and in an ephemeral guarded Linux directory."""
import base64
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

B=Path(__file__).resolve().parent
SUFFIX=sys.argv[1] if len(sys.argv)>1 else 'r1'
assert SUFFIX.isalnum()
sys.path.insert(0,str(B.parent))
from context import run

def record(name,value):
    raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
    with (B/(Path(name).stem+'-'+SUFFIX+'.json')).open('xb') as f:f.write(raw)

env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
p=subprocess.run([sys.executable,'-B','-m','unittest','-v','test_parity'],cwd=B,env=env,capture_output=True,text=True,timeout=90)
record('tests-mac.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'python':sys.version,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'provider_calls':0,'economic_executions':0})
assert p.returncode==0
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
    paths=[B/'test_parity.py']
    for folder in ('candidate','release120/tree'):
        paths.extend(p for p in (B/folder).glob('*.py'))
    for path in paths:z.writestr(str(path.relative_to(B)),path.read_bytes())
payload=base64.b64encode(buf.getvalue()).decode()
code='PAYLOAD='+repr(payload)+'\n'+r'''
import base64,datetime,hashlib,io,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
raw=base64.b64decode(PAYLOAD)
with tempfile.TemporaryDirectory(prefix='qf-parity-offline-') as tmp:
 root=Path(tmp)
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  for n in z.namelist():
   p=Path(n);assert not p.is_absolute() and '..' not in p.parts
   target=root/p;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(n))
 env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
 p=subprocess.run([sys.executable,'-B','-m','unittest','-v','test_parity'],cwd=root,env=env,capture_output=True,text=True,timeout=90)
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'python':sys.version,'os':os.uname().sysname,'input_archive_sha256':hashlib.sha256(raw).hexdigest(),'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'provider_calls':0,'economic_executions':0,'production_writes':0}
out['scratch_removed']=not Path(tmp).exists()
print(json.dumps(out))
'''
result=run(code,limit=120)
record('tests-linux.json',result)
assert result['exit_code']==0 and result['scratch_removed']
print(json.dumps({'mac':p.returncode,'linux':result['exit_code'],'linux_scratch_removed':result['scratch_removed']}))
