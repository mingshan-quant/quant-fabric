"""Only lifecycle/projection identities; no economic outcome traversal."""
import json
from deploy_worker import run,save
CODE=r'''
import datetime,hashlib,json,pathlib,sqlite3
R=pathlib.Path('/opt/quant-fabric')
paths=['04_reports/v81_information_gain_latest.json','14_ledgers/v81_information_gain_state.json',
 '14_ledgers/research_program_state.json','14_ledgers/worker_upgrade_intervention_state.json']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'states':[]}
for rel in paths:
 p=R/rel
 if not p.exists():out['states'].append({'path':str(p),'missing':True});continue
 b=p.read_bytes();d=json.loads(b)
 out['states'].append({'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),
  'selected_lifecycle_only':{k:d.get(k) for k in ('controller','phase','status','updated_at','task_id','candidate_id','program_id')}})
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['new_tasks']=[{'commit':seq,'identity':{k:d.get(k) for k in ('task_id','task_type','status','ingestion_source','created_at')}}
 for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>3103 AND ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)) for d in [json.loads(raw)]]
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0];c.close()
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['natural_jobs']=[{k:j.get(k) for k in ('id','name','enabled','no_agent','last_run_at','last_status','last_error')}
 for j in jobs if any(w in str(j.get('name','')).lower() for w in ('candidate','manifest','knowledge','daily','delivery'))]
print(json.dumps(out))
'''
if __name__=='__main__':save('operational-readback.json',run(CODE))
