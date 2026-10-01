"""Freeze a scoped successor while preserving every earlier delivery/decision."""
import base64
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    target = 'grammar-frozen'
    assert not (B/target/'identity.json').exists()
    parent = json.loads((B/'successor-frozen/identity.json').read_bytes())
    old = json.loads((B/'successor-frozen/delivery-manifest.json').read_bytes())
    assert parent['manifest_sha256'] == sha((B/'successor-frozen/delivery-manifest.json').read_bytes())
    names = ['DELIVERY.r3.md', 'independent-review-entrypoint.md',
        'successor-frozen/identity.json', 'successor-frozen/delivery-manifest.json',
        'frozen/identity.json', 'actual130-proposal-rejection.json',
        'deploy_grammar_r6.py', 'hold_grammar_supply.py', 'supply-grammar-hold-receipt.json',
        'activate_grammar_repair4.py', 'main-grammar-r6-pins.json',
        'grammar-r6-fixture-custody.json', 'grammar-r6-transition-native-tests.json',
        'grammar-r6-transition-activation.json', 'grammar-r6-transition-preview.json',
        'grammar-r6-revision-01-install-observation-20260920T013554696281Z.json',
        'grammar-r6-revision-01-qualify-observation-20260920T013450070154Z.json',
        'grammar-r6-qualify-observation.json',
        'independent-review-01/acceptance-consumption-receipt.json',
        'independent-review-03/COLLECTED.json',
        'independent-review-03/native-boundary-readback.json']
    latest = sorted((B/'chain-evidence').glob('*.json'))[-1]
    paths = [B/name for name in names]+[latest]
    for folder in ('grammar-r6', 'grammar-r6-transition', 'grammar-r6-transition-observations', 'independent-review-03'):
        paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    paths = sorted(set(paths))
    assert all(p.is_file() for p in paths)
    payload = {str(p.relative_to(B)): base64.b64encode(p.read_bytes()).decode() for p in paths}
    staged = run('BASE='+repr(REMOTE)+'\nPAYLOAD='+repr(payload)+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
from research_development_supply import frozen
B=Path(BASE);out=[]
for name,value in PAYLOAD.items():
 p=B/name;assert p.is_relative_to(B) and '..' not in Path(name).parts and not p.is_symlink()
 raw=base64.b64decode(value);h=hashlib.sha256(raw).hexdigest();extra={}
 if p.exists() and p.read_bytes()!=raw:
  previous=p.read_bytes()
  extra={'logical_path':str(p),'existing_original':{'path':str(p),'sha256':hashlib.sha256(previous).hexdigest(),'bytes':len(previous)},'custody_reason':'Hub original and Mac received bytes both preserved'}
  try:extra['json_semantically_equal']=json.loads(previous)==json.loads(raw)
  except (ValueError,UnicodeDecodeError):extra['json_semantically_equal']=None
  p=B/'grammar-frozen/input-custody'/h/name
 frozen(p,raw);out.append({'path':str(p),'sha256':h,'bytes':len(raw),**extra})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''',180)
    save('grammar-freeze-stage.json',staged)
    expected = {row['path']:row['sha256'] for row in old['deployed_runtime']}
    expected['/opt/quant-fabric/10_scripts/research_development_supply_contract.py'] = '11130514fca4971fb3c7371354320557279f9786ff7aade657e3e5f1c8d48a1f'
    inventory = run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(expected)+r'''
import datetime,hashlib,json,os
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
files=[]
for path,h in EXPECTED.items():
 row=ref(Path(path));assert row['sha256']==h,('runtime_changed',path);files.append(row)
root=ref(R/'00_root_seed/current_root_package.json');assert root['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
policy=ref(R/'11_packages/research_supply/economic-loop-supply-c01-20260919-repair4/policy.json')
assert policy['sha256']=='ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e'
files.append(policy)
registry=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
assert registry['development_supply']['enabled'] is True and registry['development_supply']['path'].endswith('economic-loop-supply-c01-20260919-repair4/policy.json')
pre=[]
for folder in ('grammar-r6/deployment','grammar-r6/revision-01/deployment','supply-grammar-hold','grammar-r6-transition/main-transaction'):
 if (B/folder).exists():
  pre.extend(ref(p) for p in (B/folder).rglob('*') if p.is_file())
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert str(node['worker_version']).lstrip('Vv')=='1.1.23.130'
assert node['package_hash']=='559157b17f913abaa5201363151ebbb246a66696874ed6f08614851912eb41d4'
fs=os.statvfs(R)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'preimages':pre,
 'root_pointer':root,'registry':ref(R/'09_configs/research_programs_v1.json'),
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','worker_generation','current_task')},
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize},
 'scope':'Fresh identity, not economic or independent acceptance'}))
''',60)
    save(target+'/runtime-inventory.json',inventory)
    staged['files'] += stage_files([B/target/'runtime-inventory.json'])['files']
    manifest = {**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},
        'manifest_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1-CONTINUATION-01-GRAMMAR-CORRECTION',
        'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
        'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,'whole_mission_complete':False,
        'active_root_pointer_sha256':inventory['root_pointer']['sha256'],
        'predecessor':{**parent,'decision':'PARTIAL; no formal signed consumption'},
        'prior_valid_acceptance_reused':old['prior_valid_acceptance_reused'],
        'scope':['worker130_request_and_response_proof','hub_receiver_r5','same_allocation_repair3_and_repair4',
            'versioned_typed_dsl_guidance_r6_revision01','actual_natural_proposal_and_honest_abstention'],
        'files':staged['files'],'deployed_runtime':inventory['files'],'preimages':old['preimages']+inventory['preimages'],
        'runtime_chain_reference':next(x for x in staged['files'] if x.get('logical_path',x['path'])==REMOTE+'/'+str(latest.relative_to(B))),
        'supersede_semantics':'Only present implementation and supply reference superseded. All prior requests, failures, abstention, budgets, frozen targets and scoped verdicts remain auditable. No economic promotion or refunded allocation.'}
    save(target+'/delivery-manifest.json',manifest)
    identity = {'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((B/target/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
    identity['delivery_identity'] = sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
    identity['manifest_path'] = REMOTE+'/'+target+'/delivery-manifest.json'
    save(target+'/identity.json',identity)
    save('grammar-freeze-receipt.json',stage_files([B/target/'delivery-manifest.json',B/target/'identity.json']))
    print(json.dumps(identity,indent=2))


if __name__ == '__main__':
    main()
