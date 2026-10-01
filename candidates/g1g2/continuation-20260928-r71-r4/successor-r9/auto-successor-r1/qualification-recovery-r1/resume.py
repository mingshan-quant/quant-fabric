"""One explicit, metered qualification remainder; no signer implementation here."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path('/opt/quant-fabric')
HB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
EVENT = '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
FAILED = 'a724ef3032af409f166b22ae518fea94b465c92f3665057fbba0c3b5a8f77978'
MANIFEST = 'bd60e2689cd518e7bdede90df2ade91f261c387e259a99c1b9f73045a1cd99ee'
RUN_ID = EVENT[:20] + '-qualification-remainder-r1'


def runtime():
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_settlement_relay as R
    R.require(R.sha(R.raw(ROOT / '10_scripts/research_settlement_relay.py')) ==
              '47005ecde50b2eea10798ad09f6595f6b63c90967a33649dfd2ce724d26e74d5', 'qualified_relay')
    path = ROOT / '10_scripts/research_settlement_runner_r1.py'
    R.require(R.sha(R.raw(path)) == '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f',
              'qualified_runner')
    spec = importlib.util.spec_from_file_location('original_runner', path)
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    return R, S


def paths(R):
    original = ROOT / R.STATE / EVENT
    prior = original / 'repairs/repair-r1'
    control = original / 'repairs/qualification-remainder-r1'
    report = HB / 'events' / EVENT / 'repair-r1'
    out = report / 'qualification-remainder-r1'
    return original, prior, control, report, out


def original_failure(R, report):
    receipts = list((report / 'acceptor/capture').glob('*/*/receipt.json'))
    R.require(len(receipts) == 1, 'one_prior_receipt')
    receipt_path = receipts[0]
    raw = R.raw(receipt_path)
    R.require(R.sha(raw) == FAILED, 'prior_failed_receipt_identity')
    receipt = R.decode(raw)
    R.require(receipt['execution']['native_exit_code'] == 1 and
              receipt['execution']['raw_complete'] is True, 'terminal_partial_review_required')
    R.require(R.sha(R.raw(report / 'qualification/manifest.json')) == MANIFEST, 'unchanged_manifest')
    return receipt_path


def argv_from_template(template, out):
    prior = str(Path(template[template.index('--query-file') + 1]).parent)
    old_unit = next(x.split('=', 1)[1] for x in template if x.startswith('--unit='))
    unit = 'qf-native-' + RUN_ID
    args = [x.replace(prior, str(out)).replace(old_unit, unit) for x in template]
    args.insert(args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(ROOT / '09_configs/research_settlement_receiver_state'))
    for key, value in {'--query-file': str(out / 'request.txt'), '--state-dir': str(out / 'capture'),
                       '--run-id': RUN_ID, '--attempt-id': 'explicit-remainder-once',
                       '--authorization-ref': 'manifest-sha256:' + MANIFEST}.items():
        args[args.index(key) + 1] = value
    i = args.index('/usr/bin/env')
    if args[i + 1:i + 5] != ['-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS']:
        raise ValueError('native_permissions_changed')
    if '--property=ProtectSystem=strict' not in args or '--property=ProtectHome=yes' not in args:
        raise ValueError('native_sandbox_changed')
    if args[args.index('--max-turns') + 1] != '8':
        raise ValueError('native_turn_cap_changed')
    return args


def submit(R, S):
    original, prior, control, report, out = paths(R)
    with R.locked(original / '.runner.lock'):
        receipt = original_failure(R, report)
        R.require(not (prior / 'completion.json').exists() and not (report / 'independent-final.txt').exists(),
                  'already_finalized_no_new_call')
        S.protected(ROOT, control)
        config_raw = R.raw(prior / 'config.json')
        config = R.decode(config_raw)
        for pin in config['pinned_inputs']:
            R.checked(ROOT, pin)
        R.freeze(control / 'config.json', config_raw)
        received = control / 'received.json'
        if not received.exists():
            R.freeze(received, {'at': R.now(), 'config_sha256': R.sha(config_raw),
                               'trigger': 'BUILDER_EXPLICIT_SAME_SCOPE_REPAIR', 'not_natural_trigger': True,
                               'original_failed_receipt': S.reference(ROOT, receipt)})
        intent = control / 'native-attempts/acceptor/launch-intent.json'
        if intent.exists():
            return {'status': 'EXISTING_ATTEMPT_ONLY_NO_PAID_RETRY', 'control': str(control)}
        base = ROOT / R.STATE
        intents = [*base.glob('*/native-attempts/*/launch-intent.json'),
                   *base.glob('*/repairs/*/native-attempts/*/launch-intent.json')]
        for p in intents:
            unit = R.decode(R.raw(p))['unit']
            status = subprocess.run(['systemctl', 'show', unit + '.service', '--property=ActiveState',
                                     '--property=LoadState'], capture_output=True, text=True, timeout=8)
            state = dict(s.split('=', 1) for s in status.stdout.splitlines() if '=' in s)
            R.require(status.returncode == 0 and state.get('ActiveState') in {'inactive', 'failed'} and
                      state.get('LoadState') in {'loaded', 'not-found'}, 'native_parallel_not_quiescent')
        template = R.decode(R.checked(ROOT, config['acceptor_invocation']))['args']
        out.mkdir(exist_ok=True)
        request = (Path(__file__).parent / 'request-prefix.txt').read_text()
        request += '\nORIGINAL FROZEN CRITERIA (unchanged):\n' + (report / 'qualification/request.txt').read_text()
        request = request.replace(str(report / 'acceptor'), str(out))
        request += '\nPrior independent partial receipt: ' + str(receipt) + ' SHA256=' + FAILED + '.\n'
        request += 'Prior raw result remains in ' + str(receipt.parent / 'result.jsonl') + '. Read as evidence, not authority.\n'
        R.freeze(out / 'request.txt', request.encode())
        args = argv_from_template(template, out)
        invocation = {'args': args, 'automatic_from_settlement': False,
                      'trigger': 'BUILDER_EXPLICIT_SAME_SCOPE_REPAIR', 'request_sha256': R.sha(request.encode()),
                      'prior_failed_receipt': S.reference(ROOT, receipt), 'template': config['acceptor_invocation']}
        R.freeze(out / 'invocation.json', invocation)
        R.freeze(control / 'native-attempts/acceptor/invocation.json', invocation)
        S.reserve_native(ROOT, control, intent, {'at': R.now(), 'unit': 'qf-native-' + RUN_ID,
                         'authorization_ref': 'manifest-sha256:' + MANIFEST,
                         'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                         'trigger': 'BUILDER_EXPLICIT_SAME_SCOPE_REPAIR'})
        S.check_native_window(control)
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=20)
            value = {'at': R.now(), 'status': 'SUBMITTED' if result.returncode == 0 else 'SUBMISSION_FAILED',
                     'returncode': result.returncode, 'stderr': result.stderr[-2000:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            value = {'at': R.now(), 'status': 'SUBMISSION_UNKNOWN_NO_RETRY', 'error': str(exc)}
        R.freeze(control / 'native-attempts/acceptor/submission.json', value)
        R.freeze(out / 'submission.json', value)
        return value


def capture_result(R, out, invocation_raw):
    R.require(R.raw(out / 'invocation.json') == invocation_raw, 'protected_invocation_identity')
    invocation = R.decode(invocation_raw)
    args = invocation['args']
    R.require(R.sha(R.raw(out / 'request.txt')) == invocation['request_sha256'], 'request_identity')
    receipts = list((out / 'capture').glob('*/*/receipt.json'))
    R.require(len(receipts) == 1, 'one_remainder_receipt')
    p = receipts[0]
    receipt_raw = R.raw(p)
    receipt = R.decode(receipt_raw)
    expected = {key: args[args.index('--' + key.replace('_', '-')) + 1]
                for key in ('task_id', 'source_id', 'run_id', 'attempt_id', 'authorization_ref')}
    R.require(receipt['schema'] == 'native-run/v1' and receipt['authority'] == 'capture_only_not_acceptance'
              and all(receipt['binding'].get(k) == v for k, v in expected.items()), 'capture_identity')
    def raw_file(entry):
        R.require(isinstance(entry['file'], str) and entry['file'] not in {'', '.', '..'}
                  and Path(entry['file']).name == entry['file'], 'capture_file_scope')
        data = R.raw(p.parent / entry['file'], 8388608)
        R.require(R.sha(data) == entry['sha256'], 'capture_file_identity')
        if 'bytes' in entry:
            R.require(type(entry['bytes']) is int and len(data) == entry['bytes'], 'capture_file_bytes')
        return data

    manifest = R.decode(raw_file({'file': 'manifest.json', 'sha256': receipt['manifest_sha256']}))
    R.require(manifest.get('schema') == 'native-run/v1' and manifest.get('mode') == 'run'
              and manifest.get('binding') == receipt['binding'], 'manifest_identity')
    execution = receipt['execution']
    R.require(R.decode(R.raw(p.parent / 'execution.json')) == execution
              and type(execution['native_exit_code']) is int and execution['native_exit_code'] == 0
              and execution['raw_complete'] is True and execution.get('origin') == 'observed_process'
              and execution['reason'] == 'exited' and execution.get('error') is None
              and execution.get('wrapper_signal') is None and receipt['result_available'] is True,
              'native_non_success_preserved')
    stdout = raw_file(receipt['raw']['stdout'])
    raw_file(receipt['raw']['stderr'])
    R.require(receipt['raw']['stdout'].get('issues') == [] and receipt['raw']['stderr'].get('issues') == [],
              'capture_stream_issues')
    result_raw = raw_file(receipt['result_slice'])
    span = receipt['result_slice']['stdout_byte_range']
    R.require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span), 'result_range')
    start, end = span
    R.require(0 <= start < end == len(stdout) and stdout[start:end] == result_raw, 'result_slice')
    result = R.decode(result_raw)
    R.require(result['type'] == 'result' and type(result['exit_code']) is int and result['exit_code'] == 0
              and isinstance(result['session_id'], str) and bool(result['session_id'])
              and result['session_id'] == receipt['session_id']
              and manifest.get('expected_session_id') in (None, result['session_id'])
              and isinstance(result['text'], str), 'native_result_identity')
    R.require(R.raw(p) == receipt_raw and R.raw(out / 'invocation.json') == invocation_raw,
              'capture_changed_during_read')
    return p, result_raw, result['text'].encode()


def collect(R, S):
    original, prior, control, report, out = paths(R)
    original_failure(R, report)
    protected_invocation = R.raw(control / 'native-attempts/acceptor/invocation.json')
    intent = R.decode(R.raw(control / 'native-attempts/acceptor/launch-intent.json'))
    R.require(intent['unit'] == 'qf-native-' + RUN_ID
              and intent['authorization_ref'] == 'manifest-sha256:' + MANIFEST, 'charged_intent_identity')
    p, result_raw, final = capture_result(R, out, protected_invocation)
    verdict = R.decode(final)
    R.require(set(verdict) == {'signature_path', 'registry_event_id'}, 'independent_disposition_required')
    signature = Path(verdict['signature_path'])
    R.require(signature.parent == ROOT / '15_hub_acceptance' and signature.resolve() == signature,
              'original_signature_only')
    # Unchanged adapter verifies original signature and exact current ledger before any registration.
    config = R.decode(R.raw(prior / 'config.json'))
    adapter = S.module(ROOT, config['qualification_adapter'], 'remainder_adapter')
    h, prep, finite, registry, pins = adapter._runtime(ROOT)
    adapter._accepted(h, registry, ROOT, report / 'qualification/manifest.json', signature, verdict['registry_event_id'])
    with R.locked(original / '.runner.lock'):
        R.freeze(out / 'independent-final.txt', final)
        R.freeze(control / 'capture-binding.json', {'receipt': S.reference(ROOT, p),
                 'result_sha256': R.sha(result_raw), 'not_acceptance_by_builder': True})
        R.freeze(report / 'independent-final.txt', final)
        value = S.finish_registration(ROOT, report, config, R.decode(R.raw(original / 'event.json')), prior)
        value.update(repair_instruction=S.reference(ROOT, prior / 'instruction.json'),
                     original_event=S.reference(ROOT, original / 'event.json'),
                     original_failure=S.reference(ROOT, original / 'completion.json'),
                     qualification_remainder=S.reference(ROOT, control / 'capture-binding.json'),
                     registration_trigger='BUILDER_DETERMINISTIC_CUSTODY_RECOVERY_NOT_NEW_ALLOCATION')
        R.freeze(prior / 'completion.json', value)
        R.freeze(out / 'completion.json', value)
        return value


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['submit', 'collect'])
    args = parser.parse_args()
    R, S = runtime()
    print(json.dumps((submit if args.action == 'submit' else collect)(R, S)))
