"""Run offline tests and freeze a local hash inventory; no deployment entrypoint."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
import integration as I
import test_signed_recovery as T


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    frozen = {name: digest(HERE.parent / name) for name in (
        'NEW/repair-r1/settlement_runner.py', 'qualification_adapter.py',
        'NEW/repair-r1/settlement_relay.py', 'NEW/repair-r1/settlement_choices_contract.py')}
    (HERE / 'runner-integration.diff').write_text(I.diff())
    log = io.StringIO()
    runner = unittest.TextTestRunner(stream=log, verbosity=2)
    candidate = runner.run(unittest.defaultTestLoader.loadTestsFromTestCase(T.RecoveryTests))
    factory = tempfile.TemporaryDirectory
    with patch.object(tempfile, 'TemporaryDirectory', side_effect=lambda: factory(dir=HERE)):
        regression = runner.run(unittest.defaultTestLoader.loadTestsFromTestCase(T.B.AdapterTests))
    unchanged = all(digest(HERE.parent / name) == pin for name, pin in frozen.items())
    (HERE / 'tests.txt').write_text(log.getvalue())
    artifacts = {path.name: digest(path) for path in sorted(HERE.iterdir())
                 if path.is_file() and path.name != 'verification.json'}
    value = dict(status='OFFLINE_CANDIDATE_FROZEN_NOT_DEPLOYED',
                 candidate_tests=candidate.testsRun, original_adapter_regressions=regression.testsRun,
                 failures=len(candidate.failures) + len(regression.failures),
                 errors=len(candidate.errors) + len(regression.errors),
                 passed=candidate.wasSuccessful() and regression.wasSuccessful() and unchanged,
                 frozen_inputs_unchanged=unchanged, frozen_inputs_sha256=frozen,
                 candidate_sha256=artifacts, independently_qualified=False, deployed=False,
                 production_recovery_tested=False, autonomous_recovery_proven=False,
                 real_signature_verification=False, final_acceptance_claim=False)
    (HERE / 'verification.json').write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    print(json.dumps({key: val for key, val in value.items() if 'sha256' not in key}, sort_keys=True))
    return 0 if value['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
