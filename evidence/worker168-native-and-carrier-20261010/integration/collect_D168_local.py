"""Collect the already-issued diagnostic; keep full raw payload private."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

B=Path(__file__).resolve().parent
REMOTE='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-d-once'
PYTHON='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
INTENT='6b98617582fc31af5ac4c55e3e91db9d74ca80f4ab66202309f39f1975f63b58'
SSH=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01']
cmd=PYTHON+' -I -B '+REMOTE+'/collect.py --intent-sha256 '+INTENT
p=subprocess.run(SSH+[cmd],capture_output=True,timeout=30)
if p.returncode:print(p.stderr.decode()[-1400:]);raise SystemExit(p.returncode)
meta=json.loads(p.stdout)
path=Path(meta['file'])
assert str(path.parent)==REMOTE and path.name=='COLLECT_'+meta['sha256']+'.json'
reader='''import hashlib,pathlib,sys
p=pathlib.Path(sys.argv[1]);assert p.is_file() and not p.is_symlink() and p.stat().st_size<=33554432
b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==sys.argv[2]
sys.stdout.buffer.write(b)
'''
cmd=PYTHON+' -I -B -c '+shlex.quote(reader)+' '+shlex.quote(str(path))+' '+meta['sha256']
q=subprocess.run(SSH+[cmd],capture_output=True,timeout=30)
if q.returncode:raise RuntimeError('private_readback_failed:'+str(q.returncode))
assert hashlib.sha256(q.stdout).hexdigest()==meta['sha256']
target=B/('WORKER168_DIAGNOSTIC_'+meta['sha256'][:16]+'.private.json')
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(q.stdout)
receipt=dict(meta,local_private_path=str(target),bytes=len(q.stdout),full_readback_equal=True,
    readback_utc=datetime.now(timezone.utc).isoformat(),redispatch=False)
with (B/('worker168-diagnostic-collection-'+meta['sha256'][:16]+'.json')).open('x') as f:
    json.dump(receipt,f,indent=2);f.write('\n')
value=json.loads(q.stdout)
print(json.dumps(receipt))
print(json.dumps({'task_states':[{'seq':x['commit_seq'],'ledger':Path(x['ledger_path']).name,
    'status':x['payload'].get('status'),'task_id':x['payload'].get('task_id')} for x in value['rows']],
    'reports_structure':[list(x) if isinstance(x,dict) else type(x).__name__ for x in value['reports']]}))
