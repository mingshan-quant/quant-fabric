"""Bounded current readback and exact maintenance task/result lineage."""
import json
from pathlib import Path
import subprocess
import sys
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent/'integrated-20260912'))
from context import SSH,PY
from deploy_worker import GUARD

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,os,sqlite3,subprocess,sys
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out['root_pointer_sha256']=sha(R/'00_root_seed/current_root_package.json')
out['original_frozen_manifest_sha256']=sha(D/'integrated-20260912/frozen/delivery-manifest.json')
m=R/'11_packages/local-worker-client_windows_v1_manifest.json'
manifest=json.loads(m.read_bytes());out['package']={k:manifest.get(k) for k in ('worker_version','source_hash','package_hash','zip_sha256','capabilities','files')}
out['manifest_file_sha256']=sha(m)
out['manifest_identity_sha256']=hashlib.sha256(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','startup_owner','worker_generation','runtime_instance_id')}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
tasks=[]
for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND commit_seq>3103 ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 row=json.loads(raw)
 if row.get('task_type') in ('worker_self_update','worker_package_attestation','deepseek_harness_attestation'):
  tasks.append({'commit':seq,'record':row})
out['maintenance_tasks']=tasks
tids=set(r['record'].get('task_id') for r in tasks)
out['maintenance_results']=[]
for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND commit_seq>3103 ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/results.jsonl'),)):
 row=json.loads(raw)
 if row.get('task_id') in tids:out['maintenance_results'].append({'commit':seq,'record':row})
c.close()
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
ids={'QF-20260912-INTEGRATED-ASCENT-R1','QF-20260913-INTEGRATED-R1-VERIFICATION-CAPACITY-CONTINUATION'}
out['delivery_registry']=[d for d in reg['deliveries'] if d.get('delivery_id') in ids]
out['qualified_acceptance_candidates']=[]
for p in (R/'15_hub_acceptance').glob('*.json'):
 if p.stat().st_size>2*1024*1024:continue
 try:
  data=json.loads(p.read_bytes())
  if data.get('delivery_id') in ids:out['qualified_acceptance_candidates'].append({'path':str(p),'sha256':sha(p),'decision':data.get('decision'),'delivery_id':data.get('delivery_id'),'reviewed_at':data.get('reviewed_at'),'reviewed_by':data.get('reviewed_by'),'signature_present':bool(data.get('signature')),'signature_verified_by_builder':False})
 except (ValueError,AttributeError):pass
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import health,services
out['API']=services();out['API_health']=health()
out['Hermes_service']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True)
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','last_run_at','last_status','last_error','enabled','no_agent')} for j in jobs if j.get('id') in ('1b652f87ede0','fa3182fe5911','d786d873fc34')]
fs=os.statvfs(R);out['filesystem']={'device':R.stat().st_dev,'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_bytes':fs.f_bfree*fs.f_frsize,'free_inodes':fs.f_favail}
out['new_economic_trials_by_this_builder']=0;out['new_paid_model_requests_by_this_builder']=0
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
 tag=sys.argv[1]
 assert tag.replace('-','').isalnum()
 p=subprocess.run(SSH+[PY+' -B -'],input=GUARD+CODE,text=True,capture_output=True,check=True,timeout=50)
 data=json.loads(p.stdout)
 with (B/('runtime-'+tag+'.json')).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
 print(json.dumps({k:data[k] for k in ('at','worker','maintenance_tasks','maintenance_results','delivery_registry','qualified_acceptance_candidates','API_health','filesystem')},ensure_ascii=False))
