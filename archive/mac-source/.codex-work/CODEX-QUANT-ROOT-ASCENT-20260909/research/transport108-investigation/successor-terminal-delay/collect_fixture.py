"""One bounded read-only SSH snapshot; allowlisted canonical task metadata only."""
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REMOTE = r'''
import hashlib,json,sqlite3,time
from datetime import datetime,timezone
from pathlib import Path
root=Path('/opt/quant-fabric')
source=(root/'06_services/cloud-hub-api/main.py').read_bytes()
assert hashlib.sha256(source).hexdigest()=='c008e1a0534f6854492c6adc750518e87fc6d774123459d1eaef49109d874b52'
ids=['worker-self-update-local-01-001-'+s for s in ('077','078','079','080')]
c=sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)
c.execute('PRAGMA query_only=ON'); deadline=time.monotonic()+6
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
rows=c.execute("SELECT o.payload_json,o.commit_seq,o.ordinal,o.payload_sha256,k.command_id,k.commit_sha256 FROM outbox o JOIN commits k ON k.commit_seq=o.commit_seq WHERE o.ledger_path=? AND json_extract(o.payload_json,'$.task_id') IN (?,?,?,?) ORDER BY o.commit_seq,o.ordinal LIMIT 129",(str(root/'14_ledgers/tasks.jsonl'),*ids)).fetchall()
assert len(rows)<129; c.close()
tasks={}; physical={}
fields=('task_id','task_type','target_node','status','timestamp','completed_at','completed_by','claimed_at','claimed_by','claim_id','worker_generation','lease_fencing_required','result_fence_status','producer_attestation_status','_v8_commit_seq')
for raw,seq,ordinal,payload,command,commit in rows:
 row=json.loads(raw)
 assert (row['_v8_commit_seq'],row['_v8_projection_ordinal'],row['_v8_payload_sha256'],row['_v8_command_id'],row['_v8_commit_sha256'])==(seq,ordinal,payload,command,commit)
 tid=row['task_id']; tasks[tid]={k:row.get(k) for k in fields}
 tasks[tid]['params']={k:row.get('params',{}).get(k) for k in ('target_worker_version','package_hash','source_hash','manifest_identity_hash')}
 physical[tid]={'commit_seq':seq,'payload_sha256':payload,'projection_sha256':hashlib.sha256(raw.encode()).hexdigest()}
assert set(tasks)==set(ids)
m=json.loads((root/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
target=(m['worker_version'].lstrip('Vv'),m['package_hash'],m['source_hash'],hashlib.sha256(json.dumps(m,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest())
print(json.dumps({'observed_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'native_api_executed':False,'raw_evidence_read':False,'preimage_main_sha256':hashlib.sha256(source).hexdigest(),'target':target,'tasks':tasks,'physical':physical}))
'''

if __name__ == '__main__':
    result = subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
        '-o','UpdateHostKeys=no','-o','ConnectTimeout=8','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
        'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
        input=REMOTE,text=True,capture_output=True,timeout=25)
    if result.returncode: raise RuntimeError(result.stderr[-1000:])
    data=json.loads(result.stdout)
    (HERE/'ACTUAL_FIXTURE.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'observed_at':data['observed_at'],'tasks':[{k:v[k] for k in ('task_id','_v8_commit_seq','status','producer_attestation_status','completed_at')} for v in data['tasks'].values()]}))
