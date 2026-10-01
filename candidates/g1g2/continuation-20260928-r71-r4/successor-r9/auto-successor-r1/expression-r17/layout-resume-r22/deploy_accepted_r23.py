"""Main-only qualified delta switch, with held correction and code-only recovery."""
import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
import importlib.util

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
OLD=BASE/'rollout-r18/deploy_accepted.py'
OLD_PIN=''

def helpers():
    # This immutable accepted utility is explicitly included in this manifest.
    manifest=json.loads((HERE/'review/manifest.json').read_bytes())
    rows=[r for r in manifest['files']if ROOT/r['path']==OLD]
    if len(rows)!=1:raise ValueError('signed_original_recovery_utility')
    import hashlib
    if hashlib.sha256(OLD.read_bytes()).hexdigest()!=rows[0]['sha256']:raise ValueError('recovery_utility_changed')
    spec=importlib.util.spec_from_file_location('accepted_r18_deployment_utilities',OLD)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value

def accepted(U,path,pin,manifest_path):
    U.require(U.sha(U.raw(path))==pin,'acceptance_receipt_identity')
    actor=json.loads(U.raw(path));I=U.module(U.IDENTITY_PATH,U.IDENTITY_PIN,'original_authority')
    release=I.release(ROOT,ROOT/I.RELEASE,I.RELEASE_SHA);os.environ['QF_ROOT']=str(ROOT)
    registry=I.authority_registry(ROOT,release);h,q=I.original(ROOT)
    event=h.decode(h.checked_ref(ROOT,actor['registry_readback']))
    sig=h.decode(h.checked_ref(ROOT,actor['signature']))
    U.require(Path(sig['manifest_path'])==manifest_path,'exact_frozen_acceptance_target')
    actual=q._accepted(h,registry,ROOT,manifest_path,ROOT/actor['signature']['path'],event['event_id'])
    U.require(actual[0]==actor['signature'] and h.decode(actual[1])==event,'actual_signature_and_registry')
    return actor

def quiescent(U,R):
    text=R.command('systemctl','list-units','qf-native-*','qf-settlement-*',
        '--state=active,activating,deactivating','--no-legend','--plain','--no-pager')
    U.require(not text.strip(),'native_or_governance_inflight')

def command(U):
    return [str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',
        str(ROOT/'10_scripts/research_consumer_bootstrap.py'),'--root',str(ROOT),
        '--scope',str(HERE/'review/consumer_migration_scope.json'),
        '--scope-sha256',U.sha(U.raw(HERE/'review/consumer_migration_scope.json')),
        '--owner-scope',str(HERE/'review/consumer_owner_scope.json'),
        '--owner-scope-sha256',U.sha(U.raw(HERE/'review/consumer_owner_scope.json')),
        '--entry',str(HERE/'runtime_probe.py'),'--']

def transition(U,path,pin):
    manifest=json.loads(U.raw(HERE/'review/manifest.json'));actor=accepted(U,path,pin,HERE/'review/manifest.json')
    U.verify_manifest_files(manifest)
    scope=manifest['consumer_migration_scope'];before=json.loads(U.raw(HERE/'review/production-before.json'))
    for relative,hash_ in manifest['history_unchanged'].items():
        U.require(U.sha(U.raw(ROOT/relative))==hash_,'original_history:'+relative)
    registry_raw=U.raw(ROOT/'09_configs/research_programs_v1.json')
    U.require(U.sha(registry_raw)==before['registry_sha256'],'registry_exact_CAS')
    registry=json.loads(registry_raw);pointer=registry['development_supply']
    U.require(pointer['consumer_migration']==scope['historical_expression_migration']
        and 'proposal_layout_resume'not in pointer,'accepted_predecessor_and_held_optin')
    old_scope=json.loads(U.checked(pointer['consumer_migration']))['scope']
    U.require(scope['policy']==old_scope['policy'] and scope['effects']==old_scope['effects']
        and scope['original_source_pins']==old_scope['original_source_pins'],'unchanged_original_authority')
    changed={}
    for name,pin_ in before['source_pins'].items():
        target=ROOT/'10_scripts'/name
        U.require((U.sha(U.raw(target))if target.exists()else None)==pin_,'source_CAS:'+name)
        if pin_!=scope['replacement_source_pins'][name]:
            changed[target]=U.raw(HERE/'candidate/10_scripts'/name)
            U.require(U.sha(changed[target])==scope['replacement_source_pins'][name],'qualified_candidate:'+name)
    plan=manifest['launcher_plan']
    U.checked(plan['receiver_config_unchanged'])
    for target,pin_ in plan['unchanged_production_owner_pins'].items():
        U.require(U.sha(U.raw(Path(target)))==pin_,'unchanged_owner')
    for row in plan['launchers']:
        target=Path(row['target']);body=U.raw(target)
        U.require(U.sha(body)==row['before_sha256'] and body.count(plan['old_prefix'].encode())==1,'launcher_CAS')
        data=U.checked({'path':row['staged_path'],'sha256':row['after_sha256']})
        U.require(body.replace(plan['old_prefix'].encode(),plan['new_prefix'].encode(),1)==data,'launcher_only_prefix')
        changed[target]=data
    migration={'schema_version':scope['schema_version'],'scope':scope,'acceptance':U.ref(path)}
    destination=HERE/'accepted/consumer_migration.json';data=U.encoded(migration)
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():U.require(U.raw(destination)==data,'immutable_migration')
    else:
        with destination.open('xb')as stream:stream.write(data)
    pointer['consumer_migration']=U.ref(destination)
    U.require('proposal_layout_resume'not in pointer,'no_early_correction')
    return manifest,changed,registry_raw,U.encoded(registry),actor

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--acceptance',type=Path,required=True)
    parser.add_argument('--acceptance-sha256',required=True);parser.add_argument('--check-only',action='store_true')
    a=parser.parse_args();U=helpers();R=U.retained_helpers();R.OUT=HERE/'review'
    manifest,changed,before,after,actor=transition(U,a.acceptance,a.acceptance_sha256)
    U.require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'recovery_capacity_floor')
    quiescent(U,R)
    if a.check_only:print(json.dumps({'qualification_verified':True,'changed_files':len(changed),'deployed':False}));return
    old={};started=False;registry=ROOT/'09_configs/research_programs_v1.json'
    with ExitStack()as locks:
        for path in (Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',
            ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            stream=locks.enter_context(path.open('a'));fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            quiescent(U,R);R.stop_owners()
            current,c,b,d,ignored=transition(U,a.acceptance,a.acceptance_sha256)
            U.require((current,c,b,d)==(manifest,changed,before,after),'fenced_transition_CAS')
            old={p:((U.raw(p),p.stat().st_mode&0o777)if p.exists()else None)for p in changed}
            started=True
            for path,body in changed.items():R.atomic(path,body,old[path][1]if old[path]else 0o644)
            U.require(U.raw(registry)==before,'registry_CAS');R.atomic(registry,after)
            result=subprocess.run(command(U),capture_output=True,text=True,timeout=70,
                env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts')))
            probe=HERE/'review'/('actual-runtime-'+str(time.time_ns())+'.json')
            R.atomic(probe,U.encoded({'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr}))
            result.check_returncode();proof=json.loads(result.stdout)
            U.require(proof['status']=='R21_ACTUAL_HELD_CONSUMER_PREFLIGHT_PASS'
                and proof['layout_resume_enabled']is False and proof['economic_executions']==0,'live_probe')
            R.command('systemctl','daemon-reload');health=R.start_owners_serialized(R.owner_readiness_budget())
            U.require(U.raw(registry)==after,'held_registry_after_restart')
            receipt={'status':'DEPLOYED_HELD_PENDING_INDEPENDENT_RUNTIME_ACCEPTANCE','at':datetime.now(timezone.utc).isoformat(),
                'manifest':U.ref(HERE/'review/manifest.json'),'qualification':U.ref(a.acceptance),
                'health':health,'owners':U.owner_observation(R),'probe':U.ref(probe),
                'database_restored':False,'new_model_calls':0,'economic_executions':0,'layout_resume_enabled':False}
            target=HERE/'review/deployment.json';R.atomic(target,U.encoded(receipt))
            review=dict(manifest);review.update(manifest_id=manifest['manifest_id']+'-runtime',
                qualification_manifest=U.ref(HERE/'review/manifest.json'),qualification_acceptance=U.ref(a.acceptance),
                deployment_receipt=U.ref(target),actual_runtime_probe=U.ref(probe),candidate_deployed=True)
            review['files']=[*manifest['files'],*[dict(**U.ref(p),bytes=len(U.raw(p)))for p in
                (target,probe,Path(__file__).resolve(),HERE/'recovery-r23-test.json')]]
            review['deployment_helper_revision']=U.ref(Path(__file__).resolve())
            review['recovery_helper_fixture']=U.ref(HERE/'recovery-r23-test.json')
            U.require(len(review['files'])<=128,'bounded_runtime_manifest')
            destination=HERE/'runtime-review/manifest.json';destination.parent.mkdir(parents=True,exist_ok=True)
            U.require(not destination.exists(),'runtime_target_unique');R.atomic(destination,U.encoded(review))
            print(json.dumps({'deployment':U.ref(target),'runtime_manifest':U.ref(destination)}))
        except Exception as exc:
            original_restore=R.restore_files
            def restore(owned,path,b,d):
                U.require(U.raw(path)in(b,d),'rollback_registry_CAS')
                for p,item in owned.items():
                    U.require((not p.exists() and item is None) or
                        (p.exists() and U.raw(p)in(([changed[p],item[0]])if item else [changed[p]])),
                        'rollback_owned_file_CAS:'+str(p))
                return original_restore(owned,path,b,d)
            R.restore_files=restore
            R.recover_after_failure(old,registry,before,after,started,exc)
            raise

if __name__=='__main__':main()
