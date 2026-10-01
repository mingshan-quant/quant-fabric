"""R31 deployment pattern, restricted to one qualified F delta; Main invokes only."""
import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time
import sys
from contracts import SOURCE, SOURCE_SHA, PRIOR_SHA, MAX_REFS, scope_delta, descriptor_delta, owner_delta, bounded_refs
from prepare import helpers, EXPECTED
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
P=None
def transition(U,path,pin):
    m=json.loads(U.raw(HERE/'review/manifest.json'));P.accepted(U,path,pin,HERE/'review/manifest.json');U.verify_manifest_files(m);bounded_refs(m['files'])
    U.require(m['registry_role']=='CURRENT_FROZEN_DELIVERY' and m['changed_source_count']==1,'signed_source_only_role')
    U.require(m['prior_manifest']=={'path':str((BASE/'reviewed-terminal-r31/review/manifest.json').relative_to(ROOT)),
        'sha256':PRIOR_SHA},'exact_R31_predecessor')
    prior=json.loads(U.checked(m['prior_manifest']))
    prior_actor=ROOT/m['prior_acceptance']['path']
    P.accepted(U,prior_actor,m['prior_acceptance']['sha256'],ROOT/m['prior_manifest']['path'])
    scope=m['consumer_migration_scope'];before=U.raw(HERE/'review/registry-before.json')
    target=ROOT/'09_configs/research_programs_v1.json';U.require(U.raw(target)==before,'current_registry_exact_CAS')
    registry=json.loads(before);pointer=registry['development_supply']
    U.require(pointer['consumer_migration']==m['prior_migration'] and pointer['proposal_layout_resume']==scope['proposal_layout_resume'],'accepted_predecessor_and_same_original_optin')
    oldscope=json.loads(U.checked(pointer['consumer_migration']))['scope']
    U.require(pointer['consumer_migration']==U.ref(BASE/'reviewed-terminal-r31/accepted/consumer_migration.json')
        and oldscope==prior['consumer_migration_scope']
        and json.loads(U.checked(pointer['consumer_migration']))['acceptance']==m['prior_acceptance'],'authenticated_old_scope')
    scope_delta(oldscope,scope,m['original_source_pins'])
    U.require(m['history_unchanged']==prior['history_unchanged'],'same_original_history')
    U.require(m['candidate_source']=={'path':str((HERE/SOURCE).relative_to(ROOT)),'sha256':SOURCE_SHA},'exact_candidate_path_hash')
    for key,ref in scope['replacement_descriptors'].items():
        U.require(ROOT/ref['path']==HERE/'review'/(key+'.json'),'candidate_descriptor_path')
        U.require(json.loads(U.checked(ref))==descriptor_delta(json.loads(U.checked(oldscope['replacement_descriptors'][key])),
            m['original_source_pins'],scope['replacement_source_pins']),'descriptor_F_only')
    U.require(m['consumer_owner_scope']==owner_delta(prior['consumer_owner_scope'],
        str(BASE/'reviewed-terminal-r31/live_probe.py'),str(HERE/'live_probe.py'),U.sha(U.raw(HERE/'live_probe.py'))),'unchanged_owner_code')
    for name,value in (('consumer_migration_scope.json',scope),('consumer_owner_scope.json',m['consumer_owner_scope'])):
        U.require(json.loads(U.raw(HERE/'review'/name))==value,'signed_scope_file')
    changed={}
    for name,pin_ in m['original_source_pins'].items():
        p=ROOT/'10_scripts'/name;U.require(U.sha(U.raw(p))==pin_,'source_CAS:'+name)
        if pin_!=scope['replacement_source_pins'][name]:
            data=U.raw(HERE/name);U.require(U.sha(data)==scope['replacement_source_pins'][name],'candidate_pin');changed[p]=data
    U.require(set(changed)=={ROOT/'10_scripts'/SOURCE},'one_source_CAS')
    for rel,pin_ in m['history_unchanged'].items():U.require(U.sha(U.raw(ROOT/rel))==pin_,'original_history')
    plan=m['launcher_plan'];U.checked(plan['receiver_config_unchanged'])
    oldplan=prior['launcher_plan'];newprefix=oldplan['new_prefix']
    for name in ('consumer_migration_scope.json','consumer_owner_scope.json'):
        old=BASE/'reviewed-terminal-r31/review'/name;new=HERE/'review'/name
        newprefix=newprefix.replace(str(old),str(new)).replace(U.sha(U.raw(old)),U.sha(U.raw(new)))
    U.require(set(plan)==set(oldplan) and all(plan[k]==oldplan[k] for k in oldplan if k not in ('old_prefix','new_prefix','launchers'))
        and plan['old_prefix']==oldplan['new_prefix'] and plan['new_prefix']==newprefix,'launcher_scope_refs_only')
    U.require(len(plan['launchers'])==4 and [r['target'] for r in plan['launchers']]==[r['target'] for r in oldplan['launchers']],
        'same_four_launchers')
    for p,pin_ in plan['unchanged_production_owner_pins'].items():U.require(U.sha(U.raw(Path(p)))==pin_,'owner_identity')
    for row,oldrow in zip(plan['launchers'],oldplan['launchers']):
        U.require(row['before_sha256']==oldrow['after_sha256']
            and ROOT/row['staged_path']==HERE/'launchers'/Path(row['target']).name,'exact_launcher_preimage_and_candidate')
        p=Path(row['target']);data=U.raw(p)
        U.require(U.sha(data)==row['before_sha256'] and data.count(plan['old_prefix'].encode())==1,'launcher_CAS')
        replacement=U.checked({'path':row['staged_path'],'sha256':row['after_sha256']})
        U.require(data.replace(plan['old_prefix'].encode(),plan['new_prefix'].encode(),1)==replacement,'launcher_prefix_only')
        changed[p]=replacement
    migration={'schema_version':scope['schema_version'],'scope':scope,'acceptance':U.ref(path)}
    destination=HERE/'accepted/consumer_migration.json';data=U.encoded(migration);destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():U.require(U.raw(destination)==data,'immutable_new_migration')
    else:
        with destination.open('xb')as f:f.write(data)
    pointer['consumer_migration']=U.ref(destination)
    return m,changed,before,U.encoded(registry)
def commit_runtime_receipt(U,R,m,receipt,acceptance,probe,target,destination):
    U.require(not target.exists() and not destination.exists(),'commit_outputs_unique')
    body=U.encoded(receipt)
    deployment_ref={'path':str(target.relative_to(ROOT)),'sha256':U.sha(body)}
    helper=Path(__file__).resolve()
    U.require(receipt['status']=='DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED'
        and receipt['historical_observation_only'] is True
        and receipt['requires_current_pointer_and_pins'] is True,'historical_receipt_not_current_authority')
    U.require(receipt['changed_source_count']==m['changed_source_count']==1 and
        {n for n,pin in m['original_source_pins'].items() if pin!=m['consumer_migration_scope']['replacement_source_pins'][n]}=={SOURCE},
        'truthful_one_source_receipt')
    runtime=dict(m,manifest_id=m['manifest_id']+'-runtime',qualification=U.ref(acceptance),
        deployment=deployment_ref,actual_probe=U.ref(probe),
        historical_runtime_probe_passed=True,current_deployment_state='REQUIRES_LIVE_AUTHORITY_CHECK',
        requires_final_deployment_receipt_identity=True,
        deployment_helper_revision=U.ref(helper))
    runtime.pop('candidate_deployed',None)
    files = {}
    for row in [*m['files'], dict(**deployment_ref, bytes=len(body)),
                *[dict(**U.ref(p), bytes=len(U.raw(p))) for p in (probe, helper)]]:
        if row['path'] in files:
            U.require(files[row['path']] == row, 'runtime_reference_conflict')
        else:
            files[row['path']] = row
    runtime['files'] = bounded_refs(list(files.values()))
    runtime_body=U.encoded(runtime)
    result={'deployment':deployment_ref,'runtime_manifest':{
        'path':str(destination.relative_to(ROOT)),'sha256':U.sha(runtime_body)}}
    destination.parent.mkdir(parents=True,exist_ok=True)
    R.atomic(destination,runtime_body)
    # Immutable historical observation; never the authority for current state.
    R.atomic(target,body)
    return result

def main():
    global P
    if sys.platform!='linux' or HERE!=EXPECTED:raise ValueError('actual_root_only_no_Mac_execution')
    p=argparse.ArgumentParser();p.add_argument('--acceptance',type=Path,required=True);p.add_argument('--acceptance-sha256',required=True);a=p.parse_args()
    P,U=helpers();R=U.retained_helpers();R.OUT=HERE/'review'
    m,changed,before,after=transition(U,a.acceptance,a.acceptance_sha256)
    destination=HERE/'runtime-review/manifest.json';target=HERE/'review/deployment.json'
    U.require(not destination.exists() and not target.exists(),'output_unique_before_transition')
    U.require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'capacity_floor')
    policy=json.loads(U.checked(m['consumer_migration_scope']['policy']))
    U.require(datetime.now(timezone.utc)<datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')),'policy_deadline')
    P.quiescent(U,R);old={};started=False;registry=ROOT/'09_configs/research_programs_v1.json'
    with ExitStack()as locks:
        for p in(Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            f=locks.enter_context(p.open('a'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            P.quiescent(U,R)
            U.require(not destination.exists() and not target.exists(),'fenced_output_unique')
            R.stop_owners()
            U.require(transition(U,a.acceptance,a.acceptance_sha256)==(m,changed,before,after),'fenced_CAS')
            old={p:(U.raw(p),p.stat().st_mode&0o777)for p in changed};started=True
            for p,data in changed.items():R.atomic(p,data,old[p][1])
            U.require(U.raw(registry)==before,'registry_last_CAS');R.atomic(registry,after)
            scope=HERE/'review/consumer_migration_scope.json';owners=HERE/'review/consumer_owner_scope.json'
            cmd=[str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',str(ROOT/'10_scripts/research_consumer_bootstrap.py'),'--root',str(ROOT),'--scope',str(scope),'--scope-sha256',U.sha(U.raw(scope)),'--owner-scope',str(owners),'--owner-scope-sha256',U.sha(U.raw(owners)),'--entry',str(HERE/'live_probe.py'),'--']
            result=subprocess.run(cmd,capture_output=True,text=True,timeout=90,env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts')))
            out=HERE/'review'/('actual-runtime-'+str(time.time_ns())+'.json')
            R.atomic(out,U.encoded({'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr}))
            result.check_returncode();proof=json.loads(result.stdout)
            U.require(proof['status']=='R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS'
                and proof['dispatch'] is False and proof.get('predecessor_custody_verified') is True,'actual_full_materializer_and_F_custody')
            R.command('systemctl','daemon-reload');health=R.start_owners_serialized(R.owner_readiness_budget())
            U.require(U.raw(registry)==after,'post_restart_registry')
            receipt={'status':'DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED','at':datetime.now(timezone.utc).isoformat(),
                'historical_observation_only':True,'requires_current_pointer_and_pins':True,
                'current_authority':'research_programs_v1.development_supply.consumer_migration_and_24_live_source_pins',
                'manifest':U.ref(HERE/'review/manifest.json'),'qualification':U.ref(a.acceptance),'health':health,
                'owners':U.owner_observation(R),'probe':U.ref(out),'changed_source_count':len([p for p in changed if p.parent==ROOT/'10_scripts']),'launcher_count':4,
                'layout_optin_preserved':True,'database_restored':False,'model_calls':0,'manual_dispatch':False}
            result=commit_runtime_receipt(U,R,m,receipt,a.acceptance,out,target,destination)
        except BaseException as exc:
            original=R.restore_files
            def restore(owned,path,b,d):
                U.require(U.raw(path)in(b,d),'rollback_registry_no_later_writer')
                for p,item in owned.items():U.require(U.raw(p)in(changed[p],item[0]),'rollback_own_file')
                return original(owned,path,b,d)
            R.restore_files=restore;R.recover_after_failure(old,registry,before,after,started,exc);raise
    print(json.dumps(result))
if __name__=='__main__':main()
