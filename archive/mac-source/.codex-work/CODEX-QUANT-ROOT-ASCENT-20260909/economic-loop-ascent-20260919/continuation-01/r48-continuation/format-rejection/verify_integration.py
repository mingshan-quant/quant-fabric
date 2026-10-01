"""Local-only test receipt; does not access the Hub or execute research."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

import test_research_proposal_rejection as classifier_tests
import test_planning_integration as integration_tests

here = Path(__file__).resolve().parent
modules = [classifier_tests, integration_tests]
paths = [here / 'research_proposal_rejection.py', here / 'verify_integration.py']
paths += [Path(m.__file__) for m in modules]
paths += [Path(m.__file__) for m in (
    integration_tests.S, integration_tests.G, integration_tests.C, integration_tests.M)]
paths += [classifier_tests.RAW_PATH, classifier_tests.REQUEST_PATH,
          here.parent / 'build-r48-json-native-custody-r2/research_development_feedback.py']
before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
output = io.StringIO()
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules)
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
receipt = {
    'scope': 'LOCAL_BUILDER_TEST_NOT_INDEPENDENT_ACCEPTANCE',
    'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
    'successful': result.wasSuccessful() and before == after,
    'candidate_and_fixture_hashes_unchanged_during_run': before == after,
    'hashes': before, 'output': output.getvalue(),
    'limits': ['Actual idea02 raw evidence and frozen expected params; isolated synthetic canonical/auth history.',
               'Parent authority, material adapter and program state mocked; not live authorization proof.',
               'Real SQLite reader, input/claim checks, classifier, planning, child reservation, CAS and receipt replay exercised.',
               'Original decisions, canonical failed status and consumed reservations unchanged.',
               'No production writes, economic execution or independent acceptance.'],
    'feedback_finding': {
        'status': 'HISTORICAL_STATUS_TRUTHFUL_BUT_PLANNING_PROOF_NOT_MODEL_VISIBLE',
        'detail': 'inherited_feedback_v2 reads original decisions via rounds_at. The new child transaction preserves predecessor-rejection-disposition.json, but the historical feedback projection does not consume it. Do not claim the next model learned the malformed-output classification.'}}
(here / 'integration-results.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(output.getvalue(), end='')
for p in [Path(integration_tests.S.__file__), Path(integration_tests.G.__file__),
          here / 'research_proposal_rejection.py', here / 'integration-results.json']:
    print(p.name, hashlib.sha256(p.read_bytes()).hexdigest())
sys.exit(0 if receipt['successful'] else 1)
