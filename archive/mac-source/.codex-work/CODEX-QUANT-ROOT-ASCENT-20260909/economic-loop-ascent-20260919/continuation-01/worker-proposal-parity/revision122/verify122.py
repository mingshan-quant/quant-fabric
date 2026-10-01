"""Native Mac runtime and Python/Linux offline tests, with bounded evidence."""
import base64
import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

B=Path(__file__).resolve().parent
SUFFIX=sys.argv[1] if len(sys.argv)>1 else ''
assert not SUFFIX or SUFFIX.isalnum()
sys.path.insert(0,str(B.parent.parent))
from context import run

def save(name,value):
    if SUFFIX:name=Path(name).stem+'-'+SUFFIX+'.json'
    with (B/name).open('x') as f:json.dump(value,f,indent=2)

for name,command in [('tests-python-mac.json',[sys.executable,'-B','-m','unittest','-v','test_parity']),
                     ('tests-official-runtime-mac.json',['node','test_official_runtime.mjs'])]:
    proc=subprocess.run(command,cwd=B,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'),
                        capture_output=True,text=True,timeout=90)
    save(name,{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':command,
               'returncode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr,
               'paid_model_calls':0,'economic_executions':0})
    assert proc.returncode==0,name
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
    z.write(B/'test_parity.py','revision122/test_parity.py')
    for p in (B/'candidate').glob('*.py'):z.write(p,'revision122/candidate/'+p.name)
    for p in (B.parent/'release120/tree').glob('*.py'):z.write(p,'release120/tree/'+p.name)
payload=base64.b64encode(buf.getvalue()).decode()
code='PAYLOAD='+repr(payload)+'\n'+r'''
import base64,datetime,hashlib,io,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
raw=base64.b64decode(PAYLOAD)
with tempfile.TemporaryDirectory(prefix='qf-parity122-offline-') as tmp:
 root=Path(tmp)
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  for n in z.namelist():
   p=Path(n);assert not p.is_absolute() and '..' not in p.parts
   target=root/p;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(n))
 p=subprocess.run([sys.executable,'-B','-m','unittest','-v','test_parity'],cwd=root/'revision122',env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'),capture_output=True,text=True,timeout=90)
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'python':sys.version,'os':os.uname().sysname,'archive_sha256':hashlib.sha256(raw).hexdigest(),'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'provider_calls':0,'production_writes':0}
out['scratch_removed']=not Path(tmp).exists()
print(json.dumps(out))
'''
result=run(code,limit=120)
save('tests-python-linux.json',result)
assert result['returncode']==0 and result['scratch_removed']
print(json.dumps({'mac_python':'PASS','mac_official_runtime':'PASS','linux_python':'PASS'}))
