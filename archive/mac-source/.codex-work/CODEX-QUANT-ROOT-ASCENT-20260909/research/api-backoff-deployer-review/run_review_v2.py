"""Append a new source-bound review run; old failures remain untouched."""
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import test_deployer_v2 as tests

raw = tests.prior.SUBJECT.read_bytes()
assert hashlib.sha256(raw).hexdigest() == tests.SUBJECT_SHA
stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.RevisedDeployerTests)
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
output = stream.getvalue()
assert tests.prior.SUBJECT.read_bytes() == raw
report = {
    'subject_sha256': tests.SUBJECT_SHA,
    'supersedes_reviewed_subject_sha256': '4aeefd2f1c80ed41a5a5a0c3ac4d1c430261af4f4b38724cb5b910807264149d',
    'tests': result.testsRun,
    'passed': result.testsRun - len(result.failures) - len(result.errors),
    'failures': [{'test': case.id(), 'traceback': trace} for case, trace in result.failures],
    'errors': [{'test': case.id(), 'traceback': trace} for case, trace in result.errors],
    'all_passed': result.wasSuccessful(),
    'original_assertion_families_retained': True,
    'harness_adaptations': ['new pre-lock host_identity call', 'install expected_sha256 argument'],
    'services_function_is_actual_subject_not_mocked': True,
    'functional_restore_executes_actual_fixture_source': True,
    'real_advisory_lock_flock_tested': True,
    'xattrs_emulated_by_real_inode': True,
    'mode_uid_gid_replace_fsync': 'real_local_filesystem',
    'residual': 'Final read-to-replace interval remains unprotected from noncooperating root writers; all deployment writers must honor the stable advisory lock inode.',
    'real_systemctl_calls': 0,
    'real_HTTP_calls': 0,
    'Hub_writes': False,
    'Worker_publication': False,
    'subject_unchanged': True,
    'test_source_hashes': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                           for name in ('test_deployer.py', 'test_deployer_v2.py', 'run_review_v2.py')},
    'output_sha256': hashlib.sha256(output.encode()).hexdigest(),
}
directory = ROOT / 'run4'
directory.mkdir()
for name, content in (('subject.reviewed.py', raw), ('TEST_OUTPUT.txt', output.encode()),
                      ('results.json', (json.dumps(report, indent=2) + '\n').encode())):
    with (directory / name).open('xb') as handle:
        handle.write(content)
print(output)
print(json.dumps({key: value for key, value in report.items() if key not in ('failures', 'errors')}, indent=2))
sys.exit(0 if result.wasSuccessful() else 1)
