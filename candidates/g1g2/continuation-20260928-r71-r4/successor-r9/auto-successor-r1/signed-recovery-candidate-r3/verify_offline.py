"""Print reviewable results/diffs only; all fixtures stay inside r3."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import integration as I
import test_recovery as R
import test_integration as T

HERE = Path(__file__).resolve().parent

def run():
    files = [p for p in HERE.iterdir() if p.is_file()]
    before = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(R.RecoveryTests),
        unittest.defaultTestLoader.loadTestsFromTestCase(T.IntegrationTests),
        T.adapter_regression_suite()])
    log = io.StringIO()
    factory = tempfile.TemporaryDirectory
    with patch.object(tempfile,'TemporaryDirectory',side_effect=lambda *a,**k:factory(dir=HERE)):
        result = unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    unchanged = before == {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    return dict(status='LOCAL_BUILDER_TESTS_NOT_ACCEPTANCE', tests=result.testsRun,
                failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped),
                passed=result.wasSuccessful() and unchanged, sources_unchanged=unchanged,
                real_linux_boundary_tested=False, real_signature_verified=False,
                deployed=False, paid_calls=0, production_writes=0, native_failure_preserved=True,
                log=log.getvalue(), repair_diff=I.diff('repair'), live_diff=I.diff('live'))

if __name__ == '__main__':
    value = run()
    print(json.dumps(value,sort_keys=True))
    raise SystemExit(0 if value['passed'] else 1)
