"""Enable the qualified order-only correction; original observer owns dispatch."""
import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
from deploy_accepted import helpers,accepted,command

ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent

def transform(registry,scope,migration):
    result=json.loads(json.dumps(registry));pointer=result['development_supply']
    if pointer.get('consumer_migration')!=migration:raise ValueError('exact_qualified_migration')
    if {k:pointer[k]for k in('path','sha256')}!=scope['policy']or pointer.get('enabled')is not True:
        raise ValueError('same_enabled_policy')
    if 'proposal_layout_resume'in pointer:
        if pointer['proposal_layout_resume']!=scope['proposal_layout_resume']:raise ValueError('conflicting_resume')
        return result,False
    pointer['proposal_layout_resume']=scope['proposal_layout_resume']
    return result,True

def main():
    p=argparse.ArgumentParser();p.add_argument('--acceptance',type=Path,required=True)
    p.add_argument('--acceptance-sha256',required=True);a=p.parse_args()
    U=helpers();accepted(U,a.acceptance,a.acceptance_sha256,HERE/'runtime-review/manifest.json')
    manifest=json.loads(U.raw(HERE/'runtime-review/manifest.json'));scope=manifest['consumer_migration_scope']
    policy=json.loads(U.checked(scope['policy']))
    U.require(datetime.now(timezone.utc)<datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')),
        'original_policy_window')
    migration=U.ref(HERE/'accepted/consumer_migration.json')
    target=ROOT/'09_configs/research_programs_v1.json';out=HERE/'activation';R=U.retained_helpers()
    with ExitStack()as locks:
        for path in(Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',
            ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            stream=locks.enter_context(path.open('a'));fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=U.raw(target);registry=json.loads(before);after,changed=transform(registry,scope,migration)
        for rel,pin in manifest['history_unchanged'].items():U.require(U.sha(U.raw(ROOT/rel))==pin,'old_history')
        for name,pin in scope['replacement_source_pins'].items():
            U.require(U.sha(U.raw(ROOT/'10_scripts'/name))==pin,'actual_source:'+name)
        for row in manifest['launcher_plan']['launchers']:
            U.require(U.sha(U.raw(Path(row['target'])))==row['after_sha256'],'actual_launcher')
        U.checked(manifest['launcher_plan']['receiver_config_unchanged'])
        if not changed:
            U.require((out/'receipt.json').exists(),'replay_original_receipt');print(U.raw(out/'receipt.json').decode());return
        U.require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'capacity_floor')
        for service in U.SERVICES:
            U.require(subprocess.run(['systemctl','is-active','--quiet',service]).returncode==0,'healthy_owner')
        result=subprocess.run(command(U),capture_output=True,text=True,timeout=70,
            env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts')))
        result.check_returncode();proof=json.loads(result.stdout)
        U.require(proof['status']=='R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS','fresh_held_probe')
        out.mkdir(parents=True,exist_ok=True)
        for filename,data in (('registry-before.json',before),('held-probe.json',U.encoded(proof))):
            dest=out/filename
            if dest.exists():U.require(U.raw(dest)==data,'immutable_activation_preimage')
            else:
                with dest.open('xb')as stream:stream.write(data)
        U.require(U.raw(target)==before,'final_CAS')
        payload=U.encoded(after);R.atomic(target,payload,target.stat().st_mode&0o777)
        U.require(U.raw(target)==payload,'actual_readback')
        receipt={'schema_version':'qualified_layout_resume_activation_v1','at':datetime.now(timezone.utc).isoformat(),
            'independent_runtime_acceptance':U.ref(a.acceptance),'policy':scope['policy'],
            'plan':scope['proposal_layout_resume'],'registry_before_sha256':U.sha(before),
            'registry_after_sha256':U.sha(payload),'manual_dispatch':False,'new_model_calls':0,
            'new_allocation':False,'refund':False,'old_requests_decisions_and_debits_preserved':True,
            'next_consumer':'Existing checked observer cron and self-operating daemon'}
        destination=out/'receipt.json'
        with destination.open('xb')as stream:stream.write(U.encoded(receipt))
        print(json.dumps({'activation':U.ref(destination),'enabled':True,'economic_result':None}))

if __name__=='__main__':main()
