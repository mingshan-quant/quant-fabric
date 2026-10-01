"""Pinned R36 critical proof replay with all scratch redirected to R38."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SRC = HERE.parent / 'runner-fresh-process-r36'
RUNNER = SRC / 'research_settlement_runner_r36.py'
EXPECTED = '80c5e00ea62a4ad62a47a77e7e80ac658ec952b6f31ebaa5e67eff0fb4becd38'
sha = lambda data: hashlib.sha256(data).hexdigest()
DATA = RUNNER.read_bytes()
assert sha(DATA) == EXPECTED
receipt_path = SRC / 'verification36-20261001T024838365098Z/verification.json'
receipt = json.loads(receipt_path.read_bytes())
checked = {row['path']: sha(Path(row['path']).read_bytes()) for row in receipt['inputs']}
assert all(checked[row['path']] == row['sha256'] for row in receipt['inputs'])
assert all(sha(Path(row['log']['path']).read_bytes()) == row['log']['sha256'] for row in receipt['suites'])
assert receipt['inputs_unchanged'] and all(row['exit_code'] == 0 for row in receipt['suites'])
trees = [ast.parse((SRC / 'research_settlement_runner_r1.readonly.py').read_bytes()), ast.parse(DATA)]
functions = [{n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)} for tree in trees]
retained = {name: ast.dump(functions[0][name], include_attributes=False) ==
            ast.dump(functions[1][name], include_attributes=False) for name in receipt['retained_ast_equal']}
assert len(retained) == 8 and all(retained.values())


def load(name):
    path = SRC / (name + '.py')
    value = types.ModuleType(name)
    value.__file__ = str(path)
    sys.modules[name] = value
    exec(compile(path.read_bytes(), str(path), 'exec'), value.__dict__)
    return value


base = load('test_runner36')
boundary = load('test_side_effect36')
inline = load('test_inline36')
receiving = load('test_receiving36')
actual_temp = tempfile.TemporaryDirectory


def scratch(*args, **kwargs):
    kwargs['dir'] = str(HERE)
    return actual_temp(*args, **kwargs)


def audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        flags = args[2]
        if os.fsdecode(args[0]) != os.devnull and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            assert Path(os.fsdecode(args[0])).absolute().is_relative_to(HERE), (event, args[0])
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.rename'):
        for p in args[:2] if event == 'os.rename' else args[:1]:
            if isinstance(p, (str, bytes, os.PathLike)):
                assert Path(os.fsdecode(p)).absolute().is_relative_to(HERE), (event, p)
    if event in ('socket.connect', 'socket.bind'):
        raise AssertionError('NO_NETWORK')
    if event == 'subprocess.Popen':
        executable = Path(args[0]).resolve()
        assert 'python' in executable.name or executable.is_relative_to(HERE), (event, args[0])


sys.addaudithook(audit)


class IndependentRecoveryNegatives(unittest.TestCase):
    setUp_base = base.RunnerTests.setUp
    setUp = inline.InlineTests.setUp
    actual_capture = inline.InlineTests.actual_capture
    proof = inline.InlineTests.proof
    charged_failure = inline.InlineTests.charged_failure
    failure_identity = inline.InlineTests.failure_identity
    authority_fixture = inline.InlineTests.authority_fixture
    accepted_authority = inline.InlineTests.accepted_authority

    def test_early_receipt_then_terminal_sdk1_retains_intent_without_resubmission(self):
        attempt = self.charged_failure()
        intent = (attempt / 'launch-intent.json').read_bytes()
        path = next((self.folder / 'capture').glob('*/*/receipt.json'))
        original = path.read_bytes()
        execution = (path.parent / 'execution.json').read_bytes()
        receipt_value = json.loads(original)
        receipt_value['execution']['raw_complete'] = False
        path.write_bytes(self.r.encoded(receipt_value))
        (path.parent / 'execution.json').write_bytes(self.r.encoded(receipt_value['execution']))
        with patch.object(self.runner, 'reserve_native', return_value=False), patch.object(
                self.runner.subprocess, 'run', side_effect=AssertionError('NO_NEW_SUBMISSION')) as submit:
            with self.assertRaisesRegex(ValueError, 'inline_observed_complete_execution'):
                self.runner.selected_native(self.root, self.folder, self.template_ref, self.request,
                    self.authorization, self.run_id, control_dir=self.directory)
            path.write_bytes(original)
            (path.parent / 'execution.json').write_bytes(execution)
            with self.assertRaises(self.runner.RecoveryPending) as found:
                self.runner.selected_native(self.root, self.folder, self.template_ref, self.request,
                    self.authorization, self.run_id, control_dir=self.directory)
            self.assertEqual(found.exception.status, 'INLINE_NATIVE_FAILURE_PRESERVED')
            submit.assert_not_called()
        self.assertEqual((attempt / 'launch-intent.json').read_bytes(), intent)
        self.assertFalse((self.report / 'independent-final.txt').exists())

    def test_ambiguous_two_new_signature_files_refuse_before_refresh(self):
        adapter, payload, refresh, accepted, signature = self.authority_fixture()
        signature.with_name('synthetic-delivery.second.json').write_bytes(signature.read_bytes())
        with self.assertRaisesRegex(ValueError, 'side_effect_unique_new_signature'):
            self.accepted_authority(adapter, payload)
        refresh.assert_not_called()
        accepted.assert_not_called()
        self.assertFalse((self.directory / 'side-effect-recovery.json').exists())

    def test_changed_review_snapshot_refuses_before_refresh(self):
        adapter, payload, refresh, accepted, signature = self.authority_fixture()
        snapshot = Path(json.loads(signature.read_bytes())['p0_snapshot_path'])
        snapshot.write_bytes(b'CHANGED_SNAPSHOT\n')
        with self.assertRaisesRegex(ValueError, 'side_effect_review_snapshot'):
            self.accepted_authority(adapter, payload)
        refresh.assert_not_called()
        accepted.assert_not_called()


suite = unittest.TestSuite()
for cls in (inline.InlineTests, inline.CurrentGuardIntegrationTests,
            boundary.SideEffectBoundaryTests, receiving.ReceivingRunnerTests, IndependentRecoveryNegatives):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
stdout, log = io.StringIO(), io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', scratch), redirect_stdout(stdout):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
evidence = dict(status='BOUNDED_INDEPENDENT_EXECUTION_NOT_LIVE_ACCEPTANCE',
    runner_sha256=EXPECTED, builder_receipt_sha256=sha(receipt_path.read_bytes()),
    verified_builder_input_hashes=checked, verified_builder_suite_logs=True,
    retained_eight_ast_equal=retained, executed_tests=result.testsRun,
    errors=len(result.errors), failures=len(result.failures), log=log.getvalue(),
    stdout=stdout.getvalue(), source_drift=RUNNER.read_bytes() != DATA,
    limits='Builder critical29 + boundary4 + receiving23 plus reviewer3 negatives independently executed in R38 scratch. Authority/Root/source fixtures and child root/pins remain synthetic; no HMAC signing/key or live Hermes/Registry/model. Capture wrapper and local synthetic interpreter runs are real. Separate reviewer Main/deploy counterexamples remain controlling.')
(HERE / 'runner-final-recheck-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print(json.dumps(dict(runner_sha256=EXPECTED, executed_tests=result.testsRun,
    errors=len(result.errors), failures=len(result.failures), source_drift=evidence['source_drift'],
    retained_eight_ast_equal=retained, log=log.getvalue()), indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
