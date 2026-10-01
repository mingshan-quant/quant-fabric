"""Capture only the existing read-only projection; never invoke apply/consumer."""
import hashlib
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
B=HERE.parent
spec=importlib.util.spec_from_file_location('guarded_context',B/'context.py')
context=importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE=r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');S=R/'10_scripts'
expected={'observer_knowledge_projection.py':'0690ff153472c5b188a5a60a72f16511ab114772da5017288ca68e35933a01b2',
          'mission_live_facts.py':'1a9a915968a01c8029e17eaf52fc0de90c3753e0042ecd070f7f7cadc248d032'}
out={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':{}}
for name in [*expected,'qf_knowledge_publication/contract.py']:
    p=S/name;raw=p.read_bytes();assert len(raw)<100000
    digest=hashlib.sha256(raw).hexdigest()
    if name in expected:assert digest==expected[name],('SOURCE_PREIMAGE_CHANGED',name,digest)
    out['sources'][name]={'sha256':digest,'bytes':len(raw),'text':raw.decode()}
sys.path.insert(0,str(S))
import observer_knowledge_projection as projector
out['projection']=projector.project_status(R)
out['program_state_provenance']=projector.state_provenance(out['projection']['payload'])
out['actions']={'apply':False,'consumer_invoked':False,'dispatch':False,'remote_writes':False}
for name in expected:
    assert hashlib.sha256((S/name).read_bytes()).hexdigest()==expected[name]
print(json.dumps(out,ensure_ascii=True))
'''

if __name__=='__main__':
    value=context.run(CODE,limit=30)
    for name,row in value.pop('sources').items():
        raw=row['text'].encode();assert hashlib.sha256(raw).hexdigest()==row['sha256']
        p=HERE/'preimage'/name;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:f.write(raw)
    with (HERE/'live-projection.json').open('x') as f:json.dump(value,f,indent=2)
    print(json.dumps({k:v for k,v in value.items() if k!='projection'},indent=2))
