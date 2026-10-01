"""Read actual frozen requests and source identities without creating work."""
import copy
import datetime
import hashlib
import json
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;R=Path('/opt/quant-fabric')
sys.path[:0]=[sys.argv[1],str(R/'10_scripts')]
import research_development_supply as s
import research_development_governance as g
import research_material_projection as m
from research_program_controller import program_runtime
checks=[]
for relative,sequence in [('11_packages/research_supply/economic-loop-supply-c01-20260919-repair4',2),
                           ('11_packages/research_supply/economic-loop-c01-governed-r9-child-03',1)]:
    p=s.load(R/relative/'policy.json');q=s.load(R/relative/'requests'/f'{sequence:03d}'/'request.json')
    obs=s.load(s.checked(R,p['template']))['model_observations']
    if s.model_request(p,sequence,q['context'],obs)!=q['task']:raise ValueError('legacy_request_changed')
    checks.append(relative+':exact_frozen_request')
if '--legacy-only' not in sys.argv:
    now=datetime.datetime.now(datetime.timezone.utc)
    ref=g.ref_at(R,B/'parent-allocation/envelope.json');value,base=g.envelope(R,ref,now)
    policy=g.make_bound_child(R,value,base,ref,1,value['history_policies'])
    reg=s.load(R/s.REGISTRY);active=[x for x in reg['programs'] if x.get('enabled')]
    if len(active)!=1:raise ValueError('program_owner')
    program=s.load(s.checked(R,active[0]));selection,evidence=program_runtime(program,R)
    context=g.bind_context(R,policy,s.compact_context(program,selection,evidence,[],R))
    obs=s.load(s.checked(R,policy['template']))['model_observations']
    task=s.model_request(policy,1,context,obs)
    if task!=s.model_request(policy,1,context,obs):raise ValueError('replay')
    reg['development_governance']={'enabled':True,**ref}
    request={'context':context,'task':task}
    g.validate_context(R,policy,request,reg)
    g.validate_context(R,policy,json.loads(json.dumps(request)),reg)
    checks.append('serialized_request_roundtrip_validates')
    changed=copy.deepcopy(request);changed['context']['previous_proposals'][0]['rounds'][0][1]='FORGED'
    try:g.validate_context(R,policy,changed,reg)
    except ValueError:checks.append('tampered_feedback_rejected')
    else:raise ValueError('tampered_feedback_accepted')
    transport=m.request_transport_proof(task)
    checks+=['real_parent_authority','real_historical_feedback','byte_identical_replay','actual_transport_bound']
else:transport=None
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':checks,
    'transport':transport,'network_model_calls':0,'economic_attempts':0,'production_writes':0,
    'runtime_sources':{x:hashlib.sha256(Path(sys.modules[x].__file__).read_bytes()).hexdigest() for x in
        ('research_development_supply','research_development_governance','research_material_projection')}}))
