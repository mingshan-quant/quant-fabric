"""Fresh exact-task maintenance lineage and raw observation, not model evidence."""
import json
import sys
from deploy_worker import run,save
if __name__=='__main__':
 name=sys.argv[1];assert name.replace('-','').isalnum()
 code=r'''
import datetime,hashlib,json,pathlib,sqlite3
R=pathlib.Path('/opt/quant-fabric')
tid='root-ascent-20260909-dsh-routing-attestation-20260913-home-successor-001'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
rows=[{'commit':s,'ledger':l,'record':json.loads(p)} for s,l,p in c.execute(
 'SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=3113 AND json_extract(payload_json,?)=? ORDER BY commit_seq,ordinal',('$.task_id',tid))];c.close()
evidence=[]
for item in rows:
 d=item['record']
 if item['ledger']!=str(R/'14_ledgers/evidence_index.jsonl'):continue
 name=d.get('stored_as');assert name and pathlib.Path(name).name==name
 p=R/'03_evidence/inbox'/name;assert p.is_file() and not p.is_symlink() and p.stat().st_size<131072
 b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==d['content_sha256']
 body=json.loads(b);assert body['task_id']==tid and body['no_model_call'] is True
 evidence.append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'payload':body})
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'rows':rows,'raw_evidence':evidence,
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','startup_owner','worker_generation')}}
print(json.dumps(out))
'''
 data=run(code)
 save(name+'.json',data)
