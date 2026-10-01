"""Freeze a successor; preserve every earlier delivery and independent decision."""
import base64
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

target='feasibility-frozen';sha=lambda raw:hashlib.sha256(raw).hexdigest()
if (B/target/'identity.json').exists():raise ValueError('already_frozen')
parent=json.loads((B/'material-frozen/identity.json').read_bytes())
old=json.loads((B/'material-frozen/delivery-manifest.json').read_bytes())
paths=[B/name for name in ('DELIVERY.r5.md','independent-review-entrypoint.md','material-frozen/identity.json',
 'material-frozen/delivery-manifest.json','r7-acceptance-consumed-readback.json','proposal-feasibility-hold-receipt.json',
 'qualify_feasibility_r8.py','qualify_recovery_r8.py','deploy_feasibility_r8.py','proposal-feasibility-r8-install.json',
 'proposal-feasibility-r8-pins.json','r8-native-qualification.json','r8-native-qualification-revision01.json',
 'r8-native-qualification-revision02.json','r8-native-qualification-final.json','r8-native-recovery-qualification.json',
 'material-chain/20260920T024732535273Z.json')]
for folder in ('proposal-feasibility-r8','proposal-feasibility-r8-review','independent-review-06'):
    paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
for folder in ('candidate','preimage','dependencies','fixtures'):
    paths.extend(p for p in (B/'proposal-feasibility-r8-final'/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
paths.extend(B/'proposal-feasibility-r8-final'/name for name in ('qualify.py','test_feasibility.py'))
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
  existing=p.read_bytes();extra={'logical_path':str(p),'existing_original':{'path':str(p),'sha256':hashlib.sha256(existing).hexdigest(),'bytes':len(existing)},'custody_reason':'Preserve original native/staged bytes and exact later received/revised form separately'}
  try:extra['json_semantically_equal']=json.loads(existing)==json.loads(raw)
  except (ValueError,UnicodeDecodeError):extra['json_semantically_equal']=None
  p=B/'feasibility-frozen/input-custody'/h/name
 frozen(p,raw);out.append({'path':str(p),'sha256':h,'bytes':len(raw),**extra})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''',180)
save('feasibility-freeze-stage.json',stage)
expected={r['path']:r['sha256'] for r in old['deployed_runtime']}
expected.update({'/opt/quant-fabric/'+p:h for p,h in json.loads((B/'proposal-feasibility-r8-pins.json').read_bytes())['files'].items()})
inventory=run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import datetime,hashlib,json,os
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
files=[]
for name,h in EXPECTED.items():
 row=ref(Path(name))
 if row['sha256']!=h:raise ValueError('runtime_drift:'+name)
 files.append(row)
native=[]
for folder in ('r8-native-final','r8-recovery-native','proposal-feasibility-r8-deployment','proposal-feasibility-hold'):
 native.extend(ref(p) for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
root=ref(R/'00_root_seed/current_root_package.json')
if root['sha256']!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
fs=os.statvfs(R)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'native_artifacts':native,
 'root_pointer':root,'registry':ref(R/'09_configs/research_programs_v1.json'),
 'preimages':[ref(p) for p in (B/'proposal-feasibility-r8-deployment/preimage').iterdir() if p.is_file()],
 'supply_state':json.loads((R/'14_ledgers/research_development_supply_state.json').read_bytes()),
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize}}))
''',90)
save(target+'/runtime-inventory.json',inventory)
stage['files']+=stage_files([B/target/'runtime-inventory.json'])['files']
manifest={**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},
 'manifest_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01-FEASIBILITY',
 'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder':'OpenAI Codex',
 'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
 'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,'whole_mission_complete':False,
 'active_root_pointer_sha256':inventory['root_pointer']['sha256'],
 'predecessor':{**parent,'decision':'R7 ACCEPTED_WITH_NOTES, signed and consumed; exact reference in r7-acceptance-consumed-readback.json'},
 'prior_valid_acceptance_reused':old['prior_valid_acceptance_reused'],
 'scope':['data_free_provably_impossible_entry_diagnostic','complete_rejection_proof_and_authenticated_source_binding',
          'pre_CAS_intent_vs_verified_publication_recovery','existing_natural_consumer_and_bounded_budget_preservation',
          'isolated_functional_preimage_restore'],
 'files':stage['files']+inventory['native_artifacts'],'deployed_runtime':inventory['files'],
 'preimages':inventory['preimages'],'supersede_semantics':'Three-file current implementation only; all historical results, proposals, costs, failures, acceptances and raw evidence remain immutable.',
 'excluded':['new_economic_result','sustainable_economic_throughput','real_orders','live_authorization','whole_mission_acceptance']}
save(target+'/delivery-manifest.json',manifest)
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((B/target/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=REMOTE+'/'+target+'/delivery-manifest.json'
save(target+'/identity.json',identity)
save('feasibility-freeze-receipt.json',stage_files([B/target/'delivery-manifest.json',B/target/'identity.json']))
print(json.dumps(identity,indent=2))
