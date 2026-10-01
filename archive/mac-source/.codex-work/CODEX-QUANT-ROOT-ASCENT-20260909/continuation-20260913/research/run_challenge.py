"""Stage only this disjoint report subtree, execute once, and read back outputs."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent.parent/'integrated-20260912'))
from context import SSH,PY
REMOTE_B='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/research'

VERIFY='''import socket,urllib.request
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
'''

def main():
    paths=[B/'challenge.py',B/'public-data-authority.json',B/'readback-initial.json']
    paths+=sorted((B/'snapshot').rglob('*.py'))
    records=[{'path':str(p.relative_to(B)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
              'data':base64.b64encode(p.read_bytes()).decode()} for p in paths]
    stage=VERIFY+'''
import base64,hashlib,json,pathlib
B=pathlib.Path(REMOTE_BASE);B.mkdir(parents=True,exist_ok=True)
for entry in RECORDS:
 p=B/entry['path'];data=base64.b64decode(entry['data'])
 assert p.resolve().is_relative_to(B.resolve())
 assert hashlib.sha256(data).hexdigest()==entry['sha256']
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==data,('different_preexisting_scoped_file',str(p))
 else:
  with p.open('xb') as f:f.write(data)
print(json.dumps({'staged':len(RECORDS),'root':str(B)}))
'''.replace('REMOTE_BASE',repr(REMOTE_B)).replace('RECORDS',repr(records))
    r=subprocess.run(SSH+[PY+' -B -'],input=stage,text=True,capture_output=True,check=True,timeout=60)
    print(r.stdout)
    run=VERIFY+f'\nimport runpy\nrunpy.run_path({REMOTE_B!r}+"/challenge.py",run_name="__main__")\n'
    r=subprocess.run(SSH+[PY+' -B -'],input=run,text=True,capture_output=True,timeout=90)
    print(r.stdout);print(r.stderr)
    suffix='run-current-attempt-'+str(len(list(B.glob('run-current-attempt-*.json')))+1)+'.json'
    with (B/suffix).open('x') as f:json.dump({'returncode':r.returncode,'stdout':r.stdout,'stderr':r.stderr},f,indent=2)
    fetch=f'''import io,pathlib,sys,tarfile
B=pathlib.Path({REMOTE_B!r});buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:gz') as t:
 for p in sorted((B/'behavior-current').rglob('*')):
  if p.is_file():t.add(p,arcname=str(p.relative_to(B)),recursive=False)
sys.stdout.buffer.write(buf.getvalue())
'''
    r2=subprocess.run(SSH+[PY+' -B -'],input=fetch.encode(),capture_output=True,check=True,timeout=45)
    with tarfile.open(fileobj=io.BytesIO(r2.stdout),mode='r:gz') as t:
        for member in t.getmembers():
            p=B/member.name
            assert p.resolve().is_relative_to(B) and member.isfile()
            p.parent.mkdir(parents=True,exist_ok=True)
            data=t.extractfile(member).read()
            if p.exists():assert p.read_bytes()==data
            else:
                with p.open('xb') as f:f.write(data)
    r.check_returncode()

if __name__=='__main__':main()
