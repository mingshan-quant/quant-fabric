"""Read only the new publication and its bounded canonical activation interval."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--floor', required=True, type=int)
    args = parser.parse_args()
    assert args.floor > 0
    remote = r'''
import hashlib,json,sqlite3,time
from datetime import datetime,timezone
from pathlib import Path
R=Path('/opt/quant-fabric');S=R/'04_reports/governance-receiving-20261009-r1/budget100-20261009'
raw=(S/'worker168-publication/publication.json').read_bytes()
assert len(raw)<32768
p=R/'14_ledgers/latest_node_state.json';assert p.stat().st_size<262144
w=json.loads(p.read_bytes())['workers']['local-01']
db=sqlite3.connect('file:'+str(R/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True,timeout=3)
db.row_factory=sqlite3.Row
deadline=time.monotonic()+5;db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
ceiling=db.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
rows=[];used=0
query='SELECT commit_seq,ordinal,ledger_path,payload_sha256,payload_json FROM outbox WHERE commit_seq BETWEEN ? AND ? AND ledger_path IN (?,?) ORDER BY commit_seq,ordinal'
for row in db.execute(query,(FLOOR,ceiling,str(R/'14_ledgers/tasks.jsonl'),str(R/'14_ledgers/results.jsonl'))):
 v=json.loads(row['payload_json']);task=str(v.get('task_id',''));wire=row['payload_json']
 if not ('7d71cb31b7e36ee4' in task or '4d9d792ba3502d68' in wire or ('1.1.23.168' in wire and 'self' in task)):continue
 used+=len(wire.encode());assert len(rows)<160 and used<4*1024*1024
 rows.append({**dict(row),'payload':v})
db.close()
keys=('timestamp','last_seen','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','runtime_instance_id','worker_generation','runtime_pid','process_started_at','activation_nonce','startup_owner','current_task','current_claim_id','package_identity_status','canonical_authoritative','identity_conflict')
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),'publication_raw_utf8':raw.decode(),'publication_sha256':hashlib.sha256(raw).hexdigest(),'worker':{key:w.get(key) for key in keys},'floor':FLOOR,'ceiling':ceiling,'rows':rows,'readonly':True,'new_tasks':0},ensure_ascii=False))
'''
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-p', '443', 'cloud-hub-01',
                             '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],
                            input='FLOOR='+repr(args.floor)+'\n'+remote, text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError('activation_read_failed:'+str(result.returncode))
    value = json.loads(result.stdout)
    raw = (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
    path = Path(__file__).resolve().parent/('WORKER168_ACTUAL_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.private.json')
    with os.fdopen(os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600), 'wb') as stream:
        stream.write(raw)
    print(json.dumps({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'worker':value['worker'],
        'canonical':[{key:row['payload'].get(key) for key in ('task_id','event','status','result_status','claim_id','failure_reason')}|
                     {'seq':row['commit_seq'],'ledger':Path(row['ledger_path']).name} for row in value['rows']]},ensure_ascii=False))


if __name__ == '__main__':
    main()
