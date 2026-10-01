"""Read exact existing cron/caller, without running any job."""
from capture_consumers import c,HERE
import json
CODE=r'''
from pathlib import Path
import json,hashlib,datetime
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'records':[]}
paths=list(Path('/etc/cron.d').glob('*'))+[R/'10_scripts/observer_candidate_bridge.py',R/'10_scripts/research_program_controller.py']
for p in paths:
 if not p.is_file() or p.stat().st_size>700000:continue
 raw=p.read_bytes();lines=raw.decode(errors='replace').splitlines()
 words=('observer_candidate','cognitive','research_program','projected_run','knowledge_projection','atomic','STATE','epilogue')
 hits=sorted({j for i,line in enumerate(lines) if any(w in line for w in words) for j in range(max(0,i-2),min(len(lines),i+6))})
 if hits:out['records'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'lines':[[i+1,lines[i]] for i in hits]})
print(json.dumps(out))
'''
if __name__=='__main__':
    result=c.run(CODE,30)
    with (HERE/'natural-consumer.json').open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
