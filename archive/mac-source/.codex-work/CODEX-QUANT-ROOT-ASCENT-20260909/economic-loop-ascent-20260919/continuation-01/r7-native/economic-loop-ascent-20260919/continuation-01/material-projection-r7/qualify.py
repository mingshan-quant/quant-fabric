"""Model-free qualification, stdout receipt only. Existing frozen inputs required."""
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
import test_material_projection as tests


def ref(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(HERE)) if path.is_relative_to(HERE) else str(path),
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def main():
    stderr, stdout = io.StringIO(), io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
    with contextlib.redirect_stdout(stdout):
        result = unittest.TextTestRunner(stream=stderr, verbosity=2).run(suite)
    p, c, observations = tests.request_fixture()
    task = tests.candidate.model_request(p, 2, c, observations)
    receipt = {
        'schema': 'r7_projection_request_qualification_v1',
        'at': datetime.now(timezone.utc).isoformat(),
        'status': 'LOCAL_PASS' if result.wasSuccessful() else 'LOCAL_FAIL',
        'formal_acceptance': False, 'python': platform.python_version(), 'optimized': sys.flags.optimize,
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'raw_stderr': stderr.getvalue(), 'raw_stdout': stdout.getvalue(),
        'fixture_only_transport_proof': tests.m.request_transport_proof(task),
        'policy_exactbytes_sha256': tests.m.sha((tests.C/'independent-review-04-custody/repair4_policy.json').read_bytes()),
        'policy_digest_in_task': task['params']['supply_policy_sha256'],
        'candidate': [ref(HERE/'candidate/research_development_supply_contract.py'),
                      ref(HERE/'candidate/research_material_projection.py')],
        'production_writes': 0, 'model_calls': 0, 'economic_runs': 0,
    }
    print(json.dumps(receipt, sort_keys=True, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
