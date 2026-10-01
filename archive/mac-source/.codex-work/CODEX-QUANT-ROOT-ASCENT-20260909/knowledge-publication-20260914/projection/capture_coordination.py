"""Read the exact current role pointer and declared coordination contract."""
import json
from datetime import datetime, timezone
import capture_p0 as p
CODE=r'''
from pathlib import Path
import datetime, hashlib, json
R=Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
q=B/'knowledge/delivery-checkpoint.json';raw=q.read_bytes();assert len(raw)<16384
index=json.loads(raw);out['index']={'sha256':hashlib.sha256(raw).hexdigest(),'value':index}
row=next(r for r in index['entries'] if r['role']=='coordination');q=B/row['path']
assert q.resolve()==q and q.is_relative_to(B) and q.is_file() and q.stat().st_size<262144
raw=q.read_bytes();assert hashlib.sha256(raw).hexdigest()==row['sha256']
out['coordination']={'path':str(q),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
q=R/'14_ledgers/research_program_state.json';v=json.loads(q.read_bytes())
out['state_header']={k:v[k] for k in ('generated_at','schema_version','task_owner')}
out['state_header']['programs']=[{k:r.get(k) for k in ('program_id','status','next_consumer')} for r in v['programs']]
print(json.dumps(out))
'''
if __name__=='__main__':
    result=p.c.run(CODE,40)
    path=p.HERE/('coordination-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps({'path':str(path),'coordination':result['coordination'],'state_header':result['state_header']}))
