from collect import context
import json

CODE=r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'anomalies':[],'read_only_result_rows':[]}
for name in ['10_scripts/reporting_snapshot.py','06_services/cloud-hub-api/main.py']:
 p=R/name;raw=p.read_bytes();out['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+30;c.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
rows=c.execute("SELECT c.commit_seq,c.created_at FROM commits c JOIN commands cmd ON cmd.command_id=c.command_id WHERE c.created_at>=? AND c.created_at<? AND cmd.command_type='task_result_acceptance' ORDER BY c.commit_seq",('2026-09-18T22:00:00+00:00','2026-09-19T22:00:00+00:00')).fetchall()
for seq,created in rows:
 records=[]
 for ledger,raw in c.execute('SELECT ledger_path,payload_json FROM outbox WHERE commit_seq=? ORDER BY ordinal',(seq,)):
  p=json.loads(raw)
  if ledger.endswith('/tasks.jsonl'):
   records.append({k:p.get(k) for k in ('task_id','task_type','result_id','claim_id','status','result_status','result_summary','current_task_release_id')})
  if ledger.endswith('/results.jsonl') and str(p.get('task_id','')).startswith('economic-loop-supply-c01-diagnostic-v123'):
   out['read_only_result_rows'].append({'commit_seq':seq,'record':{k:p.get(k) for k in ('task_id','result_id','claim_id','status','summary','timestamp')}})
 good=[p for p in records if p.get('result_id') and p.get('status') in ('completed','failed','partial','rejected')]
 if len(good)!=1:out['anomalies'].append({'commit_seq':seq,'created_at':created,'projected_tasks':records})
out['result_acceptance_commits_count']=len(rows)
c.close()
print(json.dumps(out))
'''
value=context.run(CODE,60)
p=context.save('terminal-release-integrity/report-p0.json',value)
print(json.dumps({'path':str(p),'anomalies':value['anomalies'],'result_acceptance_commits_count':value['result_acceptance_commits_count'],
                  'read_only_result_rows':value['read_only_result_rows'],'source_hashes':{k:v['sha256'] for k,v in value['files'].items()}},indent=2))
