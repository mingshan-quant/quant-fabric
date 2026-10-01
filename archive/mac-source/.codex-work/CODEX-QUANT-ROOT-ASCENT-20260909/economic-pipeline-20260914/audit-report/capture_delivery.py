"""Read reserved delivery configuration identity and installed sender code only."""
from capture import guard,save
from capture_reports import extract
import json
CODE=r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'job':[],'candidate_paths':[],'Hub_writes':0}
jobs=R/'09_configs/hermes/cron/jobs.json';raw=jobs.read_bytes();j=json.loads(raw)
out['job_registry_sha256']=hashlib.sha256(raw).hexdigest()
for row in j['jobs']:
 if row.get('id')=='fa3182fe5911':out['job'].append({k:row.get(k) for k in ('id','name','enabled','no_agent','script','schedule','deliver','last_run_at','last_status')})
paths=[R/'09_configs/hermes/cron/scripts/daily_report_deliver_existing.sh',R/'09_configs/hermes/scripts/daily_report_deliver_existing.sh',H/'hermes_cli/send.py',H/'hermes_cli/commands/send.py']
for p in paths:
 if not p.is_file():continue
 assert p.resolve()==p and p.stat().st_size<=256*1024
 raw=p.read_bytes();out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
for base in (H/'hermes_cli',H/'gateway',H/'tools'):
 if not base.is_dir():continue
 for p in base.rglob('*.py'):
  if any(x in p.name.lower() for x in ('send','qqbot')):out['candidate_paths'].append(str(p))
print(json.dumps(out))
'''
if __name__=='__main__':
    result=guard.run(CODE,35);path,sha=save('delivery-path',result);extract(result)
    print(json.dumps({'snapshot':str(path),'sha256':sha,'job':result['job'],'files':[{k:v for k,v in r.items() if k!='text'} for r in result['files']],'candidate_paths':result['candidate_paths']}))
