"""Persist local negative/recovery evidence only inside the owned R14 directory."""
import json
import os
from pathlib import Path
import subprocess
import sys

import audit as A


def main():
    inputs = {str(A.R4 / name): A.sha(A.read(A.R4 / name)) for name in A.PINS}
    initial = A.inspect()
    for point in initial['codepoints']:
        inputs[point['path']] = A.sha(A.read(Path(point['path'])))
    for name in ('audit.py', 'test_guards.py', 'verify.py', 'BLOCKERS.txt'):
        inputs[str(A.HERE / name)] = A.sha(A.read(A.HERE / name))
    tests = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'test_guards'],
                           cwd=A.HERE, capture_output=True, text=True, timeout=90)
    audit = subprocess.run([sys.executable, '-B', 'audit.py'], cwd=A.HERE,
                           capture_output=True, text=True, timeout=30)
    observed = json.loads(audit.stdout)
    A.require(tests.returncode == 0, 'tests_failed')
    A.require(audit.returncode == 2 and observed['status'] == 'BLOCKED_NO_QUALIFIED_DEPLOYER',
              'audit_must_deny_deployment')
    for path, pin in inputs.items():
        A.read(Path(path), pin)
    value = {
        'status': 'LOCAL_EVIDENCE_PASS_DEPLOYMENT_BLOCKED',
        'tests': {'command': [sys.executable, '-B', '-m', 'unittest', '-v', 'test_guards'],
                  'returncode': tests.returncode, 'stdout': tests.stdout, 'stderr': tests.stderr},
        'audit': {'returncode': audit.returncode, 'stderr': audit.stderr, 'result': observed},
        'verified_input_hashes_before_and_after': inputs,
        'coverage': {
            'V2_scope_owner_adapter_four_prefixes_against_actual_captures': 'PASS_OFFLINE',
            'empty_actor_and_wrong_hash': 'ORIGINAL_PREAUTH_REJECTION_PASS',
            'wrong_actor': 'NECESSARY_ONLY_PROJECTION_REJECTION_NOT_HMAC_TEST',
            'future_expired_naive_resource': 'TIME_PREDICATE_ONLY_PASS_NOT_RESOURCE_QUALIFICATION',
            'interruption': 'HARD_CHILD_EXIT_ORIGINAL_ATOMIC_AND_GUARDED_RECOVERY_PASS',
            'later_writer': 'REGISTRY_SOURCE_MULTITARGET_FAIL_CLOSED_PASS',
            'DB_and_history': 'ONGOING_ISOLATED_SQLITE_AND_APPEND_BYTES_PRESERVED',
            'four_locks': 'ORIGINAL_PATHS_STATIC_CHECK_AND_ISOLATED_FLOCK_CONTENTION_PASS',
            '4GiB_floor': 'ORIGINAL_CONSTANT_CHECK_ONLY_NOT_ACTUAL_HUB_DISK_TEST',
            'owner_drain_restart': 'ORIGINAL_RECOVERY_WITH_SIMULATED_SERVICE_CALLBACKS_ONLY',
            'original_quiescence_inventory_and_jobs': 'NOT_RUN_ON_ACTUAL_HUB',
            'original_Root_HMAC_Registry_current_signature': 'NOT_RUN',
            'original_verified_loader_v4_and_full_I_MC': 'NOT_RUN',
            'qualified_drycheck_and_Source24_CAS_transition': 'NOT_IMPLEMENTED_BLOCKER_FALLBACK',
            'runtime_qualification_and_natural002': 'NOT_RUN_NOT_AUTHORIZED',
        },
        'production_writes': False, 'paid_calls': 0, 'SSH': False,
        'signing': False, 'enqueue': False, 'promotion': False,
    }
    destination = A.HERE / 'verification.json'
    body = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode()
    A.require(destination.resolve() == destination and not destination.exists(), 'unique_owned_evidence')
    with destination.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({'evidence': str(destination), 'deployer': 'BLOCKED',
                      'test_returncode': tests.returncode, 'audit_returncode': audit.returncode}))


if __name__ == '__main__':
    main()
