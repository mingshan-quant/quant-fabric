"""Read back the fixed attempt files without invoking or retrying the task."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

B=Path(__file__).resolve().parent
remote=r'''
import base64,hashlib,json,pathlib
base=pathlib.Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker165-d-once')
rows=[]
for name in ('SQL_R3_DEPLOYMENT.json','dryrun.intent.json','dryrun.result.json','dryrun.stdout','dryrun.stderr','ingest.intent.json','ingest.result.json','ingest.stdout','ingest.stderr'):
    p=base/name
    assert not p.is_symlink()
    raw=p.read_bytes();assert len(raw)<100000
    rows.append({'name':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'data':base64.b64encode(raw).decode()})
print(json.dumps(rows))
'''
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],input=remote,text=True,capture_output=True,timeout=30)
if p.returncode:print(p.stderr[-1500:]);raise SystemExit(p.returncode)
out=B/'worker165-D-actual';out.mkdir(exist_ok=True)
index=[]
for row in json.loads(p.stdout):
    raw=base64.b64decode(row.pop('data'));assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)==row['bytes']
    target=out/row['name']
    if target.exists():assert target.read_bytes()==raw
    else:
        with target.open('xb') as stream:stream.write(raw)
    index.append(row)
with (out/'ATTEMPT_READBACK.json').open('x') as stream:json.dump(index,stream,indent=2)
print(json.dumps({'files':index,'result':json.loads((out/'ingest.result.json').read_bytes())}))
