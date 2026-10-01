"""Scoped report custody transport; no runtime deployment or authority change."""
import base64
import hashlib
from pathlib import Path
from deploy_worker import run,REMOTE
B=Path(__file__).resolve().parent

def upload(names):
 files={}
 for n in names:
  p=B/n
  assert p.is_relative_to(B) and '..' not in Path(n).parts and p.is_file() and not p.is_symlink()
  files[n]=base64.b64encode(p.read_bytes()).decode()
 code='PAYLOAD='+repr(files)+'; BASE='+repr(REMOTE)+r'''
import base64,hashlib,json,pathlib
B=pathlib.Path(BASE);result=[]
for n,b in PAYLOAD.items():
 p=B/n;assert p.is_relative_to(B) and '..' not in pathlib.Path(n).parts
 raw=base64.b64decode(b);p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert not p.is_symlink() and p.read_bytes()==raw,str(p)
 else:
  with p.open('xb') as f:f.write(raw)
 result.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':len(raw)})
print(json.dumps(result))
'''
 return run(code,limit=100)

def fetch(names):
 code='NAMES='+repr(names)+'; BASE='+repr(REMOTE)+r'''
import base64,json,pathlib
B=pathlib.Path(BASE);out={}
for n in NAMES:
 p=B/n;assert p.is_relative_to(B) and '..' not in pathlib.Path(n).parts and p.is_file() and not p.is_symlink()
 assert p.stat().st_size<8*1024*1024
 out[n]=base64.b64encode(p.read_bytes()).decode()
print(json.dumps(out))
'''
 data=run(code)
 for n,b in data.items():
  p=B/n;raw=base64.b64decode(b);p.parent.mkdir(parents=True,exist_ok=True)
  if p.exists():assert p.read_bytes()==raw,str(p)
  else:
   with p.open('xb') as f:f.write(raw)
 return {n:hashlib.sha256(base64.b64decode(b)).hexdigest() for n,b in data.items()}
