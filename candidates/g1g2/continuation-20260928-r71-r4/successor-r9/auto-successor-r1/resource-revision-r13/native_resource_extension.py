"""Explicit Owner-authorized extension of the existing protected native budget."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE = BASE / 'resource-revision-r13'
STATE = ROOT / '09_configs/research_settlement_receiver_state'
EVENT = STATE / '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
REVISION = STATE / 'resource-revisions/r13-20260930/revision.json'
PREVIOUS = STATE / 'resource-revisions/r12-20260930/revision.json'
PREVIOUS_PIN = '01faddbb0549cafdf9aba8bde93d35855df91bb880e3f97f6ed8a1fd389f7d14'
MANIFEST = BASE / 'finite-migration-r13/review-r13/manifest.json'
MANIFEST_PIN = '7b06ec4cc8584d608cfc4d092ac7ee0f72b23e8096007fb3ff7595075688b312'
SCOPE_PIN = 'd49f1c47a717689c47bb6552b5e6730d06e76c0f0b4ad0709a3dd3a6823960c1'
SOURCE_PIN = '388c3ca7ac1189917b81c828cb880c849a91296f8c3d83c0a3fcdc9d6858a1b8'
CONFIG_PIN = 'ac41a2b743b23b5d1936ea9411754da7789ef7380517a613278ef7511e4ebd6f'
RUNNER_PIN = '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'
RUNS = {'eligibility': 'consumer-migration-r13-qual',
        'runtime': 'consumer-migration-r13-runtime-qual'}
INPUT_NAMES = ('native_resource_extension.py', 'provider_preflight.py',
               'native-invocation.json', 'OPERATING_PROFILE_SOP-2.15.md',
               'baseline-config.json', 'qualification_mechanics.py',
               'request-eligibility.txt', 'request-runtime.txt',
               'research_settlement_runner_r1.py')


def checked(path, pin=None):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('physical_input_bound:' + str(path))
    data = path.read_bytes()
    if pin is not None and hashlib.sha256(data).hexdigest() != pin:
        raise ValueError('input_identity:' + str(path))
    return data


def reference(path):
    return {'path': str(path.relative_to(ROOT)),
            'sha256': hashlib.sha256(checked(path)).hexdigest()}


def load_runner():
    sys.path.insert(0, str(ROOT / '10_scripts'))
    baseline = HERE / 'baseline-config.json'
    config = json.loads(checked(baseline if baseline.exists() else ROOT / '09_configs/research_settlement_receiver.json', CONFIG_PIN))
    for ref in config['pinned_inputs']:
        checked(ROOT / ref['path'], ref['sha256'])
    spec = importlib.util.spec_from_loader('existing_immutable_native_capture_runner', loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(HERE / 'research_settlement_runner_r1.py')
    exec(compile(checked(HERE / 'research_settlement_runner_r1.py', RUNNER_PIN), module.__file__, 'exec'), module.__dict__)
    if not callable(getattr(module, 'reserve_native', None)):
        raise ValueError('installed_reservation_interface_missing')
    return module, config


def availability():
    spec = importlib.util.spec_from_file_location('existing_provider_preflight', HERE / 'provider_preflight.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.inspect_balance()


def native_inventory(root):
    paths = sorted((root / '09_configs/research_settlement_receiver_state').rglob('launch-intent.json'))
    if len(paths) > 128:
        raise ValueError('native_inventory_bound')
    return {str(path.relative_to(root)): reference(path) for path in paths
            if str(json.loads(checked(path)).get('unit', '')).startswith('qf-native-')}


def historical_timeout(root, row, intent_value, execution, now):
    """Consume Main's immutable terminal evidence, never recast timeout as success.

    Main supplies row['terminal_reconciliation'] = {'path': ..., 'sha256': ...},
    and includes that exact reference in the frozen R13 manifest files. The JSON
    record uses native_terminal_reconciliation_v1, intent/receipt references,
    native_unit (with .service), native_deadline_at/observed_at aware ISO times,
    systemd {ActiveState, ExecMainStatus, ExecMainCode}, active_jobs [],
    terminal_status TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE, acceptance false,
    native_retry_allowed false. No live command is called by this validator.
    """
    unit = 'qf-native-consumer-migration-r11-qual'
    expected_intent = EVENT / 'repairs/consumer-migration-r11/native-attempts/acceptor/launch-intent.json'
    if (intent_value.get('unit') != unit
            or row['intent']['path'] != str(expected_intent.relative_to(ROOT))
            or execution.get('reason') != 'timeout'
            or type(execution.get('native_exit_code')) is not int
            or execution['native_exit_code'] != -9):
        raise ValueError('historical_timeout_subject_or_exit')
    ref = row.get('terminal_reconciliation')
    if not isinstance(ref, dict) or set(ref) != {'path', 'sha256'}:
        raise ValueError('historical_timeout_terminal_reference_required')
    relative = Path(ref['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('historical_timeout_terminal_reference_scope')
    manifest = json.loads(checked(MANIFEST, MANIFEST_PIN))
    matches = [value for value in manifest.get('files', []) if value.get('path') == ref['path']]
    if len(matches) != 1 or matches[0].get('sha256') != ref['sha256']:
        raise ValueError('historical_timeout_terminal_manifest_binding')
    record = json.loads(checked(root / relative, ref['sha256']))
    if (record.get('schema_version') != 'native_terminal_reconciliation_v1'
            or record.get('intent') != row['intent'] or record.get('receipt') != row['receipt']
            or record.get('native_unit') != unit + '.service'):
        raise ValueError('historical_timeout_terminal_subject_binding')
    props = record.get('systemd', {})
    if (props.get('ActiveState') not in ('inactive', 'failed')
            or type(props.get('ExecMainStatus')) is not int or props['ExecMainStatus'] != 124
            or type(props.get('ExecMainCode')) is not int or props['ExecMainCode'] != 1
            or record.get('active_jobs') != []):
        raise ValueError('historical_timeout_systemd_not_terminal')
    deadline = datetime.fromisoformat(record['native_deadline_at'])
    observed = datetime.fromisoformat(record['observed_at'])
    if deadline.tzinfo is None or observed.tzinfo is None or not deadline < observed <= now:
        raise ValueError('historical_timeout_observation_before_deadline_or_future')
    if (record.get('terminal_status') != 'TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE'
            or record.get('acceptance') is not False
            or record.get('native_retry_allowed') is not False):
        raise ValueError('historical_timeout_failure_cannot_be_promoted')


def validate_revision(root, revision, now, allow_expired=False):
    if len(MANIFEST_PIN) != 64 or any(c not in '0123456789abcdef' for c in MANIFEST_PIN):
        raise ValueError('r13_manifest_pin_pending_main_freeze')
    if revision.get('schema_version') != 'native_resource_extension_v2':
        raise ValueError('resource_revision_schema')
    if revision.get('source') != {'path': str((HERE / 'RECEIVED.txt').relative_to(ROOT)), 'sha256': SOURCE_PIN}:
        raise ValueError('owner_source_identity')
    checked(root / revision['source']['path'], SOURCE_PIN)
    if revision.get('baseline_config') != {'path': str((HERE / 'baseline-config.json').relative_to(ROOT)), 'sha256': CONFIG_PIN}:
        raise ValueError('original_config_identity')
    config = json.loads(checked(root / revision['baseline_config']['path'], CONFIG_PIN))
    if config['authorization']['native_max_calls'] != 6:
        raise ValueError('baseline_native_budget')
    limits = revision.get('limits')
    if limits != {'historical_debits': 11, 'additional_calls': 2, 'global_total': 13,
                  'parallel': 1, 'paid_retries': 0, 'max_turns': 48, 'per_native_seconds': 450}:
        raise ValueError('bounded_resource_limits')
    if revision.get('supersedes_unused_purpose') != {
            'revision': reference(PREVIOUS), 'purpose': 'consumer-migration-r12-runtime-qual',
            'debit_status': 'NEVER_RESERVED_NOT_REFUNDED'}:
        raise ValueError('resource_revision_predecessor_binding')
    checked(PREVIOUS, PREVIOUS_PIN)
    old_runtime = EVENT / 'repairs/consumer-migration-r12-runtime/native-attempts/acceptor/launch-intent.json'
    if old_runtime.exists():
        raise ValueError('superseded_runtime_has_debit')
    expiry = datetime.fromisoformat(revision['expires_at'])
    created = datetime.fromisoformat(revision['at'])
    if created.tzinfo is None or created > now or expiry.tzinfo is None or expiry > created + timedelta(hours=6) or expiry > datetime.fromisoformat(config['expires_at']) or (now >= expiry and not allow_expired):
        raise ValueError('resource_revision_expired_or_extended')
    if revision.get('purposes') != RUNS or revision.get('manifest') != {'path': str(MANIFEST.relative_to(ROOT)), 'sha256': MANIFEST_PIN}:
        raise ValueError('resource_revision_purpose')
    checked(root / revision['manifest']['path'], MANIFEST_PIN)
    expected_inputs = {str((HERE / name).relative_to(ROOT)) for name in INPUT_NAMES}
    expected_inputs.add(str((BASE / 'finite-migration-r13/deploy_accepted.py').relative_to(ROOT)))
    supplied_inputs = [ref['path'] for ref in revision['runtime_inputs']]
    if len(supplied_inputs) != len(expected_inputs) or set(supplied_inputs) != expected_inputs:
        raise ValueError('resource_runtime_input_closure')
    for ref in revision['runtime_inputs']:
        checked(root / ref['path'], ref['sha256'])
    historical = revision['historical_debits']
    if len(historical) != 11 or len({row['intent']['path'] for row in historical}) != 11:
        raise ValueError('historical_debit_count')
    for row in historical:
        intent_value = json.loads(checked(root / row['intent']['path'], row['intent']['sha256']))
        receipt = json.loads(checked(root / row['receipt']['path'], row['receipt']['sha256']))
        execution = receipt['execution']
        binding = receipt.get('binding', {})
        if receipt.get('schema') != 'native-run/v1' or binding.get('run_id') != str(intent_value.get('unit', '')).removeprefix('qf-native-') or binding.get('authorization_ref') != intent_value.get('authorization_ref') or binding.get('source_id') != 'existing-hermes-governance-acceptor' or binding.get('task_id') != 'CODEX-QUANT-ROOT-ASCENT-20260909':
            raise ValueError('historical_capture_subject_binding')
        if execution.get('origin') != 'observed_process' or execution.get('raw_complete') is not True:
            raise ValueError('historical_process_not_observed_terminal')
        if execution.get('reason') == 'timeout':
            historical_timeout(root, row, intent_value, execution, now)
        elif execution.get('reason') != 'exited':
            raise ValueError('historical_process_not_observed_terminal')
        if type(execution.get('native_exit_code')) is not int:
            raise ValueError('historical_terminal_missing')
    # An unknown or renamed debit cannot disappear into a new budget namespace.
    inventory = native_inventory(root)
    original = {row['intent']['path'] for row in historical}
    extras = set(inventory) - original
    allowed = {str((EVENT / 'repairs' / run.removesuffix('-qual') /
                    'native-attempts/acceptor/launch-intent.json').relative_to(ROOT))
               for run in RUNS.values()}
    if not original <= set(inventory) or not extras <= allowed or len(inventory) > 13:
        raise ValueError('global_native_inventory_conflict')
    for rel in extras:
        value = json.loads(checked(root / rel))
        run = next(run for run in RUNS.values() if ('/repairs/' + run.removesuffix('-qual') + '/') in rel)
        if value.get('unit') != 'qf-native-' + run or value.get('authorization_ref') != 'manifest-sha256:' + MANIFEST_PIN:
            raise ValueError('extra_native_intent_binding')
        if value.get('resource_revision') != reference(REVISION):
            raise ValueError('extra_native_resource_revision_identity')
    return config, inventory


def require_quiet(phase, observe=False):
    text = subprocess.run(['systemctl', 'list-units', 'qf-native-*', 'qf-settlement-*',
        '--state=active,activating,deactivating', '--no-legend', '--plain', '--no-pager'],
        check=True, capture_output=True, text=True, timeout=5).stdout
    own_wrapper = 'qf-settlement-r13-resource-' + phase + '.service'
    own_native = 'qf-native-' + RUNS[phase] + '.service'
    allowed = {own_wrapper} | ({own_native} if observe else set())
    if any(line.split()[0] not in allowed for line in text.splitlines() if line.split()):
        raise ValueError('other_native_or_settlement_work_in_flight')
    jobs = subprocess.run(['systemctl', 'list-jobs', '--no-legend', '--plain', '--no-pager'],
        check=True, capture_output=True, text=True, timeout=5).stdout
    for line in jobs.splitlines():
        columns = line.split()
        if len(columns) > 1 and columns[1].startswith(('qf-native-', 'qf-settlement-')):
            if columns[1] not in allowed:
                raise ValueError('other_native_or_settlement_job_queued')


def manifest_checked(path):
    manifest = json.loads(checked(MANIFEST, MANIFEST_PIN))
    matches = [ref for ref in manifest['files'] if ref['path'] == str(path.relative_to(ROOT))]
    if len(matches) != 1:
        raise ValueError('missing_original_manifest_pin:' + str(path))
    return checked(path, matches[0]['sha256'])


def prepare():
    runner, config = load_runner()
    checked(HERE / 'RECEIVED.txt', SOURCE_PIN)
    checked(MANIFEST, MANIFEST_PIN)
    if REVISION.exists():
        revision = json.loads(checked(REVISION))
        validate_revision(ROOT, revision, datetime.now(timezone.utc))
        print(json.dumps({'status': 'EXISTING_REVISION_REUSED', 'revision': reference(REVISION)}))
        return
    require_quiet('eligibility')
    initial = availability()
    runner.R.freeze(HERE / 'baseline-config.json', checked(ROOT / '09_configs/research_settlement_receiver.json', CONFIG_PIN))
    history_path = MANIFEST.parent / 'native-quiescence-history.json'
    history = json.loads(manifest_checked(history_path))['attempts']
    template = json.loads(checked(ROOT / config['acceptor_invocation']['path'], config['acceptor_invocation']['sha256']))
    args = template['args']
    args[args.index('--run-budget') + 1] = '450'
    args[args.index('--max-turns') + 1] = '48'
    args[args.index('--timeout') + 1] = '480'
    index = next(i for i, value in enumerate(args) if value.startswith('--property=RuntimeMaxSec='))
    args[index] = '--property=RuntimeMaxSec=510'
    runner.R.freeze(HERE / 'native-invocation.json', {'args': args,
        'original_template': config['acceptor_invocation'], 'permission_changes': False,
        'purpose': 'R13 scoped repair qualification and separately gated postdeployment review'})
    runner.R.freeze(HERE / 'provider-availability.json', initial)
    manifest_checked(BASE / 'finite-migration-r13/deploy_accepted.py')
    expiry = min(datetime.fromisoformat(config['expires_at']), datetime.now(timezone.utc) + timedelta(hours=6))
    revision = {'schema_version': 'native_resource_extension_v2',
        'at': runner.R.now(), 'expires_at': expiry.isoformat(),
        'source': reference(HERE / 'RECEIVED.txt'),
        'baseline_config': reference(HERE / 'baseline-config.json'),
        'manifest': reference(MANIFEST), 'historical_debits': history,
        'limits': {'historical_debits': 11, 'additional_calls': 2, 'global_total': 13,
                   'parallel': 1, 'paid_retries': 0, 'max_turns': 48, 'per_native_seconds': 450},
        'supersedes_unused_purpose': {'revision': reference(PREVIOUS),
            'purpose': 'consumer-migration-r12-runtime-qual', 'debit_status': 'NEVER_RESERVED_NOT_REFUNDED'},
        'purposes': RUNS, 'research_allocation': False, 'authority_or_criteria_changed': False,
        'runtime_inputs': [reference(HERE / name) for name in INPUT_NAMES] +
            [reference(BASE / 'finite-migration-r13/deploy_accepted.py')],
        'provider_availability': reference(HERE / 'provider-availability.json'),
        'original_config_and_predecessors_modified': False}
    with runner.R.locked(STATE / '.lock'):
        validate_revision(ROOT, revision, datetime.now(timezone.utc))
        REVISION.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        runner.R.freeze(REVISION, revision)
    runner.R.freeze(HERE / 'resource-revision-receipt.json', {'revision': reference(REVISION),
        'source': revision['source'], 'debits_kept': 11, 'no_refund_or_reset': True,
        'deployed_for_new_native_entry': True, 'qualification_acceptance': False})
    print(json.dumps({'status': 'BOUNDED_REVISION_PREPARED', 'revision': reference(REVISION)}))


def run(phase, observe):
    runner, _ = load_runner()
    revision = json.loads(checked(REVISION))
    config, _ = validate_revision(ROOT, revision, datetime.now(timezone.utc), allow_expired=observe)
    run_id = RUNS[phase]
    control = EVENT / 'repairs' / run_id.removesuffix('-qual')
    report = BASE / ('independent-consumer-review-r13' if phase == 'eligibility' else 'independent-runtime-review-r13')
    request_file = HERE / ('request-' + phase + '.txt')
    request = checked(request_file).decode()
    if len(request.encode()) > 24000:
        raise ValueError('review_request_transport_bound')
    intent = control / 'native-attempts/acceptor/launch-intent.json'
    if intent.exists() and not observe:
        raise ValueError('attempt_exists_observe_only_no_relaunch')
    if observe and not intent.exists():
        raise ValueError('observe_requires_existing_attempt')
    phase_pins = []
    if phase == 'runtime':
        phase_pins.append(reference(MANIFEST.parent / 'deployment.json'))
        deployed = json.loads(checked(MANIFEST.parent / 'deployment.json', phase_pins[0]['sha256']))
        if deployed.get('status') != 'DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE' or deployed.get('manifest_sha256') != MANIFEST_PIN:
            raise ValueError('runtime_review_before_successful_deployment')
        migration = json.loads(checked(ROOT / deployed['migration']['path'], deployed['migration']['sha256']))
        phase_pins.append(deployed['migration'])
        spec = importlib.util.spec_from_file_location('frozen_r13_acceptance_reader', BASE / 'finite-migration-r13/deploy_accepted.py')
        verifier = importlib.util.module_from_spec(spec)
        exec(compile(manifest_checked(Path(spec.origin)), spec.origin, 'exec'), verifier.__dict__)
        scope_path = MANIFEST.parent / 'consumer_migration_scope.json'
        scope = json.loads(checked(scope_path, SCOPE_PIN))
        phase_pins.append({'path': str(scope_path.relative_to(ROOT)), 'sha256': SCOPE_PIN})
        accepted = migration['acceptance']
        verifier.trusted_acceptance(ROOT / accepted['path'], accepted['sha256'], scope)
        envelope = json.loads(checked(ROOT / accepted['path'], accepted['sha256']))
        signature_ref = envelope['signature']
        signature = json.loads(checked(ROOT / signature_ref['path'], signature_ref['sha256']))
        protected = [str(ROOT / accepted['path']), str(ROOT / signature_ref['path'])]
        phase_pins.extend((accepted, signature_ref))
        identity = signature['delivery_identity']
        if len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('original_acceptance_delivery_identity')
        snapshots = ROOT / '15_hub_acceptance/review_snapshots'
        for label in ('p0', 'p1', 'p2'):
            snapshot = snapshots / (identity + '.' + label + '.json')
            checked(snapshot)
            protected.append(str(snapshot))
        checked(ROOT / '09_configs/research_settlement_receiver.json', deployed['receiver_config_sha256'])
        phase_pins.append({'path': '09_configs/research_settlement_receiver.json', 'sha256': deployed['receiver_config_sha256']})
        template = json.loads(checked(HERE / 'native-invocation.json'))
        template['args'].insert(template['args'].index('/usr/bin/env'),
            '--property=ReadOnlyPaths=' + ' '.join(protected))
        runner.R.freeze(HERE / 'runtime-native-invocation.json', template)
        template_ref = reference(HERE / 'runtime-native-invocation.json')
    else:
        checked(ROOT / '09_configs/research_settlement_receiver.json', CONFIG_PIN)
        phase_pins.append({'path': '09_configs/research_settlement_receiver.json', 'sha256': CONFIG_PIN})
        template_ref = reference(HERE / 'native-invocation.json')
    original_window = runner.check_native_window

    def phase_cas():
        for ref in phase_pins:
            checked(ROOT / ref['path'], ref['sha256'])

    def revised_window(directory):
        original_window(directory)
        phase_cas()
        validate_revision(ROOT, revision, datetime.now(timezone.utc))

    def revised_reservation(root, directory, path, value):
        with runner.R.locked(STATE / '.native-call-reservations.lock'):
            phase_cas()
            _, inventory = validate_revision(root, revision, datetime.now(timezone.utc), allow_expired=observe)
            if path != intent or value['unit'] != 'qf-native-' + run_id:
                raise ValueError('resource_revision_attempt_identity')
            if value['authorization_ref'] != 'manifest-sha256:' + MANIFEST_PIN:
                raise ValueError('resource_revision_subject_binding')
            if path.exists():
                if json.loads(checked(path)) != value:
                    # The existing at timestamp differs on observation; bind identity only.
                    old = json.loads(checked(path))
                    if any(old.get(k) != value.get(k) for k in ('unit', 'authorization_ref', 'status')):
                        raise ValueError('existing_native_intent_identity')
                return False
            require_quiet(phase)
            if len(inventory) >= 13:
                raise ValueError('revised_native_total_exhausted')
            snapshot = availability()
            runner.R.freeze(control / 'provider-availability-before-call.json', snapshot)
            runner.R.freeze(path, dict(value, resource_revision=reference(REVISION)))
            return True

    runner.reserve_native = revised_reservation
    runner.check_native_window = revised_window
    report.mkdir(parents=True, exist_ok=True)
    with runner.R.locked(STATE / '.lock'):
        phase_cas()
        require_quiet(phase, observe=observe)
        runner.protected(ROOT, control)
        config_bytes = checked(HERE / 'baseline-config.json', CONFIG_PIN)
        runner.R.freeze(control / 'config.json', config_bytes)
        runner.R.freeze(control / 'received.json', {'config_sha256': runner.R.sha(config_bytes),
            'resource_revision': reference(REVISION), 'request': reference(request_file),
            'manifest': reference(MANIFEST), 'builder_initiated_engineering_review': True,
            'automatic_research_successor_proof': False})
        runner.R.freeze(report / 'resource-binding.json', json.loads(checked(control / 'received.json')))
        try:
            receipt, final = runner.native(ROOT, report, template_ref, request,
                'manifest-sha256:' + MANIFEST_PIN, run_id, max_turns=48, control_dir=control)
            result = {'status': 'NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE', 'receipt': reference(receipt),
                      'native_final': final, 'resource_revision': reference(REVISION)}
        except Exception as exc:
            result = {'status': getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'),
                      'error': type(exc).__name__ + ':' + str(exc)[:1500],
                      'resource_revision': reference(REVISION), 'paid_retry': False,
                      'qualification_acceptance': False}
        runner.R.freeze(control / ('observation-' + str(__import__('time').time_ns()) + '.json'), result)
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('prepare', 'run'))
    parser.add_argument('--phase', choices=tuple(RUNS), default='eligibility')
    parser.add_argument('--observe', action='store_true')
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare()
    else:
        run(args.phase, args.observe)
