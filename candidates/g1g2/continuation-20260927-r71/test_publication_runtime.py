import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).parent / 'candidate'))
from qf_knowledge_publication import consumer, runtime
import google_oauth_loopback_receiver as receiver


class PublicationRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name).resolve()
        self.api = Mock()
        self.probe = Mock(return_value={'fingerprint': 'new', 'unavailable': []})
        self.docs = [{'drive_file_id': '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'}]

    def tearDown(self):
        self.tmp.cleanup()

    def tick(self, now=1000):
        with patch.object(consumer, 'load_projection', return_value=({'revision': 1}, self.docs)), \
             patch.object(consumer.publisher, 'authenticated_preflight'), \
             patch.object(consumer.publisher, 'publish_projection', return_value={'documents': [{'outcome': 'DEDUP_NOOP'}]}), \
             patch.object(consumer, '_issuance_key', return_value='fixture-issuance'), \
             patch.object(consumer, '_credential_age_days', return_value=0), \
             patch.object(consumer, '_send_notice', side_effect=AssertionError('external send forbidden')):
            return consumer.tick(self.directory, now=now, generation=lambda: [1, 2, 3],
                                 api_factory=self.api, environment_probe=self.probe, allow_send=False)

    def state(self, **kw):
        data = dict(schema='knowledge-consumer/v1', mission=consumer.MISSION,
                    credential_generation=[1, 2, 3], attempts=8, failures=8,
                    runtime={'fingerprint': 'new', 'unavailable': []})
        data.update(kw)
        (self.directory / 'consumer-state.json').write_text(json.dumps(data))

    def test_missing_dependency_never_attempts_network(self):
        self.probe.return_value = {'fingerprint': 'missing', 'unavailable': ['httplib2']}
        for now in (1000, 4600):
            result = self.tick(now)
            self.assertEqual(result['status'], 'DEPENDENCY_BLOCKED')
            self.assertEqual(result['attempts'], 0)
            self.assertIsNone(result['next_check_at'])
        self.api.assert_not_called()

    def test_repair_resumes_without_credential_rotation(self):
        self.state(status='DEPENDENCY_BLOCKED', runtime={'fingerprint': 'old'})
        result = self.tick()
        self.assertEqual(result['status'], 'VERIFIED')
        self.assertEqual(result['attempts'], 9)
        self.api.assert_called_once()

    def test_runtime_change_rechecks_old_dependency_backoff(self):
        self.state(status='PUBLISH_FAILED', runtime={'fingerprint': 'old'}, retry_after=9999)
        self.assertEqual(self.tick()['status'], 'VERIFIED')

    def test_unchanged_runtime_keeps_network_backoff(self):
        self.state(status='PUBLISH_FAILED', retry_after=9999)
        self.assertEqual(self.tick()['status'], 'BACKOFF')
        self.api.assert_not_called()

    def test_runtime_change_does_not_bypass_auth_suspension(self):
        self.state(status='AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', runtime={'fingerprint': 'old'})
        self.assertEqual(self.tick()['status'], 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED')
        self.api.assert_not_called()

    def test_dependency_outage_preserves_existing_auth_suspension(self):
        self.state(status='AUTH_SUSPENDED_CREDENTIAL_UNCHANGED')
        self.probe.return_value = {'fingerprint': 'missing', 'unavailable': ['httplib2']}
        self.assertEqual(self.tick()['status'], 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED')
        self.probe.return_value = {'fingerprint': 'repaired', 'unavailable': []}
        self.assertEqual(self.tick(1600)['status'], 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED')
        self.api.assert_not_called()

    def test_replay_is_dedup_noop_not_new_publication(self):
        first, second = self.tick(), self.tick(1600)
        self.assertEqual(first['revision'], second['revision'])
        self.assertFalse(second['published'])
        self.assertTrue(second['readback_verified'])

    def test_environment_fingerprint_tracks_packages_and_native_source(self):
        native = self.directory / 'native.py'
        native.write_text('pass\n')
        with patch.object(runtime.importlib.metadata, 'version', return_value='1'), \
             patch.object(runtime.importlib, 'import_module'):
            first = runtime.snapshot(native)
            self.assertEqual(first, runtime.snapshot(native))
            native.write_text('pass\n# next\n')
            self.assertNotEqual(first['fingerprint'], runtime.snapshot(native)['fingerprint'])
        with patch.object(runtime.importlib.metadata, 'version', side_effect=ImportError):
            self.assertEqual(len(runtime.snapshot(native)['unavailable']), 5)

    def test_all_post_auth_commands_use_project_environment(self):
        for cmd in (receiver.CONSUMER_CMD, receiver.PUBLISH_CMD, receiver.VERIFY_CMD):
            self.assertEqual(cmd[0], runtime.PYTHON)
        tree = ast.parse((Path(__file__).parent / 'candidate/observer_candidate_bridge.py').read_text())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'run' and n.args and isinstance(n.args[0], ast.List)]
        consumer_call = next(n for n in calls if any(isinstance(x, ast.Constant)
                            and x.value == 'qf_knowledge_publication.consumer' for x in n.args[0].elts))
        self.assertEqual(consumer_call.args[0].elts[0].id, 'publication_python')

    def chain(self, payloads, rc=0):
        runner = Mock(side_effect=[subprocess.CompletedProcess([], rc, json.dumps(x)) for x in payloads])
        return receiver.run_post_auth_chain(runner=runner, receipt_path=self.directory / 'receipt.json')

    def test_callback_requires_semantic_success(self):
        good = [{'status': 'VERIFIED', 'readback_verified': True},
                {'outcome': 'DEDUP_NOOP', 'readback_verified': True},
                {'status': 'DRIVE_SCOPE_VERIFIED', 'read_verified': True}]
        self.assertEqual(self.chain(good)['status'], 'COMPLETED')
        for status in ('DEPENDENCY_BLOCKED', 'PUBLISH_FAILED', 'BACKOFF', 'CONSUMER_FAILED'):
            self.assertEqual(self.chain([{'status': status}] + good[1:])['status'], 'PARTIAL')
        self.assertEqual(self.chain(good, rc=3)['status'], 'PARTIAL')

    def test_callback_invalid_json_and_timeout_fail_closed(self):
        runner = Mock(side_effect=[subprocess.CompletedProcess([], 0, 'not-json'),
                                  subprocess.TimeoutExpired('fixture', 1),
                                  subprocess.CompletedProcess([], 0, '{}')])
        self.assertEqual(receiver.run_post_auth_chain(runner, self.directory / 'receipt.json')['status'], 'PARTIAL')


if __name__ == '__main__':
    unittest.main()
