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

try:
    import research_settlement_choices_contract as C
except ModuleNotFoundError as exc:
    if exc.name != 'research_settlement_choices_contract':
        raise
    import settlement_choices_contract as C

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


def process(root, event_path, config, *, instruction_path=None):
    event = R.decode(R.raw(event_path))
    directory = protected(root, event_path.parent)
    report = R.physical(root, config['reports']) / event['event_id']
    original_choices = None
    run_prefix = event['event_id'][:20]
    if instruction_path is not None:
        directory, report, original_choices = repair_context(root, event, directory, report, config, instruction_path)
        run_prefix += '-repair-r1'
    report.mkdir(parents=True, exist_ok=True)
    for ref in config['pinned_inputs']:
        R.checked(root, ref)
    if (directory / 'registration-intent.json').exists() or (report / 'independent-final.txt').exists():
        # Original F.register validates committed replay independently of the
        # now-advanced registry pointer. No model or new allocation is invoked.
        return finish_registration(root, report, config, event, directory)
    if (directory / 'native-attempts/acceptor/launch-intent.json').exists():
        _, final = recover_native(root, report, config, event, directory, 'acceptor', run_prefix)
        R.freeze(report / 'independent-final.txt', final.encode())
        return finish_registration(root, report, config, event, directory)
    intake_path = report / 'intake/intake.json'
    governance_started = (directory / 'native-attempts/governance/launch-intent.json').exists()
    if governance_started:
        receipt_path, final = recover_native(root, report, config, event, directory, 'governance', run_prefix)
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
        receipt_path, final = native(root, report / 'governance', config['governance_invocation'], request,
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
        run_prefix + '-qual', control_dir=directory)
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


if __name__ == '__main__':
    sys.path.insert(0, str(R.ROOT / '10_scripts'))
    main()
