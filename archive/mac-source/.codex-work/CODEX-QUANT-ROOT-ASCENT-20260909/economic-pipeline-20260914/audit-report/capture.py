"""Read-only audit transport; all persisted output is under this local directory."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('audit_guard',HERE.parent/'context.py')
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,os
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'missing':[],'inventory':[]}
def capture(p):
 if not p.exists():out['missing'].append(str(p));return
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=1024*1024
 raw=p.read_bytes();out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
for rel in ['10_scripts/reporting_dimensions.py','10_scripts/operating_daily_report.py','10_scripts/reporting_snapshot.py','09_configs/daily_report.sh','10_scripts/daily_report.sh',
 '04_reports/daily_report_readability_fix_20260914_R1.json','04_reports/economic_bottleneck_and_ticket_mechanism_20260914_R1.json']:
 capture(R/rel)
base=R/'04_reports/operating_daily'
if base.is_dir():
 for d in base.iterdir():
  if '20260914' in d.name:
   for p in d.rglob('*'):
    if p.is_file():out['inventory'].append({'path':str(p),'bytes':p.stat().st_size})
for p in (R/'10_scripts').iterdir():
 if p.is_file() and any(w in p.name for w in ('daily','deliver','report')):out['inventory'].append({'path':str(p),'bytes':p.stat().st_size})
out['Hub_writes']=0
print(json.dumps(out))
'''
def save(prefix,result):
    raw=(json.dumps(result,ensure_ascii=True,indent=2)+'\n').encode()
    dest=HERE/(prefix+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with dest.open('xb') as f:f.write(raw)
    return dest,hashlib.sha256(raw).hexdigest()
if __name__=='__main__':
    result=guard.run(CODE,40);dest,sha=save('fresh',result)
    print(json.dumps({'snapshot':str(dest),'sha256':sha,'files':[{k:v for k,v in r.items() if k!='text'} for r in result['files']],
                      'missing':result['missing'],'inventory':result['inventory']}))
