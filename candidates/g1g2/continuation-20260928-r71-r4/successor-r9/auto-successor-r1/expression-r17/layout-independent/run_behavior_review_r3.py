"""Recheck only the two reported defects; preserve all earlier evidence."""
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
old_names = ('BEHAVIOR_REVIEW.md', 'behavior_evidence.json', 'behavior_tests.raw.txt',
             'test_behavior_independent.py', 'run_behavior_review.py', 'REVIEW.md', 'REVIEW_R2.md')
paths = [HERE/n for n in old_names]
paths += [ROOT/n for n in ('fresh_behavior_identity_candidate.py',
    'fresh_behavior_identity_candidate_r2_retained.py', 'fresh_behavior_identity_preimage.py',
    'test_behavior_arithmetic_candidate.py', 'candidate/10_scripts/deterministic_hypothesis_dsl.py')]
def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
before = hashes()
previous = json.loads((HERE/'behavior_evidence.json').read_bytes())
assert before['fresh_behavior_identity_candidate_r2_retained.py'] == previous['before']['fresh_behavior_identity_candidate.py']
assert before['layout-independent/test_behavior_independent.py'] == previous['before']['layout-independent/test_behavior_independent.py']
names = [
    'test_behavior_independent.Independent.test_legal_legacy_numeric_string_preserved',
    'test_behavior_independent.Independent.test_dead_arithmetic_cannot_escape_old_behavior',
    'test_behavior_arithmetic_candidate.Tests.test_legacy_string_multiply_preserved',
    'test_behavior_arithmetic_candidate.Tests.test_dead_new_arithmetic_does_not_escape_old_behavior',
]
stream = io.StringIO()
with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
raw = stream.getvalue()
(HERE/'behavior_r3_tests.raw.txt').write_text(raw)
after = hashes()
evidence = {'at': datetime.now(timezone.utc).isoformat(),
    'scope': 'ONLY_B1_B2_ORIGINAL_COUNTEREXAMPLES_AND_CORRESPONDING_MAIN_REGRESSIONS',
    'selected_tests': names, 'tests': result.testsRun, 'failures': len(result.failures),
    'errors': len(result.errors), 'test_success': result.wasSuccessful(),
    'before': before, 'after': after, 'inputs_unchanged': before == after,
    'retained_candidate_matches_original_failed_candidate': True,
    'old_independent_suite_matches_original_hash': True,
    'economic_computation': False, 'Root_writes': 0,
    'native_model_paid_signature_calls': 0, 'technical_review_only': True}
(HERE/'behavior_r3_evidence.json').write_text(json.dumps(evidence, indent=2)+'\n')
print(raw)
print(json.dumps(evidence))
sys.exit(0 if result.wasSuccessful() and before == after else 1)
