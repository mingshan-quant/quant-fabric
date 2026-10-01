"""Capture only the scoped renderer, dependencies and sealed report pair."""
import importlib.util
import json
from pathlib import Path

D=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('_migration_readonly',D.parent.parent/'context.py')
c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
code=r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'delivery_markers':{}}
paths=['10_scripts/operating_report.py','10_scripts/reporting_snapshot.py','10_scripts/reporting_dimensions.py',
 '00_root_seed/current_root_package.json']
folder=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
paths += [str((folder/name).relative_to(R)) for name in ['current.json','seal.json','revisions/0001.json','revisions/0001.md']]
for rel in paths:
 p=R/rel;raw=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
for name in ['delivery.json','delivery_message.md','delivery_preflight.json']:
 p=folder/name
 out['delivery_markers'][name]={'exists':p.exists()}
 if p.is_file():
  raw=p.read_bytes();out['delivery_markers'][name].update(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
  if name.endswith('.json'):
   value=json.loads(raw);out['delivery_markers'][name]['status']=value.get('status')
out['revisions']=[p.name for p in (folder/'revisions').iterdir() if p.suffix in ['.md','.json']]
queue=folder/'revision_delivery'
out['correction_requests']=[]
if queue.exists():
 for p in list(queue.glob('*/request.json'))[:64]:out['correction_requests'].append(str(p.relative_to(folder)))
print(json.dumps(out))
'''
p0=c.run(code,45)
p=c.save('terminal-release-integrity/report-migration/p0.json',p0)
print(json.dumps({'path':str(p),'at':p0['at'],'sources':{k:v['sha256'] for k,v in p0['files'].items() if k.startswith('10_scripts')},
 'delivery_markers':p0['delivery_markers'],'revisions':p0['revisions']},indent=2))
