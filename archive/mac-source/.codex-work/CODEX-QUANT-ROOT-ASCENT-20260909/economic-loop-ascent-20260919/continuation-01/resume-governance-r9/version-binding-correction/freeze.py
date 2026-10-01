"""Freeze only the one-file version delta and its reproducible custody."""
import datetime
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from context import B, REMOTE, run, save, stage_files

N=B/'resume-governance-r9';D=N/'version-binding-correction'
sha=lambda b:hashlib.sha256(b).hexdigest()
if (D/'frozen/identity.json').exists():raise ValueError('already_frozen')
deployment=json.loads((D/'deployment-receipt.json').read_bytes())
tests=json.loads((N/'version-binding-tests/results.json').read_bytes())
if not tests['passed'] or tests['test_count']!=62 or tests['candidate_sha256']!=deployment['after_sha256']:
    raise ValueError('tested_source_required')
files=[p for p in D.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
files += [p for p in (N/'version-binding-tests').iterdir() if p.is_file()]
files += [B/'source/10_scripts/safe_task_ingestion.py']
stage_files(files)
refs=[{'path':REMOTE+'/'+str(p.relative_to(B)), 'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size} for p in files]
live=run('''import json,hashlib
from pathlib import Path
p=Path('/opt/quant-fabric/10_scripts/research_program_controller.py')
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}))''',30)
if live['sha256']!=deployment['after_sha256']:raise ValueError('runtime_drift')
parent=json.loads((N/'frozen/identity.json').read_bytes())
old=json.loads((N/'frozen/delivery-manifest.json').read_bytes())
manifest={**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},
 'manifest_id':old['manifest_id']+'-VERSION-BINDING-CORRECTION',
 'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(), 'builder':'OpenAI Codex',
 'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
 'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,
 'whole_mission_complete':False,'predecessor':parent,
 'scope':['exact_worker_version_representation_after_frozen_task_identity',
          'same_unpublished_research_intent_recovery_without_new_call_or_allocation'],
 'files':refs,'deployed_runtime':[live],
 'preimages':[{'path':REMOTE+'/resume-governance-r9/version-binding-correction/deployment/preimage.py',
               'sha256':deployment['before_sha256']}],
 'supersede_semantics':'Additive single-controller correction; R7/R8/R9 valid scope and all frozen research/history remain unchanged.',
 'excluded':['economic_promotion','OOS','real_orders','whole_mission_completion']}
save('resume-governance-r9/version-binding-correction/frozen/delivery-manifest.json',manifest)
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((D/'frozen/delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=REMOTE+'/resume-governance-r9/version-binding-correction/frozen/delivery-manifest.json'
save('resume-governance-r9/version-binding-correction/frozen/identity.json',identity)
save('resume-governance-r9/version-binding-correction/frozen/stage.json',stage_files([D/'frozen/delivery-manifest.json',D/'frozen/identity.json']))
print(json.dumps(identity,indent=2))
