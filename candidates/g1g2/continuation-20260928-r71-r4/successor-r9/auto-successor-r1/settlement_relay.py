"""Existing observer's bounded settlement receiver, not a task/allocation writer."""
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
CONFIG = '09_configs/research_settlement_receiver.json'
# Native acceptors may write 14_ledgers/04_reports, never this control custody.
STATE = '09_configs/research_settlement_receiver_state'
TERMINAL = {'BUDGET_COMPLETE', 'PROGRAM_COMPLETE', 'PROGRAM_EXPIRED'}


def require(ok, message):
    if not ok:
        raise ValueError('settlement_receiver:' + message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def physical(root, rel):
    rel = Path(rel)
    require(not rel.is_absolute() and '..' not in rel.parts, 'path_scope')
    path = root / rel
    require(path.resolve() == path and path.is_relative_to(root), 'symlink_or_escape')
    return path


def raw(path, limit=2097152):
    require(path.is_file() and path.resolve() == path and path.stat().st_size <= limit, 'file_bound:' + str(path))
    with path.open('rb') as stream:
        value = stream.read(limit + 1)
    require(len(value) <= limit, 'read_bound')
    return value


def checked(root, ref):
    require(set(ref) == {'path', 'sha256'}, 'reference_fields')
    value = raw(physical(root, ref['path']))
    require(sha(value) == ref['sha256'], 'hash:' + ref['path'])
    return value


def freeze(path, value):
    data = value if isinstance(value, bytes) else encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(raw(path) == data, 'immutable_conflict:' + str(path))
        return
    temp = path.with_name(path.name + '.tmp-' + str(os.getpid()))
    try:
        with temp.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def now():
    return datetime.now(timezone.utc).isoformat()


def delegated(root, config, policy):
    if policy in config['eligible_predecessors']:
        return True
    if config.get('include_registered_descendants') is not True:
        return False
    for path in (root / STATE).glob('*/completion.json'):
        completed = decode(raw(path))
        if completed.get('status') == 'REGISTERED_AWAITING_ORIGINAL_OBSERVER':
            registered = decode(checked(root, completed['registration']))
            if registered.get('policy') == policy:
                return True
    return False


def validate_config(root, config, policy):
    require(config.get('schema_version') == 'research_settlement_receiver_v1'
            and config.get('enabled') is True, 'receiver_disabled_or_schema')
    expires = datetime.fromisoformat(config['expires_at'])
    require(expires.tzinfo is not None, 'timezone_required')
    require(datetime.now(timezone.utc) < expires, 'receiver_resource_window')
    for ref in config['pinned_inputs']:
        checked(root, ref)
    require(delegated(root, config, policy), 'predecessor_not_delegated')


def wrapper_argv(root, directory, config, attempt=0):
    require(directory.parent == physical(root, STATE)
            and len(directory.name) == 64
            and all(c in '0123456789abcdef' for c in directory.name), 'wrapper_identity')
    checked(root, config['runner'])
    unit = 'qf-settlement-' + directory.name[:24]
    if attempt:
        unit += '-recovery-' + str(attempt)
    return ['systemd-run', '--unit=' + unit, '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=900', '--property=TimeoutStopSec=20',
            '--property=StandardOutput=append:' + str(directory / 'wrapper.stdout'),
            '--property=StandardError=append:' + str(directory / 'wrapper.stderr'),
            str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(physical(root, config['runner']['path'])),
            '--event', str(directory / 'event.json'), '--config', str(directory / 'config.json')]


def recover_wrapper(root, directory, runner):
    """Resume custody/registration only; native launch intents prohibit paid replay."""
    if (directory / 'completion.json').exists():
        return {'status': decode(raw(directory / 'completion.json'))['status'], 'launched': False,
                'duplicate_suppressed': True}
    config_raw = raw(directory / 'config.json')
    config = decode(config_raw)
    received = decode(raw(directory / 'received.json'))
    require(received['config_sha256'] == sha(config_raw), 'recovery_config_identity')
    for ref in config['pinned_inputs']:
        checked(root, ref)
    intent = decode(raw(directory / 'launch-intent.json'))
    require(intent['event_id'] == directory.name
            and intent['argv'] == wrapper_argv(root, directory, config), 'recovery_intent_identity')
    histories = sorted(directory.glob('recovery-[12].json'))
    for i, path in enumerate(histories, 1):
        require(path.name == 'recovery-' + str(i) + '.json'
                and decode(raw(path))['argv'] == wrapper_argv(root, directory, config, i),
                'recovery_history_identity')
    last = wrapper_argv(root, directory, config, len(histories))
    active_unit = next(a.split('=', 1)[1] for a in last if a.startswith('--unit='))
    state = runner(['systemctl', 'show', active_unit + '.service', '--property=ActiveState', '--value'],
                   capture_output=True, text=True, timeout=8)
    require(state.returncode == 0, 'wrapper_state_unknown')
    if state.stdout.strip() in {'active', 'activating', 'deactivating'}:
        return {'status': 'RECEIVED_RUNNING', 'launched': False, 'duplicate_suppressed': True}
    if len(histories) >= 2:
        return {'status': 'RECOVERY_LIMIT_REQUIRES_SAME_SCOPE_REPAIR', 'launched': False}
    attempt = len(histories) + 1
    args = wrapper_argv(root, directory, config, attempt)
    freeze(directory / ('recovery-' + str(attempt) + '.json'),
           {'at': now(), 'argv': args, 'native_retry': False})
    result = runner(args, capture_output=True, text=True, timeout=20)
    freeze(directory / ('recovery-result-' + str(attempt) + '.json'),
           {'at': now(), 'returncode': result.returncode, 'stderr': result.stderr[-2000:]})
    return {'status': 'DETERMINISTIC_RECOVERY_SUBMITTED' if result.returncode == 0 else 'RECOVERY_SUBMISSION_FAILED',
            'launched': result.returncode == 0, 'native_retry': False}


def program_status(root, program_ref):
    from research_development_supply_contract import QUIESCENT
    from research_program_controller import program_runtime
    require(set(QUIESCENT) == TERMINAL, 'original_quiescent_contract_changed')
    state, _ = program_runtime(decode(checked(root, program_ref)), root)
    return state['status']


def event(root):
    """Select exact registered policy and immutable terminal receipts, never mtime."""
    registry = decode(raw(root / '09_configs/research_programs_v1.json'))
    pointer = registry.get('development_supply') or {}
    if pointer.get('enabled') is not True:
        return None
    ref = {k: pointer[k] for k in ('path', 'sha256')}
    policy = decode(checked(root, ref))
    if policy.get('finite_allocation', {}).get('schema_version') != 'research_finite_allocation_v1':
        return None
    projected = decode(raw(root / '14_ledgers/research_development_supply_state.json'))
    if projected.get('policy_id') != policy['policy_id'] or projected.get('status') != 'WAIT_BOUNDED_ALLOCATION_REVIEW':
        return None
    base = physical(root, ref['path']).parent
    require(ref['path'] == '11_packages/research_supply/' + policy['policy_id'] + '/policy.json', 'policy_path')
    decisions = []
    for directory in sorted((base / 'requests').glob('[0-9][0-9][0-9]')):
        decision_path = directory / 'decision.json'
        if not decision_path.exists():
            return None
        content = raw(decision_path)
        value = decode(content)
        require(value.get('status') in {'PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED',
                'EXECUTION_FAILURE', 'PROPOSAL_VALIDATED_NO_EXECUTION'}, 'nonterminal_proposal')
        decisions.append({'path': str(decision_path.relative_to(root)), 'sha256': sha(content)})
    expired = datetime.now(timezone.utc) >= datetime.fromisoformat(policy['expires_at'])
    require((decisions or expired) and len(decisions) <= policy['budget']['max_proposals'], 'round_bound')
    programs = decode(raw(root / '14_ledgers/research_program_state.json')).get('programs', [])
    require(isinstance(programs, list) and len(programs) <= 64, 'program_projection_bound')
    if any(p.get('status') not in TERMINAL for p in programs):
        return None
    published = 0
    for decision_ref in decisions:
        decision = decode(checked(root, decision_ref))
        if decision['status'] == 'PROGRAM_PUBLISHED':
            program_ref = decision['program']['program']
            # Current projection intentionally omits earlier disabled programs.
            # Resolve each exact publication through the original runtime reader.
            require(program_status(root, program_ref) in TERMINAL, 'published_program_terminal_binding')
            published += 1
    cap = policy['budget']['max_economic_executions']
    require(expired or len(decisions) == policy['budget']['max_proposals'] or (cap > 0 and published == cap), 'not_settled')
    identity = {'schema_version': 'research_settlement_event_v1', 'policy': ref, 'decisions': decisions,
                'allocation': policy['finite_allocation'], 'kind': 'FINITE_ALLOCATION_SETTLED'}
    stable = {k: identity[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    return dict(identity, event_id=sha(encoded(stable)))


def reconcile(root=ROOT, runner=subprocess.run):
    root = Path(root)
    config_path = physical(root, CONFIG)
    if not config_path.exists():
        return {'status': 'NOT_CONFIGURED', 'launched': False}
    config = decode(raw(config_path))
    require(config.get('schema_version') == 'research_settlement_receiver_v1', 'config_schema')
    if config.get('enabled') is not True:
        return {'status': 'DISABLED', 'launched': False}
    # A committed registry switch can make the old settlement disappear before
    # its wrapper writes completion. Recover that old receipt before new work.
    state = physical(root, STATE)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(state.stat().st_mode & 0o077 == 0, 'control_custody_permissions')
    with locked(state / '.lock'):
        unfinished = [p.parent for p in state.glob('*/launch-intent.json')
                      if not (p.parent / 'completion.json').exists()]
        require(len(unfinished) <= 1, 'multiple_unfinished_receivers')
        if unfinished:
            result = recover_wrapper(root, unfinished[0], runner)
            return dict(result, event_id=unfinished[0].name)
    current = event(root)
    if current is None:
        return {'status': 'NO_SETTLEMENT_EVENT', 'launched': False}
    with locked(state / '.lock'):
        directory = state / current['event_id']
        directory.mkdir(exist_ok=True)
        frozen_event = directory / 'event.json'
        freeze(frozen_event, current)
        receipt = directory / 'received.json'
        if not receipt.exists():
            freeze(receipt, {'event_id': current['event_id'], 'received_at': now(),
                            'receiver': 'observer_candidate_bridge', 'trigger': 'NATURAL_OBSERVER',
                            'config_sha256': sha(raw(config_path)), 'economic_allocation': False})
        if (directory / 'launch-intent.json').exists():
            result = directory / 'completion.json'
            return {'status': decode(raw(result))['status'] if result.exists() else 'RECEIVED_RUNNING_OR_RECOVERY_REQUIRED',
                    'event_id': current['event_id'], 'launched': False, 'duplicate_suppressed': True,
                    'completion_path': str(result)}
        expires = datetime.fromisoformat(config['expires_at'])
        require(expires.tzinfo is not None, 'timezone_required')
        if datetime.now(timezone.utc) >= expires:
            return {'status': 'WAIT_RECEIVER_RESOURCE_WINDOW', 'event_id': current['event_id'], 'launched': False}
        require(type(config['max_events']) is int and 0 < config['max_events'] <= 6, 'receiver_event_cap')
        used = len(list(state.glob('*/launch-intent.json')))
        if used >= config['max_events']:
            return {'status': 'WAIT_RECEIVER_RESOURCE_CAP', 'event_id': current['event_id'], 'launched': False}
        for ref in config['pinned_inputs']:
            checked(root, ref)
        validate_config(root, config, current['policy'])
        unit = 'qf-settlement-' + current['event_id'][:24]
        args = wrapper_argv(root, directory, config)
        freeze(directory / 'config.json', config)
        freeze(directory / 'launch-intent.json', {'at': now(), 'event_id': current['event_id'], 'unit': unit,
               'argv': args, 'authorization': config['authorization'], 'no_automatic_paid_retry': True})
        try:
            result = runner(args, capture_output=True, text=True, timeout=20)
            submission = {'at': now(), 'status': 'SUBMITTED_NOT_COMPLETED' if result.returncode == 0 else 'SUBMISSION_FAILED',
                          'returncode': result.returncode, 'stdout': result.stdout[-4000:], 'stderr': result.stderr[-4000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            submission = {'at': now(), 'status': 'SUBMISSION_UNKNOWN', 'error': type(exc).__name__ + ':' + str(exc)[:500]}
        freeze(directory / 'submission.json', submission)
        return dict(submission, event_id=current['event_id'], launched=submission['status'] == 'SUBMITTED_NOT_COMPLETED')
