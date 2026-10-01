"""Read bounded producer/consumer source and defect, not economic payloads."""
import json
from datetime import datetime, timezone
import capture_p0 as p
CODE=r'''
from pathlib import Path
import datetime, hashlib, importlib.util, json
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':[]}
for rel in ['10_scripts/paired_program_runtime.py','10_scripts/hub_cognitive_observer.py','10_scripts/qf_knowledge_publication/contract.py']:
 q=R/rel;assert q.resolve()==q and q.is_file() and q.stat().st_size<512*1024
 raw=q.read_bytes();out['sources'].append({'path':str(q),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()})
q=R/'04_reports/defect_package_knowledge_projection_state_bound_20260914_R1.json'
assert q.resolve()==q and q.is_file() and q.stat().st_size<128*1024
raw=q.read_bytes();out['defect']={'path':str(q),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
out['ijson_available']=importlib.util.find_spec('ijson') is not None
p=R/'14_ledgers/research_program_state.json';value=json.loads(p.read_bytes())
out['evidence_shapes']=[{'keys':{k:type(v).__name__ for k,v in e.items()},'field_serialized_bytes':{k:len(json.dumps(v).encode()) for k,v in e.items()}} for row in value['programs'] for e in row.get('evidence',{}).values() if isinstance(e,dict)]
print(json.dumps(out))
'''
if __name__=='__main__':
    result=p.c.run(CODE,45)
    path=p.HERE/('contract-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    with path.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps({'path':str(path),'ijson_available':result['ijson_available'],
                      'evidence_shapes':result['evidence_shapes'],'defect':result['defect']}))
