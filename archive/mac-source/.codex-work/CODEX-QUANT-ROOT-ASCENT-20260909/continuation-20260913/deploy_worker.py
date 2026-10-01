"""Reuse the pinned package publisher; no direct Windows control or research dispatch."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent/'integrated-20260912'))
from context import SSH,PY
REMOTE='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913'
ROOT_SHA='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
GUARD="""
import socket,urllib.request
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
"""

def run(code,limit=100):
 p=subprocess.run(SSH+[PY+' -B -'],input=GUARD+code,text=True,capture_output=True,timeout=limit)
 if p.returncode:raise RuntimeError(p.stderr[-3000:]+'\n'+p.stdout[-4000:])
 return json.loads(p.stdout)

def save(name,obj):
 raw=(json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
 path=B/name
 if path.exists():assert path.read_bytes()==raw,path
 else:
  with path.open('xb') as f:f.write(raw)
 print(json.dumps(obj,ensure_ascii=False))

def upload():
 files={}
 for branch in ('worker-v111','worker-v112'):
  for p in (B/'publication'/branch).iterdir():
   if p.is_file():files['publication/'+branch+'/'+p.name]=p.read_bytes()
 for n in ('publish_worker_v112.py','test_publication112.py','build-receipt.json'):
  files['publication/'+n]=(B/'publication'/n).read_bytes()
 for p in (B/'worker').iterdir():
  if p.is_file() and p.suffix in ('.py','.json','.md'):files['worker/'+p.name]=p.read_bytes()
 data={n:base64.b64encode(b).decode() for n,b in files.items()}
 code='PAYLOAD='+repr(data)+'\nBASE='+repr(REMOTE)+r'''
from pathlib import Path
import base64,hashlib,json
B=Path(BASE);out=[]
for name,text in PAYLOAD.items():
 p=B/name;assert p.is_relative_to(B) and '..' not in Path(name).parts
 p.parent.mkdir(parents=True,exist_ok=True)
 raw=base64.b64decode(text)
 if p.exists():assert not p.is_symlink() and p.read_bytes()==raw,str(p)
 else:
  with p.open('xb') as f:f.write(raw)
 assert hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256(raw).digest()
 out.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
print(json.dumps({'staged':out,'production_modified':False}))
'''
 save('worker-stage-receipt.json',run(code))

def action(which):
 code='B='+repr(REMOTE) + '; ROOT_SHA='+repr(ROOT_SHA)+ '; ACTION='+repr(which)+r'''
import json,subprocess,sys
from pathlib import Path
p=Path(B)/'publication';cmd=[sys.executable,'-B',str(p/'publish_worker_v112.py'),'--action',ACTION,'--stage',str(p/'worker-v112'),'--state-dir',str(p/'transaction-111-to-112'),'--expected-root-sha256',ROOT_SHA]
r=subprocess.run(cmd,text=True,capture_output=True,timeout=80)
result={'action':ACTION,'exit_code':r.returncode,'output':json.loads(r.stdout) if r.stdout else None,'stderr':r.stderr[-2000:]}
out=Path(B)/('worker-'+ACTION+'.json')
with out.open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps(result))
'''
 save('worker-'+which+'.json',run(code))

def test():
 code='B='+repr(REMOTE)+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(B);r=subprocess.run([sys.executable,'-B','-m','unittest','-v','test_publication112'],cwd=B/'publication',text=True,capture_output=True,timeout=100)
result={'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr,'production_modified':False,'real_network_or_model_calls':0,'scope':'original updater bodies in isolated transport/supervisor fixtures'}
with (B/'publication-tests.json').open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps(result))
'''
 save('publication-tests.json',run(code,limit=120))

if __name__=='__main__':
 choice=sys.argv[1]
 if choice=='stage':upload()
 elif choice=='test':test()
 elif choice in ('dry-run','publish','rollback'):action(choice)
 else:raise SystemExit('unsupported action')
