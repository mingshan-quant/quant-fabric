"""Read only relevant installed watchdog filenames and scheduled route metadata."""
import json
from capture import context, save

if __name__ == '__main__':
    result = context.run(r'''
import datetime,json
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'source_names':[str(p.relative_to(R)) for folder in ('10_scripts','09_configs/hermes/scripts')
  for p in (R/folder).iterdir() if p.is_file() and any(s in p.name.lower() for s in ('watchdog','evolution','operating_report'))]}
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','script','no_agent')}
 for j in jobs if any(s in str(j.get('name','')).lower() for s in ('watchdog','evolution','report','mission'))]
print(json.dumps(out))
''', 60)
    save('watchdog-routes.json', result)
    print(json.dumps(result, indent=2))
