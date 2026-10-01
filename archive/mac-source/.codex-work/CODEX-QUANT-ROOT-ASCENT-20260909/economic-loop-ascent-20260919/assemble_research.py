"""Freeze a new scoped allocation and integrate existing-grammar research inputs."""
import hashlib,json,shutil
from datetime import datetime,timedelta,timezone
from pathlib import Path
from context import B,REMOTE,save
from program_activation import BATCH,MISSION,MISSION_SHA,encoded,sha

S=B/'research-input';P=B/'integrated-package'
inventory=json.loads((S/'package-manifest.json').read_bytes())
for item in inventory:
 source=S/'package'/item['path']
 assert source.stat().st_size==item['bytes'] and sha(source.read_bytes())==item['sha256']
 target=P/item['path'];target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists():assert target.read_bytes()==source.read_bytes()
 else:shutil.copyfile(source,target)

program=json.loads((S/'program.fragment.json').read_bytes())
package_rel=Path('11_packages/research_programs')/program['program_id']
allocation_path=package_rel/'allocation.json'
existing=P/allocation_path
if existing.exists():
 allocation=json.loads(existing.read_bytes())
else:
 now=datetime.now(timezone.utc)
 allocation={
  'schema_version':'governed_development_resource_allocation_v1',
  'allocation_id':BATCH+'-DEVELOPMENT-001','batch':BATCH,'mission':MISSION,
  'authority_basis':'Owner-received batch Mission; registered via existing controlled program registry',
  'mission_sha256':MISSION_SHA,
  'mission_source':REMOTE+'/MISSION.received.md',
  'owner_approval_sha256':sha((B/'OWNER_APPROVAL.received.md').read_bytes()),
  'sop_sha256':sha((B/'SOP.received.md').read_bytes()),
  'issued_at':now.isoformat(),'expires_at':(now+timedelta(days=7)).isoformat(),
  'revoked':False,'no_real_funds':True,'new_model_calls':0,'new_external_paid_calls':0,
  'max_concurrent_executions':1,'budget':program['budget'],
  'maximum_economic_trials':2,
  'attempt_accounting':'all admitted task IDs charge; transport retry included in total; no refunds',
  'retry_scope':'only existing positively identified pre-execution transport failure; no economic retry',
  'old_allocations_modified':False,'independent_positive_authority':False,
  'sample_class':program['sample_class'],
  'selection_basis':{
   'parent_result_details_sha256':json.loads((S/'integration.json').read_bytes())['parent_result_details_sha256'],
   'hypothesis':'Excess turnover may consume basis-reversion gross edge; lower arrival frequency without lowering costs.',
   'counter_hypothesis':'The directional relation lacks edge; price-risk-dominant cashflow selects the trend-conditioned successor.',
   'first':'throttle12','result_driven_alternatives':['hold6','trend24'],
   'no_period_sweep':True,'no_protected_outcome_selection':True,
  },
 }
 existing.write_bytes(encoded(allocation))
program.update(
 expires_at=allocation['expires_at'],
 owner_allocation={'path':str(allocation_path),'sha256':sha(existing.read_bytes())},
 owner_mission_source={'path':REMOTE+'/MISSION.received.md','sha256':MISSION_SHA},
 owner_approval_source={'path':REMOTE+'/OWNER_APPROVAL.received.md','sha256':allocation['owner_approval_sha256']},
 batch_id=BATCH,enabled=True,registered=False,
 review_consumer='cloud-hub-01 / Hermes; existing canonical delivery receiver and governed research result consumer',
)
program_path=package_rel/'program.json'
p=P/program_path
raw=encoded(program)
if p.exists():assert p.read_bytes()==raw
else:p.write_bytes(raw)
refs=[]
for f in sorted(P.rglob('*')):
 if f.is_file():refs.append({'path':str(f.relative_to(P)),'sha256':sha(f.read_bytes()),'bytes':f.stat().st_size})
save('research-publication-inventory.json',refs)
p0=json.loads((B/'initial-p0.json').read_bytes())
reg_entry=p0['files']['/opt/quant-fabric/09_configs/research_programs_v1.json']
active=[x for x in json.loads(reg_entry['text'])['programs'] if x.get('enabled')]
assert len(active)==1
relative_remote=str(Path(REMOTE).relative_to('/opt/quant-fabric'))
plan={
 'mission':MISSION,'batch':BATCH,
 'mission_source':{'path':relative_remote+'/MISSION.received.md','sha256':MISSION_SHA},
 'owner_approval_source':{'path':relative_remote+'/OWNER_APPROVAL.received.md','sha256':allocation['owner_approval_sha256']},
 'sop_source':{'path':relative_remote+'/SOP.received.md','sha256':allocation['sop_sha256']},
 'allocation':program['owner_allocation'],
 'program':{'path':str(program_path),'sha256':sha(raw)},
 'previous_program':active[0],
 'registry_preimage_sha256':reg_entry['sha256'],
 'frozen_inputs':[{k:r[k] for k in ('path','sha256')} for r in refs],
 'enforced_by':'existing research_program_controller and safe_task_ingestion',
 'task_writer':'existing observer_candidate_bridge',
 'independent_acceptance':False,
}
save('research-activation-plan.json',plan)
print(json.dumps({'program':plan['program'],'allocation':plan['allocation'],'files':len(refs),
 'total_bytes':sum(r['bytes'] for r in refs),'budget':program['budget'],'expires_at':program['expires_at'],
 'publication':'NOT_YET','dispatch':'NOT_YET','economic_result':'NOT_YET'},ensure_ascii=False))
