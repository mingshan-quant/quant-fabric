"""Read-only custody discovery, not acceptance, signing, refresh, or retry.

Caller supplies the pinned original relay and qualification adapter. Unknown
capture/command shapes fail closed. No model prose is parsed as authority.
"""
from datetime import datetime
import json
from pathlib import Path
import shlex

STATE = '09_configs/research_settlement_receiver_state'
BINDING = ('task_id', 'source_id', 'run_id', 'attempt_id', 'authorization_ref')
STREAM_LIMIT = 8388608


def require(ok, reason):
    if not ok:
        raise ValueError('signed_recovery:' + reason)


def instant(value):
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None, 'timezone_required')
    return result


def flag(args, name):
    require(args.count(name) == 1 and args.index(name) + 1 < len(args), 'invocation_flag:' + name)
    return args[args.index(name) + 1]


def signer_command(command, root, manifest, out):
    """Recognize only a direct original signer command, never interpret shell."""
    require(isinstance(command, str) and not any(c in command for c in '$`\n\r;&|<>'),
            'unsupported_signer_command')
    args = shlex.split(command)
    if args[:1] == ['PYTHONPATH=' + str(root / '10_scripts')]:
        args = args[1:]
    require(args[:3] == [str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
                         str(root / '10_scripts/hub_canonical_accept.py')], 'original_signer_command')
    values = {}
    allowed = {'--manifest', '--p0', '--p1', '--p2', '--decision', '--notes',
               '--engineering-value-assessment', '--criteria', '--judge-runtime-attestation'}
    require(len(args[3:]) % 2 == 0, 'signer_argument_pairs')
    for key, value in zip(args[3::2], args[4::2]):
        require(key in allowed and (key == '--notes' or key not in values), 'signer_argument')
        values[key] = value
    require(values.get('--manifest') == str(manifest), 'signer_manifest')
    require(values.get('--decision') in {'ACCEPTED', 'ACCEPTED_WITH_NOTES'}, 'signer_decision')
    for layer in ('p0', 'p1', 'p2'):
        path = Path(values['--' + layer])
        require(path.is_absolute() and path.is_relative_to(out) and path != out
                and path.resolve() == path and '..' not in path.parts
                and not path.is_relative_to(out / 'capture'), 'review_output_scope')
    require(len({values['--' + layer] for layer in ('p0', 'p1', 'p2')}) == 3, 'distinct_review_outputs')
    return values


def ordered_native_rows(rows, session, launched):
    require(rows and rows[0].get('type') == 'system'
            and rows[0].get('subtype') == 'init'
            and rows[0].get('session_id') == session,
            'native_init_must_precede_history')
    init_ms = rows[0].get('timestamp')
    require(type(init_ms) is int and init_ms >= launched.timestamp() * 1000,
            'native_init_time')
    require(rows[-1].get('type') == 'result', 'native_result_must_end_stream')
    last_ms = init_ms
    for row in rows[1:-1]:
        require(not (row.get('type') == 'system' and row.get('subtype') == 'init'),
                'duplicate_native_init')
        if row.get('type') in {'tool_use', 'tool_result'}:
            timestamp = row.get('timestamp')
            require(type(timestamp) is int and timestamp >= last_ms,
                    'native_tool_order')
            last_ms = timestamp
    return init_ms


def signing_record(R, rows, root, manifest, out, session, launched, init_ms):
    # Hermes' observed stream uses tool_use/tool_result without call IDs. Only
    # an unambiguous, serial terminal pair is supported; no name/FIFO guessing.
    pending = None
    found = []
    for row in rows:
        if 'session_id' in row:
            require(row['session_id'] == session, 'mixed_native_sessions')
        kind = row['type']
        if kind == 'tool_use':
            require(pending is None, 'ambiguous_parallel_tools')
            pending = row
        elif kind == 'tool_result':
            require(pending is not None and pending['name'] == row['name'], 'unpaired_tool_result')
            use, pending = pending, None
            if row['name'] != 'terminal':
                continue
            payload = R.decode(row['output'])
            output = payload.get('output')
            if not isinstance(output, str):
                continue
            try:
                recorded = R.decode(output)
            except ValueError:
                continue
            if not isinstance(recorded, dict) or recorded.get('status') != 'HUB_ACCEPTANCE_RECORDED':
                continue
            require(row.get('is_error') is False and payload.get('error') is None
                    and type(payload.get('exit_code')) is int and payload['exit_code'] == 0,
                    'signer_tool_failed')
            require(set(recorded) == {'status', 'acceptance_path', 'acceptance_sha256', 'delivery_identity'},
                    'signer_output_shape')
            command = signer_command(use['input']['command'], root, manifest, out)
            require(type(use.get('timestamp')) is int and type(row.get('timestamp')) is int
                    and max(launched.timestamp() * 1000, init_ms) <= use['timestamp'] <= row['timestamp'],
                    'signer_tool_time')
            found.append((recorded, command, use['timestamp'], row['timestamp']))
    require(pending is None and len(found) == 1, 'unique_completed_signer_output_required')
    return found[0]


def discover(R, adapter, root, manifest_path, out, attempt, *, witness_verifier):
    """Return a deterministic evidence descriptor; perform no writes/side effects.

    out and attempt are explicit to support the original acceptor or an already
    authorized remainder. Never search other sessions for a usable acceptance.
    """
    root, manifest_path, out, attempt = map(Path, (root, manifest_path, out, attempt))
    require(root.is_absolute() and root.resolve() == root, 'physical_root')
    require(out.is_relative_to(root / '04_reports') and out.resolve() == out
            and manifest_path.is_relative_to(root / '04_reports')
            and manifest_path.name == 'manifest.json', 'report_scope')
    require(R.STATE == STATE and attempt.is_relative_to(root / STATE)
            and attempt.resolve() == attempt and attempt.parts[-2:] == ('native-attempts', 'acceptor'),
            'protected_acceptor_attempt')
    require((root / STATE).stat().st_mode & 0o777 == 0o700, 'protected_state_mode')
    witness = witness_verifier.verify(R, root, manifest_path, out, attempt)
    files = {ref['path']: ref for ref in witness['evidence']}

    def read(path, limit=2097152):
        require(path.is_relative_to(root) and '..' not in path.parts, 'evidence_scope')
        raw = R.raw(path, limit)
        ref = {'path': str(path.relative_to(root)), 'sha256': R.sha(raw), 'bytes': len(raw)}
        previous = files.setdefault(ref['path'], ref)
        require(previous == ref, 'evidence_changed_during_read')
        return raw

    def reference(path):
        raw = read(path)
        return {'path': str(path.relative_to(root)), 'sha256': R.sha(raw)}

    manifest_ref = reference(manifest_path)
    invocation_raw = read(attempt / 'invocation.json')
    require(read(out / 'invocation.json') == invocation_raw, 'protected_invocation_identity')
    invocation = R.decode(invocation_raw)
    require(R.sha(read(out / 'request.txt')) == invocation['request_sha256'], 'request_identity')
    args = invocation['args']
    require(isinstance(args, list) and all(isinstance(a, str) for a in args)
            and args.count('--') == 1, 'invocation_args')
    expected = {key: flag(args, '--' + key.replace('_', '-')) for key in BINDING}
    require(all(expected.values()) and expected['authorization_ref'] == 'manifest-sha256:' + manifest_ref['sha256']
            and flag(args, '--query-file') == str(out / 'request.txt')
            and flag(args, '--state-dir') == str(out / 'capture'), 'invocation_scope')
    require(all(args.index('--' + key.replace('_', '-')) < args.index('--') for key in BINDING),
            'wrapper_binding_flags')
    require('--property=ReadOnlyPaths=' + str(root / STATE) in args, 'protected_custody_mount')
    intent = R.decode(read(attempt / 'launch-intent.json'))
    require(intent['unit'] == 'qf-native-' + expected['run_id']
            and args.count('--unit=' + intent['unit']) == 1
            and intent['authorization_ref'] == expected['authorization_ref']
            and intent['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'charged_intent_identity')
    launched = instant(intent['at'])
    receipts = list((out / 'capture').glob('*/*/receipt.json'))
    require(len(receipts) == 1, 'unique_native_receipt')
    receipt_path = receipts[0]
    receipt = R.decode(read(receipt_path))
    require(receipt.get('schema') == 'native-run/v1' and receipt.get('authority') == 'capture_only_not_acceptance'
            and all(receipt['binding'].get(k) == v for k, v in expected.items()), 'native_capture_binding')

    def captured(entry, limit=2097152):
        name = entry.get('file')
        require(isinstance(name, str) and name not in {'', '.', '..'} and Path(name).name == name,
                'capture_file_scope')
        raw = read(receipt_path.parent / name, limit)
        require(R.sha(raw) == entry['sha256'], 'capture_file_hash')
        if 'bytes' in entry:
            require(type(entry['bytes']) is int and entry['bytes'] == len(raw), 'capture_file_bytes')
        return raw

    capture_manifest = R.decode(captured({'file': 'manifest.json', 'sha256': receipt['manifest_sha256']}))
    command_bytes = (json.dumps(args[args.index('--') + 1:], sort_keys=True,
                              ensure_ascii=True, separators=(',', ':'), allow_nan=False) + '\n').encode('ascii')
    require(capture_manifest.get('schema') == 'native-run/v1' and capture_manifest.get('mode') == 'run'
            and capture_manifest['binding'] == receipt['binding']
            and capture_manifest['input']['argv_sha256'] == R.sha(command_bytes), 'capture_manifest_identity')
    execution = receipt['execution']
    code = execution.get('native_exit_code')
    require(R.decode(read(receipt_path.parent / 'execution.json')) == execution
            and type(code) is int and code > 0 and execution.get('raw_complete') is True
            and execution.get('origin') == 'observed_process' and execution.get('reason') == 'exited'
            and execution.get('error') is None and execution.get('wrapper_signal') is None
            and receipt.get('result_available') is True, 'terminal_native_failure_required')
    stdout = captured(receipt['raw']['stdout'], STREAM_LIMIT)
    captured(receipt['raw']['stderr'], STREAM_LIMIT)
    require(all(receipt['raw'][stream].get('issues') == [] for stream in ('stdout', 'stderr')), 'stream_issues')
    result_raw = captured(receipt['result_slice'])
    span = receipt['result_slice'].get('stdout_byte_range')
    require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
            and 0 <= span[0] < span[1] == len(stdout) and stdout[span[0]:span[1]] == result_raw, 'result_slice')
    result = R.decode(result_raw)
    session = receipt['session_id']
    require(session == witness['session_id'], 'trusted_original_session_required')
    require(isinstance(session, str) and bool(session) and result.get('type') == 'result'
            and result.get('session_id') == session and type(result.get('exit_code')) is int
            and result['exit_code'] == code and capture_manifest.get('expected_session_id') in (None, session),
            'failed_result_identity')
    lines = stdout.splitlines(keepends=True)
    require(len(lines) <= 10000 and all(line.endswith(b'\n') and len(line) <= 1048576 for line in lines),
            'stream_bounds')
    rows = [R.decode(line) for line in lines]
    require(all(isinstance(row, dict) and isinstance(row.get('type'), str) for row in rows)
            and sum(row['type'] == 'result' for row in rows) == 1, 'stream_result_count')
    init = [row for row in rows if row['type'] == 'system' and row.get('subtype') == 'init']
    require(len(init) == 1 and init[0]['session_id'] == session, 'native_session_init')
    init_ms = ordered_native_rows(rows, session, launched)
    recorded, command, started_ms, finished_ms = signing_record(
        R, rows, root, manifest_path, out, session, launched, init_ms)
    signature_path = Path(recorded['acceptance_path'])
    require(signature_path.parent == root / '15_hub_acceptance', 'original_signature_path')
    signature_ref = reference(signature_path)
    require(signature_ref['sha256'] == recorded['acceptance_sha256'], 'captured_signature_hash')
    signature = R.decode(read(signature_path))
    require(signature['delivery_identity'] == recorded['delivery_identity']
            and signature['decision'] == command['--decision'], 'captured_signature_identity')
    reviewed_ms = instant(signature['reviewed_at']).timestamp() * 1000
    require(started_ms <= reviewed_ms <= finished_ms, 'signature_not_from_this_tool_call')
    for layer in ('p0', 'p1', 'p2'):
        source = Path(command['--' + layer])
        snapshot = Path(signature[layer + '_snapshot_path'])
        require(snapshot.parent == root / '15_hub_acceptance/review_snapshots', 'snapshot_scope')
        raw = read(source)
        require(raw == read(snapshot) and R.sha(raw) == signature[layer + '_snapshot_sha256'], 'review_snapshot_identity')
    # No reimplementation of signer/Registry criteria, nor any Registry refresh.
    h, _, _, registry, _ = adapter._runtime(root)
    sig_ref, event_raw = adapter._accepted(h, registry, root, manifest_path, signature_path)
    require(sig_ref == signature_ref, 'accepted_signature_changed')
    event = R.decode(event_raw)
    proof = dict(schema_version='signed_side_effect_custody_v1',
                 status='COMMITTED_ACCEPTANCE_CUSTODY_NOT_NATIVE_SUCCESS',
                 native_status='FAILURE_PRESERVED_NO_MODEL_RETRY', native_exit_code=code,
                 native_session_id=session, manifest=manifest_ref, signature=signature_ref,
                 provenance_kind=witness['kind'], process_identity=witness['process_identity'],
                 registry_event_id=event['event_id'], registry_event_sha256=R.sha(event_raw),
                 output_path=str(out.relative_to(root)), attempt_path=str(attempt.relative_to(root)),
                 evidence=sorted(files.values(), key=lambda ref: ref['path']), no_paid_retry=True)
    for ref in proof['evidence']:
        raw = R.raw(root / ref['path'], STREAM_LIMIT)
        require(len(raw) == ref['bytes'] and R.sha(raw) == ref['sha256'], 'evidence_changed_during_read')
    require(adapter._accepted(h, registry, root, manifest_path, signature_path, event['event_id'])
            == (sig_ref, event_raw), 'acceptance_changed_during_read')
    return proof
