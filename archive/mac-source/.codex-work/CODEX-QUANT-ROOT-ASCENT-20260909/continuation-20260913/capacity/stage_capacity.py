"""Upload only allowlisted branch sources/evidence after fresh triple identity."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(B.parent.parent/'integrated-20260912'))
from context import SSH,PY

names=['rotation_guard.py','quant-fabric-integrated-diagnostics','test_retention_remote.py','PLAN.md']
payload={name:(B/name).read_text() for name in names}
remote=r'''
import hashlib,json,os,socket,urllib.request
from pathlib import Path
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
B=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/capacity')
assert B.resolve()==B
B.mkdir(parents=True,exist_ok=True,mode=0o700)
files=PAYLOAD
assert set(files)=={'rotation_guard.py','quant-fabric-integrated-diagnostics','test_retention_remote.py','PLAN.md'}
result={'identity':identity,'files':{}}
for name,text in files.items():
    p=B/name
    if p.exists() and p.read_text()!=text:
        previous=p.read_bytes()
        pre=B/'staging-preimages';pre.mkdir(exist_ok=True,mode=0o700)
        old=pre/(name+'.'+hashlib.sha256(previous).hexdigest())
        with old.open('xb') as f: f.write(previous)
        assert p.read_bytes()==previous
        temporary=p.with_name('.'+p.name+'.candidate')
        with temporary.open('x') as f: f.write(text);f.flush();os.fsync(f.fileno())
        os.chmod(temporary,0o600);os.replace(temporary,p)
    elif not p.exists():
        with p.open('x') as f: f.write(text);f.flush();os.fsync(f.fileno())
        os.chmod(p,0o600)
    result['files'][name]=hashlib.sha256(p.read_bytes()).hexdigest()
print(json.dumps(result))
'''.replace('PAYLOAD',repr(payload))
r=subprocess.run(SSH+[PY+' -B -'],input=remote,text=True,capture_output=True,timeout=30)
assert r.returncode==0,r.stderr
data=json.loads(r.stdout)
with (B/(sys.argv[1] if len(sys.argv)>1 else 'stage-receipt.json')).open('x') as f:json.dump(data,f,indent=2)
print(json.dumps(data))
