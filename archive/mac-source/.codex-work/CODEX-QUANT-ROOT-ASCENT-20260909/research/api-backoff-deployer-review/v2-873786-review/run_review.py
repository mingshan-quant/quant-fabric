"""Run only the existing 8 + 18 cases against the exact Main v2 source."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
import urllib.error

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parent
SUBJECT = PRIOR.parent / 'deploy_api_backoff_v2.py'
OLD_SUBJECT = PRIOR.parent / 'deploy_api_backoff.py'
PIN = '87378610e54d73daee70d2ef2a74e1c68d7fd0e63f8939d7f314cf9bc4c1f94c'
OLD_PIN = 'e45fbef7b306a8bcf174bed829ed0acd924d8046a81668fd78b43e87f2a4e759'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frozen(name, raw):
    with (ROOT / name).open('xb') as handle:
        handle.write(raw)


def prior_hashes():
    return {str(path.relative_to(PRIOR)): sha(path.read_bytes())
            for path in sorted(PRIOR.rglob('*'))
            if path.is_file() and not path.is_relative_to(ROOT)}


before = prior_hashes()
raw = SUBJECT.read_bytes()
old_raw = OLD_SUBJECT.read_bytes()
assert sha(raw) == PIN, 'v2_source_pin_changed'
assert sha(old_raw) == OLD_PIN, 'original_source_pin_changed'

# Removing only these two functions and the module docstring must leave the
# original AST intact, including all switch, CAS, lock and restore behavior.
def unchanged_scope(source):
    tree = ast.parse(source)
    tree.body = [node for index, node in enumerate(tree.body)
                 if not (isinstance(node, ast.FunctionDef)
                         and node.name in {'health', 'ready_health'})
                 and not (index == 0 and isinstance(node, ast.Expr)
                          and isinstance(node.value, ast.Constant)
                          and isinstance(node.value.value, str))]
    return ast.dump(tree, include_attributes=False)


assert unchanged_scope(raw) == unchanged_scope(old_raw), 'unexpected_scope_change'
sys.path.insert(0, str(PRIOR))
import test_deployer_v2 as deployer_prior
readiness_prior = load('prior_readiness_tests', PRIOR / 'readiness-135541/test_readiness.py')

deployer_prior.prior.SUBJECT = SUBJECT
deployer_prior.prior.SUBJECT_SHA = PIN
deployer_prior.prior.ROOT = ROOT


class ActualV2DeployerTests(deployer_prior.RevisedDeployerTests):
    def setUp(self):
        super().setUp()
        # The old harness made sleep a no-op. Advance the same fake monotonic
        # clock instead, retaining the actual source deadline/restore functions.
        self.clock = readiness_prior.Clock()
        self.m.time = self.clock


class ActualV2ReadinessTests(readiness_prior.ReadinessTests):
    def subject(self, revised=True, available_at=0):
        path, pin = (SUBJECT, PIN) if revised else (OLD_SUBJECT, OLD_PIN)
        source = path.read_bytes()
        self.assertEqual(sha(source), pin)
        functions = [node for node in ast.parse(source).body
                     if isinstance(node, ast.FunctionDef)
                     and node.name in {'health', 'ready_health'}]
        self.assertEqual(len(functions), 2)
        clock = readiness_prior.Clock()
        calls = []

        def open_url(url, **kwargs):
            calls.append((clock.now, url, kwargs['timeout']))
            if clock.now < available_at:
                raise urllib.error.URLError(ConnectionRefusedError('synthetic refused'))
            return readiness_prior.Response()

        def require(ok, code):
            if not ok:
                raise ValueError(code)

        module = ModuleType('actual_v2_readiness')
        module.__dict__.update(
            ROOT=ROOT, time=clock, require=require, json=json, sha=sha,
            urllib=SimpleNamespace(request=SimpleNamespace(urlopen=open_url)))
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'),
             module.__dict__)
        return module, clock, calls


class CaseResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = []

    def addSuccess(self, test):
        self.cases.append({'test': test.id(), 'status': 'PASS'})
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.cases.append({'test': test.id(), 'status': 'FAIL'})
        super().addFailure(test, err)

    def addError(self, test, err):
        self.cases.append({'test': test.id(), 'status': 'ERROR'})
        super().addError(test, err)


def run_suite(name, test_class, expected_count):
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(test_class)
    assert suite.countTestCases() == expected_count
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=CaseResult).run(suite)
    output = stream.getvalue().encode()
    report = {
        'subject_path': str(SUBJECT), 'subject_sha256': PIN,
        'tests': result.testsRun, 'passed': result.testsRun - len(result.failures) - len(result.errors),
        'all_passed': result.wasSuccessful(), 'cases': result.cases,
        'failures': [{'test': case.id(), 'traceback': trace} for case, trace in result.failures],
        'errors': [{'test': case.id(), 'traceback': trace} for case, trace in result.errors],
        'output_sha256': sha(output),
    }
    frozen(name + '_TEST_OUTPUT.txt', output)
    frozen(name + '_results.json', (json.dumps(report, indent=2) + '\n').encode())
    print(stream.getvalue())
    return report


frozen('subject.reviewed.py', raw)
readiness = run_suite('readiness', ActualV2ReadinessTests, 8)
deployer = run_suite('deployer', ActualV2DeployerTests, 18)
assert SUBJECT.read_bytes() == raw and OLD_SUBJECT.read_bytes() == old_raw
assert prior_hashes() == before, 'prior_review_files_changed'
report = {
    'at': datetime.now(timezone.utc).isoformat(),
    'subject_path': str(SUBJECT), 'subject_sha256': PIN,
    'original_subject_sha256': OLD_PIN,
    'status': 'PASS_BOUNDED_SOURCE_RECHECK' if readiness['all_passed'] and deployer['all_passed'] else 'FAIL',
    'readiness_tests': {key: readiness[key] for key in ('tests', 'passed', 'all_passed')},
    'deployer_tests': {key: deployer[key] for key in ('tests', 'passed', 'all_passed')},
    'scope_diff': 'Only health, ready_health and module docstring; remaining AST identical.',
    'assertion_methods': 'All 8 readiness and 18 deployer cases inherited unchanged.',
    'harness_adaptations': [
        'Exact Main v2 source path and hash; not the prior readiness proposal.',
        'Inherited deployer harness uses fake monotonic clock advanced by sleep.',
        'Temporary fixture files confined to this successor review directory.'
    ],
    'services_function': 'Actual subject function, not mocked.',
    'functional_restore': 'Both fake units execute old fixture bodies after restart; disk, metadata, health and loaded PID guards retained.',
    'real_local_operations': ['flock', 'mode', 'uid', 'gid', 'replace', 'fsync'],
    'xattrs': 'Original fixture emulation keyed by actual device/inode retained.',
    'prior_files_unchanged': before,
    'subject_unchanged': True, 'original_subject_unchanged': True,
    'real_HTTP_calls': 0, 'real_systemctl_calls': 0, 'Hub_access': False,
    'Hub_writes': False, 'Worker_publication': False, 'live_acceptance': False,
    'residuals': [
        'Advisory lock excludes cooperating writers only; final read-to-replace gap remains for unrelated root writers.',
        'Readiness uses deadline scheduling and remaining socket timeout, not asynchronous interruption of a slowly streaming response.',
        'This does not validate candidate native API behavior, live deployment or economic admission.'
    ],
    'artifacts': {path.name: sha(path.read_bytes()) for path in sorted(ROOT.iterdir()) if path.is_file()},
}
frozen('REVIEW.json', (json.dumps(report, indent=2) + '\n').encode())
print(json.dumps({key: report[key] for key in ('status', 'subject_sha256', 'readiness_tests', 'deployer_tests')}, indent=2))
raise SystemExit(0 if report['status'] == 'PASS_BOUNDED_SOURCE_RECHECK' else 1)
