"""Read the bounded, delegated knowledge write surface without mutations."""
import json
import sys
from pathlib import Path

C = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(C))
import context
context.SSH.insert(1, '-C')
CODE = r'''
import datetime, hashlib, json, os, subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
W=D/'economic-loop-ascent-20260919/continuation-01/r48-continuation'
K=R/'04_reports/knowledge_publication_20260916'
paths=[K/n for n in ['qf-research-recovery-20260915.md','qf-publication-manifest-20260915.json','publication-state.json','publication-last-verified.json']]
paths += [D/'knowledge/delivery-checkpoint.json',D/'knowledge/latest_handoff.md',D/'knowledge/publication-state.json',D/'knowledge/publication-last-verified.json', W/'frozen/identity.json', W/'frozen/delivery-manifest.json', W/'parent-allocation/envelope.json']
paths += [R/'10_scripts/qf_knowledge_publication/publisher.py',R/'10_scripts/qf_knowledge_publication/contract.py',R/'10_scripts/research_development_feedback.py']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for p in paths:
 if not p.exists(): out['files'][str(p)]={'exists':False};continue
 raw=p.read_bytes()
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode() if len(raw)<140000 else None}
out['knowledge_names']=[p.name for p in (D/'knowledge').iterdir()]
out['publication_names']=[p.name for p in K.iterdir()]
out['scripts']=[p.name for p in (R/'10_scripts').iterdir() if any(s in p.name for s in ('knowledge','publication','handoff'))]
out['processes']=[]
for pid in (1572753,1574808):
 p=Path('/proc')/str(pid)
 if p.exists():
  try:
   out['processes'].append({'pid':pid,'comm':(p/'comm').read_text().strip(),'status':[(l) for l in (p/'status').read_text().splitlines() if l.startswith(('State:','PPid:'))],'cwd':os.readlink(p/'cwd'),'stdin':os.readlink(p/'fd/0'),'wchan':(p/'wchan').read_text()})
  except OSError as exc: out['processes'].append({'pid':pid,'error':type(exc).__name__})
 else: out['processes'].append({'pid':pid,'exists':False})
print(json.dumps(out))
'''
result = context.run(CODE, 60)
context.save('r48-continuation/economic-truth/publication/fresh-read.json', result)
print(json.dumps({k:v for k,v in result.items() if k!='files'}, indent=2))
for p, v in result['files'].items():
    print(p, v.get('sha256'), v.get('bytes'))
