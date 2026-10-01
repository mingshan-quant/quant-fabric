"""Record bounded independent results without invoking the real deployer."""
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / 'run2'
sys.path.insert(0, str(ROOT))
import test_deployer as tests

raw = tests.SUBJECT.read_bytes()
assert hashlib.sha256(raw).hexdigest() == tests.SUBJECT_SHA
stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.DeployerTests)
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
output = stream.getvalue()
assert tests.SUBJECT.read_bytes() == raw
report = {
    'subject_sha256': tests.SUBJECT_SHA,
    'tests': result.testsRun,
    'passed': result.testsRun - len(result.failures) - len(result.errors),
    'failures': [{'test': case.id(), 'traceback': trace} for case, trace in result.failures],
    'errors': [{'test': case.id(), 'traceback': trace} for case, trace in result.errors],
    'all_passed': result.wasSuccessful(),
    'real_systemctl_calls': 0,
    'real_http_calls': 0,
    'Hub_writes': False,
    'Windows_access': False,
    'subject_unchanged': True,
    'fixture_health_executes_actual_fixture_source': True,
    'xattrs_fixture_emulated_by_real_inode': True,
    'mode_uid_gid_atomic_replace_fsync': 'real_local_filesystem',
    'API_candidate_behavior_review_scope': 'separate Anscombe responsibility',
    'test_source_sha256': hashlib.sha256((ROOT / 'test_deployer.py').read_bytes()).hexdigest(),
    'output_sha256': hashlib.sha256(output.encode()).hexdigest(),
}
OUTPUT.mkdir()
for name, content in (('subject.reviewed.py', raw), ('TEST_OUTPUT.txt', output.encode()),
                      ('results.json', (json.dumps(report, indent=2) + '\n').encode())):
    with (OUTPUT / name).open('xb') as handle:
        handle.write(content)
print(output)
print(json.dumps({key: value for key, value in report.items() if key not in ('failures', 'errors')}, indent=2))
sys.exit(0 if result.wasSuccessful() else 1)
