"""Read exact original command documents for the observed activation commits."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

remote = r'''
import hashlib,json,sqlite3,time
from pathlib import Path
from datetime import datetime,timezone
root=Path('/opt/quant-fabric');kernel=root/'10_scripts/v8_canonical_kernel.py'
assert hashlib.sha256(kernel.read_bytes()).hexdigest()=='20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'
db=sqlite3.connect('file:'+str(root/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True,timeout=3)
db.row_factory=sqlite3.Row;deadline=time.monotonic()+5
db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
rows=[];size=0
for seq in (6923,6924,6926,6928):
 row=db.execute('SELECT c.commit_seq,c.command_id,c.commit_sha256,q.payload_sha256,q.payload_json FROM commits c JOIN commands q ON q.command_id=c.command_id WHERE c.commit_seq=?',(seq,)).fetchone()
 assert row is not None
 value=dict(row);size+=len(value['payload_json'].encode());assert size<4*1024*1024
 rows.append(value)
db.close()
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),'readonly':True,'selected_commit_seqs':[6923,6924,6926,6928],'kernel_sha256':hashlib.sha256(kernel.read_bytes()).hexdigest(),'command_rows':rows},ensure_ascii=False))
'''
result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
 '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],input=remote,text=True,capture_output=True,timeout=25)
if result.returncode:
    raise RuntimeError('exact_command_proof_read_failed:'+str(result.returncode))
value=json.loads(result.stdout)
raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
target=Path(__file__).resolve().parent/'WORKER168_COMMAND_HASH_PROOF.private.json'
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
    f.write(raw)
print(json.dumps({'path':str(target),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'read_only':True}))
