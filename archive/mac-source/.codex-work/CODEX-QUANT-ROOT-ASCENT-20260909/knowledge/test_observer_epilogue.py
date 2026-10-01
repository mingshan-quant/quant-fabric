import ast
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import types
import unittest
from unittest.mock import Mock

HERE = Path(__file__).resolve().parent


class HookTests(unittest.TestCase):
    def setUp(self):
        patch = (HERE / 'observer_epilogue.patch').read_text()
        added = [line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++')]
        self.code = compile(textwrap.dedent('\n'.join(added)), '<staged-observer-hook>', 'exec')
        self.result = {'status': 'main_result_preserved', 'tasks': 0}

    def evaluate(self, stdout='', returncode=0, error=None):
        run = Mock(return_value=types.SimpleNamespace(stdout=stdout, returncode=returncode), side_effect=error)
        fake = types.SimpleNamespace(run=run, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
                                     TimeoutExpired=subprocess.TimeoutExpired)
        exec(self.code, {'subprocess': fake, 'sys': sys, 'json': json, 're': re, 'result': self.result})
        self.assertEqual(self.result['status'], 'main_result_preserved')
        self.assertEqual(self.result['tasks'], 0)
        self.assertEqual(run.call_args.kwargs['timeout'], 8)
        self.assertEqual(run.call_args.kwargs['stderr'], subprocess.DEVNULL)
        self.assertEqual(run.call_args.args[0][2], '/opt/quant-fabric/10_scripts/observer_knowledge_projection.py')
        return self.result['knowledge_publication']

    def test_success_only_allowlisted_fields(self):
        source = {'status': 'UPDATED', 'revision': 2, 'sha256': 'a' * 64,
                  'canonical': False, 'readback_verified': True, 'unknown': 'PRIVATE_SENTINEL'}
        result = self.evaluate(json.dumps(source))
        self.assertEqual(result['revision'], 2)
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_timeout_cannot_change_observer_result(self):
        result = self.evaluate(error=subprocess.TimeoutExpired(['helper'], 8))
        self.assertEqual(result['status'], 'DEGRADED_LOCAL_PROJECTION')
        self.assertEqual(result['reason'], 'HELPER_TIMEOUT')

    def test_fixed_failure_reason_not_silent_or_source_text(self):
        source = {'status': 'PROGRAM_REFERENCE_SCOPE', 'published': False,
                  'canonical': False, 'error': 'PRIVATE_SENTINEL'}
        result = self.evaluate(json.dumps(source), 3)
        self.assertEqual(result['reason'], 'PROGRAM_REFERENCE_SCOPE')
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(result))
        source['status'] = 'PRIVATE_SENTINEL'
        self.assertEqual(self.evaluate(json.dumps(source), 3)['reason'], 'HELPER_FAILED')

    def test_other_epilogue_results_preserved(self):
        capacity = {'status': 'capacity-fixture', 'nested': [1, 2]}
        governance = {'status': 'governance-fixture'}
        self.result.update(capacity_hook_result=capacity, governance_hook_result=governance)
        self.evaluate(error=subprocess.TimeoutExpired(['helper'], 8))
        self.assertIs(self.result['capacity_hook_result'], capacity)
        self.assertIs(self.result['governance_hook_result'], governance)

    def current_cli(self, args=(), env_dry=False, error=None, helper_status='UPDATED'):
        original = (HERE.parent / 'candidate/observer_candidate_bridge.py').read_text()
        release = json.loads((HERE.parent / 'support-integration/stage/manifest.json').read_text())
        rows = [r for r in release['files'] if r['path'] == '10_scripts/observer_candidate_bridge.py']
        self.assertEqual(len(rows), 1)
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(), rows[0]['sha256'])
        self.assertEqual(original.count((HERE / 'observer_epilogue.snippet').read_text()), 1)
        module = ast.parse(original)
        block = module.body[-1]
        self.assertIsInstance(block, ast.If)
        self.assertEqual(ast.unparse(block.test), "__name__ == '__main__'")
        calls = []
        def capacity(dry_run):
            calls.append(('capacity', dry_run))
            return {'pressure': 'OK', 'history_mutation': not dry_run}
        def business():
            calls.append(('main', None))
            return self.result
        def lifecycle(**kwargs):
            calls.append(('lifecycle', kwargs))
            return {'lifecycle_state': 'WAIT'}
        def helper(*args, **kwargs):
            calls.append(('helper', kwargs['timeout']))
            if error:
                raise error
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({
                'status': helper_status, 'revision': 6, 'sha256': 'a' * 64,
                'readback_verified': True, 'canonical': False}))
        run = Mock(side_effect=helper)
        fake = types.SimpleNamespace(run=run, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL,
                                     TimeoutExpired=subprocess.TimeoutExpired)
        namespace = {'__name__': '__main__', 'sys': types.SimpleNamespace(argv=['observer', *args], executable=sys.executable),
                     'os': types.SimpleNamespace(environ={'OBSERVER_BRIDGE_DRY_RUN': '1' if env_dry else '0'}),
                     'main': business, 'observer_capacity_snapshot': capacity,
                     'project_research_lifecycle_truth': lifecycle, 'record_failure_pattern': Mock(),
                     'subprocess': fake, 'json': json, 're': re}
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            exec(compile(ast.Module(body=[block], type_ignores=[]), '<actual-integrated-cli>', 'exec'), namespace)
        return json.loads(stdout.getvalue()), calls, run

    def test_actual_epilogue_dry_run_skips_helper(self):
        result, calls, run = self.current_cli(['--dry-run'])
        run.assert_not_called()
        self.assertNotIn('knowledge_publication', result)
        self.assertEqual(calls, [('capacity', True), ('main', None)])
        self.assertFalse(result['capacity']['history_mutation'])

    def test_actual_environment_dry_run_skips_helper(self):
        result, calls, run = self.current_cli(env_dry=True)
        run.assert_not_called()
        self.assertNotIn('knowledge_publication', result)
        self.assertEqual(calls, [('capacity', True), ('main', None)])

    def test_actual_integrated_cli_calls_helper_once_after_capacity(self):
        result, calls, run = self.current_cli()
        self.assertEqual([x[0] for x in calls], ['capacity', 'main', 'lifecycle', 'helper'])
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][2], '/opt/quant-fabric/10_scripts/observer_knowledge_projection.py')
        self.assertEqual(result['status'], 'main_result_preserved')
        self.assertEqual(result['tasks'], 0)
        self.assertEqual(result['knowledge_publication']['status'], 'UPDATED')

    def test_actual_integrated_timeout_is_non_blocking(self):
        result, calls, run = self.current_cli(error=subprocess.TimeoutExpired(['helper'], 8))
        self.assertEqual(result['status'], 'main_result_preserved')
        self.assertEqual(result['knowledge_publication']['reason'], 'HELPER_TIMEOUT')
        self.assertEqual([x[0] for x in calls], ['capacity', 'main', 'lifecycle', 'helper'])
        run.assert_called_once()

    def test_invalid_oversize_failure_and_boolean_revision(self):
        for raw, code in [('PRIVATE_SENTINEL', 0), ('x' * 16385, 0), ('{}', 3),
                          (json.dumps({'status': 'UPDATED', 'revision': True, 'sha256': 'a' * 64,
                                       'canonical': False, 'readback_verified': True}), 0)]:
            with self.subTest(code=code, length=len(raw)):
                result = self.evaluate(raw, code)
                self.assertEqual(result['status'], 'DEGRADED_LOCAL_PROJECTION')
                self.assertIs(result['canonical'], False)
                self.assertIn(result['reason'], {'HELPER_RESULT_INVALID', 'HELPER_FAILED', 'HELPER_LAUNCH_OR_OUTPUT_FAILED'})
                self.assertNotIn('PRIVATE_SENTINEL', json.dumps(result))


if __name__ == '__main__':
    unittest.main()
