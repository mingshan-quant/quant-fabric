"""Bounded read-only natural report investigation; writes only local evidence."""
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path

B = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('audit_context', B.parent/'context.py')
c = importlib.util.module_from_spec(s)
s.loader.exec_module(c)
CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True}
p=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
out['report_files']=[]
for f in sorted(p.rglob('*')):
 if f.is_file():
  raw=f.read_bytes();item={'path':str(f),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
  if f.name in ('seal.json','current.json','delivery.json','receipt.json','message.md'):item['text']=raw.decode()
  out['report_files'].append(item)
j=R/'09_configs/hermes/cron/jobs.json';raw=j.read_bytes();jobs=json.loads(raw)['jobs']
out['jobs_source']={'path':str(j),'sha256':hashlib.sha256(raw).hexdigest()}
out['jobs']=[{k:v for k,v in job.items() if k not in ('env','environment','secrets','credentials')}
 for job in jobs if any(t in str(job.get('name','')).lower() for t in ('operating','daily','日报'))]
out['log_directories']={}
for d in (R/'09_configs/hermes/cron',R/'09_configs/hermes/cron/output',R/'09_configs/hermes/logs',R/'05_logs'):
 if d.is_dir():out['log_directories'][str(d)]=[{'name':f.name,'bytes':f.stat().st_size if f.is_file() else None} for f in sorted(d.iterdir()) if f.is_dir() or any(t in f.name.lower() for t in ('cron','daily','operating','gateway'))]
out['script_candidates']=[str(f) for f in (R/'10_scripts').glob('*') if any(t in f.name for t in ('daily','operating'))]
print(json.dumps(out,ensure_ascii=False))
'''


if __name__ == '__main__':
    result = c.run(CODE, 60)
    raw = (json.dumps(result, indent=2, ensure_ascii=False)+'\n').encode()
    path = B/'natural-delivery-initial.json'
    with path.open('xb') as f:
        f.write(raw)
    print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(), **result}, ensure_ascii=False))
