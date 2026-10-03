"""Direct R18 accepted rollout. Main alone invokes deployment; no native calls."""
import argparse
from datetime import datetime, timezone
from contextlib import ExitStack
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=Path(__file__).resolve().parent
OUT=HERE/'review'
EXPECTED_HERE=BASE/'expression-r17/rollout-r18'
IDENTITY_PATH=BASE/'finite-migration-r13/receiver-compat/receiver_identity21.py'
IDENTITY_PIN='f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
HELPER_PIN='2565b1c8f6f1b108313e9724cc7db698f2278bbb7e304526dc22589973ef25fa'
GUARD_PIN='63ad6614908e757bf8a644da4deb4e1d5826f824ba380d9c86cf46bc61a654ef'
SERVICES=('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service')

def require(ok,reason):
    if not ok:raise ValueError('r18_deploy:'+reason)
def sha(data):return hashlib.sha256(data).hexdigest()
def raw(path):
    path=Path(path)
    require(path.is_absolute() and path.resolve()==path and path.is_file() and path.stat().st_size<=1048576,'physical_bounded_file:'+str(path))
    return path.read_bytes()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()
def ref(path):return dict(path=str(path.relative_to(ROOT)),sha256=sha(raw(path)))
def checked(reference):
    require(set(reference)=={'path','sha256'} and not Path(reference['path']).is_absolute()
            and '..' not in Path(reference['path']).parts,'reference')
    path=ROOT/reference['path'];data=raw(path)
    require(sha(data)==reference['sha256'],'reference_hash:'+str(path))
    return data
def module(path,pin,name,imports=None):
    import builtins
    source=raw(path);require(sha(source)==pin,'module_pin:'+str(path))
    value=types.ModuleType(name);value.__file__=str(path)
    if imports:
        def selected(name,globals=None,locals=None,fromlist=(),level=0):
            return imports[name] if level==0 and name in imports else builtins.__import__(name,globals,locals,fromlist,level)
        value.__dict__['__builtins__']=dict(vars(builtins),__import__=selected)
    exec(compile(source,str(path),'exec',dont_inherit=True),value.__dict__)
    return value

def retained_helpers():
    directory=HERE/'retained'
    if not (directory/'deploy_accepted.py').exists():directory=BASE/'finite-migration-r13'
    guard=module(directory/'legacy_terminal_guard.py',GUARD_PIN,'immutable_r13_terminal_utilities')
    old=module(directory/'deploy_accepted.py',HELPER_PIN,'immutable_r13_owner_recovery',{'legacy_terminal_guard':guard})
    old.ROOT=ROOT;old.HERE=HERE;old.OUT=OUT
    return old

def trusted_acceptance(acceptance_path,acceptance_sha,scope):
    require(HERE==EXPECTED_HERE,'exact_rollout_path')
    i=module(IDENTITY_PATH,IDENTITY_PIN,'original_identity21_authority_only')
    release=i.release(ROOT,ROOT/i.RELEASE,i.RELEASE_SHA)
    os.environ['QF_ROOT']=str(ROOT)
    registry=i.authority_registry(ROOT,release);h,q=i.original(ROOT)
    # Never Q._runtime(): it retains the obsolete pre-R13 fixed installed pins.
    require(sha(raw(acceptance_path))==acceptance_sha,'accepted_receipt_hash')
    accepted=h.decode(raw(acceptance_path))
    require(set(accepted)=={'schema_version','signature','registry_readback'}
            and accepted['schema_version']=='research_supply_migration_acceptance_v1','accepted_receipt')
    signature=h.decode(h.checked_ref(ROOT,accepted['signature']))
    event=h.decode(h.checked_ref(ROOT,accepted['registry_readback']))
    require(Path(signature['manifest_path'])==OUT/'manifest.json','THIS_supplement_manifest')
    manifest=h.decode(h.read(OUT/'manifest.json',signature['manifest_sha256']))
    actual=q._accepted(h,registry,ROOT,OUT/'manifest.json',ROOT/accepted['signature']['path'],event['event_id'])
    require(actual[0]==accepted['signature'] and h.decode(actual[1])==event,'exact_current_acceptance')
    require(manifest['consumer_migration_scope']==scope and scope['schema_version']=='research_supply_consumer_migration_v2_expression',
            'THIS_exact_v2_scope')
    owners=json.loads(raw(OUT/'consumer_owner_scope.json'));plan=json.loads(raw(OUT/'launcher-plan.json'))
    require(manifest['consumer_owner_scope']==owners and manifest['launcher_plan']==plan,'THIS_signed_owner_launcher_plan')
    parent_ref=manifest['parent_accepted_manifest'];parent=h.decode(h.checked_ref(ROOT,parent_ref))
    require(ROOT/parent_ref['path']==BASE/'expression-r17/review/manifest.json','exact_parent_R17')
    q._accepted(h,registry,ROOT,ROOT/parent_ref['path'])
    previous=parent['consumer_migration_scope']
    require(scope['policy']==previous['policy'] and scope['effects']==previous['effects']
            and scope['original_source_pins']==previous['original_source_pins'],'parent_scope_authorization')
    require(set(scope['replacement_source_pins'])==set(previous['replacement_source_pins'])
        and all(pin==previous['replacement_source_pins'][name] for name,pin in scope['replacement_source_pins'].items()
                if name!='research_development_supply.py'),'R17_plus_P1_only')
    require(scope['policy']['path'].endswith('/economic-loop-c01-finite-governed-successor-10/policy.json'),
            'same_policy10_only')
    return signature,manifest

def verify_manifest_files(manifest):
    rows=manifest['files'];require(0<len(rows)<=128,'bounded_manifest')
    require(len({row['path'] for row in rows})==len(rows),'unique_manifest_files')
    for row in rows:
        data=checked({k:row[k] for k in ('path','sha256')})
        require(len(data)==row['bytes'],'manifest_bytes:'+row['path'])

def declared_module(manifest,path,name,imports=None):
    rows=[row for row in manifest['files'] if ROOT/row['path']==path]
    require(len(rows)==1,'signed_script:'+str(path))
    return module(path,rows[0]['sha256'],name,imports)

def held_pointer(pointer,migration):
    result=dict(pointer)
    result.update(consumer_migration=migration,material_reopen_admission_enabled=False)
    result.pop('material_reopen',None)
    return result

def optional_report(manifest,include_report):
    if not include_report:return {}
    binding=manifest.get('human_report_source')
    require(isinstance(binding,dict) and binding['target']=='10_scripts/operating_report.py'
        and binding['before_sha256']=='66dc6f7496ad0bd980790735b73827fb9a6175eaf8d09803aad9d48e7a2c6a52',
        'explicit_signed_report_binding')
    expected=BASE/'report-human-front-r17/candidate/10_scripts/operating_report.py'
    require(ROOT/binding['candidate']['path']==expected,'exact_report_candidate')
    require(any({k:row[k] for k in ('path','sha256')}==binding['candidate'] for row in manifest['files']),
        'report_in_qualified_manifest')
    require(binding['scheduled_delivery_changed'] is False and binding['historical_window_changed'] is False,
        'report_display_only')
    target=ROOT/binding['target']
    require(sha(raw(target))==binding['before_sha256'],'report_before_CAS')
    return {target:checked(binding['candidate'])}

def history(manifest):
    for relative,pin in manifest['history_unchanged'].items():require(sha(raw(ROOT/relative))==pin,'frozen_history:'+relative)
    scope=manifest['consumer_migration_scope'];program=ROOT/Path(scope['policy']['path']).parent
    require(sorted(p.name for p in (program/'requests').iterdir())==['001'],'proposal2_not_already_reserved')
    decision=json.loads(raw(program/'requests/001/decision.json'))
    require(decision['status']=='HONEST_ABSTAIN' and len(decision['reopen_if'])==8,'direct_original_abstention')

def validate_receiver_quiescence(manifest):
    r=declared_module(manifest,HERE/'resource_runtime.py','resource_runtime')
    context=r.validate(ref(OUT/'manifest.json'),observe=True)
    _,guard,resource,inventory=context
    require(resource['limits']['historical_debits']==19 and resource['limits']['global_total']==21
            and resource['limits']['additional_calls']==2,'19_history_plus_2_ONLY')
    rows=json.loads(checked(resource['historical_debits']))
    require(len(rows)==19 and len({row['intent']['path'] for row in rows})==19,'19_exact_terminal_captures')
    old=retained_helpers()
    active=old.command('systemctl','list-units','qf-native-*','qf-settlement-*',
        '--state=active,activating,deactivating','--no-legend','--plain','--no-pager')
    jobs=old.command('systemctl','list-jobs','--no-legend','--plain','--no-pager')
    require(not active.strip() and not any('qf-native-' in row or 'qf-settlement-' in row for row in jobs.splitlines()),
            'native_or_receiver_in_flight')
    return context

def prepare_transition(acceptance_path,acceptance_sha,include_report=False):
    scope=json.loads(raw(OUT/'consumer_migration_scope.json'))
    _,manifest=trusted_acceptance(acceptance_path,acceptance_sha,scope)
    verify_manifest_files(manifest);history(manifest)
    plan=manifest['launcher_plan'];before=json.loads(raw(OUT/'production-before.json'))
    registry_path=ROOT/'09_configs/research_programs_v1.json';registry_raw=raw(registry_path)
    require(sha(registry_raw)==before['registry_sha256'],'registry_CAS')
    require(before['source_pins']==scope['original_source_pins'],'frozen_source_preimage')
    require(before['history_unchanged']==manifest['history_unchanged'],'frozen_history_preimage')
    registry=json.loads(registry_raw);pointer=registry['development_supply']
    require(pointer.get('enabled') is True and {k:pointer[k] for k in ('path','sha256')}==scope['policy']
            and 'consumer_migration' not in pointer,'original_policy10_pointer')
    require(sha(checked(plan['receiver_config_unchanged']))==plan['receiver_config_unchanged']['sha256'],'receiver_CAS')
    changed={}
    for name,pin in scope['original_source_pins'].items():
        target=ROOT/'10_scripts'/name;require(sha(raw(target))==pin,'source_CAS:'+name)
        staged=HERE/'candidate/10_scripts'/name
        data=raw(staged);require(sha(data)==scope['replacement_source_pins'][name],'qualified_source:'+name)
        if sha(data)!=pin:changed[target]=data
    for path,pin in {**plan['unchanged_production_owner_pins'],**plan['new_probe_entry']}.items():
        require(sha(raw(Path(path)))==pin,'owner_CAS:'+path)
    for row in plan['launchers']:
        target=Path(row['target']);require(sha(raw(target))==row['before_sha256'],'launcher_CAS:'+str(target))
        data=raw(ROOT/row['staged_path']);require(sha(data)==row['after_sha256'],'signed_launcher_payload')
        require(raw(target).replace(plan['old_prefix'].encode(),plan['new_prefix'].encode(),1)==data
                and raw(target).count(plan['old_prefix'].encode())==1,'exact_prefix_transition')
        changed[target]=data
    changed.update(optional_report(manifest,include_report))
    resource=declared_module(manifest,HERE/'resource_runtime.py','resource_runtime')
    preparer=declared_module(manifest,HERE/'prepare_material.py','signed_postacceptance_material_preparer',
        {'resource_runtime':resource})
    # The preparer imports the EXACT resource module already verified above.
    require(Path(preparer.R.__file__)==HERE/'resource_runtime.py'
            and sha(raw(Path(preparer.R.__file__)))==sha(raw(HERE/'resource_runtime.py')),'preparer_resource_identity')
    accepted_ref=dict(path=str(acceptance_path.relative_to(ROOT)),sha256=acceptance_sha)
    derived=preparer.prepare(accepted_ref)
    migration=json.loads(checked(derived['consumer_migration']))
    require(migration==dict(schema_version=scope['schema_version'],scope=scope,acceptance=accepted_ref),'THIS_derived_v2_migration')
    material=json.loads(checked(derived['material_reopen']))
    require(material['schema_version']=='research_supply_material_reopen_v5_expression_capability'
            and material['expression_migration_reference']==derived['consumer_migration']
            and material['prior_request']==derived['prior_request']
            and material['prior_decision']==derived['prior_decision'],'explicit_postacceptance_material_v5')
    for refname in ('prior_request','prior_decision'):
        refvalue=derived[refname];require(manifest['history_unchanged'][refvalue['path']]==refvalue['sha256'],'frozen_parent_'+refname)
    initial=json.loads(checked(pointer['initial_material']))
    require(material['source_inputs']==initial['source_inputs']
            and derived['source_unchanged']==initial['source_inputs'],'all_initial_sources_unchanged')
    decision=json.loads(checked(derived['prior_decision']))
    require(material['addressed_limitation_sha256']==sha(decision['reopen_if'][0].encode()),'exact_first_limitation')
    registry['development_supply']=held_pointer(pointer,derived['consumer_migration'])
    return manifest,changed,registry_raw,encoded(registry),derived

def probe_args(derived):
    return ['--material-revision',str(ROOT/derived['material_reopen']['path']),
            '--material-revision-sha256',derived['material_reopen']['sha256']]

def runtime_command(derived):
    return [str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',str(ROOT/'10_scripts/research_consumer_bootstrap.py'),
        '--root',str(ROOT),'--scope',str(OUT/'consumer_migration_scope.json'),
        '--scope-sha256',sha(raw(OUT/'consumer_migration_scope.json')),
        '--owner-scope',str(OUT/'consumer_owner_scope.json'),
        '--owner-scope-sha256',sha(raw(OUT/'consumer_owner_scope.json')),
        '--entry',str(HERE/'runtime_probe.py'),'--',*probe_args(derived)]

def qualified_preview(acceptance_path,acceptance_sha):
    database=ROOT/'14_ledgers/v8_canonical_core.sqlite3'
    connection=sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=2)
    try:
        connection.execute('PRAGMA query_only=ON');connection.execute('BEGIN')
        connection.execute('SELECT name FROM sqlite_master LIMIT 1').fetchall()
        command=[str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',str(HERE/'prospective_probe.py'),
                 '--acceptance',str(acceptance_path),'--acceptance-sha256',acceptance_sha]
        completed=subprocess.run(command,capture_output=True,text=True,timeout=100)
    finally:connection.rollback();connection.close()
    observation=dict(exit_code=completed.returncode,stdout=completed.stdout,stderr=completed.stderr,
                     database_copy=False,production_switch=False)
    retained_helpers().atomic(OUT/('prospective-'+str(time.time_ns())+'.json'),encoded(observation))
    completed.check_returncode();result=json.loads(completed.stdout)
    proof=json.loads(result['stdout']);require(result['exit_code']==0
        and proof['status']=='REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED'
        and all(proof[k] is False for k in ('task_reserved','model_called','economic_execution')),'mandatory_prospective_probe')
    return observation

def recover(old,registry_path,before,after,started,error,changed):
    retained=retained_helpers();original_restore=retained.restore_files
    def guarded_restore(old_files,path,a,b):
        require(raw(path) in (a,b),'restore_registry_CAS')
        for target,item in old_files.items():
            require(raw(target) in (item[0],changed[target]),'restore_owned_file_CAS:'+str(target))
        original_restore(old_files,path,a,b)
    retained.restore_files=guarded_restore
    return retained.recover_after_failure(old,registry_path,before,after,started,error)

def runtime_review(manifest,acceptance_ref,receipt_path,probe_path):
    review=dict(manifest)
    review.update(manifest_id=manifest['manifest_id']+'-runtime',
        scope='Independent postdeployment runtime review; admission remains held until Main exact-CAS enable',
        qualification_manifest=ref(OUT/'manifest.json'),qualification_acceptance=acceptance_ref,
        deployment_receipt=ref(receipt_path),actual_runtime_probe=ref(probe_path),
        runtime_acceptance=False,material_reopen_admission_enabled=False)
    review['files']=[*manifest['files'],*[
        dict(**ref(path),bytes=len(raw(path))) for path in (receipt_path,probe_path)]]
    require(len(review['files'])<=128,'runtime_review_file_bound')
    target=HERE/'runtime-review/manifest.json';data=encoded(review)
    if target.exists():require(raw(target)==data,'immutable_runtime_review')
    else:retained_helpers().atomic(target,data)
    require(target!=OUT/'manifest.json','distinct_runtime_review_target')
    return ref(target)

def owner_observation(retained):
    return {service:{key:retained.command('systemctl','show','-p',key,'--value',service).strip()
            for key in ('MainPID','ActiveState','SubState')} for service in SERVICES}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--acceptance',type=Path,required=True)
    parser.add_argument('--acceptance-sha256',required=True);parser.add_argument('--check-only',action='store_true')
    parser.add_argument('--include-report',action='store_true')
    args=parser.parse_args();require(socket.gethostname()=='cloud-hub-01','Main_Hub_only')
    manifest,changed,before,after,derived=prepare_transition(args.acceptance,args.acceptance_sha256,args.include_report)
    require(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=4294967296,'restore_space_floor')
    validate_receiver_quiescence(manifest)
    if args.check_only:
        print(json.dumps(dict(status='SIGNED_R18_PREFLIGHT_NOT_DEPLOYED',Root_writes=False,derived=derived)));return
    preview=qualified_preview(args.acceptance,args.acceptance_sha256)
    retained=retained_helpers();registry_path=ROOT/'09_configs/research_programs_v1.json'
    old={};started=False
    with ExitStack() as locks:
        for path in (Path('/run/lock/quant-fabric-research-observer.lock'),ROOT/'14_ledgers/.research_development_supply.lock',
            ROOT/'14_ledgers/.research_program_admission.lock',ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            stream=locks.enter_context(path.open('a'));fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            validate_receiver_quiescence(manifest);retained.stop_owners()
            _,again,current,expected,current_derived=prepare_transition(args.acceptance,args.acceptance_sha256,args.include_report)
            require(current==before and expected==after and again==changed and current_derived==derived,'fenced_CAS')
            validate_receiver_quiescence(manifest)
            old={path:(raw(path),path.stat().st_mode&0o777) for path in changed}
            for path,item in old.items():
                retained.atomic(OUT/'preimage/deployment'/str(path).lstrip('/'),item[0],item[1])
            started=True
            for path,data in changed.items():retained.atomic(path,data,old[path][1])
            require(raw(registry_path)==before,'registry_CAS_before_replace');retained.atomic(registry_path,after)
            completed=subprocess.run(runtime_command(derived),capture_output=True,text=True,timeout=70,
                env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts')))
            probe_path=OUT/('actual-runtime-'+str(time.time_ns())+'.json')
            retained.atomic(probe_path,encoded(dict(
                exit_code=completed.returncode,stdout=completed.stdout,stderr=completed.stderr)))
            completed.check_returncode();proof=json.loads(completed.stdout)
            require(proof['status']=='REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED'
                and proof['material_reopen_admission_enabled'] is False
                and all(proof[k] is False for k in ('task_reserved','model_called','economic_execution')),
                'mandatory_live_runtime_probe')
            retained.command('systemctl','daemon-reload');health=retained.start_owners_serialized(retained.owner_readiness_budget())
            for relative,pin in manifest['history_unchanged'].items():require(sha(raw(ROOT/relative))==pin,'history_after_switch')
            checked(manifest['launcher_plan']['receiver_config_unchanged'])
            require(raw(registry_path)==after,'held_registry_after_owner_restart')
            receipt=dict(status='DEPLOYED_HEALTHY_PENDING_RUNTIME_ACCEPTANCE',policy=manifest['consumer_migration_scope']['policy'],
                manifest=ref(OUT/'manifest.json'),derived=derived,health=health,behavior=proof,
                at=datetime.now(timezone.utc).isoformat(),deployment_pid=os.getpid(),owners=owner_observation(retained),
                material_reopen_admission_enabled=False,material_reopen_pointer_present=False,
                independent_runtime_acceptance=False,report_included=args.include_report,
                receiver_config_changed=False,database_restored=False,new_policy=False,new_resource=False,quota_reset=False)
            receipt_path=OUT/'deployment.json';retained.atomic(receipt_path,encoded(receipt))
            review_ref=runtime_review(manifest,dict(path=str(args.acceptance.relative_to(ROOT)),
                sha256=args.acceptance_sha256),receipt_path,probe_path)
            print(json.dumps(dict(receipt=receipt,runtime_review=review_ref)))
        except Exception as error:
            recover(old,registry_path,before,after,started,error,changed)
            raise

if __name__=='__main__':main()
