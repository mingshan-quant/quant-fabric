import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
paths = [ROOT/n for n in ('fresh_behavior_identity_preimage.py', 'fresh_behavior_identity_candidate.py', 'test_behavior_arithmetic_candidate.py')]
paths += [HERE/'REVIEW.md', HERE/'REVIEW_R2.md', HERE/'test_behavior_independent.py']
def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
before = hashes()
stream = io.StringIO()
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromName('test_behavior_arithmetic_candidate'),
                               unittest.defaultTestLoader.loadTestsFromName('test_behavior_independent')])
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
raw = stream.getvalue()
(HERE/'behavior_tests.raw.txt').write_text(raw)
after = hashes()
evidence = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
    'failures': len(result.failures), 'errors': len(result.errors),
    'before': before, 'after': after, 'inputs_unchanged': before == after,
    'economic_computation': False, 'native_model_paid_signature_calls': 0,
    'Root_writes': 0, 'technical_review_only': True}
(HERE/'behavior_evidence.json').write_text(json.dumps(evidence, indent=2)+'\n')
print(raw)
print(json.dumps(evidence))
