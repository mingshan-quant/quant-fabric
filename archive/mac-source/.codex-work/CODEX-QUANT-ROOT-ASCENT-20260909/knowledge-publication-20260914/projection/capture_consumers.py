"""Read-only bounded discovery of the existing state writer and observer."""
import importlib.util
import json
import sys
from pathlib import Path
from datetime import datetime, timezone
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('current_guard', HERE.parent / 'context.py')
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
CODE = r'''
import datetime, hashlib, json, subprocess
from pathlib import Path
R=Path('/opt/quant-fabric'); out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'references':[]}
needles=('observer_knowledge_projection','research_program_state.json')
for base in (R/'10_scripts', R/'09_configs', Path('/etc/systemd/system')):
 for p in base.rglob('*'):
  if not p.is_file() or p.is_symlink() or p.suffix not in ('.py','.sh','.service','.timer') or p.stat().st_size>512*1024:continue
  raw=p.read_bytes();s=raw.decode(errors='replace');lines=s.splitlines()
  hits=[i for i,line in enumerate(lines) if any(n in line for n in needles)]
  if hits:out['references'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'matches':[{'line':i+1,'context':lines[max(0,i-3):i+4]} for i in hits]})
out['timers']=subprocess.run(['systemctl','list-timers','--all','--no-pager'],capture_output=True,text=True,timeout=10).stdout
out['Hub_writes']=0
print(json.dumps(out))
'''
if __name__ == '__main__':
    result=c.run(CODE,50)
    dest=HERE/('consumers-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with dest.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
