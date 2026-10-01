"""Immutable engineering successor; runtime observations remain separate append-only records."""
import base64
import datetime
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import B, REMOTE, run, save
N=B/'resume-governance-r9';sha=lambda raw:hashlib.sha256(raw).hexdigest()
if (N/'frozen/identity.json').exists():raise ValueError('already_frozen_reconcile')
deploy=json.loads((N/'deploy-receipt.json').read_bytes())
old=json.loads((B/'feasibility-frozen/delivery-manifest.json').read_bytes())
parent=json.loads((B/'feasibility-frozen/identity.json').read_bytes())
paths=[]
for folder in ('candidate','proposal-diagnosis','governance-tests','readiness-audit','governance-session'):
 paths.extend(p for p in (N/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.log')
paths.extend(p for p in N.iterdir() if p.is_file() and p.suffix in {'.json','.md','.py','.txt'})
payload={str(p.relative_to(N)):base64.b64encode(p.read_bytes()).decode() for p in paths}
result=run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\nPAYLOAD='+repr(payload)+'\nPINS='+repr(deploy['receipt']['files'])+'\n'+r'''
import base64,datetime,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');N=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
from research_development_supply_contract import sha
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
files=[]
for name,data in PAYLOAD.items():
 raw=base64.b64decode(data);p=N/name
 if not p.is_relative_to(N) or '..' in Path(name).parts:raise ValueError('path')
 if p.exists() and p.read_bytes()!=raw:p=N/'frozen/received-custody'/sha(raw)/name
 frozen(p,raw);files.append(ref(p))
runtime=[]
for name,h in PINS.items():
 p=R/'10_scripts'/name
 if sha(p.read_bytes())!=h:raise ValueError('runtime_drift:'+name)
 runtime.append(ref(p))
files += [ref(p) for p in (N/'deployment').rglob('*') if p.is_file()]
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'deployed_runtime':runtime,
 'registry':ref(R/'09_configs/research_programs_v1.json'),'root_pointer':ref(R/'00_root_seed/current_root_package.json')}))
''',180)
save('resume-governance-r9/frozen/custody.json',result)
manifest={**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},
 'manifest_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01-GOVERNED-RESEARCH-R9',
 'created_at':result['at'],'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY',
 'immutable_delivery_manifest':True,'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',
 'independent_acceptance':False,'whole_mission_complete':False,'predecessor':parent,
 'active_root_pointer_sha256':result['root_pointer']['sha256'],
 'scope':['finite_native_Hermes_decided_child_allocation_inside_existing_observer',
          'terminal_rejection_and_result_driven_successor_no_refund_no_refill',
          'cross_allocation_feedback_and_explicit_material_transport_view',
          'truthful_opt_in_existing_DSL_guidance_no_strategy_rewrite',
          'CAS_crash_replay_revocation_and_functional_preimage_restore'],
 'files':result['files'],'deployed_runtime':result['deployed_runtime'],
 'preimages':[x for x in result['files'] if '/deployment/preimage/' in x['path']],
 'prior_valid_acceptance_reused':{'R7':parent['manifest_path'].replace('feasibility-frozen','material-frozen'),
                                 'R8':parent,'no_prior_verdict_overwritten':True},
 'supersede_semantics':'Only five current source files and explicit delegated input; preserve all previous allocations, evidence, costs, signed acceptances and canonical history.',
 'excluded':['new_economic_result_until_actual_evidence','independent_OOS','real_orders','live_readiness',
             'automatic_refill_beyond_envelope','sustained_profitability','whole_Mission_complete']}
save('resume-governance-r9/frozen/delivery-manifest.json',manifest)
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((N/'frozen/delivery-manifest.json').read_bytes()),
          'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=REMOTE+'/resume-governance-r9/frozen/delivery-manifest.json'
save('resume-governance-r9/frozen/identity.json',identity)
from context import stage_files
save('resume-governance-r9/freeze-receipt.json',stage_files([N/'frozen/delivery-manifest.json',N/'frozen/identity.json',N/'frozen/custody.json']))
print(json.dumps(identity,indent=2))
