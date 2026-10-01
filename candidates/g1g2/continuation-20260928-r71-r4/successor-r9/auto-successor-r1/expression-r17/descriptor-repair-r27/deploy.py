"""Only qualified migration metadata CAS; code and running owners unchanged."""
import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
spec=importlib.util.spec_from_file_location('_r24_deployment_helpers',BASE/'layout-resume-r24/deploy_accepted.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)

def main():
    p=argparse.ArgumentParser();p.add_argument('--acceptance',type=Path,required=True);p.add_argument('--acceptance-sha256',required=True);a=p.parse_args()
    U=P.helpers();R=U.retained_helpers()
    P.accepted(U,a.acceptance,a.acceptance_sha256,HERE/'review/manifest.json')
    m=json.loads(U.raw(HERE/'review/manifest.json'));U.verify_manifest_files(m)
    scope=m['consumer_migration_scope'];policy=json.loads(U.checked(scope['policy']))
    U.require(datetime.now(timezone.utc)<datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')),'original_deadline')
    before=U.raw(HERE/'review/registry-before.json');target=ROOT/'09_configs/research_programs_v1.json'
    previous=U.ref(BASE/'layout-resume-r24/accepted/consumer_migration.json')
    value={'schema_version':scope['schema_version'],'scope':scope,'acceptance':U.ref(a.acceptance)}
    path=HERE/'accepted/consumer_migration.json';path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():U.require(U.raw(path)==U.encoded(value),'immutable_new_migration')
    else:
        with path.open('xb')as f:f.write(U.encoded(value))
    registry=json.loads(before);U.require(registry['development_supply']['consumer_migration']==previous,'prior_r24')
    registry['development_supply']['consumer_migration']=U.ref(path);after=U.encoded(registry)
    with ExitStack()as stack:
        for lock in (Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            f=stack.enter_context(lock.open('a'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        U.require(U.raw(target)==before,'current_registry_exact_CAS')
        for name,pin in scope['replacement_source_pins'].items():U.require(U.sha(U.raw(ROOT/'10_scripts'/name))==pin,'unchanged_code')
        for rel,pin in m['history_unchanged'].items():U.require(U.sha(U.raw(ROOT/rel))==pin,'old_history')
        U.require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'recovery_floor')
        U.require(datetime.now(timezone.utc)<datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')),'final_deadline')
        R.atomic(target,after)
        try:
            probe=subprocess.run([str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',str(HERE/'probe.py')],capture_output=True,text=True,timeout=60)
            out={'exit_code':probe.returncode,'stdout':probe.stdout,'stderr':probe.stderr}
            R.atomic(HERE/'review/actual-interface-probe.json',U.encoded(out))
            probe.check_returncode()
            U.require(json.loads(probe.stdout)['status']=='ACTUAL_PROPOSAL_INTERFACE_READ_ONLY_PASS','actual_entry')
            U.require(U.raw(target)==after,'metadata_post_probe_CAS')
        except Exception:
            U.require(U.raw(target)==after,'restore_no_later_writer');R.atomic(target,before);raise
        R.atomic(HERE/'review/deployment.json',U.encoded({'at':datetime.now(timezone.utc).isoformat(),
            'status':'QUALIFIED_METADATA_DEPLOYED_ACTUAL_INTERFACE_PASS','acceptance':U.ref(a.acceptance),
            'before_sha256':U.sha(before),'after_sha256':U.sha(after),'only_field':'development_supply.consumer_migration',
            'source_and_launcher_bytes_unchanged':True,'owners_restarted':False,'database_restored':False,
            'dispatch_called':False,'model_proposal_called':False,'next_consumer':'Existing natural observer cron',
            'probe':U.ref(HERE/'review/actual-interface-probe.json')}))
        print(json.dumps({'deployment':U.ref(HERE/'review/deployment.json'),'dispatch':False}))

if __name__=='__main__':main()
