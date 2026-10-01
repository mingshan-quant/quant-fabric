from evolution_probe import B, collect
import json

CODE=r'''
import datetime,hashlib,json,os,stat,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');H=R/'09_configs/hermes'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'references':[]}
for n in ['daily_report_v6.py','operating_report.py','third_eye_breathing_cycle.py','v6_evolution_shadow.py','append_only_guard.py']:
 p=R/'10_scripts'/n
 if not p.is_file():out['files'][str(p)]={'exists':False};continue
 raw=p.read_bytes();out['files'][str(p)]={'text':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest()}
p=R/'04_reports/operating_daily/qf-daily-20260913-bj0600/current.json';raw=p.read_bytes();out['report']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'body':json.loads(raw)}
needles=['daily_five_dimension_','profit_evolution_trace','self_growth_decision','worker_value_trace','third_eye_breathing_cycle','daily_report_v5_drilldown']
for base in [R/'06_services',R/'09_configs']:
 for dirname,dirs,files in os.walk(base):
  dirs[:]=[x for x in dirs if x not in ('venv','.venv','node_modules','.git','__pycache__','skills','sessions','cron','cache','logs','backups') and not x.startswith('hermes-agent')]
  for n in files:
   p=Path(dirname)/n
   if p.is_symlink() or p.suffix not in ('.py','.sh','.json','.service','.timer'):continue
   if any(s in n.lower() for s in ('secret','token','key','credential','config')) or p.stat().st_size>1000000:continue
   try:lines=p.read_text().splitlines()
   except (OSError,UnicodeError):continue
   hits=[{'line':i,'text':t[:500]} for i,t in enumerate(lines,1) if any(x in t for x in needles)]
   if hits:out['references'].append({'path':str(p),'hits':hits})
jobs=json.loads((H/'cron/jobs.json').read_bytes())['jobs'];out['consumers']=[j for j in jobs if any(x in str(j).lower() for x in ['third-eye','third_eye','daily_report','evolution'])]
out['units']=subprocess.run(['systemctl','list-timers','--all','--no-pager'],capture_output=True,text=True).stdout
out['attention_state']=json.loads((R/'14_ledgers/owner_attention_delivery_state.json').read_bytes()).get('observations',{}).get('evolution:evolution-sentinel-daily')
out['attention_tail']=[]
with (R/'14_ledgers/owner_attention_delivery.jsonl').open() as f:
 for line in f:
  if 'evolution-sentinel-daily' in line:
   out['attention_tail'].append(json.loads(line));out['attention_tail']=out['attention_tail'][-15:]
out['python']={}
for path in ['/usr/bin/python3','/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11','/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11']:
 p=Path(path);out['python'][path]={'exists':p.exists(),'realpath':str(p.resolve())}
 if p.exists():out['python'][path]['version']=subprocess.run([path,'-B','--version'],capture_output=True,text=True).stdout.strip()
out['native_delivery_rows']=[]
c=sqlite3.connect((H/'cron/deliveries.db').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row;c.execute('pragma query_only=on')
for r in c.execute("select execution_id,status,created_at,finished_at,length(content) size from deliveries where job_json like '%a0d694f41de7%' order by created_at desc limit 8"):out['native_delivery_rows'].append(dict(r))
c.close()
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
 d=collect('consumer-trace.json',CODE)
 for k,v in d['files'].items():
  if 'text' in v:
   p=B/'preimage'/k.removeprefix('/opt/quant-fabric/');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(v['text'])
 print(json.dumps({k:v for k,v in d.items() if k not in ('files','report','attention_tail')},ensure_ascii=False))
