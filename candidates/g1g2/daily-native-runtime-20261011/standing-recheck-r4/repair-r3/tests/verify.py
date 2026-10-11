"""R3-only writes, unchanged 75-case regression and original compiler cases."""
import ast
import difflib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parents[1]
PARENT = BASE.parent


def identity(path):
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def frozen_inputs():
    files = [PARENT / 'RETURN.md', *PARENT.glob('main_native_readonly*.py')]
    for directory in ('source', 'candidate', 'tests', 'publication', 'publication-r2', 'repair-r2'):
        files.extend(p for p in (PARENT / directory).rglob('*') if p.is_file())
    for directory in ('review', 'review-r2'):
        files.extend(p for p in (PARENT / directory).iterdir() if p.is_file())
    return {str(path.relative_to(PARENT)): identity(path) for path in sorted(files)}


before = frozen_inputs()
if before['repair-r2/candidate/reporting_snapshot.py'] != {
        'bytes': 84832, 'sha256': 'f57a019277b7bf34aaf64c4e02a277ddcaf3e0687b2ec3e33d7424f54d36ed56'}:
    raise ValueError('FROZEN_R2_IDENTITY_CHANGED')


def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork'):
        raise RuntimeError('TEST_REAL_PROCESS_OR_NETWORK_FORBIDDEN')
    if event == 'exec' and args[0].co_filename == '<standing-main>':
        raise RuntimeError('COMPILED_MAIN_MUST_NOT_EXECUTE')
    if event == 'import' and args[0].startswith(('research_', 'observer_', 'safe_task_', 'worker_')):
        raise RuntimeError('PRODUCER_IMPORT_FORBIDDEN')
    if event == 'open':
        path, mode, flags = args
        write = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if write and not isinstance(path, int) and not Path(path).resolve().is_relative_to(BASE):
            raise RuntimeError('WRITE_OUTSIDE_REPAIR_R3')
        if isinstance(path, (str, bytes)) and os.fsdecode(path).startswith(('/opt/quant-fabric/', '/etc/cron.d/')):
            raise RuntimeError('LIVE_FILE_READ_FORBIDDEN')


sys.addaudithook(audit)
import test_standing_recheck as author
import test_repair as repair
import test_type_params as added

# Select only test-class definitions. Neither review script's top-level
# publisher/probe imports, copying, suite execution nor output writes are run.
observations = {}
namespace = {'__name__': 'unchanged_reviewer_assertions', 'author': author,
             'unittest': unittest, 'json': json, 'Path': Path, 'patch': patch,
             'os': os, 'sha': author.sha, 'observations': observations,
             'ast': ast, 'types': types, 'REVIEW': BASE / 'tests/reviewer-fixtures'}
namespace['REVIEW'].mkdir(exist_ok=True)
tree = ast.parse((PARENT / 'review/test_independent.py').read_bytes())
checker = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CheckerCases')
exec(compile(ast.Module(body=[checker], type_ignores=[]), '<unchanged-Bacon-CheckerCases>', 'exec'), namespace)
OriginalCases = namespace['CheckerCases']
namespace['OriginalCases'] = OriginalCases
delta_tree = ast.parse((PARENT / 'review-r2/verify_review.py').read_bytes())
delta = next(n for n in delta_tree.body if isinstance(n, ast.ClassDef) and n.name == 'CompilerDeltaCases')
exec(compile(ast.Module(body=[delta], type_ignores=[]), '<unchanged-Bacon-CompilerDeltaCases>', 'exec'), namespace)
CompilerCases = namespace['CompilerDeltaCases']
delta_names = sorted(n for n in CompilerCases.__dict__ if n.startswith('test_'))
added_names = sorted(n for n in added.TypeParameterCases.__dict__ if n.startswith('test_'))

baseline_spec = importlib.util.spec_from_file_location('frozen_r2', PARENT / 'repair-r2/candidate/reporting_snapshot.py')
baseline = importlib.util.module_from_spec(baseline_spec)
baseline_spec.loader.exec_module(baseline)
baseline_output = io.StringIO()
with patch.object(author, 'report', baseline):
    baseline_result = unittest.TextTestRunner(stream=baseline_output, verbosity=2).run(
        unittest.TestSuite(CompilerCases(name) for name in delta_names))
baseline_observations = dict(observations)
expected_failures = {'test_generic_generator_bootstrap_is_dormant', 'test_generic_generator_direct_is_dormant'}
baseline_reproduced = (
    baseline_result.testsRun == 3 and not baseline_result.errors and not baseline_result.skipped
    and {test._testMethodName for test, _ in baseline_result.failures} == expected_failures
    and all(value['status'] == 'CONFIGURED_DAEMON_ACTIVE'
            for name, value in baseline_observations.items() if name.rsplit('.', 1)[-1] in expected_failures))
observations.clear()

suite = unittest.TestSuite()
for cls in (author.StandingTests, repair.RepairCases, OriginalCases):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
suite.addTests(CompilerCases(name) for name in delta_names)
suite.addTests(added.TypeParameterCases(name) for name in added_names)
output = io.StringIO()
started = time.monotonic()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
elapsed = time.monotonic() - started
fixture = author.StandingTests('test_fresh_new_exact_bytes_success')
fixture.setUp()
try:
    positive = fixture.check('CONFIGURED_DAEMON_ACTIVE')
    reads = fixture.reads
    actual_main = next(n for n in ast.parse(fixture.files[fixture.entry]).body
                       if isinstance(n, ast.FunctionDef) and n.name == 'main')
    actual_shape = {'entry_sha256': author.sha(fixture.files[fixture.entry]),
                    'main_lineno': actual_main.lineno,
                    'main_type_params_count': len(getattr(actual_main, 'type_params', ()))}
finally:
    fixture.tearDown()
unchanged = before == frozen_inputs()
success = result.wasSuccessful() and not result.skipped and baseline_reproduced and unchanged
record = {
    'scope': 'R3_AUTHOR_REGRESSION_NOT_INDEPENDENT_ACCEPTANCE_OR_DEPLOYMENT',
    'observed_utc': datetime.now(timezone.utc).isoformat(), 'python': platform.python_version(),
    'candidate': identity(author.CANDIDATE),
    'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
    'skipped': len(result.skipped), 'expected_failures': len(result.expectedFailures),
    'groups': {'unchanged_prior_regression': 75, 'unchanged_Bacon_compiler_delta': len(delta_names),
               'added_support_boundary_cases': len(added_names)},
    'elapsed_seconds': round(elapsed, 6), 'successful': success,
    'r2_two_counterexamples_reproduced': baseline_reproduced,
    'baseline_failed_tests': [test.id() for test, _ in baseline_result.failures],
    'baseline_observations': baseline_observations, 'r3_reviewer_observations': observations,
    'test_identities': {p.name: identity(p) for p in sorted((BASE / 'tests').glob('*.py'))},
    'frozen_inputs_unchanged': unchanged, 'frozen_input_identities': before,
    'actual_entry_shape': actual_shape, 'fresh_input_sandbox_result': positive, 'sandbox_reads': reads,
    'review_reuse': 'Unchanged CheckerCases and CompilerDeltaCases AST; REVIEW fixture writes redirected under R3 tests',
    'source_reuse': '../source; no source bundle copy',
    'producer_import_or_execution': False, 'native_probe': 'NOT_RUN',
    'production_acceptance': False,
}
(BASE / 'tests/R2_BASELINE_REPRO_OUTPUT.txt').write_text(baseline_output.getvalue())
(BASE / 'tests/TEST_OUTPUT.txt').write_text(output.getvalue())
(BASE / 'tests/RESULT.json').write_text(json.dumps(record, indent=2) + '\n')
r2 = (PARENT / 'repair-r2/candidate/reporting_snapshot.py').read_text().splitlines(keepends=True)
r3 = author.CANDIDATE.read_text().splitlines(keepends=True)
(BASE / 'candidate/repair-from-r2.patch').write_text(''.join(difflib.unified_diff(
    r2, r3, fromfile='r2/reporting_snapshot.py', tofile='r3/reporting_snapshot.py')))
print(output.getvalue(), end='')
print(json.dumps({k: record[k] for k in ('candidate', 'tests_run', 'groups', 'elapsed_seconds',
    'successful', 'r2_two_counterexamples_reproduced', 'frozen_inputs_unchanged', 'actual_entry_shape')}))
sys.exit(0 if success else 1)
