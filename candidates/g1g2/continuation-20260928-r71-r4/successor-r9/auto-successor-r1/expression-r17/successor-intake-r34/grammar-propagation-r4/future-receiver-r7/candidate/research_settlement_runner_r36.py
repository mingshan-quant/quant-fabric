"""Finite native governance continuation. No model output is an allocation by itself."""
import argparse
from datetime import datetime, timezone
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, '/opt/quant-fabric/10_scripts')

FRESH_PHASES = {'event', 'prepare', 'current', 'pack', 'adapter-prepare', 'adapter-register'}
SIDE_EFFECT_PHASES = {'adapter-signature-baseline', 'adapter-accepted'}
INLINE_TRANSPORT = 'literal_argv_v1'
EPOCH_TRANSPORT = 'literal_argv_epoch_r5_v1'
HERMES_INLINE_EXECUTABLE = '/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged/venv/bin/hermes'
PHASE_TIMEOUT_SECONDS = 60
PHASE_MAX_ATTEMPTS = 3
BASE_RUNNER_SHA256 = '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'
SOURCE_CONTINUATION_DIRECTORY = 'receiver-source-r34'

R37_SHA256 = 'db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22'
R = None

C = None

PROTECTED_STATE = '09_configs/research_settlement_receiver_state'


def inline_mode(config):
    if 'receiving_epoch' in config:
        return ('receiving_continuation' not in config
                and config['receiving_epoch'].get('schema_version') == 'settlement_receiving_epoch_r5_v1'
                and config.get('native_query_transport') == EPOCH_TRANSPORT)
    return config.get('native_query_transport') == INLINE_TRANSPORT and 'receiving_continuation' in config


def bound_event_ref(root, config, directory):
    return (reference(root, directory / 'event.json') if 'receiving_epoch' in config
            else config['receiving_continuation']['original_event'])


def bound_run_prefix(config, event):
    value = event['event_id'][:20]
    return value if 'receiving_epoch' in config else value + '-' + SOURCE_CONTINUATION_DIRECTORY


class RecoveryPending(RuntimeError):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status


def protected(root, path):
    base = R.physical(root, PROTECTED_STATE)
    R.require(R.STATE == PROTECTED_STATE and path.is_relative_to(base)
              and path != base and path.resolve() == path, 'protected_receiver_state_required')
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    R.require(base.stat().st_mode & 0o777 == 0o700, 'protected_receiver_state_mode')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def check_native_window(directory):
    frozen = R.raw(directory / 'config.json')
    received = R.decode(R.raw(directory / 'received.json'))
    R.require(received['config_sha256'] == R.sha(frozen), 'receiver_request_identity')
    config = R.decode(frozen)
    expires = datetime.fromisoformat(config['expires_at'])
    R.require(expires.tzinfo is not None, 'timezone_required')
    if datetime.now(timezone.utc) >= expires:
        raise RecoveryPending('RECEIVER_WINDOW_EXPIRED_NO_NEW_NATIVE', 'frozen_receiver_resource_window')


def reserve_native(root, directory, intent, value):
    """The protected launch intent is the debit, including unknown submissions."""
    base = root / PROTECTED_STATE
    with R.locked(base / '.native-call-reservations.lock'):
        if intent.exists():
            return False
        check_native_window(directory)
        config = R.decode(R.raw(directory / 'config.json'))
        authorization = config['authorization']
        R.require(type(authorization['native_max_calls']) is int
                  and authorization['native_max_calls'] == 6
                  and authorization['automatic_paid_retries'] == 0
                  and authorization['parallel'] == 1, 'unchanged_native_authorization')
        intents = sorted([*base.glob('*/native-attempts/*/launch-intent.json'),
                          *base.glob('*/repairs/*/native-attempts/*/launch-intent.json')])
        R.require(len(intents) <= 128, 'native_intent_inventory_bound')
        for path in intents:
            R.raw(path)
        if len(intents) >= authorization['native_max_calls']:
            raise RecoveryPending('NATIVE_TOTAL_EXHAUSTED', 'all_durable_intents_including_unknown_are_charged')
        R.freeze(intent, value)
        return True


def module(root, ref, name):
    data = R.checked(root, ref)
    spec = importlib.util.spec_from_loader(name, loader=None)
    value = importlib.util.module_from_spec(spec)
    value.__file__ = str(root / ref['path'])
    exec(compile(data, value.__file__, 'exec'), value.__dict__)
    return value


_original_native_window = check_native_window


def checked_interfaces(root, config):
    for key in ('choices_contract', 'operating_resource_guard',
                'intake_helper', 'qualification_adapter', 'release', 'engineering_manifest',
                'policy_template'):
        R.require(key in config and config[key] in config['pinned_inputs'], 'explicit_interface_pin:' + key)
        R.checked(root, config[key])
    # The signed resource revision binds its manifest/config without a self-hash cycle.
    R.checked(root, config['operating_resource_revision'])


def configure_interfaces(root, config):
    """Retain the actual R16 typed-choice and operating-resource hook contract."""
    global C, reserve_native, check_native_window
    checked_interfaces(root, config)
    C = module(root, config['choices_contract'], 'configured_typed_choices')
    guard = module(root, config['operating_resource_guard'], 'configured_operating_resource_guard')
    pending = []

    def reservation(root, directory, intent, value):
        frozen = R.decode(R.raw(directory / 'config.json'))
        R.require(frozen == config, 'resource_exact_frozen_config')
        result = guard.reserve(root, directory, intent, value, frozen['operating_resource_revision'])
        pending[:] = [intent, value]
        return result

    def window(directory):
        _original_native_window(directory)
        frozen = R.decode(R.raw(directory / 'config.json'))
        R.require(frozen == config, 'resource_exact_frozen_config')
        if pending and 'receiving_continuation' in config:
            R.continuation_context(root, config, directory / 'provenance.json',
                                   for_admission=True, require_intent=True)
        if pending and 'receiving_epoch' in config:
            R.epoch_context(root, config, directory, for_admission=True, require_intent=True)
        guard.validate(root, frozen['operating_resource_revision'])
        if pending:
            guard.submission_window(root, directory, pending[0], pending[1],
                                    frozen['operating_resource_revision'])

    reserve_native = reservation
    check_native_window = window


def reference(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': R.sha(R.raw(path))}


def bootstrap_relay(root, config):
    """Only a reviewed runner-embedded relay pin can execute before authority."""
    global R
    def require(ok, reason):
        if not ok:
            raise ValueError('runner36_bootstrap:' + reason)
    ref = config['relay']
    require(set(ref) == {'path', 'sha256'} and ref in config['pinned_inputs'],
            'explicit_relay_pin')
    rel = Path(ref['path'])
    path = root / rel
    require(root.is_absolute() and root.resolve() == root and not rel.is_absolute()
            and '..' not in rel.parts and path.resolve() == path
            and path.is_relative_to(root / '04_reports')
            and path.name == 'research_settlement_relay_r37.py',
            'exact_versioned_relay_path')
    require(path.is_file() and path.stat().st_size <= 2097152, 'relay_file_bound')
    data = path.read_bytes()
    require(len(data) <= 2097152 and hashlib.sha256(data).hexdigest() == ref['sha256']
            == R37_SHA256, 'reviewed_relay_version')
    if R is not None:
        require(Path(R.__file__) == path and R.sha(R.raw(path)) == ref['sha256'],
                'parent_child_exact_relay')
        return
    spec = importlib.util.spec_from_loader('runner36_configured_relay37', loader=None)
    relay = importlib.util.module_from_spec(spec)
    relay.__file__ = str(path)
    exec(compile(data, str(path), 'exec', dont_inherit=True), relay.__dict__)
    require(relay.ROOT == root and relay.CONTINUATION == SOURCE_CONTINUATION_DIRECTORY
            and relay.CONTINUATION_SCHEMA == 'settlement_receiving_continuation37_v1'
            and callable(relay.continuation_context), 'relay_protocol')
    R = relay


def bootstrap_json(path):
    """Non-executing bounded parser used before selecting the relay."""
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('runner36_bootstrap:physical_json')
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('runner36_bootstrap:duplicate_json_key')
            value[key] = item
        return value
    def reject(_):
        raise ValueError('runner36_bootstrap:nonfinite_json')
    return json.loads(path.read_bytes(), object_pairs_hook=unique, parse_constant=reject)


def source_continuation_context(root, directory, config, event, report):
    """Reserved R37 handoff. No unsigned or guessed protocol can authorize work."""
    if 'receiving_continuation' in config:
        original, actual, frozen, proof = R.continuation_context(
            root, config, directory / 'provenance.json', for_admission=False, require_intent=True)
        R.require(actual == directory and frozen == event
                  and not (directory / 'event.json').exists(), 'receiving_original_event_only')
        R.require(report == R.physical(root, config['reports']) / event['event_id']
                  / SOURCE_CONTINUATION_DIRECTORY and report.resolve() == report,
                  'receiving_report_scope')
        return original, reference(root, Path(__file__).resolve())
    original = directory.parent.parent
    R.require(root == R.ROOT and root.resolve() == root
              and directory == original / 'repairs' / SOURCE_CONTINUATION_DIRECTORY
              and original.parent == root / PROTECTED_STATE
              and original.name == event['event_id']
              and directory.resolve() == directory, 'source_continuation_exact_scope')
    R.require(R.raw(directory / 'event.json') == R.raw(original / 'event.json')
              and R.decode(R.raw(directory / 'event.json')) == event,
              'source_continuation_faithful_event_copy')
    frozen = R.raw(directory / 'config.json')
    received = R.decode(R.raw(directory / 'received.json'))
    R.require(R.decode(frozen) == config and received['config_sha256'] == R.sha(frozen)
              and received['event_id'] == event['event_id'],
              'source_continuation_new_received_binding')
    R.require(report == R.physical(root, config['reports']) / event['event_id'],
              'source_continuation_report_scope')
    # R37's concrete lineage protocol and independently signed scope are not
    # available yet. Neither a historical summary nor repair-r1 authorizes this.
    raise RecoveryPending('SOURCE_CONTINUATION_INTERFACE_PENDING',
                          'R37_exact_lineage_and_original_signed_scope_required_no_native')


def phase_context(root, directory, config, event, report, *, validated_context=None):
    """Only exact frozen config and protected event lineage can enter a child."""
    R.require(root == R.ROOT and root.resolve() == root, 'phase_root_identity')
    protected(root, directory)
    if 'receiving_epoch' in config:
        if validated_context is None:
            observe = any((directory / 'native-attempts' / role / 'launch-intent.json').exists()
                          for role in ('governance', 'acceptor'))
            context = R.epoch_context(root, config, directory, for_admission=not observe, require_intent=True)
            R.require(context['event'] == event, 'epoch_phase_event')
        else:
            R.require(validated_context == context_identity(root, directory, config, event, report),
                      'epoch_isolated_context')
        R.require(directory.parent == root / PROTECTED_STATE
                  and directory.name == event['event_id']
                  and report == R.physical(root, config['reports']) / event['event_id']
                  and R.decode(R.raw(directory / 'event.json')) == event, 'epoch_phase_scope')
        self_ref = reference(root, Path(__file__).resolve())
        R.require(config['runner'] == self_ref and config['relay'] == reference(root, Path(R.__file__)),
                  'epoch_phase_sources')
        checked_interfaces(root, config)
        for ref in config['pinned_inputs']:
            R.checked(root, ref)
        return directory, self_ref
    original = directory
    if directory.parent.name == 'repairs':
        if directory.name == SOURCE_CONTINUATION_DIRECTORY:
            if 'receiving_continuation' not in config:
                return source_continuation_context(root, directory, config, event, report)
            if validated_context is None:
                original, self_ref = source_continuation_context(root, directory, config, event, report)
            else:
                original = R.physical(root, config['receiving_continuation']['original_event']['path']).parent
                self_ref = reference(root, Path(__file__).resolve())
                R.require(validated_context == context_identity(root, directory, config, event, report),
                          'isolated_context_exact_binding')
            R.require(config['runner'] == self_ref and self_ref in config['pinned_inputs'],
                      'reviewed_versioned_phase_runner')
            R.require(config['relay'] == reference(root, Path(R.__file__)), 'phase_relay_identity')
            for ref in config['pinned_inputs']:
                R.checked(root, ref)
            checked_interfaces(root, config)
            return original, self_ref
        R.require(directory.name == 'repair-r1', 'phase_repair_scope')
        original = directory.parent.parent
    R.require(original.parent == root / PROTECTED_STATE
              and original.name == event['event_id'], 'phase_event_scope')
    R.require(R.decode(R.raw(original / 'event.json')) == event, 'phase_frozen_event')
    frozen = R.raw(directory / 'config.json')
    received = R.decode(R.raw(directory / 'received.json'))
    R.require(R.decode(frozen) == config and received['config_sha256'] == R.sha(frozen)
              and received['event_id'] == event['event_id'], 'receiver_request_identity')
    expected_report = R.physical(root, config['reports']) / event['event_id']
    authority_config = config
    if original != directory:
        expected_report /= 'repair-r1'
        instruction = R.decode(R.raw(directory / 'instruction.json'))
        authority_config = R.decode(R.checked(root, instruction['active_config']))
    R.require(report == expected_report and report.resolve() == report, 'phase_report_scope')
    self_ref = reference(root, Path(__file__).resolve())
    R.require(authority_config['runner'] == self_ref
              and self_ref in authority_config['pinned_inputs'], 'reviewed_versioned_phase_runner')
    for ref in config['pinned_inputs']:
        R.checked(root, ref)
    checked_interfaces(root, config)
    return original, self_ref


def context_identity(root, directory, config, event, report):
    if 'receiving_epoch' in config:
        return dict(directory=str(directory), report=str(report), event=event,
                    config=reference(root, directory / 'config.json'), epoch=config['receiving_epoch'],
                    provenance=reference(root, directory / 'provenance.json'),
                    received=reference(root, directory / 'received.json'),
                    intent=reference(root, directory / 'launch-intent.json'),
                    relay=config['relay'], runner=config['runner'])
    return dict(directory=str(directory), report=str(report), event=event,
                config=reference(root, directory / 'config.json'),
                original_event=config['receiving_continuation']['original_event'],
                original_received=config['receiving_continuation']['original_received'],
                provenance=reference(root, directory / 'provenance.json'),
                received=reference(root, directory / 'received.json'),
                intent=reference(root, directory / 'launch-intent.json'),
                relay=config['relay'], runner=config['runner'])


def isolated_context(request, request_sha, payload, config, event):
    """Authenticate in an exec'd process without preloading the helper closure."""
    root, directory, report = map(Path, (payload['root'], payload['directory'], payload['report']))
    expected = context_identity(root, directory, config, event, report)
    R.freeze(request.parent / 'authority-intent.json',
             dict(request_sha256=request_sha, binding=expected, no_automatic_retry=True))
    args = [sys.executable, '-B', str(Path(__file__).resolve()), '--check-receiving-context',
            str(request), '--request-sha256', request_sha]
    with (request.parent / 'authority.stdout').open('xb') as stdout, (request.parent / 'authority.stderr').open('xb') as stderr:
        try:
            result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                    timeout=PHASE_TIMEOUT_SECONDS)
            code, error = result.returncode, None
        except (OSError, subprocess.TimeoutExpired) as exc:
            code, error = None, type(exc).__name__
        for stream in (stdout, stderr):
            stream.flush()
            os.fsync(stream.fileno())
    R.freeze(request.parent / 'authority-exit.json', dict(returncode=code, error=error))
    R.require(code == 0 and error is None, 'isolated_receiving_authority_failure')
    result = R.decode(R.raw(request.parent / 'authority-result.json'))
    R.require(result == dict(request_sha256=request_sha, binding=expected)
              and R.raw(request) == R.encoded(payload), 'isolated_receiving_authority_binding')
    return expected


def fresh_phase(root, directory, config, event, report, phase, *, receipt=None):
    """One finite child per invocation; custody is durable before it can act."""
    R.require(phase in FRESH_PHASES | SIDE_EFFECT_PHASES and (receipt is not None) == (phase == 'pack'),
              'finite_phase_operation')
    original, self_ref = phase_context(root, directory, config, event, report)
    base = protected(root, directory / 'fresh-phases' / phase)
    # No loop retries an operation. The original wrapper has two recovery slots.
    prior = sorted(base.glob('attempt-*'))
    R.require(len(prior) < PHASE_MAX_ATTEMPTS
              and [p.name for p in prior] == ['attempt-' + str(i) for i in range(1, len(prior) + 1)],
              'finite_phase_attempt_bound')
    attempt = base / ('attempt-' + str(len(prior) + 1))
    attempt.mkdir(mode=0o700)
    payload = dict(schema_version='runner_fresh_phase36_v1', root=str(root),
        directory=str(directory), report=str(report), operation=phase,
        config=reference(root, directory / 'config.json'),
        event=reference(root, original / 'event.json'), runner=self_ref)
    if 'receiving_continuation' in config:
        payload.update(relay=config['relay'],
                       provenance=reference(root, directory / 'provenance.json'),
                       original_received=config['receiving_continuation']['original_received'])
        if phase == 'adapter-register':
            payload['registration_intent'] = reference(root, directory / 'registration-intent.json')
    if 'receiving_epoch' in config:
        payload.update(relay=config['relay'], epoch=config['receiving_epoch'],
                       provenance=reference(root, directory / 'provenance.json'))
        if phase == 'adapter-register':
            payload['registration_intent'] = reference(root, directory / 'registration-intent.json')
    if receipt is not None:
        payload['receipt'] = reference(root, receipt)
    if phase == 'adapter-accepted':
        payload['side_effect_intent'] = reference(root, directory / 'side-effect-intent.json')
    request = attempt / 'request.json'
    R.freeze(request, payload)
    request_sha = R.sha(R.raw(request))
    args = [sys.executable, '-B', str(Path(__file__).resolve()),
            '--fresh-phase', str(request), '--request-sha256', request_sha]
    R.freeze(attempt / 'launch-intent.json', dict(args=args, request_sha256=request_sha,
             status='ATTEMPT_MAY_HAVE_EFFECTS_NO_AUTOMATIC_RETRY', timeout_seconds=PHASE_TIMEOUT_SECONDS))
    for parent in (base, base.parent, directory):
        fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    child = None
    timed_out = False
    error = None
    returncode = None
    # Files, not unbounded in-memory pipes; the child also caps file/CPU/memory use.
    with (attempt / 'stdout.raw').open('xb') as stdout, (attempt / 'stderr.raw').open('xb') as stderr:
        try:
            child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                     start_new_session=True)
            R.freeze(attempt / 'started.json', dict(pid=child.pid, at=R.now()))
            try:
                returncode = child.wait(timeout=PHASE_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                timed_out = True
                import signal
                os.killpg(child.pid, signal.SIGKILL)
                returncode = child.wait()
        except OSError as exc:
            error = type(exc).__name__ + ':' + str(exc)
        finally:
            if child is not None and child.poll() is None:
                import signal
                os.killpg(child.pid, signal.SIGKILL)
                returncode = child.wait()
            stdout.flush()
            stderr.flush()
            os.fsync(stdout.fileno())
            os.fsync(stderr.fileno())
    R.freeze(attempt / 'exit.json', dict(returncode=returncode, timed_out=timed_out,
             error=error, stdout=reference(root, attempt / 'stdout.raw'),
             stderr=reference(root, attempt / 'stderr.raw'), no_automatic_retry=True))
    if error is not None or timed_out or returncode != 0:
        status = 'REGISTRATION_OUTCOME_UNKNOWN' if phase == 'adapter-register' else 'FRESH_PHASE_OUTCOME_NOT_ESTABLISHED'
        raise RecoveryPending(status, phase + ':exit=' + str(returncode) + ':timeout=' + str(timed_out))
    result = R.decode(R.raw(attempt / 'result.json'))
    R.require(set(result) == {'operation', 'request_sha256', 'result'}
              and result['operation'] == phase and result['request_sha256'] == request_sha,
              'phase_result_identity')
    R.require(R.raw(request) == R.encoded(payload), 'phase_request_changed')
    phase_context(root, directory, config, event, report)
    return result['result']


def phase_worker(request, request_sha):
    """Fresh interpreter, real helper/adapter, one install boundary, no native."""
    import resource
    limits = [(resource.RLIMIT_CPU, 45), (resource.RLIMIT_FSIZE, 2 * 1024 * 1024)]
    if sys.platform == 'linux':
        limits.append((resource.RLIMIT_AS, 512 * 1024 * 1024))
    for limit, cap in limits:
        soft, hard = resource.getrlimit(limit)
        for inherited in (soft, hard):
            if inherited != resource.RLIM_INFINITY:
                cap = min(cap, inherited)
        resource.setrlimit(limit, (cap, cap))
    data = R.raw(request)
    R.require(R.sha(data) == request_sha, 'phase_request_hash')
    payload = R.decode(data)
    phase = payload['operation']
    R.require(phase in FRESH_PHASES | SIDE_EFFECT_PHASES and payload['schema_version'] == 'runner_fresh_phase36_v1',
              'finite_phase_operation')
    R.require(set(payload) == {'schema_version', 'root', 'directory', 'report', 'operation',
                              'config', 'event', 'runner'} | ({'receipt'} if phase == 'pack' else set())
              | ({'epoch', 'relay', 'provenance'} if 'epoch' in payload else
                 {'relay', 'provenance', 'original_received'} if 'provenance' in payload else set())
              | ({'registration_intent'} if 'provenance' in payload and phase == 'adapter-register' else set())
              | ({'side_effect_intent'} if phase == 'adapter-accepted' else set()),
              'phase_request_fields')
    root, directory, report = map(Path, (payload['root'], payload['directory'], payload['report']))
    R.require(request.resolve() == request and request.parent.parent ==
              directory / 'fresh-phases' / phase and request.name == 'request.json'
              and request.parent.name in {'attempt-1', 'attempt-2', 'attempt-3'}, 'phase_request_scope')
    config = R.decode(R.checked(root, payload['config']))
    event = R.decode(R.checked(root, payload['event']))
    validation = None
    if 'receiving_continuation' in config:
        R.require(payload.get('relay') == config['relay']
                  == reference(root, Path(R.__file__))
                  and payload.get('provenance') == reference(root, directory / 'provenance.json')
                  and payload.get('original_received') == config['receiving_continuation']['original_received'],
                  'phase_continuation_request_binding')
        validation = isolated_context(request, request_sha, payload, config, event)
    if 'receiving_epoch' in config:
        R.require(payload.get('epoch') == config['receiving_epoch']
                  and payload.get('relay') == config['relay'] == reference(root, Path(R.__file__))
                  and payload.get('provenance') == reference(root, directory / 'provenance.json'),
                  'epoch_phase_request_binding')
        validation = isolated_context(request, request_sha, payload, config, event)
    original, self_ref = phase_context(root, directory, config, event, report, validated_context=validation)
    R.require(payload['runner'] == self_ref
              and payload['config'] == reference(root, directory / 'config.json')
              and payload['event'] == reference(root, original / 'event.json'), 'phase_lineage_binding')
    if phase == 'adapter-register' and validation is not None:
        R.require(payload['registration_intent'] == reference(root, directory / 'registration-intent.json'),
                  'phase_registration_intent_binding')
        R.checked(root, payload['registration_intent'])
    R.freeze(request.parent / 'result-pending.json',
             dict(operation=phase, request_sha256=request_sha, outcome='NOT_ESTABLISHED'))
    intake_path = report / 'intake/intake.json'
    packed_path = report / 'intake/native/packing-receipt.json'
    if phase in {'current', 'pack'}:
        intake = R.decode(R.raw(intake_path))
        R.require(intake['release'] == config['release']
                  and intake['helper_sha256'] == config['intake_helper']['sha256']
                  and intake['reviewed_policy_template'] == config['policy_template']
                  == intake['skeletons']['policy']['template'], 'exact_config_intake_binding')
    if phase in {'event', 'prepare', 'current', 'pack'}:
        prep = module(root, config['intake_helper'], 'accepted_intake')
        if phase == 'event':
            F, _ = prep.installed(root, root / config['release']['path'], config['release']['sha256'])
            R.require(R.event(root) == event, 'settlement_changed')
            result = {'status': 'EVENT_CHECKED_NOT_AUTHORITY'}
        elif phase == 'prepare':
            engineering = R.decode(R.checked(root, config['engineering_manifest']))
            scope = engineering['finite_receiver_source_binding_v2']
            R.require(set(scope) == {'source_manifest', 'intake_helper', 'source_factory',
                                    'qualification_adapter', 'a1_qualification', 'policy_template'}
                      and scope['intake_helper'] == config['intake_helper']
                      and scope['qualification_adapter'] == config['qualification_adapter']
                      and scope['source_manifest'] == config['release']
                      and scope['policy_template'] == config['policy_template'],
                      'exact_receiver_config_binding')
            for ref in scope.values():
                R.checked(root, ref)
                rows = [row for row in engineering['files'] if row.get('path') == ref['path']]
                R.require(len(rows) == 1 and rows[0]['sha256'] == ref['sha256'],
                          'receiver_manifest_file_binding')
            R.require(prep.INSTALLED_SOURCES34_SHA256 == scope['source_factory']['sha256'],
                      'factory_helper_binding')
            R.checked(root, scope['policy_template'])
            result = prep.prepare(root, report / 'intake', root / config['release']['path'],
                config['release']['sha256'], report / 'evidence-index.json',
                R.physical(root, config['policy_template']['path']))
        elif phase == 'current':
            intake = R.decode(R.raw(intake_path))
            R.require(intake['predecessor_policy'] == event['policy'], 'event_intake_binding')
            F, _ = prep.installed(root, root / config['release']['path'], config['release']['sha256'])
            prep.current(root, F, intake)
            result = {'status': 'CURRENT_CHECKED_NOT_AUTHORITY'}
        else:
            receipt_path = R.physical(root, payload['receipt']['path'])
            R.require(receipt_path.is_relative_to(report / 'governance'), 'phase_capture_scope')
            R.checked(root, payload['receipt'])
            result = prep.pack(intake_path, R.sha(R.raw(intake_path)), report / 'intake/choices.json',
                               receipt_path, payload['receipt']['sha256'])
    else:
        adapter = module(root, config['qualification_adapter'], 'event_qualification_adapter')
        if phase in {'adapter-signature-baseline', 'adapter-accepted'}:
            result = original_side_effect_authority(root, directory, config, event, report,
                                                    adapter, phase, payload)
        elif phase == 'adapter-prepare':
            result = adapter.prepare(root, report / 'qualification', packed_path,
                                     root / config['engineering_manifest']['path'])
        else:
            inputs = R.decode(R.raw(directory / 'registration-intent.json'))
            R.require(inputs['event_id'] == event['event_id']
                      and inputs['adapter'] == config['qualification_adapter'], 'registration_replay_identity')
            for key in ('manifest', 'signature', 'independent_final'):
                R.checked(root, inputs[key])
            if (directory / 'side-effect-recovery.json').exists():
                validate_side_effect_recovery(root, report, config, event, directory)
                R.require(inputs['independent_final'] == reference(root, directory / 'side-effect-recovery.json'),
                          'side_effect_registration_receipt_exact')
            result = adapter.register(root, root / inputs['manifest']['path'],
                                      root / inputs['signature']['path'], inputs['registry_event_id'])
    # Persist the returned value before any fallible final readback. Never consume
    # it as success without the exact envelope AND the child exit record.
    R.freeze(request.parent / 'operation-result.json',
             dict(operation=phase, request_sha256=request_sha, result=result))
    R.require(R.raw(request) == data, 'phase_request_changed')
    for ref in config['pinned_inputs']:
        R.checked(root, ref)
    if validation is not None:
        R.require(validation == context_identity(root, directory, config, event, report),
                  'phase_context_changed_after_operation')
    R.freeze(request.parent / 'result.json',
             dict(operation=phase, request_sha256=request_sha, result=result))


def preserve_partial(folder):
    if not folder.exists():
        return
    files = [p for p in folder.rglob('*') if p.is_file()]
    R.require(len(files) <= 64, 'partial_artifact_bound')
    inventory = [{'path': str(p.relative_to(folder)), 'sha256': R.sha(R.raw(p))} for p in sorted(files)]
    identity = R.sha(R.encoded(inventory))
    target = folder.with_name(folder.name + '.partial-' + identity[:16])
    R.require(not target.exists(), 'repeated_partial_failure')
    folder.rename(target)
    R.freeze(target.with_name(target.name + '.custody.json'),
             {'original': str(folder), 'preserved': str(target), 'files': inventory, 'reason': 'incomplete_custody_write'})


def finish_registration(root, report, config, event, directory):
    if 'receiving_epoch' in config:
        R.epoch_context(root, config, directory, for_admission=False, require_intent=True)
        R.require((directory / 'native-attempts/acceptor/launch-intent.json').is_file()
                  and R.raw(report / 'acceptor/request.txt') == R.raw(report / 'qualification/request.txt'),
                  'epoch_register_charged_acceptor')
        if (directory / 'side-effect-recovery.json').exists():
            validate_side_effect_recovery(root, report, config, event, directory)
        else:
            _, final = recover_selected_native(root, report, config, event, directory, 'acceptor')
            R.require(R.raw(report / 'independent-final.txt') == final.encode(),
                      'epoch_independent_capture')
    if 'receiving_continuation' in config:
        R.require((directory / 'native-attempts/acceptor/launch-intent.json').is_file(),
                  'receiving_register_requires_charged_acceptor')
        R.require(R.raw(report / 'acceptor/request.txt') == R.raw(report / 'qualification/request.txt'),
                  'receiving_acceptor_request_exact')
        if (directory / 'side-effect-recovery.json').exists():
            validate_side_effect_recovery(root, report, config, event, directory)
        else:
            _, final = recover_selected_native(root, report, config, event, directory, 'acceptor',
                                              event['event_id'][:20] + '-' + SOURCE_CONTINUATION_DIRECTORY)
            R.require(R.raw(report / 'independent-final.txt') == final.encode(),
                      'receiving_independent_final_capture_exact')
    intent_path = directory / 'registration-intent.json'
    if intent_path.exists():
        inputs = R.decode(R.raw(intent_path))
        R.require(inputs['event_id'] == event['event_id'] and inputs['adapter'] == config['qualification_adapter'],
                  'registration_replay_identity')
        for key in ('manifest', 'signature', 'independent_final'):
            R.checked(root, inputs[key])
    else:
        recovered = directory / 'side-effect-recovery.json'
        disposition_path = recovered if recovered.exists() else report / 'independent-final.txt'
        disposition = R.decode(R.raw(disposition_path))
        if recovered.exists():
            disposition = disposition['disposition']
        R.require(set(disposition) == {'signature_path', 'registry_event_id'}, 'independent_final_fields')
        inputs = {'event_id': event['event_id'], 'adapter': config['qualification_adapter'],
                  'manifest': reference(root, report / 'qualification/manifest.json'),
                  'signature': reference(root, Path(disposition['signature_path'])),
                  'independent_final': reference(root, disposition_path),
                  'registry_event_id': disposition['registry_event_id']}
        # This must be durable before entering the original register side-effect boundary.
        R.freeze(intent_path, inputs)
    try:
        result = fresh_phase(root, directory, config, event, report, 'adapter-register')
        R.require(result.get('status') == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'registration_not_read_back')
        result = {k: v for k, v in result.items() if k not in {'replay', 'registry_mutated'}}
        R.freeze(directory / 'registration-result.json', result)
        R.freeze(report / 'registration-result.json', result)
    except Exception as exc:
        raise RecoveryPending('REGISTRATION_OUTCOME_UNKNOWN', type(exc).__name__ + ':' + str(exc)) from exc
    return {'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER', 'event_id': event['event_id'],
            'registration': reference(root, directory / 'registration-result.json'),
            'next_consumer': 'observer_candidate_bridge -> existing Worker API/lease/result',
            'economic_result': False, 'autonomous_research_execution_proven': False}


def inline_failure_identity(root, report, config, event, directory):
    R.require(inline_mode(config), 'side_effect_explicit_transport')
    attempt = directory / 'native-attempts/acceptor'
    invocation = R.decode(R.raw(attempt / 'invocation.json'))
    folder = report / 'acceptor'
    R.require(R.raw(folder / 'invocation.json') == R.raw(attempt / 'invocation.json')
              and R.raw(folder / 'request.txt') == R.raw(report / 'qualification/request.txt'),
              'side_effect_exact_request_invocation')
    request = R.raw(folder / 'request.txt').decode('utf-8')
    manifest = reference(root, report / 'qualification/manifest.json')
    authorization = 'manifest-sha256:' + manifest['sha256']
    run_id = bound_run_prefix(config, event) + '-qual'
    template = R.decode(R.checked(root, config['acceptor_invocation']))['args']
    args, unit = inline_arguments(root, folder, template, request, authorization, run_id)
    R.require(invocation == dict(args=args, template=config['acceptor_invocation'],
              request_sha256=R.sha(request.encode('utf-8')), automatic_from_settlement=True),
              'side_effect_signed_transform')
    intent = R.decode(R.raw(attempt / 'launch-intent.json'))
    R.require(set(intent) == {'at', 'unit', 'authorization_ref', 'status', 'resource_revision'}
              and intent['unit'] == unit and intent['authorization_ref'] == authorization
              and intent['resource_revision'] == config['operating_resource_revision']
              and intent['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'side_effect_charged_intent')
    submission = R.decode(R.raw(attempt / 'submission.json'))
    R.require(type(submission.get('exit_code')) is int and submission['exit_code'] == 0
              and R.raw(attempt / 'submission.json') == R.raw(folder / 'submission.json'),
              'side_effect_submission_observed')
    _, _, capture = inline_capture(root, folder, invocation, transport=config['native_query_transport'])
    R.require(capture['execution']['native_exit_code'] == 1 and capture['native_success'] is False,
              'side_effect_only_actual_sdk_exit1')
    R.require(R.decode(R.raw(attempt / 'inline-capture.json')) == capture, 'side_effect_capture_same')
    baseline = R.decode(R.raw(attempt / 'signature-baseline.json'))
    R.require(baseline['manifest'] == manifest and baseline['query_sha256'] == capture['query_sha256']
              and baseline['config'] == reference(root, directory / 'config.json')
              and baseline['event'] == bound_event_ref(root, config, directory),
              'side_effect_prelaunch_baseline_binding')
    before = datetime.fromisoformat(baseline['at'])
    launched = datetime.fromisoformat(intent['at'])
    submitted = datetime.fromisoformat(submission['at'])
    R.require(all(t.tzinfo is not None for t in (before, launched, submitted))
              and before <= launched <= submitted <= datetime.now(timezone.utc), 'side_effect_time_order')
    return dict(manifest=manifest, query_sha256=capture['query_sha256'],
                invocation=reference(root, attempt / 'invocation.json'),
                charged_intent=reference(root, attempt / 'launch-intent.json'),
                submission=reference(root, attempt / 'submission.json'),
                capture=reference(root, attempt / 'inline-capture.json'),
                signature_baseline=reference(root, attempt / 'signature-baseline.json'))


def original_side_effect_authority(root, directory, config, event, report, adapter, phase, payload):
    R.require(inline_mode(config), 'side_effect_explicit_transport')
    manifest_path = report / 'qualification/manifest.json'
    manifest_ref = reference(root, manifest_path)
    query = R.raw(report / 'qualification/request.txt')
    R.require(R.raw(report / 'acceptor/request.txt') == query, 'side_effect_exact_prepared_request')
    # Only the reviewed original adapter constructs the authentic source/HMAC/Root runtime.
    h, _, _, registry, _, _ = adapter._runtime(root, root / config['engineering_manifest']['path'])
    identity = registry.manifest_identity(manifest_path, root_binding=registry.root_sha256())
    inventory = sorted((root / '15_hub_acceptance').glob(identity['delivery_identity'] + '.*.json'))
    R.require(len(inventory) <= 64, 'side_effect_signature_inventory_bound')
    if phase == 'adapter-signature-baseline':
        R.require(not (directory / 'native-attempts/acceptor/launch-intent.json').exists(),
                  'side_effect_baseline_before_charge')
        return dict(schema_version='runner36_signature_baseline_v1', at=R.now(), manifest=manifest_ref,
                    query_sha256=R.sha(query), config=reference(root, directory / 'config.json'),
                    event=bound_event_ref(root, config, directory),
                    signatures=[reference(root, path) for path in inventory])
    R.require(payload['side_effect_intent'] == reference(root, directory / 'side-effect-intent.json'),
              'side_effect_fresh_request_binding')
    frozen = R.decode(R.checked(root, payload['side_effect_intent']))
    R.require(frozen == inline_failure_identity(root, report, config, event, directory),
              'side_effect_intent_exact')
    baseline = R.decode(R.checked(root, frozen['signature_baseline']))
    R.require(baseline.get('schema_version') == 'runner36_signature_baseline_v1', 'side_effect_baseline_version')
    old_paths = {ref['path'] for ref in baseline['signatures']}
    for ref in baseline['signatures']:
        R.checked(root, ref)
    new = [path for path in inventory if str(path.relative_to(root)) not in old_paths]
    R.require(len(new) == 1, 'side_effect_unique_new_signature')
    signature = new[0]
    sig = h.decode(h.read(signature))
    R.require(not registry.acceptance_contract_errors(sig), 'side_effect_original_hmac_contract')
    R.require(all(sig.get(k) == v for k, v in identity.items())
              and sig['manifest_sha256'] == manifest_ref['sha256']
              and sig['reviewed_by'] == 'cloud-hub-01 / Hermes'
              and sig['decision'] in {'ACCEPTED', 'ACCEPTED_WITH_NOTES'}, 'side_effect_original_disposition')
    launched = datetime.fromisoformat(R.decode(R.checked(root, frozen['charged_intent']))['at'])
    reviewed = datetime.fromisoformat(sig['reviewed_at'])
    R.require(reviewed.tzinfo is not None and launched <= reviewed <= datetime.now(timezone.utc),
              'side_effect_fresh_signature')
    for level in ('p0', 'p1', 'p2'):
        path = Path(sig[level + '_snapshot_path'])
        R.require(path.is_relative_to(root / '15_hub_acceptance/review_snapshots') and path.resolve() == path,
                  'side_effect_original_review_snapshot_scope')
        R.require(R.sha(R.raw(path)) == sig[level + '_snapshot_sha256'], 'side_effect_review_snapshot')
    # This is the original Registry refresh, with no allocation/native budget side effect.
    registry.refresh()
    signature_ref, event_raw = adapter._accepted(h, registry, root, manifest_path, signature)
    row = h.decode(event_raw)
    R.require(signature_ref == reference(root, signature), 'side_effect_current_signature_exact')
    event_path = directory / 'side-effect-registry-event.json'
    R.freeze(event_path, event_raw)
    R.require(frozen == inline_failure_identity(root, report, config, event, directory),
              'side_effect_inputs_changed_after_authority')
    return dict(schema_version='runner36_side_effect_recovery_v1',
                status='SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS', native_success=False,
                actual_sdk_exit_code=1, inputs=frozen, signature=signature_ref,
                registry_event=reference(root, event_path),
                disposition=dict(signature_path=str(signature), registry_event_id=row['event_id']))


def validate_side_effect_recovery(root, report, config, event, directory):
    value = R.decode(R.raw(directory / 'side-effect-recovery.json'))
    R.require(set(value) == {'schema_version', 'status', 'native_success', 'actual_sdk_exit_code',
                            'inputs', 'signature', 'registry_event', 'disposition', 'authority_phase'}
              and value['schema_version'] == 'runner36_side_effect_recovery_v1'
              and value['status'] == 'SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS'
              and value['native_success'] is False and type(value['actual_sdk_exit_code']) is int
              and value['actual_sdk_exit_code'] == 1
              and value['inputs'] == inline_failure_identity(root, report, config, event, directory),
              'side_effect_recovery_typed_binding')
    evidence = value['authority_phase']
    R.require(set(evidence) == {'request', 'result', 'exit'}, 'side_effect_authority_phase_fields')
    for ref in evidence.values():
        R.checked(root, ref)
    request_path = root / evidence['request']['path']
    R.require(request_path.parent.parent == directory / 'fresh-phases/adapter-accepted'
              and request_path.parent.name in {'attempt-1', 'attempt-2', 'attempt-3'}
              and request_path.name == 'request.json'
              and root / evidence['result']['path'] == request_path.parent / 'result.json'
              and root / evidence['exit']['path'] == request_path.parent / 'exit.json', 'side_effect_authority_phase_scope')
    request = R.decode(R.checked(root, evidence['request']))
    result = R.decode(R.checked(root, evidence['result']))
    exited = R.decode(R.checked(root, evidence['exit']))
    R.require(request['operation'] == 'adapter-accepted' and request['runner'] == config['runner']
              and request['config'] == reference(root, directory / 'config.json')
              and request['event'] == bound_event_ref(root, config, directory)
              and request['side_effect_intent'] == reference(root, directory / 'side-effect-intent.json')
              and result == dict(operation='adapter-accepted', request_sha256=evidence['request']['sha256'],
                                 result={k: v for k, v in value.items() if k != 'authority_phase'})
              and type(exited['returncode']) is int and exited['returncode'] == 0
              and exited['timed_out'] is False and exited['error'] is None,
              'side_effect_actual_authority_phase_exit')
    for key in ('stdout', 'stderr'):
        R.checked(root, exited[key])
    R.checked(root, value['signature'])
    row = R.decode(R.checked(root, value['registry_event']))
    R.require(value['disposition'] == dict(signature_path=str(root / value['signature']['path']),
                                          registry_event_id=row['event_id']), 'side_effect_disposition_exact')
    # F.register's original adapter calls _accepted again before and after registration.
    return value


def recover_acceptor(root, report, config, event, directory, run_prefix):
    try:
        _, final = recover_selected_native(root, report, config, event, directory, 'acceptor', run_prefix)
    except RecoveryPending as exc:
        if exc.status != 'INLINE_NATIVE_FAILURE_PRESERVED':
            raise
        inputs = inline_failure_identity(root, report, config, event, directory)
        R.freeze(directory / 'side-effect-intent.json', inputs)
        value = fresh_phase(root, directory, config, event, report, 'adapter-accepted')
        attempt = sorted((directory / 'fresh-phases/adapter-accepted').glob('attempt-*'))[-1]
        value = dict(value, authority_phase={key: reference(root, attempt / name) for key, name in
                     (('request', 'request.json'), ('result', 'result.json'), ('exit', 'exit.json'))})
        R.freeze(directory / 'side-effect-recovery.json', value)
        validate_side_effect_recovery(root, report, config, event, directory)
    else:
        R.freeze(report / 'independent-final.txt', final.encode())
    return finish_registration(root, report, config, event, directory)


def capture_argv_sha(command):
    return R.sha((json.dumps(command, sort_keys=True, separators=(',', ':'),
                            ensure_ascii=True, allow_nan=False) + '\n').encode('ascii'))


def inline_command(args, request):
    R.require(args.count('--') == 1, 'inline_capture_separator')
    command = args[args.index('--') + 1:]
    R.require(command[:2] == [HERMES_INLINE_EXECUTABLE, 'chat'], 'inline_exact_hermes_version')
    values = {'--format', '--provider', '--model', '--reasoning', '--toolsets',
              '--max-turns', '--run-budget', '--query'}
    switches = {'-Q'}
    seen = set()
    i = 2
    while i < len(command):
        flag = command[i]
        R.require(flag in values | switches and flag not in seen, 'inline_single_query_options')
        seen.add(flag)
        if flag in values:
            R.require(i + 1 < len(command), 'inline_option_value')
            if flag == '--query':
                R.require(command[i + 1] == request and request and not request.startswith('-')
                          and '\x00' not in request, 'inline_query_literal_exact')
            i += 2
        else:
            i += 1
    R.require('--query' in seen and '-Q' in seen and '--format' in seen
              and command[command.index('--format') + 1] == 'stream-json', 'inline_headless_query')
    R.require(len(args) <= 256 and sum(len(a.encode('utf-8')) + 1 for a in args) <= 65536,
              'inline_argv_bound')
    return command


def inline_arguments(root, folder, template, request, authorization, run_id, max_turns=None):
    R.require(isinstance(template, list) and all(isinstance(a, str) for a in template)
              and template.count('--query-file') == 1 and template.count('--') == 1,
              'inline_original_template')
    query_index = template.index('--query-file')
    R.require(query_index > template.index('--') and query_index + 1 < len(template),
              'inline_template_query_scope')
    prior = str(Path(template[query_index + 1]).parent)
    oldunit = next(x.split('=', 1)[1] for x in template if x.startswith('--unit='))
    unit = 'qf-native-' + run_id
    args = [a.replace(prior, str(folder)).replace(oldunit, unit) for a in template]
    args.insert(args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(root / PROTECTED_STATE))
    for key, value in {'--state-dir': str(folder / 'capture'), '--run-id': run_id,
                       '--attempt-id': 'event-bound-first-attempt', '--authorization-ref': authorization}.items():
        R.require(args.count(key) == 1 and args.index(key) + 1 < args.index('--'),
                  'inline_capture_argument:' + key)
        args[args.index(key) + 1] = value
    if max_turns is not None:
        args[args.index('--max-turns') + 1] = str(max_turns)
    args[args.index('--query-file'):args.index('--query-file') + 2] = ['--query', request]
    R.require('--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args,
              'native_sandbox_template')
    for command in (template, args):
        R.require(command.count('/usr/bin/env') == 1, 'original_native_permissions')
        env_index = command.index('/usr/bin/env')
        R.require(command[env_index + 1:env_index + 5] ==
                  ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS'], 'original_native_permissions')
        query_value = command.index('--query') + 1 if command is args else None
        controls = command[:query_value] + command[query_value + 1:] if query_value is not None else command
        for name in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS'):
            R.require(controls.count(name) == 1 and not any(name + '=' in a for a in controls),
                      'original_native_permissions')
    inline_command(args, request)
    return args, unit


def inline_capture(root, folder, invocation, *, transport=INLINE_TRANSPORT):
    R.require(transport in {INLINE_TRANSPORT, EPOCH_TRANSPORT}, 'inline_capture_version')
    request_raw = R.raw(folder / 'request.txt')
    R.require(invocation['request_sha256'] == R.sha(request_raw), 'inline_request_sha')
    request = request_raw.decode('utf-8', errors='strict')
    command = inline_command(invocation['args'], request)
    args = invocation['args']
    expected = {}
    for key in ('task_id', 'source_id', 'run_id', 'attempt_id', 'authorization_ref'):
        flag = '--' + key.replace('_', '-')
        R.require(args.count(flag) == 1 and args.index(flag) + 1 < args.index('--'),
                  'inline_capture_binding_argument')
        expected[key] = args[args.index(flag) + 1]
    expected['run_key'] = capture_argv_sha({k: expected[k] for k in ('task_id', 'source_id', 'run_id')})
    receipts = sorted((folder / 'capture').glob('*/*/receipt.json'))
    R.require(len(receipts) == 1, 'inline_exact_receipt')
    path = receipts[0]
    R.require(path.parent.parent.name == expected['run_key']
              and path.parent.name == R.sha(expected['attempt_id'].encode()), 'inline_capture_provenance_path')
    receipt_bytes = R.raw(path)
    receipt = R.decode(receipt_bytes)
    R.require(receipt.get('schema') == 'native-run/v1'
              and receipt.get('authority') == 'capture_only_not_acceptance'
              and receipt.get('binding') == expected, 'inline_receipt_provenance')
    files = {'receipt': reference(root, path)}

    def captured(entry, name, limit=2097152):
        filename = entry.get('file')
        R.require(isinstance(filename, str) and Path(filename).name == filename
                  and filename not in {'', '.', '..'}, 'inline_capture_file_scope')
        p = path.parent / filename
        data = R.raw(p, limit)
        R.require(R.sha(data) == entry.get('sha256'), 'inline_capture_file_hash')
        if 'bytes' in entry:
            R.require(type(entry['bytes']) is int and entry['bytes'] == len(data), 'inline_capture_file_bytes')
        files[name] = reference(root, p)
        return data

    manifest = R.decode(captured(dict(file='manifest.json', sha256=receipt.get('manifest_sha256')), 'manifest'))
    R.require(manifest.get('schema') == 'native-run/v1' and manifest.get('mode') == 'run'
              and manifest.get('binding') == expected
              and manifest.get('input') == dict(bytes=0, sha256=R.sha(b''), argv_sha256=capture_argv_sha(command)),
              'inline_manifest_actual_argv')
    execution = receipt['execution']
    R.require(R.decode(R.raw(path.parent / 'execution.json')) == execution
              and type(execution.get('native_exit_code')) is int
              and execution['raw_complete'] is True and execution.get('origin') == 'observed_process'
              and execution.get('reason') == 'exited' and execution.get('error') is None
              and execution.get('wrapper_signal') is None, 'inline_observed_complete_execution')
    files['execution'] = reference(root, path.parent / 'execution.json')
    stdout = captured(receipt['raw']['stdout'], 'stdout', 8388608)
    captured(receipt['raw']['stderr'], 'stderr', 8388608)
    R.require(receipt['raw']['stdout'].get('issues') == []
              and receipt['raw']['stderr'].get('issues') == [], 'inline_stream_issues')
    summary = R.decode(captured(receipt['summary'], 'summary'))
    R.require(summary.get('schema') == 'native-run/v1' and summary.get('binding') == expected
              and summary.get('session_id') == receipt.get('session_id')
              and summary.get('result_available') is receipt.get('result_available')
              and summary.get('issues') == ([] if receipt.get('result_available') else ['missing_result']),
              'inline_summary_provenance')
    session = receipt.get('session_id')
    R.require(isinstance(session, str) and bool(session)
              and manifest.get('expected_session_id') in (None, session), 'inline_session_identity')
    result = None
    R.require(type(receipt.get('result_available')) is bool, 'inline_result_availability_type')
    if receipt['result_available']:
        raw = captured(receipt['result_slice'], 'result')
        span = receipt['result_slice'].get('stdout_byte_range')
        R.require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
                  and 0 <= span[0] < span[1] == len(stdout) and stdout[span[0]:span[1]] == raw,
                  'inline_result_slice')
        result = R.decode(raw)
        R.require(result.get('type') == 'result' and type(result.get('exit_code')) is int
                  and result['exit_code'] == execution['native_exit_code']
                  and result.get('session_id') == session and isinstance(result.get('text'), str),
                  'inline_result_identity')
    else:
        R.require(receipt.get('result_slice') is None, 'inline_no_fabricated_result')
    R.require(R.raw(path) == receipt_bytes, 'inline_receipt_changed')
    proof = dict(schema_version='runner36_literal_argv_capture_v1', query_transport=transport,
                 query_sha256=R.sha(request_raw), argv_sha256=capture_argv_sha(command),
                 binding=expected, session_id=session, execution=execution, files=files,
                 native_success=execution['native_exit_code'] == 0 and result is not None)
    return path, result, proof


def selected_native(root, folder, template_ref, request, authorization, run_id, max_turns=None, *, control_dir=None):
    config = R.decode(R.raw(control_dir / 'config.json'))
    transport = config.get('native_query_transport')
    if 'receiving_epoch' in config:
        R.require(inline_mode(config), 'epoch_no_transport_fallback')
        R.epoch_context(root, config, control_dir, for_admission=not
                        (control_dir / 'native-attempts' /
                         ('governance' if run_id.endswith('-gov') else 'acceptor') / 'launch-intent.json').exists(),
                        require_intent=True)
    if transport is None:
        return native(root, folder, template_ref, request, authorization, run_id, max_turns, control_dir=control_dir)
    R.require(inline_mode(config), 'signed_inline_transport_version')
    R.require(folder.is_relative_to(root) and folder.resolve() == folder, 'native_folder_scope')
    role = 'governance' if run_id.endswith('-gov') else 'acceptor' if run_id.endswith('-qual') else None
    R.require(role is not None and template_ref == config[role + '_invocation'], 'inline_signed_role_template')
    attempt = protected(root, control_dir / 'native-attempts' / role)
    folder.mkdir(parents=True, exist_ok=True)
    R.freeze(folder / 'request.txt', request.encode('utf-8'))
    template = R.decode(R.checked(root, template_ref))['args']
    args, unit = inline_arguments(root, folder, template, request, authorization, run_id, max_turns)
    invocation = dict(args=args, template=template_ref, request_sha256=R.sha(request.encode('utf-8')),
                      automatic_from_settlement=True)
    R.freeze(attempt / 'invocation.json', invocation)
    R.freeze(folder / 'invocation.json', invocation)
    intent = attempt / 'launch-intent.json'
    if role == 'acceptor' and not intent.exists():
        R.require(R.raw(folder / 'request.txt') == R.raw(folder.parent / 'qualification/request.txt'),
                  'receiving_acceptor_request_exact')
        baseline = attempt / 'signature-baseline.json'
        if not baseline.exists():
            event = R.decode(R.checked(root, bound_event_ref(root, config, control_dir)))
            value = fresh_phase(root, control_dir, config, event, folder.parent, 'adapter-signature-baseline')
            R.freeze(baseline, value)
    if not intent.exists():
        R.require(not (folder / 'launch-intent.json').exists(), 'legacy_native_intent_requires_reconciliation')
    if reserve_native(root, control_dir, intent, dict(at=R.now(), unit=unit, authorization_ref=authorization,
                                                   status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')):
        check_native_window(control_dir)
        try:
            submitted = subprocess.run(args, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RecoveryPending('NATIVE_SUBMISSION_UNKNOWN', type(exc).__name__ + ':' + str(exc)) from exc
        submission = dict(at=R.now(), exit_code=submitted.returncode,
                          stdout=submitted.stdout[-4000:], stderr=submitted.stderr[-4000:])
        R.freeze(attempt / 'submission.json', submission)
        R.freeze(folder / 'submission.json', submission)
        R.require(submitted.returncode == 0, 'native_submission_failure_preserved')
    deadline = time.monotonic() + 330
    while not list((folder / 'capture').glob('*/*/receipt.json')):
        try:
            state = subprocess.run(['systemctl', 'show', unit + '.service', '--property=ActiveState', '--value'],
                                   capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RecoveryPending('NATIVE_OUTCOME_UNKNOWN', type(exc).__name__ + ':' + str(exc)) from exc
        if state.returncode != 0 or state.stdout.strip() not in {'active', 'activating', 'deactivating'}:
            raise RecoveryPending('NATIVE_OUTCOME_UNKNOWN', 'inline_missing_receipt:' + state.stdout.strip())
        if time.monotonic() >= deadline:
            raise RecoveryPending('AWAITING_EXISTING_NATIVE_RECEIPT', 'native_still_running_observe_existing_unit')
        time.sleep(2)
    path, result, proof = inline_capture(root, folder, invocation, transport=transport)
    R.freeze(attempt / 'inline-capture.json', proof)
    if not proof['native_success']:
        raise RecoveryPending('INLINE_NATIVE_FAILURE_PRESERVED', 'actual_sdk_exit=' + str(proof['execution']['native_exit_code']))
    R.freeze(attempt / 'capture-binding.json', dict(receipt=reference(root, path),
             result_sha256=proof['files']['result']['sha256'], request_sha256=proof['query_sha256']))
    return path, result['text']


def recover_selected_native(root, report, config, event, directory, role, run_prefix=None):
    if 'receiving_epoch' in config:
        R.require(inline_mode(config), 'epoch_recovery_no_transport_fallback')
    if config.get('native_query_transport') is None:
        return recover_native(root, report, config, event, directory, role, run_prefix)
    R.require((directory / 'native-attempts' / role / 'launch-intent.json').is_file(), 'native_recovery_requires_intent')
    template, source, prefix, suffix = ('governance_invocation', 'intake/intake.json', 'intake-sha256:', '-gov') if role == 'governance' else (
        'acceptor_invocation', 'qualification/manifest.json', 'manifest-sha256:', '-qual')
    return selected_native(root, report / role, config[template], R.raw(report / role / 'request.txt').decode('utf-8'),
                           prefix + R.sha(R.raw(report / source)), (run_prefix or event['event_id'][:20]) + suffix,
                           control_dir=directory)


def native(root, folder, template_ref, request, authorization, run_id, max_turns=None, *, control_dir=None):
    """No repeat model invocation when any durable launch intent already exists."""
    R.require(folder.is_relative_to(root) and folder.resolve() == folder, 'native_folder_scope')
    R.require(control_dir is not None, 'protected_native_attempt_required')
    role = 'governance' if run_id.endswith('-gov') else 'acceptor' if run_id.endswith('-qual') else None
    R.require(role is not None, 'native_attempt_role')
    attempt_state = protected(root, control_dir / 'native-attempts' / role)
    folder.mkdir(parents=True, exist_ok=True)
    R.freeze(folder / 'request.txt', request.encode())
    template = R.decode(R.checked(root, template_ref))['args']
    R.require(isinstance(template, list) and all(isinstance(a, str) for a in template), 'native_template_args')
    prior = str(Path(template[template.index('--query-file') + 1]).parent)
    oldunit = next(x.split('=', 1)[1] for x in template if x.startswith('--unit='))
    unit = 'qf-native-' + run_id
    args = [a.replace(prior, str(folder)).replace(oldunit, unit) for a in template]
    args.insert(args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(root / PROTECTED_STATE))
    for key, value in {'--query-file': str(folder / 'request.txt'), '--state-dir': str(folder / 'capture'),
                       '--run-id': run_id, '--attempt-id': 'event-bound-first-attempt',
                       '--authorization-ref': authorization}.items():
        args[args.index(key) + 1] = value
    if max_turns is not None:
        args[args.index('--max-turns') + 1] = str(max_turns)
    R.require('--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args,
              'native_sandbox_template')
    # Check the original env operation, not merely the presence of variable names.
    for command in (template, args):
        R.require(command.count('/usr/bin/env') == 1, 'original_native_permissions')
        env_index = command.index('/usr/bin/env')
        R.require(command[env_index + 1:env_index + 5] ==
                  ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS'], 'original_native_permissions')
        for name in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS'):
            R.require(command.count(name) == 1 and not any(name + '=' in a for a in command),
                      'original_native_permissions')
    expected_binding = {}
    for key in ('task_id', 'source_id', 'run_id', 'attempt_id', 'authorization_ref'):
        flag = '--' + key.replace('_', '-')
        R.require(args.count(flag) == 1 and args.index(flag) + 1 < args.index('--'), 'native_binding_argument')
        value = args[args.index(flag) + 1]
        R.require(bool(value), 'native_binding_argument')
        if key in ('task_id', 'source_id'):
            R.require(template.count(flag) == 1 and value == template[template.index(flag) + 1],
                      'native_template_identity')
        expected_binding[key] = value
    invocation = {'args': args, 'template': template_ref,
                  'request_sha256': R.sha(request.encode()), 'automatic_from_settlement': True}
    R.freeze(attempt_state / 'invocation.json', invocation)
    R.freeze(folder / 'invocation.json', invocation)
    intent = attempt_state / 'launch-intent.json'
    if not intent.exists():
        R.require(not (folder / 'launch-intent.json').exists(), 'legacy_native_intent_requires_reconciliation')
    if reserve_native(root, control_dir, intent,
                      {'at': R.now(), 'unit': unit, 'authorization_ref': authorization,
                       'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'}):
        # Fsync may cross the deadline; do not submit even though intent is durable.
        check_native_window(control_dir)
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RecoveryPending('NATIVE_SUBMISSION_UNKNOWN', type(exc).__name__ + ':' + str(exc)) from exc
        submission = {'at': R.now(), 'exit_code': result.returncode,
                      'stdout': result.stdout[-4000:], 'stderr': result.stderr[-4000:]}
        R.freeze(attempt_state / 'submission.json', submission)
        R.freeze(folder / 'submission.json', submission)
        R.require(result.returncode == 0, 'native_submission_failure_preserved')
    deadline = time.monotonic() + 330
    while True:
        receipts = list((folder / 'capture').glob('*/*/receipt.json'))
        if receipts:
            R.require(len(receipts) == 1, 'ambiguous_native_receipt')
            receipt_raw = R.raw(receipts[0])
            receipt = R.decode(receipt_raw)
            R.require(receipt.get('schema') == 'native-run/v1'
                      and receipt.get('authority') == 'capture_only_not_acceptance', 'native_capture_schema')
            binding = receipt.get('binding')
            R.require(isinstance(binding, dict) and all(binding.get(k) == v for k, v in expected_binding.items()),
                      'native_capture_binding')

            def captured(entry, limit=2097152):
                filename = entry.get('file')
                R.require(isinstance(filename, str) and bool(filename)
                          and Path(filename).name == filename and filename not in {'.', '..'},
                          'native_capture_file_scope')
                data = R.raw(receipts[0].parent / filename, limit)
                R.require(R.sha(data) == entry.get('sha256'), 'native_capture_file_hash')
                if 'bytes' in entry:
                    R.require(type(entry['bytes']) is int and entry['bytes'] == len(data), 'native_capture_file_bytes')
                return data

            manifest = R.decode(captured({'file': 'manifest.json', 'sha256': receipt.get('manifest_sha256')}))
            R.require(manifest.get('schema') == 'native-run/v1' and manifest.get('mode') == 'run'
                      and manifest.get('binding') == binding, 'native_manifest_binding')
            execution = receipt['execution']
            R.require(R.decode(R.raw(receipts[0].parent / 'execution.json')) == execution
                      and type(execution['native_exit_code']) is int and execution['native_exit_code'] == 0
                      and execution['raw_complete'] is True and execution.get('origin') == 'observed_process'
                      and execution.get('reason') == 'exited' and execution.get('error') is None
                      and execution.get('wrapper_signal') is None
                      and receipt['result_available'] is True, 'native_failure_preserved')
            stdout = captured(receipt['raw']['stdout'], 8388608)
            captured(receipt['raw']['stderr'], 8388608)
            R.require(receipt['raw']['stdout'].get('issues') == []
                      and receipt['raw']['stderr'].get('issues') == [], 'native_capture_stream_issues')
            result_raw = captured(receipt['result_slice'])
            span = receipt['result_slice'].get('stdout_byte_range')
            R.require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
                      and 0 <= span[0] < span[1] == len(stdout) and stdout[span[0]:span[1]] == result_raw,
                      'native_result_slice')
            result = R.decode(result_raw)
            session = receipt.get('session_id')
            R.require(result.get('type') == 'result' and type(result.get('exit_code')) is int
                      and result['exit_code'] == 0 and isinstance(session, str) and bool(session)
                      and result.get('session_id') == session and manifest.get('expected_session_id') in (None, session)
                      and isinstance(result.get('text'), str), 'native_result_identity')
            R.require(R.raw(receipts[0]) == receipt_raw, 'native_receipt_changed')
            R.freeze(attempt_state / 'capture-binding.json', {'receipt': reference(root, receipts[0]),
                     'result_sha256': R.sha(result_raw), 'request_sha256': R.sha(request.encode())})
            return receipts[0], result['text']
        try:
            state = subprocess.run(['systemctl', 'show', unit + '.service', '--property=ActiveState', '--value'],
                                   capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RecoveryPending('NATIVE_OUTCOME_UNKNOWN', type(exc).__name__ + ':' + str(exc)) from exc
        if state.returncode != 0 or state.stdout.strip() not in {'active', 'activating', 'deactivating'}:
            raise RecoveryPending('NATIVE_OUTCOME_UNKNOWN', 'native_missing_receipt:' + state.stdout.strip())
        if time.monotonic() >= deadline:
            raise RecoveryPending('AWAITING_EXISTING_NATIVE_RECEIPT', 'native_still_running_observe_existing_unit')
        time.sleep(2)


def recover_native(root, report, config, event, directory, role, run_prefix=None):
    R.require((directory / 'native-attempts' / role / 'launch-intent.json').exists(), 'native_recovery_requires_intent')
    if role == 'governance':
        template, source, prefix, suffix = 'governance_invocation', 'intake/intake.json', 'intake-sha256:', '-gov'
    else:
        template, source, prefix, suffix = 'acceptor_invocation', 'qualification/manifest.json', 'manifest-sha256:', '-qual'
    try:
        return native(root, report / role, config[template], R.raw(report / role / 'request.txt').decode(),
                      prefix + R.sha(R.raw(report / source)), (run_prefix or event['event_id'][:20]) + suffix,
                      max_turns=2 if role == 'governance' and run_prefix and run_prefix.endswith('-repair-r1') else None,
                      control_dir=directory)
    except RecoveryPending:
        raise
    except Exception as exc:
        raise RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING', type(exc).__name__ + ':' + str(exc)) from exc


def repair_context(root, event, original, report, config, instruction_path):
    directory = protected(root, original / 'repairs/repair-r1')
    R.require(instruction_path == directory / 'instruction.json', 'protected_explicit_repair_instruction')
    instruction = R.decode(R.raw(instruction_path))
    R.require(set(instruction) == {'schema_version', 'event_id', 'authorization', 'original_config',
              'completion', 'choices', 'capture_binding', 'active_config'}, 'repair_instruction_fields')
    R.require(instruction['schema_version'] == 'settlement_same_contract_repair_r1'
              and instruction['event_id'] == event['event_id']
              and instruction['authorization'] == 'ONE_EXPLICIT_DECISION_ID_CORRECTION', 'repair_authorization')
    expected = {'original_config': original / 'config.json', 'completion': original / 'completion.json',
                'choices': report / 'intake/choices.json',
                'capture_binding': original / 'native-attempts/governance/capture-binding.json'}
    for key, path in expected.items():
        R.require(instruction[key] == reference(root, path), 'repair_original_binding:' + key)
    completion = R.decode(R.checked(root, instruction['completion']))
    R.require(completion['status'] == 'FAILURE_PRESERVED_NO_MODEL_RETRY'
              and completion['error'] == 'ValueError:finite_allocation:decision_identity', 'repair_failure_scope')
    R.require(not (original / 'registration-intent.json').exists()
              and not (original / 'native-attempts/acceptor/launch-intent.json').exists(), 'repair_before_qualification_only')
    active = R.decode(R.checked(root, instruction['active_config']))
    R.require(active['max_events'] == 2 and active['expires_at'] == config['expires_at']
              and active['authorization'] == config['authorization'], 'repair_no_refill_or_window_extension')
    runner_ref = reference(root, Path(__file__))
    contract_ref = reference(root, Path(C.__file__))
    relay_ref = reference(root, Path(R.__file__))
    R.require(active['runner'] == runner_ref and active['runner']['path'] != config['runner']['path']
              and all(ref in active['pinned_inputs'] for ref in (runner_ref, contract_ref, relay_ref)),
              'reviewed_versioned_repair_implementation')
    for ref in active['pinned_inputs']:
        R.checked(root, ref)
    receipt, final = recover_native(root, report, config, event, original, 'governance')
    original_choices = R.raw(report / 'intake/choices.json')
    R.require(final.encode() == original_choices, 'repair_exact_original_capture')
    intake_raw = R.raw(report / 'intake/intake.json')
    C.validate(R.decode(intake_raw), R.decode(original_choices), invalid_original_id=True)
    R.freeze(directory / 'lineage.json', {'instruction': reference(root, instruction_path),
             'original_event': reference(root, original / 'event.json'), 'original_receipt': reference(root, receipt),
             'original_failure': instruction['completion'], 'original_choices': instruction['choices'],
             'automatic_paid_retry': False, 'maximum_corrections': 1})
    R.freeze(directory / 'config.json', R.raw(original / 'config.json'))
    R.freeze(directory / 'received.json', R.raw(original / 'received.json'))
    repaired_report = report / 'repair-r1'
    R.freeze(repaired_report / 'intake/intake.json', intake_raw)
    return directory, repaired_report, R.decode(original_choices)


def process(root, event_path, config, *, instruction_path=None, provenance_path=None):
    if 'receiving_epoch' in config:
        R.require(instruction_path is None and provenance_path is None and inline_mode(config),
                  'epoch_no_legacy_repair_or_transport')
    event = R.decode(R.raw(event_path))
    directory = protected(root, event_path.parent)
    report = R.physical(root, config['reports']) / event['event_id']
    if provenance_path is not None:
        R.require(instruction_path is None and 'receiving_continuation' in config,
                  'receiving_not_id_correction')
        directory = provenance_path.parent
        report /= SOURCE_CONTINUATION_DIRECTORY
        original, _ = phase_context(root, directory, config, event, report)
        R.require(event_path == original / 'event.json'
                  and provenance_path == directory / 'provenance.json', 'exact_original_event_new_context')
    elif instruction_path is None:
        R.require('receiving_continuation' not in config, 'receiving_flag_required')
        if directory.parent.name == 'repairs' and directory.name == SOURCE_CONTINUATION_DIRECTORY:
            source_continuation_context(root, directory, config, event, report)
        R.require(directory.parent == root / PROTECTED_STATE, 'runner_scope')
    configure_interfaces(root, config)
    original_choices = None
    run_prefix = event['event_id'][:20]
    if provenance_path is not None:
        run_prefix += '-' + SOURCE_CONTINUATION_DIRECTORY
    if instruction_path is not None:
        directory, report, original_choices = repair_context(root, event, directory, report, config, instruction_path)
        run_prefix += '-repair-r1'
    report.mkdir(parents=True, exist_ok=True)
    for ref in config['pinned_inputs']:
        R.checked(root, ref)
    if ((directory / 'registration-intent.json').exists() or (report / 'independent-final.txt').exists()
            or (directory / 'side-effect-recovery.json').exists()):
        # Original F.register validates committed replay independently of the
        # now-advanced registry pointer. No model or new allocation is invoked.
        return finish_registration(root, report, config, event, directory)
    if (directory / 'native-attempts/acceptor/launch-intent.json').exists():
        return recover_acceptor(root, report, config, event, directory, run_prefix)
    intake_path = report / 'intake/intake.json'
    governance_started = (directory / 'native-attempts/governance/launch-intent.json').exists()
    if governance_started:
        receipt_path, final = recover_selected_native(root, report, config, event, directory, 'governance', run_prefix)
    else:
        R.validate_config(root, config, event['policy'])
        fresh_phase(root, directory, config, event, report, 'event')
        index = R.decode(R.checked(root, config['evidence_index']))
        R.freeze(report / 'evidence-index.json', index)
        if not intake_path.exists():
            preserve_partial(report / 'intake')
            fresh_phase(root, directory, config, event, report, 'prepare')
        intake = R.decode(R.raw(intake_path))
        R.require(intake['predecessor_policy'] == event['policy'], 'event_intake_binding')
        # Current-state gates apply to new work, not collection of an existing capture.
        fresh_phase(root, directory, config, event, report, 'current')
        if original_choices is not None:
            instruction = R.decode(R.raw(instruction_path))
            request = ('ONE explicit contract-only correction for original settlement event ' + event['event_id'] +
                       '. This is NOT a new settlement or a new resource decision. '
                       'Original F rejected decision_id: 82 characters, allowed total 2..81 ASCII. '
                       'Choose a valid decision_id yourself. Only decision_id may change. Preserve every other '
                       'JSON value EXACT, including resource_id, policy_id, caps, evidence IDs and absolute dates. '
                       'Do not refresh dates or repeat governance deliberation. Return the full corrected JSON '
                       'object only, without markdown or extra fields. No artifact writes, dispatch, provider calls, '
                       'signing, registration, secret access or bypass. One new captured attempt, no automatic retry. '
                       'The original raw decision and failure remain immutable.\n'
                       'Provenance (not new authority): ' + json.dumps(instruction, sort_keys=True) +
                       '\nOriginal intake remains available at ' + str(intake_path) + ' sha256=' +
                       R.sha(R.raw(intake_path)) + '. No full reread needed for this ID-only correction.\n'
                       'Evidence index (available if needed): ' + json.dumps(intake['evidence'], sort_keys=True) +
                       '\nOriginal choices RAW:\n' + R.checked(root, instruction['choices']).decode() + '\n')
        else:
            request = (report / 'intake/request.draft.txt').read_text()
            request += '\nEvent-driven continuation, not Main manually requesting another experiment.\n'
            request += R.checked(root, config['research_feedback']).decode()
            request += ('\nCurrent predecessor is ' + event['policy']['path'] + '. Preserve its consumed economic slot. '
                        'If the cited continuing delegation permits an exclusive finite new reservation, decide explicit '
                        'caps and absolute UTC expiry; do not require an unexpired old numeric parent, and do not treat '
                        'available credentials as an unlimited resource. Missing evidence is not a negative finding. '
                        'These compatibility limits are not dictated allocation quantities. No database access is needed.\n')
        request += C.prompt(intake)
        receipt_path, final = selected_native(root, report / 'governance', config['governance_invocation'], request,
                     'intake-sha256:' + R.sha(R.raw(intake_path)), run_prefix + '-gov',
                     max_turns=2 if original_choices is not None else None,
                     control_dir=directory)
    R.freeze(report / 'intake/choices.json', final.encode())
    choices = R.decode(final)
    intake = R.decode(R.raw(intake_path))
    if original_choices is not None:
        C.correction(intake, original_choices, choices)
    elif choices.get('allocate') is True:
        C.validate(intake, choices)
    if choices.get('allocate') is not True:
        return {'status': 'GOVERNANCE_WITHHELD', 'event_id': event['event_id'],
                'native_receipt': reference(root, receipt_path), 'decision': reference(root, report / 'intake/choices.json'),
                'allocation': False, 'next_consumer': 'Hermes operational governance; exact evidence/resource condition in decision'}
    check_native_window(directory)
    if governance_started:
        try:
            R.validate_config(root, config, event['policy'])
            fresh_phase(root, directory, config, event, report, 'event')
            intake = R.decode(R.raw(intake_path))
            R.require(intake['predecessor_policy'] == event['policy'], 'event_intake_binding')
            fresh_phase(root, directory, config, event, report, 'current')
        except Exception as exc:
            raise RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING', type(exc).__name__ + ':' + str(exc)) from exc
    packed_path = report / 'intake/native/packing-receipt.json'
    if not packed_path.exists():
        preserve_partial(report / 'intake/native')
        fresh_phase(root, directory, config, event, report, 'pack', receipt=receipt_path)
    prepared = fresh_phase(root, directory, config, event, report, 'adapter-prepare')
    # The independent original signer remains the authority. No helper writes a PASS.
    manifest_path = report / 'qualification/manifest.json'
    request_path = report / 'qualification/request.txt'
    check_native_window(directory)
    try:
        review_receipt, review_final = selected_native(root, report / 'acceptor', config['acceptor_invocation'],
            R.raw(request_path).decode('utf-8'), 'manifest-sha256:' + R.sha(R.raw(manifest_path)),
            run_prefix + '-qual', control_dir=directory)
    except RecoveryPending as exc:
        if exc.status != 'INLINE_NATIVE_FAILURE_PRESERVED':
            raise
        return recover_acceptor(root, report, config, event, directory, run_prefix)
    R.freeze(report / 'independent-final.txt', review_final.encode())
    return finish_registration(root, report, config, event, directory)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--event', type=Path, required=True)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--repair-instruction', type=Path)
    args = p.parse_args()
    root = R.ROOT
    R.require(args.config == args.event.parent / 'config.json'
              and args.event.parent.parent == root / R.STATE, 'runner_scope')
    original = protected(root, args.event.parent)
    directory = original
    if args.repair_instruction is not None:
        directory = protected(root, original / 'repairs/repair-r1')
        R.require(args.repair_instruction == directory / 'instruction.json', 'repair_instruction_scope')
    with R.locked(original / '.runner.lock'):
        if (directory / 'completion.json').exists():
            if args.repair_instruction is not None:
                completed = R.decode(R.raw(directory / 'completion.json'))
                R.require(completed['repair_instruction'] == reference(root, args.repair_instruction),
                          'repair_replay_identity')
            print(R.raw(directory / 'completion.json').decode())
            return
        try:
            received = R.decode(R.raw(original / 'received.json'))
            intent = R.decode(R.raw(original / 'launch-intent.json'))
            R.require(received['event_id'] == intent['event_id'] == original.name
                      and received['config_sha256'] == R.sha(R.raw(args.config)), 'receiver_request_identity')
            value = process(root, args.event, R.decode(R.raw(args.config)), instruction_path=args.repair_instruction)
        except Exception as exc:
            uncollected = any((directory / 'native-attempts' / role / 'launch-intent.json').exists()
                              and not (directory / 'native-attempts' / role / 'capture-binding.json').exists()
                              for role in ('governance', 'acceptor'))
            if isinstance(exc, (RecoveryPending, OSError)) or (directory / 'registration-intent.json').exists() or uncollected:
                status = exc.status if isinstance(exc, RecoveryPending) else (
                    'REGISTRATION_OUTCOME_UNKNOWN' if (directory / 'registration-intent.json').exists()
                    else 'EXISTING_NATIVE_CUSTODY_PENDING' if uncollected else 'CUSTODY_IO_PENDING')
                value = {'status': status, 'at': R.now(), 'no_paid_retry': True,
                         'outcome': 'NOT_ESTABLISHED', 'error': type(exc).__name__ + ':' + str(exc)[:1200]}
                R.freeze(directory / ('observation-' + str(time.time_ns()) + '.json'), value)
                print(json.dumps(value), flush=True)
                return
            value = {'status': 'FAILURE_PRESERVED_NO_MODEL_RETRY', 'at': R.now(),
                     'error': type(exc).__name__ + ':' + str(exc)[:1200],
                     'next_consumer': 'same-Mission repair of exact persisted stage', 'outcome': 'NOT_ESTABLISHED'}
        if args.repair_instruction is not None:
            value = dict(value, repair_instruction=reference(root, args.repair_instruction),
                         original_event=reference(root, args.event), original_failure=reference(root, original / 'completion.json'))
        R.freeze(directory / 'completion.json', value)
        print(json.dumps(value, ensure_ascii=False), flush=True)


def source_continuation_main():
    """Expose the bounded pending interface without changing the original CLI."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--event', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--source-continuation', type=Path, required=True)
    args = parser.parse_args()
    directory = args.source_continuation
    R.require(args.event == directory / 'event.json' and args.config == directory / 'config.json',
              'source_continuation_cli_scope')
    config, event = R.decode(R.raw(args.config)), R.decode(R.raw(args.event))
    report = R.physical(R.ROOT, config['reports']) / event['event_id']
    try:
        source_continuation_context(R.ROOT, directory, config, event, report)
    except RecoveryPending as exc:
        print(json.dumps(dict(status=exc.status, outcome='NOT_ESTABLISHED',
                              no_paid_retry=True, error=str(exc))), flush=True)
        raise SystemExit(75) from exc


def receiving_context_worker(request, request_sha):
    data = R.raw(request)
    R.require(R.sha(data) == request_sha, 'phase_request_hash')
    payload = R.decode(data)
    root, directory, report = map(Path, (payload['root'], payload['directory'], payload['report']))
    phase = payload['operation']
    R.require(phase in FRESH_PHASES | SIDE_EFFECT_PHASES and request.resolve() == request
              and request.parent.parent == directory / 'fresh-phases' / phase
              and request.name == 'request.json'
              and request.parent.name in {'attempt-1', 'attempt-2', 'attempt-3'}, 'authority_request_scope')
    config = R.decode(R.checked(root, payload['config']))
    event = R.decode(R.checked(root, payload['event']))
    original, self_ref = phase_context(root, directory, config, event, report)
    R.require(payload['runner'] == self_ref
              and payload['config'] == reference(root, directory / 'config.json')
              and payload['event'] == reference(root, original / 'event.json')
              and payload['relay'] == config['relay']
              and payload['provenance'] == reference(root, directory / 'provenance.json')
              and ((payload.get('epoch') == config['receiving_epoch'] and 'original_received' not in payload)
                   if 'receiving_epoch' in config else
                   payload['original_received'] == config['receiving_continuation']['original_received']),
              'authority_request_lineage')
    binding = context_identity(root, directory, config, event, report)
    R.require(R.raw(request) == data, 'phase_request_changed')
    R.freeze(request.parent / 'authority-result.json', dict(request_sha256=request_sha, binding=binding))


def receiving_continuation_main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--event', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--receiving-continuation', type=Path, required=True)
    args = parser.parse_args()
    root = R.ROOT
    config = R.decode(R.raw(args.config))
    event = R.decode(R.raw(args.event))
    directory = args.receiving_continuation.parent
    R.require(args.config == directory / 'config.json'
              and args.receiving_continuation == directory / 'provenance.json',
              'receiving_cli_scope')
    report = R.physical(root, config['reports']) / event['event_id'] / SOURCE_CONTINUATION_DIRECTORY
    original, _ = phase_context(root, directory, config, event, report)
    R.require(args.event == original / 'event.json', 'exact_original_event_new_context')
    with R.locked(original / '.runner.lock'):
        phase_context(root, directory, config, event, report)
        provenance = reference(root, args.receiving_continuation)
        completion = directory / 'completion.json'
        if completion.exists():
            value = R.decode(R.raw(completion))
            R.require(value['receiving_continuation'] == provenance, 'receiving_completion_binding')
            print(R.raw(completion).decode(), flush=True)
            if value.get('outcome') == 'NOT_ESTABLISHED':
                raise SystemExit(1)
            return
        try:
            value = process(root, args.event, config, provenance_path=args.receiving_continuation)
        except Exception as exc:
            value = dict(status=exc.status if isinstance(exc, RecoveryPending)
                         else 'FAILURE_PRESERVED_NO_MODEL_RETRY', at=R.now(),
                         outcome='NOT_ESTABLISHED', no_paid_retry=True,
                         error=type(exc).__name__ + ':' + str(exc)[:1200],
                         receiving_continuation=provenance)
            R.freeze(directory / ('observation-' + str(time.time_ns()) + '.json'), value)
            print(json.dumps(value), flush=True)
            raise SystemExit(1) from exc
        R.freeze(completion, dict(value, receiving_continuation=provenance))
        print(R.raw(completion).decode(), flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] in {'--fresh-phase', '--check-receiving-context'}:
        mode = sys.argv[1]
        parser = argparse.ArgumentParser()
        parser.add_argument(mode, type=Path, required=True)
        parser.add_argument('--request-sha256', required=True)
        args = parser.parse_args()
        request = getattr(args, mode[2:].replace('-', '_'))
        payload = bootstrap_json(request)
        if hashlib.sha256(request.read_bytes()).hexdigest() != args.request_sha256:
            raise ValueError('runner36_bootstrap:phase_request_hash')
        root = Path(payload['root'])
        config_path = root / payload['config']['path']
        config = bootstrap_json(config_path)
        if hashlib.sha256(config_path.read_bytes()).hexdigest() != payload['config']['sha256']:
            raise ValueError('runner36_bootstrap:phase_config_hash')
        bootstrap_relay(root, config)
        if mode == '--fresh-phase':
            phase_worker(request, args.request_sha256)
        else:
            receiving_context_worker(request, args.request_sha256)
    else:
        # Full argument parsing still rejects mixed receiving/repair interfaces.
        argv = sys.argv[1:]
        config_path = Path(argv[argv.index('--config') + 1])
        config = bootstrap_json(config_path)
        root = Path('/opt/quant-fabric')
        bootstrap_relay(root, config)
        sys.path.insert(0, str(R.ROOT / '10_scripts'))
        if '--receiving-continuation' in argv:
            receiving_continuation_main()
        elif '--source-continuation' in argv:
            source_continuation_main()
        else:
            main()
