"""Finite native governance continuation. No model output is an allocation by itself."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

try:
    import research_settlement_relay as R
except ModuleNotFoundError as exc:
    if exc.name != 'research_settlement_relay':
        raise
    import settlement_relay as R

PROTECTED_STATE = '09_configs/research_settlement_receiver_state'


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


def module(root, ref, name):
    data = R.checked(root, ref)
    spec = importlib.util.spec_from_loader(name, loader=None)
    value = importlib.util.module_from_spec(spec)
    value.__file__ = str(root / ref['path'])
    exec(compile(data, value.__file__, 'exec'), value.__dict__)
    return value


def reference(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': R.sha(R.raw(path))}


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
    intent_path = directory / 'registration-intent.json'
    if intent_path.exists():
        inputs = R.decode(R.raw(intent_path))
        R.require(inputs['event_id'] == event['event_id'] and inputs['adapter'] == config['qualification_adapter'],
                  'registration_replay_identity')
        for key in ('manifest', 'signature', 'independent_final'):
            R.checked(root, inputs[key])
    else:
        disposition = R.decode(R.raw(report / 'independent-final.txt'))
        R.require(set(disposition) == {'signature_path', 'registry_event_id'}, 'independent_final_fields')
        inputs = {'event_id': event['event_id'], 'adapter': config['qualification_adapter'],
                  'manifest': reference(root, report / 'qualification/manifest.json'),
                  'signature': reference(root, Path(disposition['signature_path'])),
                  'independent_final': reference(root, report / 'independent-final.txt'),
                  'registry_event_id': disposition['registry_event_id']}
        # This must be durable before entering the original register side-effect boundary.
        R.freeze(intent_path, inputs)
    adapter = module(root, config['qualification_adapter'], 'event_qualification_adapter')
    try:
        result = adapter.register(root, root / inputs['manifest']['path'],
                                  root / inputs['signature']['path'], inputs['registry_event_id'])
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
        check_native_window(control_dir)
        R.freeze(intent, {'at': R.now(), 'unit': unit, 'authorization_ref': authorization,
                          'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'})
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


def recover_native(root, report, config, event, directory, role):
    R.require((directory / 'native-attempts' / role / 'launch-intent.json').exists(), 'native_recovery_requires_intent')
    if role == 'governance':
        template, source, prefix, suffix = 'governance_invocation', 'intake/intake.json', 'intake-sha256:', '-gov'
    else:
        template, source, prefix, suffix = 'acceptor_invocation', 'qualification/manifest.json', 'manifest-sha256:', '-qual'
    try:
        return native(root, report / role, config[template], R.raw(report / role / 'request.txt').decode(),
                      prefix + R.sha(R.raw(report / source)), event['event_id'][:20] + suffix, control_dir=directory)
    except RecoveryPending:
        raise
    except Exception as exc:
        raise RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING', type(exc).__name__ + ':' + str(exc)) from exc


def process(root, event_path, config):
    event = R.decode(R.raw(event_path))
    directory = protected(root, event_path.parent)
    report = R.physical(root, config['reports']) / event['event_id']
    report.mkdir(parents=True, exist_ok=True)
    for ref in config['pinned_inputs']:
        R.checked(root, ref)
    if (directory / 'registration-intent.json').exists() or (report / 'independent-final.txt').exists():
        # Original F.register validates committed replay independently of the
        # now-advanced registry pointer. No model or new allocation is invoked.
        return finish_registration(root, report, config, event, directory)
    if (directory / 'native-attempts/acceptor/launch-intent.json').exists():
        _, final = recover_native(root, report, config, event, directory, 'acceptor')
        R.freeze(report / 'independent-final.txt', final.encode())
        return finish_registration(root, report, config, event, directory)
    intake_path = report / 'intake/intake.json'
    governance_started = (directory / 'native-attempts/governance/launch-intent.json').exists()
    if governance_started:
        receipt_path, final = recover_native(root, report, config, event, directory, 'governance')
    else:
        R.validate_config(root, config, event['policy'])
        R.require(R.event(root) == event, 'settlement_changed')
        prep = module(root, config['intake_helper'], 'accepted_intake')
        index = R.decode(R.checked(root, config['evidence_index']))
        R.freeze(report / 'evidence-index.json', index)
        if not intake_path.exists():
            preserve_partial(report / 'intake')
            prep.prepare(root, report / 'intake', root / config['release']['path'],
                         config['release']['sha256'], report / 'evidence-index.json')
        intake = R.decode(R.raw(intake_path))
        R.require(intake['predecessor_policy'] == event['policy'], 'event_intake_binding')
        # Current-state gates apply to new work, not collection of an existing capture.
        F, _ = prep.installed(root, root / config['release']['path'], config['release']['sha256'])
        prep.current(root, F, intake)
        request = (report / 'intake/request.draft.txt').read_text()
        request += '\nEvent-driven continuation, not Main manually requesting another experiment.\n'
        request += R.checked(root, config['research_feedback']).decode()
        request += ('\nCurrent predecessor is ' + event['policy']['path'] + '. Preserve its consumed economic slot. '
                    'If the cited continuing delegation permits an exclusive finite new reservation, decide explicit '
                    'caps and absolute UTC expiry; do not require an unexpired old numeric parent, and do not treat '
                    'available credentials as an unlimited resource. Missing evidence is not a negative finding. '
                    'Use the same bounded profile: actual per-call timeout is 240 seconds, so choose model seconds '
                    'at least 240 and at most300; policy_id must use economic-loop-c01-finite- prefix. '
                    'These are compatibility limits, not dictated allocation quantities. No database access is needed.\n')
        receipt_path, final = native(root, report / 'governance', config['governance_invocation'], request,
                     'intake-sha256:' + R.sha(R.raw(intake_path)), event['event_id'][:20] + '-gov',
                     control_dir=directory)
    R.freeze(report / 'intake/choices.json', final.encode())
    choices = R.decode(final)
    if choices.get('allocate') is not True:
        return {'status': 'GOVERNANCE_WITHHELD', 'event_id': event['event_id'],
                'native_receipt': reference(root, receipt_path), 'decision': reference(root, report / 'intake/choices.json'),
                'allocation': False, 'next_consumer': 'Hermes operational governance; exact evidence/resource condition in decision'}
    check_native_window(directory)
    if governance_started:
        try:
            R.validate_config(root, config, event['policy'])
            R.require(R.event(root) == event, 'settlement_changed')
            prep = module(root, config['intake_helper'], 'accepted_intake')
            intake = R.decode(R.raw(intake_path))
            R.require(intake['predecessor_policy'] == event['policy'], 'event_intake_binding')
            F, _ = prep.installed(root, root / config['release']['path'], config['release']['sha256'])
            prep.current(root, F, intake)
        except Exception as exc:
            raise RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING', type(exc).__name__ + ':' + str(exc)) from exc
    packed_path = report / 'intake/native/packing-receipt.json'
    if not packed_path.exists():
        preserve_partial(report / 'intake/native')
        prep.pack(intake_path, R.sha(R.raw(intake_path)), report / 'intake/choices.json',
                  receipt_path, R.sha(R.raw(receipt_path)))
    adapter = module(root, config['qualification_adapter'], 'event_qualification_adapter')
    prepared = adapter.prepare(root, report / 'qualification', packed_path,
                               root / config['engineering_manifest']['path'])
    # The independent original signer remains the authority. No helper writes a PASS.
    manifest_path = report / 'qualification/manifest.json'
    request_path = report / 'qualification/request.txt'
    check_native_window(directory)
    review_receipt, review_final = native(root, report / 'acceptor', config['acceptor_invocation'],
        request_path.read_text(), 'manifest-sha256:' + R.sha(R.raw(manifest_path)),
        event['event_id'][:20] + '-qual', control_dir=directory)
    R.freeze(report / 'independent-final.txt', review_final.encode())
    return finish_registration(root, report, config, event, directory)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--event', type=Path, required=True)
    p.add_argument('--config', type=Path, required=True)
    args = p.parse_args()
    root = R.ROOT
    R.require(args.config == args.event.parent / 'config.json'
              and args.event.parent.parent == root / R.STATE, 'runner_scope')
    directory = protected(root, args.event.parent)
    with R.locked(directory / '.runner.lock'):
        if (directory / 'completion.json').exists():
            print(R.raw(directory / 'completion.json').decode())
            return
        try:
            received = R.decode(R.raw(directory / 'received.json'))
            intent = R.decode(R.raw(directory / 'launch-intent.json'))
            R.require(received['event_id'] == intent['event_id'] == directory.name
                      and received['config_sha256'] == R.sha(R.raw(args.config)), 'receiver_request_identity')
            value = process(root, args.event, R.decode(R.raw(args.config)))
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
        R.freeze(directory / 'completion.json', value)
        print(json.dumps(value, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    sys.path.insert(0, str(R.ROOT / '10_scripts'))
    main()
