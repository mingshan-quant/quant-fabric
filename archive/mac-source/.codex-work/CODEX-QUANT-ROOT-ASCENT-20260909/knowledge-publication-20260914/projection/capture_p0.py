"""Guarded source/structure capture only; no outcomes, keys or remote writes."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
M = HERE.parent.parent
spec = importlib.util.spec_from_file_location('prior_transport', M / 'private-download-20260914/context.py')
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
CODE = r'''
from pathlib import Path
import datetime, hashlib, json, os
R=Path('/opt/quant-fabric'); out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':[]}
paths=['10_scripts/observer_knowledge_projection.py','10_scripts/mission_live_facts.py','10_scripts/research_program_controller.py']
for rel in paths:
 p=R/rel; assert p.resolve()==p and p.is_file() and p.stat().st_size<=512*1024
 raw=p.read_bytes();out['sources'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
p=R/'14_ledgers/research_program_state.json'; before=p.stat(); h=hashlib.sha256()
with p.open('rb') as f:
 for chunk in iter(lambda:f.read(65536),b''):h.update(chunk)
out['state']={'path':str(p),'bytes':before.st_size,'sha256':h.hexdigest(),'inode':before.st_ino,'mtime_ns':before.st_mtime_ns}
assert before.st_size<=32*1024*1024
value=json.loads(p.read_bytes())
out['state']['top_fields']={k:type(v).__name__ for k,v in value.items()}
out['state']['program_shapes']=[{'keys':{k:type(v).__name__ for k,v in row.items()},'json_bytes':len(json.dumps(row).encode()),'nested_counts':{k:len(v) for k,v in row.items() if isinstance(v,(dict,list))}} for row in value.get('programs',[]) if isinstance(row,dict)]
after=p.stat();out['state']['stable']=(before.st_ino,before.st_mtime_ns,before.st_size)==(after.st_ino,after.st_mtime_ns,after.st_size)
out['report_candidates']=[str(p) for p in (R/'04_reports').iterdir() if '20260914' in p.name and any(s in p.name.lower() for s in ('knowledge','defect','continuity'))]
out['ledger_index_candidates']=[p.name for p in (R/'14_ledgers').iterdir() if any(s in p.name.lower() for s in ('defect','issue','incident'))]
out['Hub_writes']=0;out['outcome_values_returned']=False
print(json.dumps(out))
'''
if __name__ == '__main__':
    result=c.run(CODE,45)
    raw=(json.dumps(result,ensure_ascii=True,indent=2)+'\n').encode()
    path=HERE/('p0-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('xb') as f:f.write(raw)
    print(json.dumps({'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),'state':result['state'],
                     'reports':result['report_candidates'],'indices':result['ledger_index_candidates']}))
