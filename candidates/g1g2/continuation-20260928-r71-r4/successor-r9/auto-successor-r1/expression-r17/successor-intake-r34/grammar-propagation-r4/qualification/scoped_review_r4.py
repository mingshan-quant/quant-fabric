"""Two bounded delta reviews, with the original sandbox and durable historical debits."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import time
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
INTAKE = HERE.parents[1]
STATE = ROOT / '09_configs/research_settlement_receiver_state'
CONTROL = STATE / 'scoped-reviews-grammar-propagation-r4'
PRIOR_RESOURCE = CONTROL / 'resource-v2.json'
PRIOR_RESOURCE_PIN = 'a8ed982d928742ce0653007af21485bbbce710708fc67e95f077b2f48512ae96'
RESOURCE = CONTROL / 'resource-v3.json'
EXPECTED_HERE = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
    'g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/'
    'successor-intake-r34/grammar-propagation-r4/qualification')
SOURCE35 = INTAKE.parent / 'predecessor-source-r35/review/manifest.json'
SOURCE35_PIN = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'
UPPER = INTAKE / 'receiver-freeze-r2/active-config.preimage.json'
UPPER_PIN = 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
LIMITS = dict(historical_debits=56, additional_calls=2, global_total=58,
              parallel=1, paid_retries=0, max_turns=40, run_seconds=450, timeout=480)
PHASES = {'qualification': ('grammar-propagation-r4-qualification-qual',
                            HERE.parent / 'deployment/review/manifest.json'),
          'runtime': ('grammar-propagation-r4-runtime-qual',
                      HERE.parent / 'deployment/runtime-review/manifest.json')}
_SOURCE_PROOF = None

def require(ok, reason):
    if not ok:
        raise ValueError('scoped_grammar_review:' + reason)

def module(path, pin):
    require(path.is_relative_to(ROOT / '04_reports') and path.resolve() == path
            and path.is_file() and path.stat().st_size <= 2097152,
            'physical_module')
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin, 'module_identity')
    mod = types.ModuleType('_scoped_grammar_' + path.stem)
    mod.__file__ = str(path)
    exec(compile(data, str(path), 'exec', dont_inherit=True), mod.__dict__)
    return mod

def helpers():
    require(ROOT == Path('/opt/quant-fabric') and ROOT.resolve() == ROOT
        and HERE == EXPECTED_HERE and HERE.resolve() == HERE
        and Path(__file__).resolve() == HERE / 'scoped_review_r4.py', 'actual_report_namespace')
    guard = module(INTAKE / 'bounded_receiver_resource34_r2.py',
        '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee')
    relay = module(INTAKE / 'relay-continuation-r37/research_settlement_relay_r37.py',
        '3cdd5e05e80b36623bee8263ab8714e1fcc1bcdd5ac0816a6a78a9022f2f16d1')
    runner = module(INTAKE / 'runner-fresh-process-r36/research_settlement_runner_r36.py',
        '798245536b904c13b25ce047eaf7617093563f94bfef33d876adf0e229991c1a')
    runner.R = relay
    original = guard.module(ROOT, dict(path=str(guard.ORIGINAL_GUARD), sha256=guard.ORIGINAL_GUARD_SHA))
    return guard, relay, runner, original

def authenticate_current_source(manifest_path, manifest_sha):
    global _SOURCE_PROOF
    factory = module(INTAKE / 'installed_sources34.py',
        'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
    if _SOURCE_PROOF is None:
        _, proof = factory.installed(ROOT, manifest_path, manifest_sha)
        _SOURCE_PROOF = proof
    else:
        require(_SOURCE_PROOF['source_manifest'] == dict(
            path=str(manifest_path.relative_to(ROOT)), sha256=manifest_sha), 'same_process_source_binding')
        proof = factory.recheck(ROOT, _SOURCE_PROOF)
    return proof

def intent(phase):
    return CONTROL / PHASES[phase][0] / 'native-attempts/acceptor/launch-intent.json'

def prepare():
    guard, _, _, original = helpers()
    require(not RESOURCE.exists(), 'prepare_once')
    upper_ref = guard.reference(ROOT, UPPER)
    require(upper_ref['sha256'] == UPPER_PIN, 'original_upper_config')
    upper = guard.decode(guard.checked(ROOT, upper_ref))
    require(upper['authorization']['source'] == guard.OWNER_REF
        and upper['authorization']['mission'] == guard.MISSION, 'continuing_owner_source')
    guard.checked(ROOT, guard.OWNER_REF)
    authenticate_current_source(SOURCE35, SOURCE35_PIN)
    inventory = original.inventory(ROOT)
    require(len(inventory) == 56, 'exact_56_preserved_debits')
    now = datetime.now(timezone.utc)
    prior_ref = guard.reference(ROOT, PRIOR_RESOURCE)
    require(prior_ref['sha256'] == PRIOR_RESOURCE_PIN, 'prepared_prior_preserved')
    prior = guard.decode(guard.checked(ROOT, prior_ref))
    require(prior['limits'] == LIMITS and prior['upper_config'] == upper_ref
        and prior['owner_source'] == guard.OWNER_REF
        and all(not intent(phase).exists() for phase in PHASES), 'unlaunched_revision_only')
    deadline = datetime.fromisoformat(prior['expires_at'])
    require(now < deadline, 'upper_delegation_window')
    require(CONTROL.stat().st_mode & 0o777 == 0o700, 'protected_control')
    value = dict(schema_version='same_mission_delta_review_resource_v2',
        mission=guard.MISSION, created_at=prior['created_at'], expires_at=deadline.isoformat(),
        revised_at=now.isoformat(), prior_prepared_resource=prior_ref,
        owner_source=guard.OWNER_REF, upper_config=upper_ref,
        limits=LIMITS, historical_intents=[guard.reference(ROOT, ROOT / name)
                                         for name in sorted(inventory)],
        purposes={phase: dict(run_id=run, target_path=str(path.relative_to(ROOT)),
                    request_path=str((HERE / (phase + '-request.txt')).relative_to(ROOT)))
                  for phase, (run, path) in PHASES.items()},
        runtime=guard.reference(ROOT, Path(__file__).resolve()),
        quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
        native_sandbox_unchanged=True, historical_charges_retained=True,
        automatic_retry=False, economic_allocation=False, refund=False, refill=False)
    guard.freeze(RESOURCE, value)
    guard.freeze(HERE / 'resource-v3-readback.json', value)
    print(json.dumps(dict(resource=guard.reference(ROOT, RESOURCE), limits=LIMITS, paid_calls=0)))

def validate(phase, observe=False):
    guard, relay, runner, original = helpers()
    value = guard.decode(guard.raw(RESOURCE))
    require(value['schema_version'] == 'same_mission_delta_review_resource_v2'
        and value['mission'] == guard.MISSION and value['limits'] == LIMITS
        and value['runtime'] == guard.reference(ROOT, Path(__file__).resolve())
        and value['owner_source'] == guard.OWNER_REF
        and value['upper_config'] == dict(path=str(UPPER.relative_to(ROOT)), sha256=UPPER_PIN)
        and value['native_sandbox_unchanged'] is True and value['historical_charges_retained'] is True
        and all(value[k] is False for k in ('automatic_retry','economic_allocation','refund','refill')),
        'exact_frozen_resource')
    prior_ref = value['prior_prepared_resource']
    require(prior_ref == dict(path=str(PRIOR_RESOURCE.relative_to(ROOT)), sha256=PRIOR_RESOURCE_PIN),
        'immutable_prepared_revision')
    prior = guard.decode(guard.checked(ROOT, prior_ref))
    require(value['created_at'] == prior['created_at'] and value['expires_at'] == prior['expires_at']
        and value['historical_intents'] == prior['historical_intents']
        and value['purposes'] == prior['purposes'] and prior['limits'] == LIMITS,
        'no_new_time_or_debit_capacity')
    upper = guard.decode(guard.checked(ROOT, value['upper_config']))
    guard.checked(ROOT, value['owner_source'])
    now = datetime.now(timezone.utc)
    created, expires = map(datetime.fromisoformat, (value['created_at'], value['expires_at']))
    require(created <= now and created < expires <= created + timedelta(hours=4)
        and expires <= datetime.fromisoformat(upper['expires_at'])
        and (observe or now < expires), 'finite_time_window')
    expected_purposes = {key: dict(run_id=run, target_path=str(path.relative_to(ROOT)),
        request_path=str((HERE / (key + '-request.txt')).relative_to(ROOT)))
        for key, (run, path) in PHASES.items()}
    require(value['purposes'] == expected_purposes, 'unique_declared_purposes')
    history = {ref['path'] for ref in value['historical_intents']}
    require(len(history) == len(value['historical_intents']) == 56, 'history_uniqueness')
    for ref in value['historical_intents']:
        guard.checked(ROOT, ref)
    inventory = original.inventory(ROOT)
    planned = {str(intent(key).relative_to(ROOT)) for key in PHASES}
    require(not history & planned and history <= set(inventory)
        and set(inventory) - history <= planned and len(inventory) <= 58,
        'bounded_global_inventory')
    run, target = PHASES[phase]
    require(target == EXPECTED_HERE.parent / 'deployment' /
        ('review' if phase == 'qualification' else 'runtime-review') / 'manifest.json'
        and target.resolve() == target, 'exact_target_namespace')
    target_ref = guard.reference(ROOT, target)
    manifest = guard.decode(guard.checked(ROOT, target_ref))
    require(manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY'
        and manifest['scoped_review_resource'] == value
        and manifest['scoped_review_resource_reference'] == guard.reference(ROOT, RESOURCE),
        'target_resource_binding')
    for row in manifest['files']:
        raw = guard.checked(ROOT, {k: row[k] for k in ('path','sha256')})
        require(type(row['bytes']) is int and row['bytes'] == len(raw), 'file_identity')
    require(1 <= len(manifest['files']) <= 128
        and len({row['path'] for row in manifest['files']}) == len(manifest['files']), 'manifest_bound')
    request_ref = guard.reference(ROOT, HERE / (phase + '-request.txt'))
    require(any({k: row[k] for k in ('path','sha256')} == request_ref for row in manifest['files']),
        'signed_request_in_target')
    require(any({k: row[k] for k in ('path','sha256')} == value['runtime'] for row in manifest['files']),
        'driver_bound_to_target')
    source_ref = (manifest['prior_manifest'] if phase == 'qualification'
                  else manifest['qualification_manifest'])
    if phase == 'qualification':
        require(source_ref == dict(path=str(SOURCE35.relative_to(ROOT)), sha256=SOURCE35_PIN),
            'exact_prequalification_source35')
    else:
        require(source_ref == guard.reference(ROOT, PHASES['qualification'][1]),
            'exact_new_qualification_manifest')
    source_proof = authenticate_current_source(ROOT / source_ref['path'], source_ref['sha256'])
    expected_pins = manifest['consumer_migration_scope'][
        'original_source_pins' if phase == 'qualification' else 'replacement_source_pins']
    require(source_proof['source_manifest'] == source_ref and source_proof['source_pins'] == expected_pins,
        'exact_authenticated_source_closure')
    if phase == 'runtime':
        require(intent('qualification').exists(), 'prior_qualification_attempt_retained')
        qualification = guard.decode(guard.checked(ROOT, manifest['qualification']))
        require(set(qualification) == {'schema_version','signature','registry_readback'}
            and qualification['schema_version'] == 'research_supply_migration_acceptance_v1'
            and qualification['signature'] == source_proof['signature'],
                'real_qualification_receipt_required')
        factory = module(INTAKE / 'installed_sources34.py',
            'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211')
        identity = module(ROOT / factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
        h, accepted_reader = identity.original(ROOT)
        registry = identity.authority_registry(ROOT, {'original_source_pins': factory.ORIGINAL_AUTHORITY})
        signature, canonical_event_bytes = accepted_reader._accepted(h, registry, ROOT, ROOT / source_ref['path'])
        event_bytes = guard.checked(ROOT, qualification['registry_readback'])
        require(signature == source_proof['signature']
            and hashlib.sha256(canonical_event_bytes).hexdigest() == source_proof['registry_event_sha256']
            and guard.decode(event_bytes) == guard.decode(canonical_event_bytes)
            and guard.decode(event_bytes)['event_id'] == source_proof['registry_event_id'],
            'exact_qualification_registry_event')
        qualified = guard.decode(guard.checked(ROOT, source_ref))
        require(all(manifest[key] == qualified[key] for key in (
            'consumer_migration_scope', 'consumer_owner_scope', 'original_source_pins',
            'candidate_sources', 'launcher_plan', 'scoped_review_resource',
            'scoped_review_resource_reference', 'history_unchanged')),
            'runtime_qualified_delta_unchanged')
    return guard, relay, runner, value, target_ref, request_ref

def run(phase, observe=False):
    guard, relay, runner, value, target_ref, request_ref = validate(phase, observe)
    run_id, _ = PHASES[phase]
    folder = HERE / 'native' / phase
    template_ref = guard.NATIVE_TEMPLATE
    args_template = guard.decode(guard.checked(ROOT, template_ref))['args'].copy()
    for flag, wanted in (('--max-turns','40'),('--run-budget','450'),('--timeout','480')):
        require(args_template.count(flag) == 1, 'bounded_template_flag')
        args_template[args_template.index(flag) + 1] = wanted
    request = guard.checked(ROOT, request_ref).decode('utf-8')
    authorization = 'manifest-sha256:' + target_ref['sha256']
    args, unit = runner.inline_arguments(ROOT, folder, args_template, request, authorization, run_id, 40)
    invocation = dict(args=args, template=template_ref, request_sha256=relay.sha(request.encode()),
                      automatic_from_settlement=False)
    if not observe:
        with relay.locked(STATE / '.native-call-reservations.lock'):
            _, _, _, locked_value, locked_target, locked_request = validate(phase)
            require((locked_value, locked_target, locked_request) == (value, target_ref, request_ref),
                'fenced_invocation_snapshot_changed')
            require(not intent(phase).exists(), 'never_repeat_paid_delta_review')
            guard.quiet({'purposes': {'acceptor': {'wrapper_unit': 'qf-grammar-review-r4.service'}}}, 'acceptor')
            _, _, _, last_value, last_target, last_request = validate(phase)
            require((last_value, last_target, last_request) == (value, target_ref, request_ref)
                and guard.checked(ROOT, request_ref).decode('utf-8') == request
                and guard.checked(ROOT, template_ref) == guard.checked(ROOT, guard.NATIVE_TEMPLATE),
                'quiescent_invocation_snapshot_changed')
            folder.mkdir(parents=True, exist_ok=False)
            guard.freeze(folder / 'request.txt', request.encode())
            guard.freeze(folder / 'invocation.json', invocation)
            guard.freeze(intent(phase).parent / 'invocation.json', invocation)
            guard.freeze(intent(phase), dict(at=relay.now(), unit=unit, authorization_ref=authorization,
                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', resource_revision=guard.reference(ROOT, RESOURCE)))
            submitted = subprocess.run(args, capture_output=True, text=True, timeout=20)
            guard.freeze(folder / 'submission.json', dict(exit_code=submitted.returncode,
                stdout=submitted.stdout[-4000:], stderr=submitted.stderr[-4000:]))
            require(submitted.returncode == 0, 'submission_failure_preserved')
    else:
        require(intent(phase).exists() and guard.decode(guard.raw(folder / 'invocation.json')) == invocation,
                'observe_exact_existing_request')
    deadline = time.monotonic() + 510
    while not list((folder / 'capture').glob('*/*/receipt.json')):
        require(time.monotonic() < deadline, 'capture_pending_observation_only')
        state = subprocess.run(['systemctl','is-active',unit+'.service'], capture_output=True, text=True, timeout=8)
        require(state.stdout.strip() in {'active','activating','deactivating'}, 'native_ended_no_capture')
        time.sleep(3)
    receipt, result, proof = runner.inline_capture(ROOT, folder, invocation)
    guard.freeze(folder / 'capture-proof.json', proof)
    outcome = dict(status='NATIVE_SUCCESS_NOT_ACCEPTANCE' if proof['native_success'] else 'NATIVE_FAILURE_PRESERVED',
        receipt=guard.reference(ROOT, receipt), independent_text=result['text'] if result else None,
        signature_checked=False, automatic_retry=False, registration=False)
    guard.freeze(folder / 'outcome.json', outcome)
    print(json.dumps(outcome, ensure_ascii=False))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare','validate','run','observe'))
    parser.add_argument('--phase', choices=tuple(PHASES), default='qualification')
    args = parser.parse_args()
    if args.mode == 'prepare':
        prepare()
    elif args.mode == 'validate':
        _, _, _, value, target, _ = validate(args.phase)
        print(json.dumps(dict(valid=True, resource=value, target=target, paid_calls=0)))
    else:
        run(args.phase, args.mode == 'observe')
