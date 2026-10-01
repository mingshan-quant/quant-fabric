"""Adapt the prior nine delta cases; mock all production process/registrar calls."""
import io
import json
import subprocess
import sys
import types
import unittest
from unittest.mock import Mock, patch

import fresh_handoff_tests as prior


class Recheck(prior.HandoffTests):
    def setUp(self):
        super().setUp()
        self.call.__globals__['json'] = json
        self.h.checked_ref = self.g.checked
        self.h.read = self.g.raw
        self.stdout_data, self.stderr_data, self.exit_code = b'{"registered":false}\n', b'', 0
        self.spawn_exception = None
        self.executed_scopes = []

        def process(args, **kwargs):
            kwargs['stdout'].write(self.stdout_data)
            kwargs['stdout'].flush()
            kwargs['stderr'].write(self.stderr_data)
            kwargs['stderr'].flush()
            if self.spawn_exception:
                raise self.spawn_exception
            return subprocess.CompletedProcess(args, self.exit_code)

        self.process = Mock(side_effect=process)
        self.process_api = types.SimpleNamespace(run=self.process)

    def bootstrap_fixture(self, args, data):
        def fixture_exec(code, scope):
            # This can execute only synthetic marker bytes supplied by this test.
            exec(code, scope)
            self.executed_scopes.append(scope)

        fake_stdin = types.SimpleNamespace(buffer=io.BytesIO(data))
        with patch.object(sys, 'argv', ['-c', *args[4:]]), patch.object(sys, 'stdin', fake_stdin):
            exec(compile(args[3], '<literal-bootstrap-fixture>', 'exec'), {'exec': fixture_exec})

    def test_success_runs_one_fresh_child_and_preserves_prior_intent(self):
        self.assertEqual(self.run_tail(), {'registered': False})
        self.assertEqual(self.process.call_count, 1)
        args, kwargs = self.process.call_args
        command = args[0]
        self.assertEqual(command[:3], [sys.executable, '-B', '-c'])
        self.assertEqual(command[4:], [prior.base.sha(self.child.read_bytes()), str(self.child),
                                     str(self.here / 'consumption-intent-r2.json')])
        self.assertEqual(kwargs['input'], self.child.read_bytes())
        self.assertNotIn('capture_output', kwargs)
        self.assertFalse(kwargs['check'])
        self.assertEqual(self.old_intent.read_bytes(), self.old_bytes)
        launch = self.g.decode(self.g.raw(self.here / 'registrar-launch-r2.json'))
        self.assertEqual(launch['status'], 'MAY_HAVE_STARTED_NO_AUTOMATIC_RETRY')
        receipt = self.g.decode(self.g.raw(self.here / 'registrar-exit-r2.json'))
        self.assertEqual(receipt['exit_code'], 0)
        self.g.checked(self.root, receipt['stdout'])
        self.g.checked(self.root, receipt['stderr'])

    def test_nonzero_preserves_raw_stdout_stderr_and_stops(self):
        self.stdout_data, self.stderr_data, self.exit_code = b'possible effects\n', b'synthetic refusal\n', 1
        with self.assertRaisesRegex(ValueError, 'fresh_registrar_exit:1'):
            self.run_tail()
        self.assertEqual((self.here / 'registrar-r2.stdout').read_bytes(), self.stdout_data)
        self.assertEqual((self.here / 'registrar-r2.stderr').read_bytes(), self.stderr_data)
        self.assertEqual(self.g.decode(self.g.raw(self.here / 'registrar-exit-r2.json'))['exit_code'], 1)
        with self.assertRaises(FileExistsError):
            self.run_tail()
        self.assertEqual(self.process.call_count, 1)

    def test_malformed_stdout_after_exit0_is_preserved_before_parse_failure(self):
        self.stdout_data = b'log contamination\n{}\n'
        with self.assertRaises(json.JSONDecodeError):
            self.run_tail()
        self.assertEqual((self.here / 'registrar-r2.stdout').read_bytes(), self.stdout_data)
        self.assertEqual(self.g.decode(self.g.raw(self.here / 'registrar-exit-r2.json'))['exit_code'], 0)
        with self.assertRaises(FileExistsError):
            self.run_tail()
        self.assertEqual(self.process.call_count, 1)

    def test_launch_exception_preserves_intent_but_no_raw_files(self):
        self.stdout_data = b''
        self.spawn_exception = OSError('synthetic spawn refusal')
        with self.assertRaises(OSError):
            self.run_tail()
        self.assertTrue((self.here / 'consumption-intent-r2.json').is_file())
        self.assertTrue((self.here / 'registrar-launch-r2.json').is_file())
        self.assertTrue((self.here / 'registrar-r2.stdout').is_file())
        self.assertTrue((self.here / 'registrar-r2.stderr').is_file())
        self.assertFalse((self.here / 'registrar-exit-r2.json').exists())
        with self.assertRaises(FileExistsError):
            self.run_tail()
        self.assertEqual(self.process.call_count, 1)

    def test_timeout_has_no_bound_or_output_custody_handler(self):
        self.stdout_data, self.stderr_data = b'partial effects', b'partial error'
        self.spawn_exception = subprocess.TimeoutExpired(['fixture'], 5)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_tail()
        self.assertEqual((self.here / 'registrar-r2.stdout').read_bytes(), self.stdout_data)
        self.assertEqual((self.here / 'registrar-r2.stderr').read_bytes(), self.stderr_data)
        self.assertNotIn('timeout', self.process.call_args.kwargs)
        self.assertFalse((self.here / 'registrar-exit-r2.json').exists())
        with self.assertRaises(FileExistsError):
            self.run_tail()
        self.assertEqual(self.process.call_count, 1)

    def test_reentry_with_same_intent_submits_child_again(self):
        self.run_tail()
        with self.assertRaises(FileExistsError):
            self.run_tail()
        self.assertEqual(self.process.call_count, 1)

    def test_recorded_child_pin_does_not_pin_executed_path(self):
        def spawn(args, **kwargs):
            self.child.write_bytes(b"MARKER = 'swapped'\n")
            self.bootstrap_fixture(args, kwargs['input'])
            kwargs['stdout'].write(b'{"registered":false}\n')
            return subprocess.CompletedProcess(args, 0)

        self.process.side_effect = spawn
        self.run_tail()
        self.assertEqual(self.executed_scopes[0]['MARKER'], 'trusted')
        self.assertEqual(self.executed_scopes[0]['__file__'], str(self.child))
        self.assertEqual(self.child.read_bytes(), b"MARKER = 'swapped'\n")

    def test_bootstrap_bad_hash_refuses_before_fixture_execution(self):
        def spawn(args, **kwargs):
            with self.assertRaisesRegex(AssertionError, 'child_source_identity'):
                self.bootstrap_fixture(args, b"MARKER = 'tampered-input'\n")
            self.assertFalse(self.executed_scopes)
            return subprocess.CompletedProcess(args, 1)

        self.process.side_effect = spawn
        with self.assertRaisesRegex(ValueError, 'fresh_registrar_exit:1'):
            self.run_tail()

    def test_bootstrap_oversized_input_refuses_before_fixture_execution(self):
        def spawn(args, **kwargs):
            with self.assertRaisesRegex(AssertionError, 'child_source_identity'):
                self.bootstrap_fixture(args, b' ' * 2097153)
            self.assertFalse(self.executed_scopes)
            return subprocess.CompletedProcess(args, 1)

        self.process.side_effect = spawn
        with self.assertRaisesRegex(ValueError, 'fresh_registrar_exit:1'):
            self.run_tail()


if __name__ == '__main__':
    inputs = {'parent_r2': prior.PARENT, 'child': prior.CHILD, 'old_consumer': prior.OLD,
              'adapter': prior.OUT.parent.parent / 'qualification_adapter34.py',
              'previous_evidence': prior.OUT / 'fresh-handoff-evidence.json',
              'previous_report': prior.OUT / 'FRESH_PROCESS_REVIEW.md'}
    before = {k: prior.base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Recheck))
    after = {k: prior.base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = dict(scope='VERIFIED_STDIN_BOOTSTRAP_AND_ONCE_ONLY_CUSTODY_MOCK_DELTA',
                    production_register_calls=0, network_calls=0, sign_calls=0, paid_calls=0,
                    bootstrap_executed='literal bootstrap with harmless synthetic marker only',
                    inputs_before=before, inputs_after=after, inputs_unchanged=before == after,
                    corresponding_previous_cases=9, additional_bootstrap_cases=2,
                    tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                    unittest_output=stream.getvalue())
    with (prior.OUT / 'fresh-handoff-recheck-final-evidence.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
