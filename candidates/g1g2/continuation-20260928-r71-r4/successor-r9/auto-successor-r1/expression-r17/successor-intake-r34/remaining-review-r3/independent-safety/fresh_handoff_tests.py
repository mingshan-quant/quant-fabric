"""Isolated handoff delta tests; all registrar/process behavior is mocked."""
import ast
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock

import review_tests as base

OUT = Path(__file__).resolve().parent
PARENT = OUT.parent / 'consume_verdict_r2.py'
CHILD = OUT.parent / 'register_fresh_process.py'
OLD = OUT / 'consumer-source-481462.py'


def main_body(path):
    tree = ast.parse(path.read_bytes(), filename=str(path))
    return next(n.body for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')


def tail():
    nodes = main_body(PARENT)
    start = next(i for i, n in enumerate(nodes) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'child' for t in n.targets))
    end = next(i for i, n in enumerate(nodes) if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'after' for t in n.targets))
    fn = ast.FunctionDef(name='mocked_handoff',
        args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=k) for k in
             ('ROOT', 'HERE', 'before', 'h', 'adapter', 'subprocess')],
             kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=nodes[start:end] + [ast.Return(value=ast.Name(id='result', ctx=ast.Load()))], decorator_list=[])
    env = {'sys': sys, 'require': base.module('guard').require}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])),
                 str(PARENT) + ':mocked_handoff_only', 'exec'), env)
    return env['mocked_handoff']


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=OUT, prefix='handoff-mock-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.here = self.root / '04_reports/residual'
        self.here.mkdir(parents=True)
        self.g = base.module('guard')
        self.h = types.SimpleNamespace(reference=self.g.reference, decode=self.g.decode)
        self.adapter = types.SimpleNamespace(_freeze=lambda h, root, p, value: self.g.freeze(p, value))
        self.child = self.here / 'register_fresh_process.py'
        self.g.freeze(self.child, b"MARKER = 'trusted'\n")
        self.old_intent = self.here / 'consumption-intent.json'
        self.g.freeze(self.old_intent, {'old_attempt': 'preserved before locks'})
        self.old_bytes = self.old_intent.read_bytes()
        self.before = {'fixture': 'authenticated parent inputs, no real authority'}
        self.process = Mock(return_value=subprocess.CompletedProcess([], 0, b'{"registered":false}\n', b''))
        self.process_api = types.SimpleNamespace(run=self.process)
        self.call = tail()

    def run_tail(self):
        return self.call(self.root, self.here, self.before.copy(), self.h, self.adapter, self.process_api)

    def test_capture_signature_and_snapshot_prefix_ast_unchanged(self):
        old, new = main_body(OLD), main_body(PARENT)
        old_stop = next(i for i, n in enumerate(old) if isinstance(n, ast.Expr)
                        and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
                        and n.value.func.attr == '_freeze')
        new_stop = next(i for i, n in enumerate(new) if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == 'child' for t in n.targets))
        self.assertEqual(ast.dump(ast.Module(body=old[:old_stop], type_ignores=[])),
                         ast.dump(ast.Module(body=new[:new_stop], type_ignores=[])))

    def test_success_runs_one_fresh_child_and_preserves_prior_intent(self):
        self.assertEqual(self.run_tail(), {'registered': False})
        self.assertEqual(self.process.call_count, 1)
        args, kwargs = self.process.call_args
        self.assertEqual(args[0], [sys.executable, '-B', str(self.child), str(self.here / 'consumption-intent-r2.json')])
        self.assertEqual(kwargs, {'capture_output': True, 'check': False})
        value = self.g.decode(self.g.raw(self.here / 'consumption-intent-r2.json'))
        self.assertEqual(value['prior_attempt'], self.g.reference(self.root, self.old_intent))
        self.assertEqual(value['registrar_entry'], self.g.reference(self.root, self.child))
        self.assertEqual(self.old_intent.read_bytes(), self.old_bytes)

    def test_nonzero_preserves_raw_stdout_stderr_and_stops(self):
        self.process.return_value = subprocess.CompletedProcess([], 1, b'possible effects\n', b'synthetic refusal\n')
        with self.assertRaisesRegex(ValueError, 'fresh_registrar_exit:1'):
            self.run_tail()
        self.assertEqual((self.here / 'registrar-r2.stdout').read_bytes(), b'possible effects\n')
        self.assertEqual((self.here / 'registrar-r2.stderr').read_bytes(), b'synthetic refusal\n')
        self.assertEqual(self.process.call_count, 1)
        self.assertEqual(self.old_intent.read_bytes(), self.old_bytes)

    def test_malformed_stdout_after_exit0_is_preserved_before_parse_failure(self):
        self.process.return_value = subprocess.CompletedProcess([], 0, b'log contamination\n{}\n', b'')
        with self.assertRaises(json.JSONDecodeError):
            self.run_tail()
        self.assertEqual((self.here / 'registrar-r2.stdout').read_bytes(), b'log contamination\n{}\n')
        self.assertEqual(self.process.call_count, 1)

    def test_launch_exception_preserves_intent_but_no_raw_files(self):
        self.process.side_effect = OSError('synthetic spawn refusal')
        with self.assertRaises(OSError):
            self.run_tail()
        self.assertTrue((self.here / 'consumption-intent-r2.json').is_file())
        self.assertFalse((self.here / 'registrar-r2.stdout').exists())
        self.assertEqual(self.process.call_count, 1)

    def test_timeout_has_no_bound_or_output_custody_handler(self):
        self.process.side_effect = subprocess.TimeoutExpired(['fixture'], 5, output=b'partial effects', stderr=b'partial error')
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_tail()
        self.assertNotIn('timeout', self.process.call_args.kwargs)
        self.assertFalse((self.here / 'registrar-r2.stdout').exists())
        self.assertTrue((self.here / 'consumption-intent-r2.json').exists())

    def test_reentry_with_same_intent_submits_child_again(self):
        self.run_tail()
        self.run_tail()
        self.assertEqual(self.process.call_count, 2)

    def test_recorded_child_pin_does_not_pin_executed_path(self):
        marker = {}

        def spawn(args, **kwargs):
            recorded = self.g.decode(self.g.raw(self.here / 'consumption-intent-r2.json'))
            self.assertEqual(recorded['registrar_entry']['sha256'], base.sha(self.child.read_bytes()))
            self.child.write_bytes(b"MARKER = 'swapped'\n")
            # Model direct script execution with harmless fixture source only.
            exec(compile(Path(args[2]).read_bytes(), args[2], 'exec'), marker)
            return subprocess.CompletedProcess(args, 0, b'{"registered":false}\n', b'')

        self.process.side_effect = spawn
        self.run_tail()
        self.assertEqual(marker['MARKER'], 'swapped')
        recorded = self.g.decode(self.g.raw(self.here / 'consumption-intent-r2.json'))
        self.assertNotEqual(recorded['registrar_entry']['sha256'], base.sha(self.child.read_bytes()))

    def test_child_has_one_register_and_no_pre_register_runtime_or_cache_reset(self):
        nodes = main_body(CHILD)
        calls = [n for statement in nodes for n in ast.walk(statement) if isinstance(n, ast.Call)]
        self.assertEqual(sum(isinstance(n.func, ast.Attribute) and n.func.attr == 'register' for n in calls), 1)
        self.assertFalse(any(isinstance(n.func, ast.Attribute) and n.func.attr == '_runtime' for n in calls))
        self.assertNotIn('sys.modules', CHILD.read_text())
        self.assertNotIn('subprocess', CHILD.read_text())


if __name__ == '__main__':
    inputs = {'parent_r2': PARENT, 'child': CHILD, 'old_consumer': OLD,
              'adapter': OUT.parent.parent / 'qualification_adapter34.py',
              'prior_evidence': OUT / 'consumer-final-evidence.json'}
    before = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(HandoffTests))
    after = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = dict(scope='FRESH_PROCESS_DELTA_MOCK_ONLY_NOT_PRODUCTION_REGISTRATION',
                    production_register_calls=0, network_calls=0, sign_calls=0, paid_calls=0,
                    inputs_before=before, inputs_after=after, inputs_unchanged=before == after,
                    tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                    unittest_output=stream.getvalue())
    with (OUT / 'fresh-handoff-evidence.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
