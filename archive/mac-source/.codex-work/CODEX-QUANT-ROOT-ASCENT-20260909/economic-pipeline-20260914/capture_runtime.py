"""Read current named consumers and identity; do not trigger them."""
import json
import sys
from context import B, run, save

name = sys.argv[1] if len(sys.argv) > 1 else 'runtime/current.json'
record = run(r'''
from pathlib import Path
import datetime,hashlib,json,os,sqlite3,subprocess
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
files=['00_root_seed/current_root_package.json','04_reports/v81_information_gain_latest.json',
 '14_ledgers/research_program_state.json','09_configs/research_programs_v1.json']
files += [str((D/p).relative_to(R)) for p in ['knowledge/publication.json','knowledge/native-publication/consumer-state.json']]
out['files']={}
for rel in files:
 p=R/rel;raw=p.read_bytes();v=json.loads(raw)
 if 'v81_information' in rel:v={k:v.get(k) for k in ('controller','status','updated_at','frontier_observation','candidate')}
 out['files'][rel]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':v}
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','worker_generation','runtime_instance_id','startup_owner','current_task')}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True)
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','schedule','last_run_at','last_run_status','next_run_at','script','no_agent')} for j in jobs if j.get('id') in ('fa3182fe5911','d786d873fc34')]
out['observer_cron']=(Path('/etc/cron.d/quant-fabric-research-observer')).read_text()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['recent_task_events']=[]
for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND commit_seq>=3459 ORDER BY commit_seq,ordinal LIMIT 120',(str(R/'14_ledgers/tasks.jsonl'),)):
 row=json.loads(raw);out['recent_task_events'].append({'commit_seq':seq,**{k:row.get(k) for k in ('task_id','task_type','status','event','timestamp','claimed_at','completed_at','result_id','claim_id')}})
c.close()
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['scoped_registry']=[r for r in reg['deliveries'] if r.get('delivery_id') in ('QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1','QF-20260914-KNOWLEDGE-PUBLICATION-CLOSURE-R1')]
fs=os.statvfs(R);out['storage']={'available_bytes':fs.f_bavail*fs.f_frsize,'total_bytes':fs.f_blocks*fs.f_frsize,'free_inodes':fs.f_favail}
out['meminfo']={line.split(':')[0]:line.split(':')[1].strip() for line in Path('/proc/meminfo').read_text().splitlines() if line.split(':')[0] in ('MemTotal','MemAvailable','SwapTotal','SwapFree')}
print(json.dumps(out))
''')
save(name, record)
print(json.dumps({k: record[k] for k in ('at', 'worker', 'canonical_head', 'storage', 'meminfo')}))
