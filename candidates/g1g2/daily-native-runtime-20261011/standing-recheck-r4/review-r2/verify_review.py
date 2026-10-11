"""R2 delta review: immutable inputs, review-only fixtures, no live actions."""
import ast
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
REVIEW = Path(__file__).resolve().parent
ROOT = REVIEW.parent
ISO = REVIEW / 'isolated'
blocked = []
main_compiles = 0


def fd_path(fd):
    if sys.platform == 'darwin':
        return Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, b'\0' * 1024).split(b'\0')[0]))
    return Path(os.readlink('/proc/self/fd/' + str(fd)))


def write_target(path, dir_fd=None):
    target = fd_path(path) if isinstance(path, int) else Path(os.fsdecode(path))
    if not target.is_absolute() and dir_fd not in (None, -1):
        target = fd_path(dir_fd) / target
    target = target.absolute()
    if not target.is_relative_to(REVIEW) or not target.parent.resolve().is_relative_to(REVIEW):
        raise RuntimeError('REVIEW_R2_WRITE_OUTSIDE:' + str(target))


def audit(event, args):
    global main_compiles
    if event.startswith('socket.') or event in (
            'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork', 'os.forkpty'):
        blocked.append(event)
        raise RuntimeError('REVIEW_R2_NO_NETWORK_OR_PROCESS:' + event)
    if event == 'import' and args[0].startswith(('research_', 'observer_', 'safe_task_', 'worker_')):
        blocked.append(event)
        raise RuntimeError('REVIEW_R2_NO_PRODUCER_IMPORT:' + args[0])
    if event == 'compile' and len(args) > 1 and args[1] == '<standing-main>':
        main_compiles += 1
    if event == 'exec' and args[0].co_filename == '<standing-main>':
        blocked.append(event)
        raise RuntimeError('COMPILED_MAIN_MUST_NOT_EXECUTE')
    if event == 'open':
        path, mode, flags = args
        if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                (isinstance(flags, int) and flags & (
                    os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))):
            write_target(path)
        if isinstance(path, (str, bytes)) and os.fsdecode(path).startswith(('/opt/quant-fabric/', '/etc/cron.d/')):
            raise RuntimeError('REVIEW_R2_NO_LIVE_READ')
    elif event in ('os.remove', 'os.rmdir', 'os.mkdir'):
        write_target(args[0], args[-1])
    elif event == 'os.rename':
        write_target(args[0], args[2])
        write_target(args[1], args[3])
    elif event in ('os.chmod', 'os.chown', 'os.utime', 'os.truncate'):
        write_target(args[0])
    elif event == 'os.symlink':
        write_target(args[1], args[2])
    elif event == 'os.link':
        write_target(args[0], args[2])
        write_target(args[1], args[3])


sys.addaudithook(audit)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(path):
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': sha(raw)}


def frozen():
    files = [ROOT / 'RETURN.md', ROOT / 'main_native_readonly.py']
    for directory in ('source', 'candidate', 'tests', 'publication', 'repair-r2'):
        files.extend(p for p in (ROOT / directory).rglob('*') if p.is_file())
    files.extend(p for p in (ROOT / 'review').iterdir() if p.is_file())
    files.extend((ROOT.parent / 'closure-candidate-r2/upgrade').glob('*.py'))
    return {str(p): identity(p) for p in sorted(files)}


before = frozen()
assert before[str(ROOT / 'repair-r2/candidate/reporting_snapshot.py')] == {
    'bytes': 84832, 'sha256': 'f57a019277b7bf34aaf64c4e02a277ddcaf3e0687b2ec3e33d7424f54d36ed56'}
assert before[str(ROOT / 'candidate/reporting_snapshot.py')] == {
    'bytes': 83750, 'sha256': '2504b91f4bf5da726a896371b776943c809b0ba36c5c20e4840e9fcf3d819765'}
initial = REVIEW / 'FROZEN_BEFORE.json'
if initial.exists():
    assert json.loads(initial.read_bytes()) == before, 'INPUT_DRIFT'
else:
    initial.write_text(json.dumps(before, indent=2) + '\n')
for directory in ('source', 'candidate', 'tests', 'repair-r2'):
    shutil.copytree(ROOT / directory, ISO / directory, dirs_exist_ok=True)
(ISO / 'review').mkdir(exist_ok=True)
shutil.copy2(ROOT / 'review/test_independent.py', ISO / 'review/test_independent.py')
sys.path.insert(0, str(ISO / 'repair-r2/tests'))
import test_standing_recheck as author
import test_repair as repair

tree = ast.parse((ISO / 'review/test_independent.py').read_bytes())
checker = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CheckerCases')
observations = {}
namespace = {'__name__': 'independent_r1_assertions', 'author': author, 'unittest': unittest,
             'json': json, 'Path': Path, 'patch': patch, 'os': os, 'sha': sha,
             'observations': observations}
exec(compile(ast.Module(body=[checker], type_ignores=[]), '<original-review-assertions>', 'exec'), namespace)
OriginalCases = namespace['CheckerCases']


class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.rows.append({'test': test.id(), 'status': 'PASS'})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.rows.append({'test': test.id(), 'status': 'SKIP', 'reason': reason})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.rows.append({'test': test.id(), 'status': 'FAIL'})

    def addError(self, test, err):
        super().addError(test, err)
        self.rows.append({'test': test.id(), 'status': 'ERROR'})


def run_suite(name, suite):
    with (REVIEW / (name + '.txt')).open('w') as output:
        result = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=Results).run(suite)
    return {'tests_run': result.testsRun, 'passed': sum(r['status'] == 'PASS' for r in result.rows),
            'failures': len(result.failures), 'errors': len(result.errors),
            'skipped': [{'test': t.id(), 'reason': why} for t, why in result.skipped],
            'skipped_count': len(result.skipped), 'expected_failures': len(result.expectedFailures),
            'unexpected_successes': len(result.unexpectedSuccesses), 'successful': result.wasSuccessful(),
            'cases': result.rows}


original_names = ('test_generator_main_is_not_a_reachable_hook', 'test_legacy_generator_is_also_dormant',
                  'test_required_main_argument_makes_cli_call_impossible', 'test_root_Path_rebound_by_function_definition')
baseline_spec = importlib.util.spec_from_file_location('frozen_r1', ISO / 'candidate/reporting_snapshot.py')
baseline = importlib.util.module_from_spec(baseline_spec)
baseline_spec.loader.exec_module(baseline)
with patch.object(author, 'report', baseline):
    r1 = run_suite('R1_FOUR_REPRO', unittest.TestSuite(OriginalCases(n) for n in original_names))
r1_observations = copy_observations = json.loads(json.dumps(observations))
assert (r1['tests_run'], r1['failures'], r1['errors'], r1['skipped_count']) == (4, 4, 0, 0)
observations.clear()

started = time.monotonic()
suite = unittest.TestSuite()
for cls in (author.StandingTests, repair.RepairCases, OriginalCases):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
regression = run_suite('R2_REGRESSION_75', suite)
r2_observations = json.loads(json.dumps(observations))
observations.clear()


class CompilerDeltaCases(OriginalCases):
    def require_generic_syntax(self):
        try:
            ast.parse('def main[T]():\n    yield None\n')
        except SyntaxError:
            self.skipTest('Interpreter cannot parse generic function syntax (requires Python 3.12+)')

    def test_generic_generator_bootstrap_is_dormant(self):
        self.require_generic_syntax()
        raw = self.f.files[self.f.entry].replace(b'def main():', b'def main[T]():\n    yield None', 1)
        self.bind_entry(raw)
        (REVIEW / 'generic-bootstrap-entry.py').write_bytes(raw)
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_generic_generator_direct_is_dormant(self):
        self.require_generic_syntax()
        raw = author.LEGACY.replace(b'def main():', b'def main[T]():\n    yield None', 1)
        self.f.legacy(raw)
        (REVIEW / 'generic-direct-entry.py').write_bytes(raw)
        self.assertEqual(self.raw_result()['status'], 'UNKNOWN')

    def test_generic_compiler_wrapper_hides_main_one_level_down(self):
        self.require_generic_syntax()
        node = ast.parse('def main[T]():\n    yield None\n').body[0]
        compiled = compile(ast.Module(body=[node], type_ignores=[]), '<review-compile-only>', 'exec', dont_inherit=True)
        immediate = [c for c in compiled.co_consts if isinstance(c, types.CodeType)]
        nested = [c for outer in immediate for c in outer.co_consts if isinstance(c, types.CodeType)]
        observations[self.id()] = {
            'immediate': [{'name': c.co_name, 'flags': c.co_flags} for c in immediate],
            'nested': [{'name': c.co_name, 'flags': c.co_flags} for c in nested],
            'executed': False}
        self.assertFalse(any(c.co_name == 'main' and c.co_flags & 0x20 for c in immediate))
        self.assertTrue(any(c.co_name == 'main' and c.co_flags & 0x20 for c in nested))


delta = run_suite('R2_COMPILER_DELTA', unittest.TestSuite(
    CompilerDeltaCases(n) for n in sorted(CompilerDeltaCases.__dict__) if n.startswith('test_')))
delta_observations = json.loads(json.dumps(observations))
fixture = author.StandingTests('test_fresh_new_exact_bytes_success')
fixture.setUp()
try:
    positive = fixture.check('CONFIGURED_DAEMON_ACTIVE')
    reads = fixture.reads
finally:
    fixture.tearDown()
after = frozen()
record = {'scope': 'NONAUTHOR_R2_FOUR_ORIGINAL_CASES_AND_COMPILER_BINDING_DELTA_ONLY',
          'reviewer': 'Codex Main scoped non-author reviewer; not Nash; not production publisher',
          'python': platform.python_version(), 'candidate': identity(author.CANDIDATE),
          'r1_four_reproduction': r1, 'r1_observations': r1_observations,
          'r2_regression': regression, 'r2_original_observations': r2_observations,
          'compiler_delta': delta, 'compiler_delta_observations': delta_observations,
          'fresh_captured_input_isolated_result': positive, 'fresh_checker_reads': reads,
          'elapsed_seconds': time.monotonic() - started, 'frozen_unchanged': before == after,
          'main_compiles_seen': main_compiles, 'prohibited_events': blocked,
          'native_probe': 'NOT_RUN_NO_REMOTE_OR_REAL_SUBPROCESS_IN_THIS_REVIEW',
          'native_target_python3147': 'NOT_RUN_LOCAL_RUNTIME_IS_' + platform.python_version(),
          'publisher_suite': 'NOT_RERUN_REUSED_R1_LIMITED_MECHANISM_EVIDENCE',
          'production_acceptance': False}
(REVIEW / 'RESULT.json').write_text(json.dumps(record, indent=2) + '\n')
assert before == after, 'FROZEN_INPUTS_CHANGED'
assert not blocked, 'PROHIBITED_ACTION_ATTEMPTED'
success = regression['successful'] and delta['successful']
print(json.dumps({'regression': {k: regression[k] for k in ('tests_run', 'passed', 'failures', 'errors', 'skipped_count')},
                  'compiler_delta': {k: delta[k] for k in ('tests_run', 'passed', 'failures', 'errors', 'skipped_count')},
                  'frozen_unchanged': before == after, 'result': 'PASS' if success else 'FAIL'}, indent=2))
sys.exit(0 if success else 1)
