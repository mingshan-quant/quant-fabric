"""No network/models; prints raw tests and exact packet-derived proof to stdout."""
import contextlib
import hashlib
import io
import json
import platform
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_feasibility as tests


def ref(path):
    data = path.read_bytes()
    return {'path': str(path.relative_to(HERE)), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def main():
    log, output = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output):
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(tests))
    compiled = []
    for path in sorted((HERE/'candidate').glob('*.py')):
        compile(path.read_bytes(), str(path), 'exec')
        compiled.append(ref(path))
    receipt = {'schema': 'proposal_feasibility_r8_builder_qualification_v1',
        'at': datetime.now(timezone.utc).isoformat(),
        'status': 'LOCAL_PASS' if result.wasSuccessful() else 'LOCAL_FAIL',
        'python': platform.python_version(), 'optimized': sys.flags.optimize,
        'pandas': tests.pd.__version__ if tests.pd is not None else None,
        'numpy': tests.np.__version__ if tests.np is not None else None,
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'skipped': [{'test': str(test), 'reason': reason} for test, reason in result.skipped],
        'rendered_seeded_cases': 300 if tests.pd is not None else 0,
        'raw_tests': log.getvalue(), 'raw_stdout': output.getvalue(), 'candidate': compiled,
        'actual_proposal_proof': tests.analyze(tests.ACTUAL['freqtrade_followup']['execution_contract']),
        'actual_fixture': ref(HERE/'fixtures/actual-model-response.json'),
        'dsl': ref(HERE/'dependencies/deterministic_hypothesis_dsl.py'),
        'production_writes': 0, 'model_calls': 0, 'economic_attempts': 0,
        'independent_acceptance': False,
        'test_boundary': 'Local exact-renderer behavior and isolated observer; authenticated receive/program state mocked; NOT live/native acceptance'}
    print(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
