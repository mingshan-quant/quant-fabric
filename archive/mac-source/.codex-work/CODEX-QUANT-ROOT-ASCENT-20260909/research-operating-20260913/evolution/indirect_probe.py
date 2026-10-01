"""Read-only consumer trace, not invocation of the observer or its dependencies."""
from evolution_probe import collect
import json
import datetime

CODE = r'''
import datetime,hashlib,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for name in ['hub_cognitive_observer.py','cognitive_compute_routing_check.py','third_eye_breathing_cycle.py']:
 p=R/'10_scripts'/name;raw=p.read_bytes()
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
out['crontab']=subprocess.run(['crontab','-l'],capture_output=True,text=True).stdout
for name in ['hub_cognitive_observer.log','hub_cognitive_observer.out','hub_cognitive_observer.err']:
 p=R/'05_logs/cron'/name
 if p.is_file():
  with p.open('rb') as f:f.seek(max(0,p.stat().st_size-6000));raw=f.read()
  out[name]={'size':p.stat().st_size,'tail':raw.decode(errors='replace')}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
 data=collect('indirect-consumer-p0-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json',CODE)
 for p,f in data['files'].items():
  lines=f['text'].splitlines()
  hits=[i for i,s in enumerate(lines) if any(t in s for t in ['third_eye','breathing_script','self_growth_decision','check_evolution_drought','cognitive_compute_routing_check'])]
  indexes=sorted({j for i in hits for j in range(max(0,i-12),min(len(lines),i+22))})
  print(p,f['sha256'])
  for i in indexes:print(f'{i+1}: {lines[i]}')
 print(json.dumps({k:v for k,v in data.items() if k!='files'},ensure_ascii=False))
