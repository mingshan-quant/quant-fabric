from probe import capture

CODE = r'''
from pathlib import Path
import collections,datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'files':{},'blind_results':[]}
for name in ('v81_information_gain_controller.py','blind_hypothesis_admission.py'):
 p=R/'10_scripts'/name;raw=p.read_bytes();assert len(raw)<600000
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
p=R/'14_ledgers/v81_information_gain_state.json'
if p.is_file():
 raw=p.read_bytes();v=json.loads(raw)
 # Public control projection only. Never open validation escrow / OOS artifacts.
 out['v81_state']={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'keys':list(v),'value':{k:v[k] for k in ('schema','generated_at','phase','status','reason','wait_reason','budget','quota','summary','counts','next_action','dispatch_ready') if k in v}}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
tasks={}
for (raw,) in c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 t=json.loads(raw)
 if t.get('task_type')=='deepseek_harness_blind_hypothesis':tasks[t['task_id']]=t
for raw,seq in c.execute('SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/results.jsonl'),)):
 row=json.loads(raw);task=tasks.get(row.get('task_id'));d=row.get('details') or {}
 if not task:continue
 p=task.get('params') or {}
 if p.get('oos_timerange') or p.get('candidate_stage') in ('oos','forward','independent_oos'):continue
 probe=d.get('probe') or {};model=d.get('model_response') or {};artifact=d.get('research_artifact') or {}
 allow=('model','model_id','actual_model','provider','actual_provider','profile','profile_name','returncode','timed_out','elapsed_seconds','status','model_call_attempted','model_call_count','runtime_version','harness_version')
 out['blind_results'].append({'task_id':row['task_id'],'commit_seq':seq,'timestamp':row.get('timestamp'),'status':row.get('status'),'failure_reason':d.get('failure_reason'),'missing':d.get('missing'),'usage':{k:v for k,v in (d.get('usage') or {}).items() if k in ('usage_records','prompt_tokens','completion_tokens','total_tokens','reasoning_tokens','cache_read_tokens','usage_observation_source')},'probe_keys':list(probe) if isinstance(probe,dict) else [],'probe':{k:v for k,v in probe.items() if k in allow} if isinstance(probe,dict) else {},'model_response':{k:v for k,v in model.items() if k in allow} if isinstance(model,dict) else {},'research_decision':{k:v for k,v in artifact.items() if k in ('abstain','status','decision','operator_id','response','horizon_hours')},'params_keys':sorted(p),'task_revision':task.get('created_at'),'declared_max_seconds':p.get('timeout_seconds')})
# Target-side telemetry is metadata, not direct Windows access or environment secrets.
latest={}
for (raw,) in c.execute('SELECT payload_json FROM outbox WHERE ledger_path LIKE ? ORDER BY commit_seq,ordinal',('%/heartbeats.jsonl',)):
 v=json.loads(raw)
 if v.get('node_id')=='local-01':latest=v
out['worker_heartbeat_shape']=list(latest)
out['worker_resources']={k:v for k,v in latest.items() if k in ('timestamp','node_id','cpu_percent','memory_percent','memory_available_mb','disk_free_gb','system','resources','hardware','worker_version','worker_generation')}
c.close()
out['hub_resources']={'cpu_count':__import__('os').cpu_count(),'loadavg':list(__import__('os').getloadavg())}
print(json.dumps(out,ensure_ascii=False))
'''

if __name__ == '__main__':
    capture('final-scope', CODE)
