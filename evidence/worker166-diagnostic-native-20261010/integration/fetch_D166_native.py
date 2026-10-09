"""Download one already-produced, hash-pinned native collector artifact."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

p=argparse.ArgumentParser();p.add_argument('sha256');args=p.parse_args()
d=args.sha256
assert len(d)==64 and all(x in '0123456789abcdef' for x in d)
name='COLLECT_'+d+'.json'
path='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker166-d-once/'+name
code='import pathlib,sys; p=pathlib.Path('+repr(path)+'); assert not p.is_symlink() and p.stat().st_size<2000000; sys.stdout.buffer.write(p.read_bytes())'
import shlex
result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)],capture_output=True,timeout=30)
if result.returncode:print(result.stderr.decode()[-1000:]);raise SystemExit(result.returncode)
assert hashlib.sha256(result.stdout).hexdigest()==d
target=Path(__file__).resolve().parent/'worker166-D-actual'/name
if target.exists():assert target.read_bytes()==result.stdout
else:
    with target.open('xb') as stream:stream.write(result.stdout)
value=json.loads(result.stdout)
summary=[]
for row in value['rows']:
    v=row['payload']
    summary.append({'commit_seq':row['commit_seq'],'ledger':Path(row['ledger_path']).name,**{k:v.get(k) for k in ('task_id','status','event','claim_id','result_status','failure_reason','result')}})
print(json.dumps({'path':str(target),'sha256':d,'bytes':len(result.stdout),'observed_utc':value['observed_utc'],'rows':summary,'reports':value['reports']},ensure_ascii=False))
