"""Scoped, independently accepted consumer switch; no database restore."""
import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sqlite3
import socket
import sys
import tempfile
import time
import urllib.request
from legacy_terminal_guard import decode_unit

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
OUT=HERE/'review-r13'
SERVICES=('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service')


def raw(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_size>1048576:
        raise ValueError('deployment_physical_bound:'+str(path))
    return path.read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path,data,mode=0o644):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.consumer-migration-',dir=path.parent)
    tmp=Path(name)
    try:
        with os.fdopen(fd,'wb') as stream:
            os.fchmod(stream.fileno(),mode);stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
        directory=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        tmp.unlink(missing_ok=True)


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()


def command(*args, timeout=30):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=timeout,
        env=dict(os.environ,COLUMNS='160',SYSTEMD_PAGER='cat')).stdout


def stop_owners():
    # Honor the existing 90-second drain contract without changing unit policy.
    for service in SERVICES:
        value=command('systemctl','show','-p','TimeoutStopUSec','--value',service).strip()
        if value!='1min 30s':
            raise ValueError('owner_drain_configuration_changed:'+service+':'+value)
    command('systemctl','stop',*SERVICES,timeout=105)
    for service in SERVICES:
        value=command('systemctl','show','-p','ActiveState','--value',service).strip()
        if value not in ('inactive','failed'):
            raise ValueError('owner_not_quiescent:'+service+':'+value)


def restore_files(old,registry_path,before,after):
    current=raw(registry_path)
    if current not in (before,after):
        raise RuntimeError('rollback_registry_conflict_requires_reconciliation')
    for path,item in old.items():
        if item is None:path.unlink(missing_ok=True)
        else:atomic(path,item[0],item[1])
    if current==after:atomic(registry_path,before,0o644)


def recover_after_failure(old,registry_path,before,after,writes_started,error):
    observation={'status':'RECOVERY_REQUIRED','original_error':repr(error),
        'database_restored':False,'writes_started':writes_started,'recovery_errors':{}}
    try:
        stop_owners()
    except Exception as exc:
        observation['recovery_errors']['stop']=repr(exc)
    else:
        try:
            if writes_started:restore_files(old,registry_path,before,after)
        except Exception as exc:
            observation['recovery_errors']['restore']=repr(exc)
        else:
            try:
                command('systemctl','daemon-reload')
                observation['health']=start_owners_serialized(owner_readiness_budget())
                observation['status']='AFFECTED_CODE_AND_OWNERS_RESTORED'
            except Exception as exc:
                observation['recovery_errors']['restart_or_health']=repr(exc)
    path=OUT/('rollback-'+str(time.time_ns())+'.json')
    try:
        atomic(path,encoded(observation))
        observation['receipt_path']=str(path)
    except Exception as exc:
        observation['receipt_persistence_error']=repr(exc)
    print(json.dumps(observation),file=sys.stderr)
    return observation


def healthy(seconds=0):
    deadline=time.monotonic()+seconds
    while True:
        try:
            with urllib.request.urlopen('http://127.0.0.1:18081/health',timeout=2) as response:
                value=json.load(response)
            break
        except Exception:
            if time.monotonic()>=deadline:raise
            time.sleep(1)
    for service in SERVICES:command('systemctl','is-active',service)
    return value


def require_receiver_quiescence():
    units=command('systemctl','list-units','qf-native-*','qf-settlement-*',
        '--state=active,activating,deactivating','--no-legend','--plain','--no-pager')
    if units.strip():raise ValueError('receiver_or_native_unit_in_flight')
    jobs=command('systemctl','list-jobs','--no-legend','--no-pager')
    if any('qf-native-' in line or 'qf-settlement-' in line for line in jobs.splitlines()):
        raise ValueError('receiver_or_native_queued_job')
    state=ROOT/'09_configs/research_settlement_receiver_state'
    native={}
    for intent in state.rglob('launch-intent.json'):
        value=json.loads(raw(intent))
        unit=decode_unit(ROOT,intent,value,raw)
        if unit.startswith('qf-native-'):
            native[str(intent.relative_to(ROOT))]=dict(intent=value,sha256=sha(raw(intent)))
            continue
        if not unit.startswith('qf-settlement-'):
            raise ValueError('unknown_receiver_intent_unit')
        completion=intent.parent/'completion.json'
        if not completion.exists():raise ValueError('unfinished_original_receiver_intent')
        value=json.loads(raw(completion))
        allowed={'REGISTERED_AWAITING_ORIGINAL_OBSERVER','FAILURE_PRESERVED_NO_MODEL_RETRY',
            'COMMITTED_SIDE_EFFECT_RECONCILED'}
        if value.get('status') not in allowed:raise ValueError('unreconciled_original_receiver_terminal')
    history=json.loads(raw(OUT/'native-quiescence-history.json'))
    if history.get('schema_version')!='observed_native_terminal_binding_v1':
        raise ValueError('native_terminal_binding_schema')
    rows=history.get('attempts',[])
    historical={r['intent']['path'] for r in rows}
    if len(historical)!=len(rows) or not historical<=set(native):
        raise ValueError('new_or_missing_native_attempt_requires_reconciliation')
    extra=set(native)-historical
    if extra:
        # The review of THIS manifest completes after it is frozen. Its single
        # terminal capture is read only after trusted_acceptance has succeeded.
        if len(extra)!=1:raise ValueError('new_or_missing_native_attempt_requires_reconciliation')
        key=next(iter(extra));item=native[key];intent=item['intent']
        if intent.get('unit')!='qf-native-consumer-migration-r13-qual':
            raise ValueError('new_or_missing_native_attempt_requires_reconciliation')
        manifest_sha=sha(raw(OUT/'manifest.json'))
        if intent.get('authorization_ref')!='manifest-sha256:'+manifest_sha:
            raise ValueError('new_or_missing_native_attempt_requires_reconciliation')
        review=HERE.parent/'independent-consumer-review-r13'
        captures=list(review.glob('capture/*/*/receipt.json'))
        if len(captures)!=1:raise ValueError('current_review_terminal_capture_required')
        receipt_path=captures[0]
        rows=rows+[dict(intent=dict(path=key,sha256=item['sha256']),
            receipt=dict(path=str(receipt_path.relative_to(ROOT)),sha256=sha(raw(receipt_path))))]
    for row in rows:
        original=native[row['intent']['path']]
        if original['sha256']!=row['intent']['sha256']:
            raise ValueError('native_intent_mutated')
        reference=row['receipt'];rel=Path(reference['path'])
        if rel.is_absolute() or '..' in rel.parts:
            raise ValueError('native_receipt_path')
        receipt_data=raw(ROOT/rel)
        if sha(receipt_data)!=reference['sha256']:
            raise ValueError('native_receipt_mutated')
        receipt=json.loads(receipt_data);execution=receipt.get('execution',{});binding=receipt.get('binding',{})
        intent=original['intent']
        if (receipt.get('schema')!='native-run/v1'
            or binding.get('run_id')!=intent['unit'].removeprefix('qf-native-')
            or binding.get('authorization_ref')!=intent.get('authorization_ref')
            or execution.get('origin')!='observed_process'
            or execution.get('raw_complete') is not True
            or type(execution.get('native_exit_code')) is not int):
            raise ValueError('native_terminal_unproven')
        if execution.get('reason') == 'timeout':
            require_observed_timeout_terminal(intent, receipt)
        elif execution.get('reason') != 'exited':
            raise ValueError('native_terminal_unproven')
        # Process completion, including exit 1, is NOT successful acceptance.


def require_observed_timeout_terminal(intent, receipt):
    execution = receipt['execution']
    binding = receipt['binding']
    unit = intent['unit']
    if (execution.get('native_exit_code') != -9
        or binding.get('source_id') != 'existing-hermes-governance-acceptor'
        or binding.get('task_id') != 'CODEX-QUANT-ROOT-ASCENT-20260909'
        or not unit.startswith('qf-native-')):
        raise ValueError('native_timeout_capture_unbound')
    values = dict(line.split('=', 1) for line in command(
        'systemctl', 'show', unit + '.service', '-p', 'ActiveState', '-p', 'SubState',
        '-p', 'Result', '-p', 'ExecMainCode', '-p', 'ExecMainStatus', '-p', 'MainPID',
        '-p', 'ExecMainExitTimestamp').splitlines() if '=' in line)
    if (values.get('ActiveState') != 'failed' or values.get('SubState') != 'failed'
        or values.get('Result') != 'exit-code' or values.get('ExecMainCode') != '1'
        or values.get('ExecMainStatus') != '124' or values.get('MainPID') != '0'
        or not values.get('ExecMainExitTimestamp')):
        raise ValueError('native_timeout_terminal_unproven')
    # A killed capture is a retained failure, never an acceptance or paid retry.


def trusted_acceptance(acceptance_path,acceptance_sha,scope):
    # Reuse the unchanged previously accepted verifier, before loading ANY
    # candidate project module. Its internal runtime pins remain authoritative.
    original=ROOT/'10_scripts/research_settlement_qualification.py'
    code=raw(original)
    if sha(code)!='b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b':
        raise ValueError('original_qualified_verifier_changed')
    data=raw(acceptance_path)
    if sha(data)!=acceptance_sha:raise ValueError('acceptance_receipt_hash')
    accepted=json.loads(data)
    if set(accepted)!={'schema_version','signature','registry_readback'} or accepted['schema_version']!='research_supply_migration_acceptance_v1':
        raise ValueError('acceptance_receipt_shape')
    def ref(value):
        if set(value)!={'path','sha256'} or Path(value['path']).is_absolute() or '..' in Path(value['path']).parts:
            raise ValueError('acceptance_reference')
        p=ROOT/value['path'];payload=raw(p)
        if sha(payload)!=value['sha256']:raise ValueError('acceptance_reference_hash')
        return p,json.loads(payload)
    sig_path,sig=ref(accepted['signature']);_,row=ref(accepted['registry_readback'])
    manifest_path=Path(sig['manifest_path'])
    sys.path.insert(0,str(ROOT/'10_scripts'))
    spec=importlib.util.spec_from_loader('original_qualified_acceptance',loader=None)
    module=importlib.util.module_from_spec(spec);module.__file__=str(original)
    exec(compile(code,str(original),'exec'),module.__dict__)
    h,_,_,registry,_=module._runtime(ROOT)
    signature_ref,event=module._accepted(h,registry,ROOT,manifest_path,sig_path,row['event_id'])
    if signature_ref!=accepted['signature'] or json.loads(event)!=row:
        raise ValueError('original_acceptance_event_mismatch')
    manifest=json.loads(raw(manifest_path))
    if manifest.get('consumer_migration_scope')!=scope:
        raise ValueError('independently_signed_scope_mismatch')
    return sig,manifest


def launchers(scope_sha,owner_sha):
    python=ROOT/'06_services/cloud-hub-api/venv/bin/python'
    bootstrap=ROOT/'10_scripts/research_consumer_bootstrap.py'
    prefix=f'{python} -B {bootstrap} --root {ROOT} --scope {OUT}/consumer_migration_scope.json --scope-sha256 {scope_sha} --owner-scope {OUT}/consumer_owner_scope.json --owner-scope-sha256 {owner_sha}'
    http=ROOT/'06_services/cloud-hub-api/run.sh'
    tls=ROOT/'06_services/cloud-hub-api/run-tls.sh'
    cron=Path('/etc/cron.d/quant-fabric-research-observer')
    drop=Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf')
    a=raw(http).decode();before='exec python3 main.py'
    if a.count(before)!=1:raise ValueError('http_launcher_anchor')
    a=a.replace(before,f'exec {prefix} --entry {http.parent}/main.py')
    t=raw(tls).decode();before=f'exec {tls.parent}/venv/bin/uvicorn main:app'
    if t.count(before)!=1:raise ValueError('tls_launcher_anchor')
    t=t.replace(before,f'exec {prefix} --entry {tls.parent}/venv/bin/uvicorn -- main:app')
    c=raw(cron).decode();before=f'{python} {ROOT}/10_scripts/observer_candidate_bridge.py'
    if c.count(before)!=1:raise ValueError('observer_launcher_anchor')
    c=c.replace(before,f'{prefix} --entry {ROOT}/10_scripts/observer_candidate_bridge.py')
    if drop.exists():raise ValueError('existing_owner_dropin')
    d='[Service]\nExecStart=\nExecStart='+prefix+' --entry '+str(ROOT/'10_scripts/self_operating_daemon.py')+'\n'
    return {http:a.encode(),tls:t.encode(),cron:c.encode(),drop:d.encode()}


def owner_readiness_budget():
    for service in SERVICES[1:]:
        value = command('systemctl', 'show', '-p', 'TimeoutStartUSec', '--value', service).strip()
        if value not in ('1min 30s', '90s'):
            raise ValueError('startup_readiness_policy_drift:' + service)
    return 90


def start_owners_serialized(seconds):
    # Canonical projection/integrity work runs synchronously at API startup.
    # Bring HTTP up before TLS and the scheduler can contend for that work.
    command('systemctl', 'start', SERVICES[1], timeout=seconds+15)
    deadline = time.monotonic() + seconds
    while True:
        try:
            command('systemctl', 'is-active', SERVICES[1])
            with urllib.request.urlopen('http://127.0.0.1:18081/health', timeout=2) as response:
                value = json.loads(response.read())
            if value.get('status') != 'ok' or value.get('service') != 'cloud-hub-api':
                raise ValueError('http_owner_not_ready')
            break
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    command('systemctl', 'start', SERVICES[2], SERVICES[0], timeout=seconds+15)
    deadline = time.monotonic() + seconds
    while True:
        try:
            value = healthy()
            with socket.create_connection(('127.0.0.1', 18443), timeout=2):
                pass
            return value
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def qualified_preview(acceptance, acceptance_sha):
    database = ROOT / '14_ledgers/v8_canonical_core.sqlite3'
    connection = sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')
        connection.execute('SELECT name FROM sqlite_master LIMIT 1').fetchall()
        completed = subprocess.run([str(ROOT/'06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(HERE/'prospective_probe.py'), '--acceptance', str(acceptance),
            '--acceptance-sha256', acceptance_sha], capture_output=True, text=True, timeout=70)
    finally:
        connection.rollback()
        connection.close()
    observation = {'schema_version':'mandatory_qualified_preview_before_switch_v1',
        'exit_code':completed.returncode, 'stdout':completed.stdout, 'stderr':completed.stderr,
        'sqlite_coordination_reader':'mode=ro/query_only/BEGIN/SELECT; no SQL writes',
        'active_writes_started':False, 'at_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    path = OUT / ('mandatory-preview-' + str(time.time_ns()) + '.json')
    with path.open('xb') as stream:
        stream.write(encoded(observation))
    completed.check_returncode()
    result = json.loads(completed.stdout)
    behavior = json.loads(result['stdout'])
    if (result['exit_code'] != 0
        or behavior['status'] != 'REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED'
        or behavior.get('task_reserved') is not False or behavior.get('model_called') is not False
        or behavior.get('economic_execution') is not False):
        raise ValueError('mandatory_qualified_preview_not_passed')
    return {'path':str(path.relative_to(ROOT)), 'sha256':sha(raw(path))}


def main():
    p=argparse.ArgumentParser();p.add_argument('--acceptance',required=True,type=Path)
    p.add_argument('--acceptance-sha256',required=True);p.add_argument('--check-only',action='store_true')
    args=p.parse_args()
    scope_path=OUT/'consumer_migration_scope.json';owner_path=OUT/'consumer_owner_scope.json'
    scope=json.loads(raw(scope_path));owners=json.loads(raw(owner_path))
    accepted_ref={'path':str(args.acceptance.relative_to(ROOT)),'sha256':args.acceptance_sha256}
    sig,manifest=trusted_acceptance(args.acceptance,args.acceptance_sha256,scope)
    manifest_path=Path(sig['manifest_path'])
    if manifest.get('consumer_owner_scope')!=owners:
        raise ValueError('owner_scope_not_independently_signed')
    for row in manifest['files']:
        if sha(raw(ROOT/row['path']))!=row['sha256']:
            raise ValueError('frozen_manifest_file_changed:'+row['path'])
    compat=HERE/'receiver-compat'
    generator=compat/'regenerate.py'
    spec=importlib.util.spec_from_file_location('signed_receiver_config_resolution',generator)
    resolver=importlib.util.module_from_spec(spec);spec.loader.exec_module(resolver)
    binding=manifest['receiver_compatibility']
    resolved=resolver.resolve_config(ROOT,binding['namespace'],str(manifest_path.relative_to(ROOT)))
    receiver_path=ROOT/'09_configs/research_settlement_receiver.json'
    receiver_before=raw(receiver_path)
    generation=json.loads(raw(compat/'GENERATION.json'))
    if sha(receiver_before)!=generation['config_before_sha256']:
        raise ValueError('receiver_configuration_changed')
    receiver_after=encoded(resolved)
    baseline=json.loads(raw(OUT/'preimage/source_pins.json'))
    for name,pin in baseline.items():
        path=ROOT/'10_scripts'/name
        if (path.exists() and sha(raw(path))!=pin) or (not path.exists() and pin is not None):
            raise ValueError('production_source_changed:'+name)
    for name,pin in scope['replacement_source_pins'].items():
        if sha(raw(HERE/'10_scripts'/name))!=pin:raise ValueError('candidate_source_changed:'+name)
    proposed=launchers(sha(raw(scope_path)),sha(raw(owner_path)))
    frozen=json.loads(raw(OUT/'launcher-plan.json'))
    if {str(k):sha(v) for k,v in proposed.items()}!=frozen['after_sha256']:
        raise ValueError('signed_launcher_plan_changed')
    for rel,pin in frozen['before_sha256'].items():
        path=Path(rel)
        if (path.exists() and sha(raw(path))!=pin) or (not path.exists() and pin is not None):
            raise ValueError('launcher_baseline_changed:'+rel)
    registry_path=ROOT/'09_configs/research_programs_v1.json'
    registry_before=raw(registry_path);registry=json.loads(registry_before)
    pointer=registry['development_supply']
    if {k:pointer[k] for k in ('path','sha256')}!=scope['policy'] or 'consumer_migration' in pointer:
        raise ValueError('active_policy_changed_or_already_migrated')
    if os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize<4294967296:
        raise ValueError('restore_space_floor')
    for service in SERVICES:
        command('systemctl','is-active',service)
    if args.check_only:
        print(json.dumps({'status':'SIGNED_DEPLOYMENT_PREFLIGHT_ONLY','active_writes':False}));return
    readiness_seconds = owner_readiness_budget()
    preview_reference = qualified_preview(args.acceptance, args.acceptance_sha256)
    migration={'schema_version':'research_supply_consumer_migration_v1','scope':scope,'acceptance':accepted_ref}
    migration_path=OUT/'accepted-consumer-migration.json'
    if migration_path.exists():raise ValueError('migration_receipt_already_exists_no_blind_retry')
    pointer['consumer_migration']={'path':str(migration_path.relative_to(ROOT)),
                                  'sha256':sha(encoded(migration))}
    pointer['material_reopen']=manifest['material_revision']['descriptor']
    registry_after=encoded(registry)
    changed={}
    changed[receiver_path]=receiver_after
    for name,pin in scope['replacement_source_pins'].items():
        data=raw(HERE/'10_scripts'/name)
        if sha(data)!=pin:raise ValueError('staged_candidate_bytes_changed:'+name)
        if baseline.get(name)!=pin:changed[ROOT/'10_scripts'/name]=data
    with ExitStack() as locks:
        for path in (Path('/run/lock/quant-fabric-research-observer.lock'),
                     ROOT/'14_ledgers/.research_development_supply.lock',
                     ROOT/'14_ledgers/.research_program_admission.lock',
                     ROOT/'09_configs/research_settlement_receiver_state/.lock'):
            stream=locks.enter_context(path.open('a'));fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if raw(registry_path)!=registry_before:raise ValueError('registry_cas_changed')
        writes_started=False
        try:
            require_receiver_quiescence()
            stop_owners()
            if raw(registry_path)!=registry_before:raise ValueError('registry_cas_changed_after_quiesce')
            if raw(receiver_path)!=receiver_before:raise ValueError('receiver_cas_changed_after_quiesce')
            require_receiver_quiescence()
            with migration_path.open('xb') as stream:stream.write(encoded(migration))
            signed_before={ROOT/'10_scripts'/n:p for n,p in baseline.items()}
            signed_before.update({Path(p):pin for p,pin in frozen['before_sha256'].items()})
            signed_before.update({Path(p):pin for p,pin in owners['entrypoints'].items()})
            signed_before.update({Path(v['path']):v['sha256'] for v in owners['import_modules'].values()})
            for path,pin in signed_before.items():
                if ((path.exists() and sha(raw(path))!=pin)
                    or (not path.exists() and pin is not None)):
                    raise ValueError('signed_fenced_preimage_changed:'+str(path))
            old={path:(raw(path),path.stat().st_mode & 0o777) if path.exists() else None
                 for path in {**changed,**proposed}}
            for path,item in old.items():
                target=OUT/'preimage/deployment'/str(path).lstrip('/')
                if item is not None:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with target.open('xb') as stream:stream.write(item[0])
            writes_started=True
            for path,data in {**changed,**proposed}.items():
                atomic(path,data,old[path][1] if old[path] else 0o644)
            if raw(registry_path)!=registry_before:raise ValueError('registry_cas_changed_before_replace')
            atomic(registry_path,registry_after,0o644)
            probe_command=[str(ROOT/'06_services/cloud-hub-api/venv/bin/python'),'-B',
                str(ROOT/'10_scripts/research_consumer_bootstrap.py'),'--root',str(ROOT),
                '--scope',str(scope_path),'--scope-sha256',sha(raw(scope_path)),
                '--owner-scope',str(owner_path),'--owner-scope-sha256',sha(raw(owner_path)),
                '--entry',str(HERE/'runtime_probe.py')]
            completed=subprocess.run(probe_command,capture_output=True,text=True,timeout=30,
                env=dict(os.environ,PYTHONPATH=str(ROOT/'10_scripts'),SYSTEMD_PAGER='cat'))
            with (OUT/'actual-runtime-probe.json').open('xb') as stream:
                stream.write(encoded(dict(command=probe_command,exit_code=completed.returncode,
                    stdout=completed.stdout,stderr=completed.stderr,PYTHONPATH=str(ROOT/'10_scripts'))))
            completed.check_returncode()
            behavior=json.loads(completed.stdout)
            if behavior['status']!='REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED':
                raise ValueError('behavior_preflight_not_passed')
            command('systemctl','daemon-reload')
            health=start_owners_serialized(readiness_seconds)
            # No state/database is rolled back; the original policy/history remain owners.
            for rel,pin in manifest['history_unchanged'].items():
                if sha(raw(ROOT/rel))!=pin:raise ValueError('history_changed:'+rel)
            receipt={'status':'DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE',
                'at_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
                'manifest':str(manifest_path),'manifest_sha256':sha(raw(manifest_path)),
                'migration':pointer['consumer_migration'],'history_unchanged':manifest['history_unchanged'],
                'health':health,'read_only_behavior_probe':behavior,
                'readiness_budget_seconds':readiness_seconds,
                'startup_order':'HTTP_READY_THEN_TLS_AND_SCHEDULER',
                'mandatory_predeployment_preview':preview_reference,
                'receiver_config_sha256':sha(raw(receiver_path)),
                'services':{s:command('systemctl','show','-p','MainPID','--value',s).strip() for s in SERVICES}}
            with (OUT/'deployment.json').open('xb') as stream:stream.write(encoded(receipt))
            print(json.dumps(receipt))
        except Exception as exc:
            recover_after_failure(old if writes_started else {},registry_path,
                registry_before,registry_after,writes_started,exc)
            raise


if __name__=='__main__':main()
