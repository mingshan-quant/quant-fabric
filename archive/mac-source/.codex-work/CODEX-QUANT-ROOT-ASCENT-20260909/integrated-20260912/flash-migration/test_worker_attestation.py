"""Exercise isolated published functions with fakes; no Worker/model invocation."""
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


BASE = Path(__file__).resolve().parent
SOURCE = BASE.parents[1] / 'research/claim-no-result-20260911/worker-v111'


def function(path, name, namespace):
    tree = ast.parse(path.read_text())
    selected = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == name)
    module = ast.Module(body=[selected], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(path), 'exec'), namespace)
    return namespace[name]


class PublishedAttestationTests(unittest.TestCase):
    def test_published_source_identity(self):
        expected = {
            'local_worker_client.py': 'c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51',
            'deepseek_harness_canary.py': '90376094ea1fd09127d80dff3f6b2926730ad01a651afe2cf0e0997b1518f175',
        }
        for name, sha in expected.items():
            self.assertEqual(hashlib.sha256((SOURCE / name).read_bytes()).hexdigest(), sha)

    def helper(self, available=True):
        command_info = Mock(return_value={'available': available})
        run = Mock(return_value={'returncode': 0})
        namespace = {
            'OFFICIAL_REPOSITORY': 'deepseek-ai/deepseek-harness',
            'DEFAULT_RELEASE_TAG': 'historical-claim',
            'command_info': command_info,
            'resolve_dsh': Mock(return_value=Path('/fixture/dsh') if available else None),
            'dsh_command': lambda p, *args: [str(p), *args],
            'run_command': run,
            'platform': SimpleNamespace(platform=lambda: 'fixture'),
            'python_package_state': lambda: {},
            'dsh_resolution': lambda: {'available': available},
            'npm_global_packages': lambda: {},
            'web_ui_probe': lambda: {'reachable': False},
            'os': SimpleNamespace(environ={}),
        }
        result = function(SOURCE / 'deepseek_harness_canary.py', 'attestation', namespace)()
        return result, command_info, run

    def test_helper_has_no_model_prompt(self):
        result, info, run = self.helper()
        info.assert_called_once_with('dsh', '--version')
        run.assert_called_once_with(['/fixture/dsh', '--help'], timeout=20)
        self.assertFalse(result['api_key_present'])
        self.assertNotIn('model', result)

    def test_absent_launcher_is_observation_not_success(self):
        result, _, run = self.helper(False)
        self.assertFalse(result['dsh_command']['available'])
        self.assertTrue(result['dsh_help']['skipped'])
        run.assert_not_called()

    def worker(self, payload, code=0, params=None):
        probe = Mock(return_value={'returncode': code, '_stdout_full': json.dumps(payload)})
        finalize = Mock(side_effect=lambda _id, _type, body, _prefix: body)
        obj = SimpleNamespace(_deepseek_harness_probe=probe, _finalize_light_evidence=finalize)
        method = function(SOURCE / 'local_worker_client.py',
                          '_execute_deepseek_harness_attestation', {'json': json})
        evidence = method(obj, 'fixture-task', params or {})
        probe.assert_called_once_with('attestation', timeout=45)
        return evidence

    def test_expected_tag_is_only_echo_not_model_proof(self):
        evidence = self.worker({'dsh_command': {'available': False}}, params={
            'expected_release_tag': 'unverified-tag', 'model': 'deepseek-flash'})
        self.assertTrue(evidence['status_ok'])
        self.assertEqual(evidence['declared_release_tag'], 'unverified-tag')
        self.assertFalse(evidence['attestation']['dsh_command']['available'])
        self.assertNotIn('model', evidence)

    def test_subprocess_failure_not_masked(self):
        self.assertFalse(self.worker({'dsh_command': {'available': True}}, 124)['status_ok'])

    def test_missing_payload_not_success(self):
        self.assertFalse(self.worker({})['status_ok'])


if __name__ == '__main__':
    unittest.main()
