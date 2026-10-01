"""Stage candidates and build a non-active, source-verified delegation artifact."""
import base64
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import B, REMOTE, run, save, stage_files

N = B / 'resume-governance-r9'
import hashlib
FILES = sorted((N / 'candidate').glob('*.py'))
revision = hashlib.sha256(b''.join(p.name.encode()+p.read_bytes() for p in FILES)).hexdigest()[:16]
staged = N / ('candidate-' + revision)
staged.mkdir(exist_ok=True)
for p in FILES:
    q=staged/p.name
    if q.exists(): assert q.read_bytes()==p.read_bytes()
    else: q.write_bytes(p.read_bytes())
save('resume-governance-r9/candidate-stage-'+revision+'.json', stage_files(sorted(staged.glob('*.py'))))
CODE = '''
import base64,hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');N=Path(BASE)
sys.path[:0]=[str(N/CANDIDATE),str(R/'10_scripts')]
from research_development_supply import frozen,rounds_at,checked,load,compact_context
from research_development_supply_contract import encoded,sha,digest,model_request
from research_development_governance import envelope,make_child,bind_context
from research_program_controller import program_runtime
def ref(p):return {'path':str(p.relative_to(R)),'sha256':sha(p.read_bytes())}
native=load(N/'governance-session/decision.json')
assert load(N/'governance-session/exit.json')['returncode']==0
reg=load(R/'09_configs/research_programs_v1.json')
history=[]
for suffix in ('','-repair1','-repair2','-repair3','-repair4'):
 p=R/('11_packages/research_supply/economic-loop-supply-c01-20260919'+suffix+'/policy.json')
 history.append(ref(p))
base=load(checked(R,history[-1]))
allrounds=[row for h in history for row in rounds_at(R,load(checked(R,h)))]
assert len(allrounds)==6 and all(row.get('decision') for row in allrounds)
allocation={'schema_version':'research_development_delegation_v1','delegation_id':'economic-loop-c01-governed-r9',
 'owner_source':ref(N/'OWNER.received.txt'),'governance_decision':ref(N/'governance-session/decision.json'),
 'base_policy':history[-1],'history_policies':history,'expires_at':base['expires_at'],
 'caps':{'max_proposals':6,'max_economic_runs':3,'max_worker_seconds':7200},
 'child_caps':{'max_proposals':2,'max_economic_runs':1},'max_children':3,
 'old_charges':{'proposals':6,'economic_runs':0,'worker_seconds':1800},
 'no_refund':True,'no_refill':True,'material_descriptor':reg['development_supply']['material_reopen']}
p=N/'delegation-envelope.json';frozen(p,encoded(allocation));eref=ref(p)
value,base=envelope(R,eref,datetime.now(timezone.utc))
child=make_child(value,base,eref,1,history)
active=[x for x in reg['programs'] if x.get('enabled')];assert len(active)==1
program=load(checked(R,active[0]));selection,evidence=program_runtime(program,R)
context=bind_context(R,child,compact_context(program,selection,evidence,[],R))
task=model_request(child,1,context,load(checked(R,child['template']))['model_observations'])
task=json.loads(encoded(task))
from research_material_projection import request_transport_proof
proof=request_transport_proof(task)
out={'at':datetime.now(timezone.utc).isoformat(),'envelope':eref,'current_program':selection,
 'inherited_feedback':len(context['previous_proposals']),'feedback_refs':[x['decision_reference'] for x in context['previous_proposals']],
 'source_projection_sha256':context['governed_material']['projection_reference']['sha256'],
 'transport':proof,'transport_scope':'SERIALIZED_FROZEN_PREVIEW_NOT_ACTUAL_WORKER_EXECUTION','not_dispatched':True,'production_unchanged':True,
 'code_hashes':{x.name:sha(x.read_bytes()) for x in (N/'candidate').glob('*.py')},
 'registry_preimage':ref(R/'09_configs/research_programs_v1.json')}
out['code_hashes']={x.name:sha(x.read_bytes()) for x in (N/CANDIDATE).glob('*.py')}
frozen(N/('preflight-'+REVISION+'.json'),encoded(out))
frozen(N/('preview-child-policy-'+REVISION+'.json'),encoded(child))
frozen(N/('preview-request-'+REVISION+'.json'),encoded({'context':context,'task':task}))
pull={str(x.relative_to(N)):base64.b64encode(x.read_bytes()).decode() for x in
 [p,N/('preflight-'+REVISION+'.json'),N/('preview-child-policy-'+REVISION+'.json'),N/('preview-request-'+REVISION+'.json'),*list((N/'governance-session').glob('*.json')),N/'governance-session/decision.md']}
print(json.dumps({'summary':out,'pull':pull}))
'''
result = run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\nCANDIDATE='+repr(staged.name)+'\nREVISION='+repr(revision)+'\n'+CODE)
for name, raw in result.pop('pull').items():
    p = N / name; p.parent.mkdir(parents=True, exist_ok=True)
    decoded = base64.b64decode(raw)
    if p.exists(): assert p.read_bytes() == decoded
    else: p.write_bytes(decoded)
print(json.dumps(result, ensure_ascii=False, indent=2))
