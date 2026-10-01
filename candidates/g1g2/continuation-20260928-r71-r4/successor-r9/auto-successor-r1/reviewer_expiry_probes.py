"""Preserved independent R3 expiry probes, not implementation or acceptance.

python3 -B reviewer_expiry_probes.py --assert-r3
    Verify the three known defects against the exact R3 source/fixture hashes.
    Success means the defects were reproduced, NOT that the implementation passes.

python3 -B reviewer_expiry_probes.py
    Observe the same boundaries on later bytes without asserting the old defects.
    This is evidence for scoped re-review, not an automatic R4 verdict.

Uses the existing disposable ProcessContracts fixture. Native capture, adapter,
signer and Registry results are doubles. No Hub, real subprocess or network call
is permitted. Prints JSON only; no report or implementation file is modified.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from unittest import mock

import test_settlement_runner as T


R3_HASHES = {
    'settlement_relay.py': '2012c7b0eacfd8aae34e2c3f07d35f1ec22708ed049afdacac52eb4965e5c52b',
    'settlement_runner.py': '3f2e4f73abba3fc564ddec77b1440c2b4b64f5414b69335753209704770ddaf2',
    'test_settlement_relay.py': '3d744595e69171f524d51b6130e511566958ce38ddd0c1cff7f35d0f01817453',
    'test_settlement_runner.py': '1f588ededab118459f899236b02cc6f268b815bd5cd0d3dca7693a83533961f6',
}


def source_hashes():
    base = Path(__file__).resolve().parent
    return {name: hashlib.sha256((base / name).read_bytes()).hexdigest()
            for name in R3_HASHES}


@contextmanager
def process_fixture(method):
    case = T.ProcessContracts(method)
    try:
        case.setUp()
        yield case
    finally:
        case.doCleanups()


class Expired(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2101, 1, 1, tzinfo=timezone.utc)


def existing_capture(role):
    with process_fixture('test_native_submission_unknown_main_never_writes_terminal_completion') as case:
        if role == 'acceptor':
            case.governance_text = '{"allocate":true}'

        def stopped_after_capture(root, folder, *args, **kwargs):
            attempt = kwargs['control_dir'] / 'native-attempts' / folder.name
            case.write(attempt / 'launch-intent.json', {
                'fixture_only': True, 'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'})
            result = case.native_result(root, folder, *args, **kwargs)
            if folder.name == role:
                raise T.S.RecoveryPending('AWAITING_EXISTING_NATIVE_RECEIPT',
                                         'fixture interrupted before custody return')
            return result

        case.native.side_effect = stopped_after_capture
        first = case.main()
        first_completion = (case.event_path.parent / 'completion.json').exists()
        case.native.reset_mock()
        case.native.side_effect = case.native_result
        with mock.patch.object(T.R, 'datetime', Expired):
            second = case.main()
        return {
            'probe': 'expired_existing_' + role + '_capture',
            'initial_status': first['status'],
            'initial_completion_exists': first_completion,
            'recovery_status': second['status'],
            'error': second.get('error'),
            'completion_exists': (case.event_path.parent / 'completion.json').exists(),
            'capture_recovery_calls': case.native.call_count,
            'registration_calls': case.adapter.register.call_count,
            'claims_allocation_false': second.get('allocation') is False,
            'real_processes': 0,
            'boundary': 'Orchestration doubles, not authentic capture or acceptance.',
        }


def between_native_phases():
    with process_fixture('test_success_calls_original_adapter_but_does_not_claim_economic_execution') as case:
        case.governance_text = '{"allocate":true}'
        roles = []
        with mock.patch.object(T.R, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 9, 29, tzinfo=timezone.utc)

            def boundary(root, folder, *args, **kwargs):
                roles.append({
                    'role': folder.name,
                    'expired': clock.now.return_value.year == 2101,
                    'existing_attempt': (kwargs['control_dir'] / 'native-attempts'
                                         / folder.name / 'launch-intent.json').exists(),
                })
                result = case.native_result(root, folder, *args, **kwargs)
                if folder.name == 'governance':
                    clock.now.return_value = datetime(2101, 1, 1, tzinfo=timezone.utc)
                return result

            case.native.side_effect = boundary
            result = case.main()
        return {
            'probe': 'expiry_between_native_phases',
            'native_boundary_calls': roles,
            'runner_status': result['status'],
            'real_processes': 0,
            'boundary': 'Native and adapter are doubles; phase entry is not a paid launch or acceptance.',
        }


def assert_r3_defects(results):
    for result in results[:2]:
        assert result['initial_status'] == 'AWAITING_EXISTING_NATIVE_RECEIPT', result
        assert not result['initial_completion_exists'], result
        assert result['recovery_status'] == 'FAILURE_PRESERVED_NO_MODEL_RETRY', result
        assert result['error'] == 'ValueError:settlement_receiver:receiver_resource_window', result
        assert result['completion_exists'], result
        assert result['capture_recovery_calls'] == result['registration_calls'] == 0, result
        assert not result['claims_allocation_false'], result
    assert results[2]['native_boundary_calls'] == [
        {'role': 'governance', 'expired': False, 'existing_attempt': False},
        {'role': 'acceptor', 'expired': True, 'existing_attempt': False},
    ], results[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assert-r3', action='store_true',
                        help='Assert known R3 defects, not repaired behavior.')
    args = parser.parse_args()
    before = source_hashes()
    if args.assert_r3 and before != R3_HASHES:
        raise RuntimeError('R3 hashes changed; omit --assert-r3 for observational re-review.')
    results = [existing_capture('governance'), existing_capture('acceptor'), between_native_phases()]
    after = source_hashes()
    if before != after:
        raise RuntimeError('Source or fixture changed during probes; discard this observation.')
    print(json.dumps({'source_hashes': before, 'r3_hashes_match': before == R3_HASHES,
                      'probes': results, 'production_acceptance': False,
                      'repair_acceptance': False}, indent=2))
    if args.assert_r3:
        assert_r3_defects(results)


if __name__ == '__main__':
    main()
