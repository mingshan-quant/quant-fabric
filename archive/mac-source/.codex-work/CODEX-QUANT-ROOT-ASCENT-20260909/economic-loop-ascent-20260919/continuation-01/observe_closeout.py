"""Read only named current consumers, capacity and retained economic boundaries."""
import datetime
import json
from context import B, REMOTE, run, save

value=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
fs=os.statvfs(R);mem={}
for row in Path('/proc/meminfo').read_text().splitlines():
 key,value=row.split(':',1)
 if key in ('MemTotal','MemAvailable','SwapTotal','SwapFree'):mem[key]=value.strip()
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
state=json.loads((R/'14_ledgers/research_development_supply_state.json').read_bytes())
policy=R/'11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json'
directory=policy.parent/'requests';requests=[]
for folder in sorted(directory.iterdir()):
 if folder.is_dir() and folder.name.isdigit():
  row={'sequence':int(folder.name),'request':ref(folder/'request.json')}
  if (folder/'decision.json').exists():row['decision']={**ref(folder/'decision.json'),'value':json.loads((folder/'decision.json').read_bytes())}
  row['publication_exists']=(folder/'publication.json').exists();requests.append(row)
services=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts','-p','WorkingDirectory'],text=True)
repo=R/'06_services/hermes/hermes-agent'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root_pointer':ref(R/'00_root_seed/current_root_package.json'),
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'used_percent':100*(1-fs.f_bfree/fs.f_blocks),'available_inodes':fs.f_favail},
 'memory':mem,'load':Path('/proc/loadavg').read_text().strip(),'services':services,
 'hermes':{'resolved_repository':str(repo.resolve()),'git_head':subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()},
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','worker_generation','package_hash','runtime_source_hash','manifest_identity_hash','current_task')},
 'supply_state':state,'policy':ref(policy),'requests':requests,
 'registry_supply_ref':json.loads((R/'09_configs/research_programs_v1.json').read_bytes())['development_supply'],
 'stage_economic_result_increment':0,'stage_real_order_count':0,
 'counter_scope':'Continuation research programs: no proposal has reached publication; this is not a full real-account trade ledger query',
 'cleanup_stage_deleted_bytes':0,'prior_batch_deleted_bytes_not_recounted':143908864,
 'next_daily_natural_cycle':'2026-09-21 06:00/06:05 Asia/Shanghai; not yet observed',
 'read_only':True,'model_calls':0,'economic_dispatches':0}
print(json.dumps(out))
''',60)
name='closeout-observations/'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'
save(name,value)
print(json.dumps({'saved':name,'at':value['at'],'capacity':value['capacity'],'memory':value['memory'],
 'worker':value['worker'],'supply_state':value['supply_state'],'requests':[{k:v for k,v in r.items() if k!='decision'}|{'decision_status':r.get('decision',{}).get('value',{}).get('status')} for r in value['requests']]},indent=2))
