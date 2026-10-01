"""Main CAS-enable one original unused proposal after actual runtime acceptance."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
HERE=BASE/'rollout-r18'
TARGET_SHA='4175f75a0e732e5d4b72b467d271784d1f2feda508107ba52047709da9d3df3e'
POLICY_SHA='a2c919de3ed8390c94072455100b07141fc844a49240f5139cc2b2489f3d802a'
def require(ok,reason):
    if not ok:raise ValueError('activation:'+reason)
def raw(path):
    require(path.resolve()==path and path.is_file() and path.stat().st_size<=2097152,'bounded_physical_file')
    return path.read_bytes()
def sha(data):return hashlib.sha256(data).hexdigest()
def enc(value):return (json.dumps(value,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode()
def checked(reference):
    require(set(reference)=={'path','sha256'} and not Path(reference['path']).is_absolute()
        and '..' not in Path(reference['path']).parts,'ref')
    data=raw(ROOT/reference['path']);require(sha(data)==reference['sha256'],'ref_hash');return data
def freeze(path,value):
    data=enc(value);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():require(raw(path)==data,'immutable_receipt')
    else:
        with path.open('xb') as stream:stream.write(data)
def transform(registry,policy,migration,descriptor):
    result=json.loads(json.dumps(registry));pointer=result['development_supply']
    require(pointer.get('enabled') is True and {k:pointer[k] for k in ('path','sha256')}==policy,'same_policy')
    require(pointer.get('consumer_migration')==migration,'exact_accepted_migration')
    if pointer.get('material_reopen_admission_enabled') is True:
        require(pointer.get('material_reopen')==descriptor,'not_latest_file_wins');return result,False
    require(pointer.get('material_reopen_admission_enabled') is False and 'material_reopen' not in pointer,'explicit_hold')
    pointer['material_reopen']=json.loads(json.dumps(descriptor));pointer['material_reopen_admission_enabled']=True
    return result,True

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--acceptance',type=Path,required=True)
    parser.add_argument('--acceptance-sha256',required=True);args=parser.parse_args()
    require(socket.gethostname()=='cloud-hub-01','actual_Hub')
    require(sha(raw(args.acceptance))==args.acceptance_sha256,'receipt_hash')
    receipt=json.loads(raw(args.acceptance));signature=json.loads(checked(receipt['signature']))
    event=json.loads(checked(receipt['registry_readback']))
    target=HERE/'runtime-review/manifest.json';require(sha(raw(target))==TARGET_SHA,'frozen_runtime_target')
    require(signature['manifest_path']==str(target) and signature['manifest_sha256']==TARGET_SHA,'runtime_not_qualification')
    sys.path.insert(0,str(HERE));import deploy_accepted as D
    identity=D.module(D.IDENTITY_PATH,D.IDENTITY_PIN,'original_runtime_acceptance_identity')
    release=identity.release(ROOT,ROOT/identity.RELEASE,identity.RELEASE_SHA)
    registry_module=identity.authority_registry(ROOT,release);h,q=identity.original(ROOT)
    accepted=q._accepted(h,registry_module,ROOT,target,ROOT/receipt['signature']['path'],event['event_id'])
    require(accepted[0]==receipt['signature'] and json.loads(accepted[1])==event,'latest_HMAC_registry_event')
    manifest=json.loads(raw(target));scope=manifest['consumer_migration_scope']
    require(scope['policy']['sha256']==POLICY_SHA,'no_new_grant')
    policy=json.loads(checked(scope['policy']))
    require(datetime.now(timezone.utc)<datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')),'original_policy_window')
    deployment=json.loads(checked(manifest['deployment_receipt']));derived=deployment['derived']
    require(deployment['status']=='DEPLOYED_HEALTHY_PENDING_RUNTIME_ACCEPTANCE','actual_deployment')
    require(derived['material_reopen']['sha256']=='7737dcadd3eae90d573d51727a799a3c7824547fc3d31a12191c74469fc816e1','exact_v5')
    material=json.loads(checked(derived['material_reopen']))
    require(material['schema_version']=='research_supply_material_reopen_v5_expression_capability'
        and material['target_sequence']==2,'only_original_second_proposal')
    registry_path=ROOT/'09_configs/research_programs_v1.json';out=HERE/'activation'
    locks=(Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',
           ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock')
    with ExitStack() as stack:
        for lock in locks:
            stream=stack.enter_context(lock.open('a'));fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=raw(registry_path);registry=json.loads(before)
        after,changed=transform(registry,scope['policy'],derived['consumer_migration'],derived['material_reopen'])
        for name,pin in scope['replacement_source_pins'].items():require(sha(raw(ROOT/'10_scripts'/name))==pin,'active_source:'+name)
        for row in manifest['launcher_plan']['launchers']:
            require(sha(raw(Path(row['target'])))==row['after_sha256'],'active_owner_launcher')
        for rel,pin in manifest['history_unchanged'].items():require(sha(raw(ROOT/rel))==pin,'frozen_history')
        checked(manifest['launcher_plan']['receiver_config_unchanged'])
        for service in D.SERVICES:
            require(subprocess.run(['systemctl','is-active','--quiet',service]).returncode==0,'healthy_owner')
        if not changed:
            require((out/'receipt.json').exists(),'replay_requires_original_receipt')
            print(json.dumps(dict(status='ALREADY_ENABLED_NO_REDISPATCH',receipt=str(out/'receipt.json'))));return
        require(not (ROOT/Path(scope['policy']['path']).parent/'requests/002').exists(),'no_duplicate_second_proposal')
        require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'recovery_floor')
        probe=subprocess.run(D.runtime_command(derived),capture_output=True,text=True,timeout=70,
            env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts')))
        freeze(out/'held-probe.json',dict(exit_code=probe.returncode,stdout=probe.stdout,stderr=probe.stderr))
        probe.check_returncode();proof=json.loads(probe.stdout)
        require(proof['status']=='REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED'
            and proof['material_reopen_admission_enabled'] is False,'actual_held_behavior')
        require(raw(registry_path)==before,'last_CAS')
        out.mkdir(parents=True,exist_ok=True)
        preimage=out/'registry-before.json'
        if preimage.exists():require(raw(preimage)==before,'original_preimage')
        else:
            with preimage.open('xb') as stream:stream.write(before)
        payload=enc(after);D.retained_helpers().atomic(registry_path,payload,registry_path.stat().st_mode&0o777)
        require(raw(registry_path)==payload,'actual_enable_readback')
        freeze(out/'receipt.json',dict(schema_version='accepted_runtime_material_activation_v1',
            at=datetime.now(timezone.utc).isoformat(),actor='OpenAI Codex Main integration',
            independent_acceptance={'path':str(args.acceptance.relative_to(ROOT)),'sha256':args.acceptance_sha256},
            registry_before_sha256=sha(before),registry_after_sha256=sha(payload),
            policy=scope['policy'],material=derived['material_reopen'],enabled=True,
            manual_dispatch=False,model_call=False,new_allocation=False,old_consumption_preserved=True,
            next_consumer='existing checked observer cron and self-operating daemon'))
        print(json.dumps(dict(status='ENABLED_WAIT_EXISTING_NATURAL_CONSUMER',
            receipt=str(out/'receipt.json'),sha256=sha(raw(out/'receipt.json')))))

if __name__=='__main__':main()
