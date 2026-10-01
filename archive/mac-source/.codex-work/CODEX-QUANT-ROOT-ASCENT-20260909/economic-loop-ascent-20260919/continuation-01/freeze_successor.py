"""Freeze the completion correction; reuse rather than rewrite accepted history."""
import base64
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    assert not (B/'successor-frozen/identity.json').exists()
    prior=json.loads((B/'frozen/identity.json').read_bytes())
    assert prior['manifest_sha256']=='f7e58547bec9902dca1484f1df839e38c490c681b44f0df1d42871892f3a6c87'
    old=json.loads((B/'frozen/delivery-manifest.json').read_bytes())
    names=['DELIVERY.r2.md','review.instructions.r2.md','review_runner_r2.py',
        'deploy_supply_r5.py','supply-r5-qualify.json','supply-r5-install.json',
        'deploy_worker130.py','worker130-dry-run.json','worker130-publish.json',
        'admit_preflight130.py','preflight130-admission.json','collect_preflight130.py',
        'preflight130-raw-inspection.json','main-trusted130.json',
        'activate_repaired_supply130.py','same-allocation-repair3-v130.json',
        'test_activate_repaired_supply130.py',
        'repair3-integration-optimized.json',
        'repair3-native-tests.json','repair3-idempotent-native-reconciliation.json',
        'completion-closure-r2/DELIVERY.json','repair2-settlement-and-registry.json',
        'frozen/identity.json','frozen/delivery-manifest.json',
        'independent-review-01/acceptance-consumption-receipt.json',
        'independent-review-01/governance-receipt.json']
    latest=sorted((B/'chain-evidence').glob('*.json'))[-1]
    paths=[B/p for p in names]+[latest]
    for folder in ('receiver-r5','repair3-preparation','repair3-adapter-receipts'):
        paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ('completion-closure-r2/DELIVERY.json','worker-publication/targets/v130/delivery-staged-v130.json'):
        delivery=json.loads((B/name).read_bytes())
        paths.append(B/name)
        for key in ('candidate','candidate_receipt','publisher','publisher_delivery','stage_delivery',
                    'baseline_readonly','manifest','qualification','handoff','production_artifact_qualification'):
            row=delivery.get(key)
            if isinstance(row,dict) and 'path' in row:
                path=B/row['path'];assert sha(path.read_bytes())==row['sha256'];paths.append(path)
        for key in ('evidence','support','stage'):
            for row in delivery.get(key,[]):
                path=B/row['path'];assert sha(path.read_bytes())==row['sha256'];paths.append(path)
        if 'manifest' in delivery:
            for row in json.loads((B/delivery['manifest']['path']).read_bytes())['files']:
                path=B/row['path'];assert sha(path.read_bytes())==row['sha256'];paths.append(path)
    paths=sorted(set(paths));assert all(p.is_file() for p in paths)
    payload={str(p.relative_to(B)):base64.b64encode(p.read_bytes()).decode() for p in paths}
    staged=run('BASE='+repr(REMOTE)+'\nPAYLOAD='+repr(payload)+r'''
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
  p=B/'successor-frozen/input-custody'/h/name
 frozen(p,raw);out.append({'path':str(p),'sha256':h,'bytes':len(raw),**extra})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''',180)
    save('successor-freeze-stage.json',staged)
    expected={x['path']:x['sha256'] for x in old['deployed_runtime']}
    r5=json.loads((B/'supply-r5-install.json').read_bytes())
    expected[r5['target']]=r5['candidate_sha256']
    formal=json.loads((B/'worker-publication/targets/v130/delivery-staged-v130.json').read_bytes())['preparation']
    inventory=run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(expected)+'\nFORMAL='+repr(formal)+r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
def ref(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
files=[]
for path,h in EXPECTED.items():
 item=ref(Path(path));assert item['sha256']==h,('runtime_changed',path);files.append(item)
root=ref(R/'00_root_seed/current_root_package.json');assert root['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
manifest=ref(R/'11_packages/local-worker-client_windows_v1_manifest.json');assert manifest['sha256']==FORMAL['target']['manifest']
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert str(node['worker_version']).lstrip('Vv')=='1.1.23.130'
assert node['package_hash']==FORMAL['target']['archive'] and node['runtime_source_hash']==FORMAL['target']['source'] and node['manifest_identity_hash']==FORMAL['manifest_identity_sha256']
pre=[]
for folder in ('receiver-r5/deployment','same-allocation-repair3-v130','worker-publication/targets/v130/transaction-129-to-130'):
 for p in (B/folder).rglob('*'):
  if p.is_file() and ('preimage' in str(p) or p.suffix=='.json'):pre.append(ref(p))
fs=os.statvfs(R)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'preimages':pre,
 'root_pointer':root,'formal_worker_manifest':manifest,'worker':{k:node.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','worker_generation','current_task')},
 'capacity':{'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail},
 'scope':'identity observation, not completion or economic acceptance'}))
''',60)
    save('successor-frozen/runtime-inventory.json',inventory)
    staged['files']+=stage_files([B/'successor-frozen/runtime-inventory.json'])['files']
    manifest={'manifest_id':old['manifest_id']+'-COMPLETION-CORRECTION',
        'task_id':old['task_id'],'batch_id':old['batch_id'],'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
        'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,'whole_mission_complete':False,
        'active_root_sha256':old['active_root_sha256'],'active_root_pointer_sha256':inventory['root_pointer']['sha256'],
        'criteria_authority':old['criteria_authority'],'prior_valid_acceptance_reused':{**prior,'decision':'ACCEPTED_WITH_NOTES','history_unchanged':True},
        'scope':['worker130_request_scoped_non_thinking_json','official_usage_provenance_range_accounting',
            'hub_receiver_r5','same_allocation_repair3_transaction','actual_natural_supply_and_research_observation'],
        'files':staged['files'],'deployed_runtime':inventory['files'],'preimages':inventory['preimages'],
        'runtime_chain_reference':next(x for x in staged['files'] if x.get('logical_path',x['path'])==REMOTE+'/'+str(latest.relative_to(B))),
        'limits':old['limits'],
        'supersede_semantics':'Correction supersedes only current completion implementation. Original failed runs, consumed reservations, frozen deliveries, scoped acceptance and economic history remain immutable. No budget refill or Root/economic promotion.'}
    save('successor-frozen/delivery-manifest.json',manifest)
    identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((B/'successor-frozen/delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
    identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
    identity['manifest_path']=REMOTE+'/successor-frozen/delivery-manifest.json'
    save('successor-frozen/identity.json',identity)
    save('successor-freeze-receipt.json',stage_files([B/'successor-frozen/delivery-manifest.json',B/'successor-frozen/identity.json']))
    print(json.dumps(identity,indent=2))


if __name__=='__main__':
    main()
