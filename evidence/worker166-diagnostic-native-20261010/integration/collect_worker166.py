"""Capture bounded original166 activation and native governance, without dispatch."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent
REMOTE = r'''
import hashlib,json,sqlite3,time
from datetime import datetime,timezone
from pathlib import Path
root=Path('/opt/quant-fabric')
state=root/'04_reports/governance-receiving-20261009-r1/budget100-20261009'
publication=(state/'worker166-publication/publication.json').read_bytes()
worker=json.loads((root/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
db=sqlite3.connect('file:'+str(root/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True,timeout=3)
db.row_factory=sqlite3.Row
deadline=time.monotonic()+5
db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
ceiling=db.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
rows=[];used=0
for row in db.execute('SELECT commit_seq,ordinal,ledger_path,payload_sha256,payload_json FROM outbox WHERE commit_seq BETWEEN ? AND ? ORDER BY commit_seq,ordinal',(6848,ceiling)):
    payload=json.loads(row['payload_json'])
    task=str(payload.get('task_id',''))
    serialized=row['payload_json']
    if not ('cdd67c19c0cdf0c8' in task or '14d639931114d189' in serialized or ('1.1.23.166' in serialized and 'self' in task)):
        continue
    used+=len(serialized.encode())
    assert len(rows)<160 and used<4*1024*1024
    rows.append({**dict(row),'payload':payload})
db.close()
keys=('timestamp','last_seen','worker_version','package_hash','source_hash','runtime_source_hash','manifest_identity_hash','runtime_instance_id','worker_generation','runtime_pid','process_started_at','activation_nonce','startup_owner','current_task','current_claim_id','package_identity_status','canonical_authoritative','identity_conflict')
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),'publication_raw_utf8':publication.decode(),'publication_sha256':hashlib.sha256(publication).hexdigest(),'worker':{k:worker.get(k) for k in keys},'floor':6848,'ceiling':ceiling,'rows':rows,'readonly':True,'new_tasks':0},ensure_ascii=False))
'''
result = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],input=REMOTE,text=True,capture_output=True,timeout=30)
if result.returncode:
    print(result.stderr[-1500:]);raise SystemExit(result.returncode)
data=json.loads(result.stdout)
target=BASE/('WORKER166_ACTUAL_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
with target.open('x') as stream:json.dump(data,stream,ensure_ascii=False,indent=2)
print(json.dumps({'path':str(target),'worker':data['worker'],'canonical':[{k:r['payload'].get(k) for k in ('task_id','event','status','result_status','claim_id','failure_reason')} | {'seq':r['commit_seq'],'ledger':Path(r['ledger_path']).name} for r in data['rows']]},ensure_ascii=False))

