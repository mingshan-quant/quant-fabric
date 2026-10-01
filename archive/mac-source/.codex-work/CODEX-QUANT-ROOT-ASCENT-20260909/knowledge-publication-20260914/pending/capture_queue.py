"""Bounded guarded source/queue discovery; no uploads or remote writes."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("knowledge_guard", H.parent / "context.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'10_scripts/qf_knowledge_publication'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':[], 'candidates':{}}
paths=sorted(D.glob('*.py'))
assert len(paths)<=20
for p in paths:
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=256*1024
 raw=p.read_bytes();out['sources'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
for rel in ['14_ledgers','04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge','09_configs']:
 p=R/rel
 out['candidates'][str(p)]=[{'name':q.name,'is_dir':q.is_dir()} for q in p.iterdir()
  if any(s in q.name.lower() for s in ('knowledge','pending','publication','runtime','projection'))][:100] if p.is_dir() else []
out['remote_writes']=0;out['economic_body_read']=False;out['google_actions']=0
print(json.dumps(out))
'''

if __name__ == "__main__":
    result = c.run(CODE, 45)
    p = H / ("queue-source-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    with p.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"capture": str(p), "sources": [{k:v for k,v in x.items() if k!='text'} for x in result['sources']],
                      "candidates": result['candidates']}))
