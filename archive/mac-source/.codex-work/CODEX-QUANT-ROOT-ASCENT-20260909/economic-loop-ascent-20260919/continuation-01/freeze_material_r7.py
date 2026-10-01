"""Freeze the scoped material/reopen successor without rewriting earlier targets."""
import base64
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

sha=lambda raw:hashlib.sha256(raw).hexdigest()
target='material-frozen'
if (B/target/'identity.json').exists():raise ValueError('already_frozen_reconcile')
parent=json.loads((B/'grammar-frozen/identity.json').read_bytes())
old=json.loads((B/'grammar-frozen/delivery-manifest.json').read_bytes())
paths=[B/name for name in ('DELIVERY.r4.md','independent-review-entrypoint.md','grammar-frozen/identity.json',
 'grammar-frozen/delivery-manifest.json','prepare_material_r7.py','qualify_material_r7.py','deploy_material_r7.py',
 'activate_material_r7.py','r7-native-qualification.json','material-r7-main-pins.json',
 'material-r7-install.json','material-r7-preview.json','material-r7-activation.json')]
latest=sorted((B/'chain-evidence').glob('*.json'))[-1]
paths.append(latest)
for folder in ('abstain-material-audit','material-projection-r7','material-reopen-r7','material-r7-main',
               'material-r7-observations','material-r7-deployment','independent-review-04','independent-review-04-custody',
               'independent-review-05','independent-review-05-custody'):
    paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
payload={str(p.relative_to(B)):base64.b64encode(p.read_bytes()).decode() for p in sorted(set(paths))}
stage=run('BASE='+repr(REMOTE)+'\nPAYLOAD='+repr(payload)+'\n'+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from research_development_supply import frozen
B=Path(BASE);out=[]
for name,data in PAYLOAD.items():
 p=B/name;raw=base64.b64decode(data);h=hashlib.sha256(raw).hexdigest();extra={}
 if not p.is_relative_to(B) or '..' in Path(name).parts or p.is_symlink():raise ValueError('custody_path')
 if p.exists() and p.read_bytes()!=raw:
  old=p.read_bytes();extra={'logical_path':str(p),'existing_original':{'path':str(p),'sha256':hashlib.sha256(old).hexdigest(),'bytes':len(old)},'custody_reason':'Exact Hub original and Mac received forms both preserved'}
  try:extra['json_semantically_equal']=json.loads(old)==json.loads(raw)
  except (ValueError,UnicodeDecodeError):extra['json_semantically_equal']=None
  p=B/'material-frozen/input-custody'/h/name
 frozen(p,raw);out.append({'path':str(p),'sha256':h,'bytes':len(raw),**extra})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''',180)
save('material-freeze-stage.json',stage)
expected={row['path']:row['sha256'] for row in old['deployed_runtime']}
pins=json.loads((B/'material-r7-main-pins.json').read_bytes())
expected.update({'/opt/quant-fabric/'+p:h for p,h in pins['files'].items()})
inventory=run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import datetime,hashlib,json,os
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
files=[]
for path,h in EXPECTED.items():
 row=ref(Path(path))
 if row['sha256']!=h:raise ValueError('runtime_changed:'+path)
 files.append(row)
root=ref(R/'00_root_seed/current_root_package.json')
if root['sha256']!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_changed')
native=[]
for folder in ('r7-native','material-r7-transaction'):
 native.extend(ref(p) for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
pre=[ref(p) for p in (B/'material-r7-deployment/preimage').iterdir() if p.is_file()]
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
fs=os.statvfs(R)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'native_artifacts':native,
 'preimages':pre,'root_pointer':root,'registry':ref(R/'09_configs/research_programs_v1.json'),
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','worker_generation','current_task')},
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize}}))
''',90)
save(target+'/runtime-inventory.json',inventory)
stage['files']+=stage_files([B/target/'runtime-inventory.json'])['files']
manifest={**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},
 'manifest_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01-MATERIAL-REOPEN',
 'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder':'OpenAI Codex',
 'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
 'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,'whole_mission_complete':False,
 'active_root_pointer_sha256':inventory['root_pointer']['sha256'],
 'predecessor':{**parent,'decision':'Review05 ACCEPTED_WITH_NOTES scope recommendation; unsigned/unconsumed at freeze'},
 'prior_valid_acceptance_reused':old['prior_valid_acceptance_reused'],
 'scope':['R5_R6_worker130_previously_independently_checked_deltas','source_verified_outcome_blind_development_material_projection',
          'same_policy_bounded_abstain_reopen','existing_owner_natural_handoff_and_replay','functional_recovery_and_admission_revocation'],
 'files':stage['files']+inventory['native_artifacts'],'deployed_runtime':inventory['files'],
 'preimages':old['preimages']+inventory['preimages'],
 'runtime_chain_reference':next(x for x in stage['files'] if x.get('logical_path',x['path'])==REMOTE+'/'+str(latest.relative_to(B))),
 'supersede_semantics':'Current four-file capability and explicitly selected material only. Preserve all prior failures, abstention, costs, requests, raw evidence and scoped verdicts. No policy reset, budget refund, automatic refill, economic promotion or source acquisition.',
 'independent_review_reuse':'Native04/05 own raw checks and outputs remain attributable; no Builder conversion of their recommendation into a signature.'}
save(target+'/delivery-manifest.json',manifest)
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((B/target/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=REMOTE+'/'+target+'/delivery-manifest.json'
save(target+'/identity.json',identity)
save('material-freeze-receipt.json',stage_files([B/target/'delivery-manifest.json',B/target/'identity.json']))
print(json.dumps(identity,indent=2))
