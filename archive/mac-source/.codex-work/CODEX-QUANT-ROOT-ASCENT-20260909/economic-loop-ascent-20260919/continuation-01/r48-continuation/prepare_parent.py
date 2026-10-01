"""Prepare a frozen, inactive parent from the actual native governance decision."""
import json
import sys
from pathlib import Path

B=Path(__file__).resolve().parent;C=B.parent
sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE

stage_files(list((B/'candidate').glob('*.py')))
result=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import copy,datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
sys.path[:0]=[str(B/'candidate'),str(R/'10_scripts')]
import research_development_governance as g
from research_development_supply import frozen,rounds_at
from research_development_supply_contract import encoded,timestamp
now=datetime.datetime.now(datetime.timezone.utc)
ref=lambda p:{'path':str(p.relative_to(R)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
registry_path=R/'09_configs/research_programs_v1.json';registry=json.loads(registry_path.read_bytes())
prior_ref={k:registry['development_supply'][k] for k in ('path','sha256')}
prior=g.read(R,prior_ref);old_value,old_base=g.verify_child(R,prior)
assert prior['delegated_allocation']['child_index']==old_value['max_children']
native_ref=ref(B/'governance-correction/decision.json');native=g.read(R,native_ref)
owner=ref(B/'OWNER.received.txt');assert native['owner_source_hash']==owner['sha256']
assert timestamp(native['at'])<=now
limits=g.parent_limits(native)
base=copy.deepcopy(prior)
base.pop('delegated_allocation');base.pop('same_contract_repair',None)
base.update(policy_id='economic-loop-c01-parent-r10-base',mission_source=owner,
    sop_source=ref(B/'SOP-2.14.6.received.md'),not_before=limits['not_before'],expires_at=limits['expires_at'],
    allocation_basis='CURRENT_OWNER_NEW_FINITE_PARENT; old full reservations preserved; no refund or refill')
base['budget'].update(max_proposals=native['per_child_caps']['max_proposals'],
    max_economic_executions=native['per_child_caps']['max_economic_runs'],
    max_model_seconds=limits['max_model_seconds'],max_task_seconds=limits['max_task_seconds'])
base['resource_bound']['maximum_reserved_worker_seconds']=(base['budget']['max_proposals']*limits['max_model_seconds']
    +base['budget']['max_economic_executions']*limits['max_task_seconds'])
out=B/'parent-allocation';out.mkdir(exist_ok=True)
frozen(out/'base-policy.json',encoded(base))
manifest=R/'11_packages/local-worker-client_windows_v1_manifest.json'
frozen(out/'worker-manifest.json',manifest.read_bytes())
history=prior['delegated_allocation']['prior_policies']+[prior_ref]
rounds=[r for h in history for r in rounds_at(R,g.read(R,h))]
value={'schema_version':g.PARENT_SCHEMA,'delegation_id':'economic-loop-c01-governed-r10',
    'owner_source':owner,'governance_decision':native_ref,'base_policy':ref(out/'base-policy.json'),
    'parent_limits':limits,'caps':{'max_proposals':limits['max_proposals'],'max_economic_runs':limits['max_economic_runs'],
        'max_worker_seconds':limits['max_total_worker_seconds']},
    'child_caps':{k:native['per_child_caps'][k] for k in ('max_proposals','max_economic_runs')},
    'max_children':limits['max_children'],'expires_at':limits['expires_at'],'no_refund':True,'no_refill':True,
    'predecessor_envelope':prior['delegated_allocation']['envelope'],'predecessor_policy':prior_ref,
    'history_policies':history,'old_charges':{'proposals':len(rounds),
        'economic_runs':sum(r['decision']['status']=='PROGRAM_PUBLISHED' for r in rounds)},
    'old_reserved_worker_seconds':old_value['old_charges']['worker_seconds']+old_value['caps']['max_worker_seconds'],
    'worker_manifest':ref(out/'worker-manifest.json'),'material_source_policy':old_value['base_policy'],
    'material_descriptor':old_value['material_descriptor']}
frozen(out/'envelope.json',encoded(value));envelope_ref=ref(out/'envelope.json')
g.envelope(R,envelope_ref,now)
child=g.make_bound_child(R,value,base,envelope_ref,1,history)
g.verify_child(R,child);g.material_context(R,child)
frozen(out/'child-01.preview.json',encoded(child))
frozen(out/'registry.preimage.json',registry_path.read_bytes())
result={'at':now.isoformat(),'status':'PREPARED_NOT_ACTIVATED','parent_reference':envelope_ref,
    'limits':limits,'old_charges':value['old_charges'],'old_reserved_worker_seconds':value['old_reserved_worker_seconds'],
    'current_registry_sha256':ref(registry_path)['sha256'],'economic_dispatch':False,'model_calls':0,
    'files':{p.name:p.read_text() for p in out.iterdir() if p.is_file()}}
print(json.dumps(result))
''',60)
save('r48-continuation/parent-preparation.json',result)
for name,text in result['files'].items():
    p=B/'parent-allocation'/name;p.parent.mkdir(exist_ok=True)
    if p.exists():assert p.read_text()==text
    else:p.write_text(text)
print(json.dumps({k:v for k,v in result.items() if k!='files'},ensure_ascii=False))
