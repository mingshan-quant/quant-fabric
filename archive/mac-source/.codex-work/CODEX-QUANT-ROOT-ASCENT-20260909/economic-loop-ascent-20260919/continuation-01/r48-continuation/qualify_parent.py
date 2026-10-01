"""Actual source readback and request reconstruction; no reserve/dispatch."""
import json
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent
sys.path.insert(0,str(C))
from context import run,save,REMOTE
CODE=r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
sys.path[:0]=[str(B/'candidate'),str(R/'10_scripts')]
import research_development_governance as g
import research_development_supply as s
import research_material_projection as m
from research_program_controller import program_runtime
reg=s.load(R/s.REGISTRY);active=[x for x in reg['programs'] if x.get('enabled')]
if len(active)!=1:raise ValueError('program_owner')
program=s.load(s.checked(R,active[0]));selection,evidence=program_runtime(program,R)
policy=json.loads((B/'parent-allocation/child-01.preview.json').read_bytes())
context=g.bind_context(R,policy,s.compact_context(program,selection,evidence,[],R))
template=s.load(s.checked(R,policy['template']))
task=s.model_request(policy,1,context,template['model_observations'])
if task!=s.model_request(policy,1,context,template['model_observations']):raise ValueError('replay_changed')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'ACTUAL_SOURCE_PREVIEW_NOT_DISPATCH',
 'parent_program_status':selection['status'],'transport':m.request_transport_proof(task),'context':context,
 'model_calls':0,'economic_executions':0,'registry_sha256':hashlib.sha256((R/s.REGISTRY).read_bytes()).hexdigest(),
 'task_sha256':s.digest(task),'task':task}
print(json.dumps(out))
'''
if __name__=='__main__':
    out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+CODE,120)
    save('r48-continuation/parent-qualification.json',out)
    print(json.dumps({k:v for k,v in out.items() if k not in ('context','task')}))
