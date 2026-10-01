"""Offline tests. Native imports are mocked; no Hub, model, or real auth reads."""
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[2]
MAIN = MISSION/'research/run_native_component_review.py'
BASE = HERE/'original_wrapper_fixture.py'
BASE_SHA = 'e00c05d0a225d60d6e71ed0e02381c88a701b4951a0f10846866f35c2ba2e3de'
MAIN_SHA = 'd751dfeed884371e158ce4f1d08908a4f8a1ae0eea0769e8de08fbaa1bd61a49'


class AuthProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Never patch Main: apply to an owned disposable output and import only.
        if hashlib.sha256(BASE.read_bytes()).hexdigest() != BASE_SHA:
            raise RuntimeError('HISTORICAL_WRAPPER_IDENTITY_MISMATCH')
        cls.temp = tempfile.TemporaryDirectory(prefix='route-test-', dir=HERE)
        target = Path(cls.temp.name)/'candidate.py'
        completed = subprocess.run(['/usr/bin/patch', '--batch', '--forward', '-o', str(target),
                                    str(BASE), str(HERE/'MAIN_ROUTE_REMEDY.patch')],
                                   capture_output=True, text=True, timeout=5)
        if completed.returncode:
            raise RuntimeError(completed.stdout + completed.stderr)
        cls.source = target.read_text()
        spec = importlib.util.spec_from_file_location('route_candidate', target)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def native_modules(self, provider='fixture-provider', error=False):
        loader = types.ModuleType('hermes_cli.env_loader')
        resolver = types.ModuleType('hermes_cli.runtime_provider')
        events = []

        def load(**kwargs):
            events.append(('load', kwargs['project_env']))
            os.environ['FIXTURE_API_KEY'] = 'synthetic-not-a-real-secret'
            print('synthetic loader output must not escape')

        def resolve():
            events.append(('resolve', None))
            self.assertIn('FIXTURE_API_KEY', os.environ)
            if error:
                raise ValueError('synthetic-not-a-real-secret')
            return provider

        loader.load_hermes_dotenv = load
        resolver.resolve_requested_provider = resolve
        return {'hermes_cli.env_loader': loader, 'hermes_cli.runtime_provider': resolver}, events

    def call_route(self, provider='fixture-provider', error=False):
        modules, events = self.native_modules(provider, error)
        with patch.dict(sys.modules, modules), patch.dict(os.environ, {}, clear=True), patch.object(sys, 'path', sys.path.copy()):
            result = self.module.existing_native_route()
        return result, events

    def test_loader_before_resolver_existing_environment_inherited(self):
        (env, provider), events = self.call_route()
        self.assertEqual([e[0] for e in events], ['load', 'resolve'])
        self.assertEqual(provider, 'fixture-provider')
        self.assertIn('FIXTURE_API_KEY', env)
        self.assertEqual(str(events[0][1]), str(self.module.RUNTIME.resolve()/'.env'))

    def test_missing_or_auto_fails_closed(self):
        for value in [None, '', ' ', 'auto', 'AUTO']:
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, '^EXISTING_EXPLICIT_PROVIDER_REQUIRED$'):
                self.call_route(value)

    def test_exception_does_not_disclose_native_values(self):
        with self.assertRaisesRegex(RuntimeError, '^EXISTING_NATIVE_ROUTE_INIT_FAILED$'):
            self.call_route(error=True)

    def test_native_output_is_suppressed(self):
        output = io.StringIO()
        with patch('sys.stdout', output), patch('sys.stderr', output):
            self.call_route()
        self.assertEqual(output.getvalue(), '')

    def test_only_provider_added_to_original_bounded_cli(self):
        tree = ast.parse(self.source)
        args_node = next(n.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == 'args' for t in n.targets))
        env = dict(vars(self.module), provider='fixture-provider')
        args = eval(compile(ast.Expression(args_node), '<args>', 'eval'), env)
        self.assertEqual(args[-2:], ['--provider', 'fixture-provider'])
        self.assertNotIn('--api-key', args)
        self.assertNotIn('--base-url', args)
        self.assertNotIn('--model', args)
        self.assertEqual(args[args.index('--max-turns')+1], '8')
        self.assertEqual(args[args.index('--run-budget')+1], '240')
        self.assertIn("'argv':receipt_args", self.source)
        self.assertIn('destination.mkdir(exist_ok=False)', self.source)

    def test_live_native_evidence_route_diverges_and_remedy_matches(self):
        proof = json.loads((HERE/'native_init_shape.json').read_text())
        self.assertEqual(proof['last_stage'], 'completed')
        self.assertNotIn('error_class', proof)
        self.assertTrue(proof['provider_request_is_synthesized_default'])
        self.assertTrue(proof['cli_requested_provider_is_auto'])
        self.assertFalse(proof['cli_gateway_resolver_same']['provider'])
        self.assertFalse(proof['cli_gateway_resolver_same']['base_url'])
        self.assertTrue(proof['cli_gateway_resolver_same']['api_key'])
        self.assertTrue(all(proof['explicit_existing_provider_gateway_same'].values()))
        self.assertTrue(proof['explicit_existing_provider_model_unchanged'])
        self.assertEqual(proof['model_calls'], 0)
        self.assertEqual(proof['hub_writes'], 0)
        self.assertFalse(proof['network_permitted'])

    def test_original_wrapper_unchanged(self):
        self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest(), BASE_SHA)

    def test_current_main_exact_route_and_preserved_failure_attempt(self):
        current = MAIN.read_bytes()
        self.assertEqual(hashlib.sha256(current).hexdigest(), MAIN_SHA, 'MAIN_WRAPPER_REBASE_REQUIRED')
        def function(source, name):
            return next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name)
        self.assertEqual(ast.dump(function(current, 'existing_native_route')),
                         ast.dump(function(self.source, 'existing_native_route')))
        self.assertIn(b"'-native-route-r1'", current)
        self.assertIn(b"'supersedes_attempt':'hermes-component-review-' + identity[:16]", current)
        self.assertIn(b"'canonical_acceptance':False", current)


if __name__ == '__main__':
    unittest.main(verbosity=2)
