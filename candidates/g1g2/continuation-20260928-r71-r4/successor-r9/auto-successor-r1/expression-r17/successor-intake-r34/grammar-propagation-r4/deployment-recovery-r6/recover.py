"""One separately reviewed model-free redeployment after exact restored failure."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
R34 = BASE / 'successor-intake-r34'
DEPLOY = R34 / 'grammar-propagation-r4/deployment'
HERE = Path(__file__).resolve().parent
EXPECTED = DEPLOY.parent / 'deployment-recovery-r6'
SOURCE_PIN = '045517bd004c0f3aed79eb82c7e0f1e018bba83d4133975d0ffd05f935bd7c46'
ACTOR_PIN = 'fcc3cff5fa6b4cf3a89974c75a66912cdac4a518fc3235e3cf130e81d600a928'
ORIGINAL = {'contracts.py': '17f2a3bcc65dc9fc0252c7165d85ebd9ddff3ef0c498e01b65483c6a1df16a02',
    'prepare.py': 'b3db3134709286ea273336bc2298fbd10ea16bb8ca591a0c1f979c46dcfc8924',
    'deploy.py': '00f05b65fb58a7bedf9b08a882b060c369c9a49ccec3fa35f58385a24bad012e',
    'runtime_probe.py': '6b5c0ec9d6980b047913ef9ef4bd5317f432dff38dab620e01b74f043c6ca2d1'}
FAILED = {'review/rollback-1790848200794886605.json': '967f672a52b27f05ec49fb3214647449a13b27aa9a379121feba4ba419a6c72f',
    'review/runtime-exit.json': 'dd4fb97001d4e9e6192221a4cef1fcd790a2de92ee7600a2c479e35b22b6e0c8',
    'review/runtime.stderr': 'f8a3b785c7c77080a46584afdd9ee2e297e657b023e46da8b39991646871eddd',
    'review/runtime.stdout': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'review/deployment-attempt.json': '6a679e2eb24334802a78a1f951b4e574f37eb1b673a57f12927692dccf223397',
    'review/runtime-attempt.json': '466d6018ffe9b21321eb74788ca99fe0366e62ff28500afb45aba3c2b952c436'}
FLOOR = 4294967296
STATUS = 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS'


def require(ok, why):
    if not ok:
        raise ValueError('recovery_r6:' + why)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


def raw(path, bound=2097152):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(bound + 1)
    require(len(body) <= bound, 'read_bound')
    return body


def reference(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(raw(path))}


def exclusive(path, value):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'own_run_custody')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(value if isinstance(value, bytes) else encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def original():
    require(sha(raw(DEPLOY / 'review/manifest.json')) == SOURCE_PIN, 'unchanged_57_source_manifest')
    require(sha(raw(DEPLOY / 'accepted/actor-receipt.json')) == ACTOR_PIN, 'unchanged_57_actor')
    for name, pin in ORIGINAL.items():
        require(sha(raw(DEPLOY / name)) == pin, 'unchanged_57_helper:' + name)
    sys.path.insert(0, str(DEPLOY))
    for name in ('contracts', 'prepare'):
        require(name not in sys.modules, 'clean_helper_interpreter:' + name)
    spec = importlib.util.spec_from_file_location('_qualified_57_deploy', DEPLOY / 'deploy.py')
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def failed_custody():
    for name, pin in FAILED.items():
        require(sha(raw(DEPLOY / name)) == pin, 'failed_history_immutable:' + name)
    rollback = json.loads(raw(DEPLOY / 'review/rollback-1790848200794886605.json'))
    require(rollback['status'] == 'AFFECTED_CODE_AND_OWNERS_RESTORED'
        and rollback['database_restored'] is False and rollback['recovery_errors'] == {}
        and rollback['health']['status'] == 'ok' and rollback['writes_started'] is True, 'exact_restored_rollback')
    exit_record = json.loads(raw(DEPLOY / 'review/runtime-exit.json'))
    require(exit_record['returncode'] == 1 and exit_record['timeout'] is False
        and exit_record['no_retry'] is True
        and exit_record['stdout'] == reference(DEPLOY / 'review/runtime.stdout')
        and exit_record['stderr'] == reference(DEPLOY / 'review/runtime.stderr'), 'actual_failed_exit')
    require(b"ModuleNotFoundError: No module named 'numpy'" in raw(DEPLOY / 'review/runtime.stderr'), 'specific_dependency_failure')
    require(not (DEPLOY / 'runtime-review/manifest.json').exists()
        and not (DEPLOY / 'review/deployment.json').exists(), 'no_prior_success_runtime_or_commit')


def interpreter(path, pin):
    require(path.is_absolute() and '..' not in path.parts and path.is_file() and os.access(path, os.X_OK),
        'Main_selected_existing_interpreter')
    real = path.resolve(strict=True)
    require(sha(raw(real, 67108864)) == pin, 'existing_interpreter_binary_pin')
    return {'invoked_path': str(path), 'real_path': str(real), 'sha256': pin}


def capture(label, command, env):
    out, err = HERE / 'run' / (label + '.stdout'), HERE / 'run' / (label + '.stderr')
    out.parent.mkdir(parents=True, exist_ok=True)
    require(out.resolve() == out and err.resolve() == err, 'physical_streams')
    pending = None
    with out.open('xb') as stdout, err.open('xb') as stderr:
        try:
            result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=240, env=env)
            outcome = {'returncode': result.returncode, 'timeout': False}
        except subprocess.TimeoutExpired:
            outcome = {'returncode': None, 'timeout': True}
        except BaseException as error:
            outcome = {'returncode': None, 'timeout': False, 'exception': type(error).__name__}
            pending = error
        stdout.flush(); stderr.flush()
        os.fsync(stdout.fileno()); os.fsync(stderr.fileno())
    exit_path = HERE / 'run' / (label + '-exit.json')
    exclusive(exit_path, dict(outcome, stdout=reference(out), stderr=reference(err), no_retry=True,
        command=command, model_calls=0))
    if pending is not None:
        raise pending
    require(outcome == {'returncode': 0, 'timeout': False}, 'failed_' + label + '_preserve_custody')
    return exit_path, json.loads(raw(out))


def preflight_command(python):
    # Exact retained source factory, original baseline Root/loader, all24 imports.
    # No policy migration resolution, API call, package, registry or model operation.
    script = (
        "import hashlib,json,platform,types;from pathlib import Path;"
        "import numpy,pandas;"
        "root=Path('/opt/quant-fabric');"
        "base=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17';"
        "p=base/'successor-intake-r34/installed_sources34.py';b=p.read_bytes();"
        "assert hashlib.sha256(b).hexdigest()=='a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211';"
        "m=types.ModuleType('original_factory_preflight');m.__file__=str(p);exec(compile(b,str(p),'exec'),m.__dict__);"
        "F,proof=m.installed(root,base/'predecessor-source-r35/review/manifest.json',"
        "'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0');"
        "assert len(proof['source_pins'])==24;"
        "a=json.loads(m.bounded(root,str((base/'successor-intake-r34/grammar-propagation-r4/deployment/accepted/actor-receipt.json').relative_to(root)),"
        "'fcc3cff5fa6b4cf3a89974c75a66912cdac4a518fc3235e3cf130e81d600a928'));"
        "signed=json.loads(m.bounded(root,a['signature']['path'],a['signature']['sha256']));"
        "assert proof['active_root_sha256']==signed['active_root_sha256'];"
        "print(json.dumps(dict(status='EXISTING_FT_BASELINE24_IMPORTS_PASS',python=platform.python_version(),"
        "numpy=numpy.__version__,pandas=pandas.__version__,source=proof['source_manifest'],"
        "loaded_source_count=len(proof['source_pins']),active_root_sha256=proof['active_root_sha256'],model_calls=0)))")
    return [str(python), '-B', '-c', script]


def validate_preflight(proof):
    require(proof['status'] == 'EXISTING_FT_BASELINE24_IMPORTS_PASS'
        and proof['python'] == '3.11.15' and proof['numpy'] == '2.4.6' and proof['pandas'] == '3.0.5'
        and proof['loaded_source_count'] == 24 and proof['model_calls'] == 0
        and proof['source'] == {'path': str((BASE / 'predecessor-source-r35/review/manifest.json').relative_to(ROOT)),
            'sha256': 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'}
        and type(proof['active_root_sha256']) is str and len(proof['active_root_sha256']) == 64
        and all(c in '0123456789abcdef' for c in proof['active_root_sha256']),
        'actual_existing_FT_dependencies_and_Core')


def run_command(D, U, python):
    command = D.probe_command(U)
    require(command[0] == str(ROOT / '06_services/cloud-hub-api/venv/bin/python'), 'only_interpreter_override')
    command[0] = str(python)
    require(command[-1] == '--' and str(DEPLOY / 'runtime_probe.py') in command, 'unchanged_qualified_owner_entry')
    return command


def commit(U, R, manifest, actor, probe, proof, health, py):
    runtime_path = DEPLOY / 'runtime-review/manifest.json'
    target = HERE / 'run/deployment.json'
    require(not runtime_path.exists() and not target.exists(), 'unique_runtime_receipt')
    require(proof['status'] == STATUS and proof['verify_only'] is False and proof['dispatch'] is False
        and proof['raw_evidence_unchanged'] is True and proof['material_reopen_enabled'] is False
        and proof['source_manifest'] == U.ref(DEPLOY / 'review/manifest.json')
        and proof['model_calls'] == 0 and proof['economic_executions'] == 0
        and health['status'] == 'ok', 'actual_same_qualified_probe')
    candidate = proof['prospective_reopen']
    require(ROOT / candidate['path'] == DEPLOY / 'runtime/reopen-descriptor.json', 'same_owner_reopen_output')
    U.checked(candidate)
    receipt = {'status': 'DEPLOYED_HELD_PENDING_INDEPENDENT_RUNTIME_ACCEPTANCE',
        'manifest': U.ref(DEPLOY / 'review/manifest.json'), 'qualification': U.ref(actor),
        'probe': U.ref(probe), 'health': health, 'owners': U.owner_observation(R),
        'at': datetime.now(timezone.utc).isoformat(), 'historical_observation_only': True,
        'requires_current_pointer_and_pins': True, 'material_reopen_enabled': False,
        'database_restored': False, 'model_calls': 0, 'economic_executions': 0, 'dispatch': False,
        'changed_source_count': 6, 'launcher_count': 4,
        'receiver_source_factory_dependency': manifest['receiver_source_factory_dependency'],
        'recovery_helper': reference(Path(__file__).resolve()), 'interpreter': py}
    body = encoded(receipt)
    receipt_ref = {'path': str(target.relative_to(ROOT)), 'sha256': sha(body)}
    runtime = dict(manifest, manifest_id=manifest['manifest_id'] + '-runtime-recovery-r6',
        qualification_manifest=U.ref(DEPLOY / 'review/manifest.json'),
        qualification_acceptance=U.ref(actor), qualification=U.ref(actor),
        actual_probe=U.ref(probe), deployment=receipt_ref, reopen_candidate=candidate,
        current_deployment_state='HELD_REQUIRES_INDEPENDENT_RUNTIME_ACCEPTANCE',
        requires_final_deployment_receipt_identity=True, historical_runtime_probe_passed=True,
        recovery_layer={'helper': reference(Path(__file__).resolve()), 'interpreter': py,
            'prior_failed_files_preserved': True, 'new_native_purpose': False, 'model_calls': 0})
    runtime.pop('candidate_deployed', None)
    actor_body = json.loads(U.raw(actor))
    extra = [Path(__file__).resolve(), HERE / 'test_recovery.py', HERE / 'tests.raw.txt', HERE / 'README.md',
        *[DEPLOY / name for name in FAILED], actor,
        ROOT / actor_body['signature']['path'], ROOT / actor_body['registry_readback']['path'],
        ROOT / candidate['path'], *[p for p in sorted((HERE / 'run').iterdir()) if p.is_file()]]
    rows = [*manifest['files'], dict(**receipt_ref, bytes=len(body)),
        *[dict(**U.ref(path), bytes=len(U.raw(path))) for path in extra]]
    seen = {}
    for row in rows:
        require(row['path'] not in seen or seen[row['path']] == row, 'no_conflicting_runtime_refs')
        seen[row['path']] = row
    require(len(seen) <= 128, 'same_driver_manifest_bound')
    runtime['files'] = list(seen.values())
    # The original H58 target has never existed: create it once, never replace.
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    with runtime_path.open('xb') as stream:
        stream.write(encoded(runtime)); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(runtime_path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    exclusive(target, body)
    return {'runtime_manifest': U.ref(runtime_path), 'deployment': receipt_ref, 'held': True}


def main():
    require(sys.platform == 'linux' and HERE == EXPECTED and HERE.resolve() == HERE, 'Main_actual_Hub_only')
    parser = argparse.ArgumentParser()
    parser.add_argument('--python', type=Path, required=True)
    parser.add_argument('--python-sha256', required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    D = original()
    P, U = D.helpers()
    R = U.retained_helpers()
    R.OUT = HERE / 'run'
    actor = DEPLOY / 'accepted/actor-receipt.json'
    failed_custody()
    plan = D.transition(U, P, actor, ACTOR_PIN)
    py = interpreter(args.python, args.python_sha256)
    D.require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, '4GiB_floor')
    P.quiescent(U, R)
    if args.check_only:
        print(json.dumps({'restored_CAS_verified': True, 'deployed': False,
            'interpreter_import_preflight': 'REQUIRED_AT_RUN_NOT_CLAIMED', 'interpreter': py}))
        return
    registry = ROOT / '09_configs/research_programs_v1.json'
    manifest, changed, before, after, migration = plan
    old, started = {}, False
    owner_stop_attempted = False
    with ExitStack() as locks:
        for path in D.lock_paths():
            stream = locks.enter_context(path.open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        failed_custody()
        require(D.transition(U, P, actor, ACTOR_PIN) == plan, 'fenced_restored_all24_four_launchers_registry')
        require(not (HERE / 'run/attempt.json').exists(), 'sole_separate_attempt_no_retry')
        exclusive(HERE / 'run/attempt.json', {'source57': U.ref(DEPLOY / 'review/manifest.json'),
            'qualification57': U.ref(actor), 'interpreter': py, 'retry_of_native': False,
            'old_failure': U.ref(DEPLOY / 'review/rollback-1790848200794886605.json'), 'no_retry': True})
        env = dict(os.environ, PYTHONPATH=str(ROOT / '10_scripts'))
        try:
            P.quiescent(U, R)
            require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, 'fenced_4GiB_floor')
            preflight, imported = capture('preflight', preflight_command(args.python), env)
            validate_preflight(imported)
            require(interpreter(args.python, args.python_sha256) == py, 'interpreter_unchanged')
            owner_stop_attempted = True
            R.stop_owners()
            require(D.transition(U, P, actor, ACTOR_PIN) == plan, 'post_drain_original_transition_CAS')
            require(U.raw(DEPLOY / 'accepted/consumer_migration.json') == migration, 'original_envelope_unchanged')
            old = {path: (U.raw(path), path.stat().st_mode & 0o777) for path in changed}
            started = True
            for path, body in changed.items():
                R.atomic(path, body, old[path][1])
            require(U.raw(registry) == before, 'registry_last_CAS')
            R.atomic(registry, after)
            probe, proof = capture('runtime', run_command(D, U, args.python), env)
            require(proof['status'] == STATUS and proof['dispatch'] is False
                and proof['raw_evidence_unchanged'] is True and proof['material_reopen_enabled'] is False,
                'original_qualified_probe_contract')
            failed_custody()
            R.command('systemctl', 'daemon-reload')
            health = R.start_owners_serialized(R.owner_readiness_budget())
            require(U.raw(registry) == after, 'held_pointer_after_restart')
            result = commit(U, R, manifest, actor, probe, proof, health, py)
        except BaseException as error:
            if owner_stop_attempted:
                D.guarded_recovery(U, R, old, changed, registry, before, after, started, error)
            raise
    print(json.dumps(result))


if __name__ == '__main__':
    main()
