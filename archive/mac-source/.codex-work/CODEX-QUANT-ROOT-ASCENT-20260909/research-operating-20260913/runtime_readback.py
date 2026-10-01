"""Fresh allowlisted runtime/canonical receipts, no model or research dispatch."""
import json
import sys
from context import run, save, stage_files

CODE=r'''
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,sqlite3,subprocess,sys
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
tid='root-ascent-20260909-dsh-routing-attestation-20260913-v114-001'
def safe(x):
 if isinstance(x,dict):return {k:('[REDACTED]' if k.lower() in {'lease_token','api_key','access_token','refresh_token','password','secret'} else safe(v)) for k,v in x.items()}
 if isinstance(x,list):return [safe(v) for v in x]
 return x
def file_id(p):
 raw=p.read_bytes();return {'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
out={'at':datetime.now(timezone.utc).isoformat()}
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out['worker']={k:n.get(k) for k in ('worker_version','timestamp','current_task','worker_generation','runtime_source_hash','package_hash','manifest_identity_hash','startup_owner','capabilities')}
out['root_pointer']=file_id(R/'00_root_seed/current_root_package.json')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
out['head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['routing_records']=[];out['routing_evidence']=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal",(tid,)):
 row=json.loads(raw);out['routing_records'].append({'commit':seq,'ledger':ledger,'record':safe(row)})
 if 'evidence_index' in ledger and row.get('stored_as'):
  p=R/'03_evidence/inbox'/row['stored_as']
  if p.is_file() and p.stat().st_size<256000:
   out['routing_evidence'].append({**file_id(p),'data':safe(json.loads(p.read_bytes()))})
out['new_economic_task_events']=[{'commit':s,'task_id':json.loads(r).get('task_id'),'task_type':json.loads(r).get('task_type'),'status':json.loads(r).get('status')} for s,r in c.execute(
 "SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>3197 AND ledger_path=? AND json_extract(payload_json,'$.task_type') IN ('freqtrade_min_backtest','research_paired_calibration') ORDER BY commit_seq",(str(R/'14_ledgers/tasks.jsonl'),))]
c.close()
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','schedule','next_run_at','last_run_at','last_status')} for j in jobs if j.get('id') in ('a0d694f41de7','fa3182fe5911','d786d873fc34')]
log=R/'05_logs/cron/hub_cognitive_observer.log'
with log.open('rb') as f:f.seek(max(0,log.stat().st_size-48000));out['observer_log_tail']=f.read().decode(errors='replace')
usage=R/'14_ledgers/model_usage_log.jsonl'
with usage.open('rb') as f:
 start=max(0,usage.stat().st_size-128000);f.seek(start)
 if start:f.readline()
 out['new_operating_consumer_records']=[safe(json.loads(line)) for line in f if b'operating_production_consumer_v1' in line]
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['acceptance_registry']=[x for x in reg['deliveries'] if '20260913' in str(x.get('delivery_id')) or '20260912-INTEGRATED' in str(x.get('delivery_id'))]
out['acceptance_reports']=[file_id(p) for p in (R/'04_reports').iterdir() if p.is_file() and '20260913' in p.name and 'accept' in p.name and p.stat().st_size<300000]
out['services']=subprocess.check_output(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','hermes-gateway-cloud-hub.service','-p','Id','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True)
fs=os.statvfs(R);out['capacity']={'available_bytes':fs.f_bavail*fs.f_frsize,'total_bytes':fs.f_blocks*fs.f_frsize,'free_inodes':fs.f_favail}
out['load']=Path('/proc/loadavg').read_text()
out['google_offline_grant']={n:(R/'09_configs/hermes'/n).exists() for n in ('google_token.json','google_client_secret.json')}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
    result=run(CODE,120)
    p=save(sys.argv[1],result);stage_files([p])
    print(json.dumps({k:result[k] for k in ('at','worker','head','capacity','new_economic_task_events')},ensure_ascii=False))
