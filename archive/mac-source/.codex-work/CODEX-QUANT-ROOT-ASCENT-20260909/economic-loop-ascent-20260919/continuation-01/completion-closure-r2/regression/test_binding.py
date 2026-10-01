"""Synthetic Windows filesystem plus stubbed process boundary, never a paid call."""
import hashlib
import json
import ntpath
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock
from completion_fixture import complete

import test_transport as t


class Binding(unittest.TestCase):
    setUp = t.TransportTests.setUp
    tearDown = t.TransportTests.tearDown
    bound = t.TransportTests.bound
    def invocation(self, fs, mutate=None, healthy=False):
        calls = []
        prepared = {}
        def process(cmd, **kw):
            calls.append((cmd, kw))
            if cmd[-1] == 'prepare':
                prepared.update(json.loads(kw['input']))
                root = Path(prepared['root'])
                overlay = root / 'o.json'
                overlay.write_text('[]')
                if mutate:
                    mutate()
                return subprocess.CompletedProcess(cmd, 0, json.dumps({'status_ok': True, 'overlay': str(overlay)}), '')
            if not healthy:
                raise AssertionError('model boundary must not be reached')
            root = Path(prepared['root'])
            sessions = root / 'sessions'
            sessions.mkdir()
            (sessions/'fixture.jsonl').write_text(json.dumps({'usage': {'prompt_tokens': 10, 'completion_tokens': 10}})+'\n')
            reply = {'mechanism_class': 'synthetic', 'hypothesis': 'not economic evidence',
                     'directional_bias': 'unknown', 'abstain': True, 'evidence_used': ['count'],
                     'uncertainty': 'fixture', 'falsifiers': [], 'data_limitations': [],
                     'freqtrade_followup': {}, 'challenge_nonce': t.request()['challenge_nonce'],
                     'input_request_sha256': prepared['input_sha256'], 'non_fixture_guard': True}
            text = json.dumps(reply)
            proof = {'contract': 'qf_research_only_profile_v122', 'completed': True,
                     'model_requests': 1, 'request_attempts': 1, 'tool_schemas': 0,
                     'input_sha256': prepared['input_sha256'], 'nonce_sha256': prepared['nonce_sha256'],
                     'prompt_sha256': prepared['prompt_sha256'], 'response_sha256': hashlib.sha256(text.encode()).hexdigest(),
                     'request_max_tokens': 8192, 'output_tokens': 10,
                     'policy': {'tools': [], 'max_requests': 1, 'max_tokens': 8192, 'timeout_seconds': 240, 'retries': 0}}
            (root/'profile-proof.json').write_text(json.dumps(complete(proof,10,10)))
            return subprocess.CompletedProcess(cmd, 0, text, 'synthetic progress diagnostic')
        with self.bound(fs, runner=Mock(side_effect=process)):
            result = t.h.real_research(str(self.input))
        return result, calls

    def test_healthy_real_prepare_and_launch_share_installation_environment(self):
        fs = t.fixture()
        result, calls = self.invocation(fs, healthy=True)
        self.assertTrue(result['status_ok'])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0][0], calls[1][0][0])
        self.assertEqual(calls[1][0][:2], [fs.node, fs.entry])
        self.assertEqual(calls[0][1]['env'], calls[1][1]['env'])
        self.assertEqual([x[1]['timeout'] for x in calls], [20, 240])
        self.assertTrue(all(x[1]['shell'] is False for x in calls))
        self.assertNotIn(fs.node, json.dumps(result))
        self.assertNotIn('environment', result['run']['profile_preflight'])

    def test_each_selected_file_changed_during_prepare_blocks_model(self):
        for role in ('launcher', 'anchor', 'entry', 'node'):
            with self.subTest(role=role):
                fs = t.fixture()
                path = getattr(fs, role)
                result, calls = self.invocation(fs, lambda: fs.put(path, fs.paths[ntpath.normcase(path)]+b'changed'))
                self.assertEqual(len(calls), 1)
                self.assertFalse(result['model_process_started'])
                self.assertEqual(result['failure_code'], 'RESEARCH_INSTALLATION_CHANGED_AFTER_PREPARE')
                self.assertEqual(result['failure_stage'], 'INSTALLATION_IDENTITY')

    def test_same_bytes_different_node_path_blocks_model(self):
        fs = t.WinFS(adjacent=False)
        def mutate():
            raw = fs.paths[ntpath.normcase(fs.node)]
            fs.node = r'C:\Other\node.exe'
            fs.put(fs.node, raw)
        result, calls = self.invocation(fs, mutate)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['failure_code'], 'RESEARCH_LAUNCHER_RESOLUTION_CHANGED_AFTER_PREPARE')

    def test_injection_case_matrix_before_any_process(self):
        for key in ('NODE_OPTIONS', 'NODE_PATH', 'node_options', 'Node_Path'):
            with self.subTest(key=key):
                runner = Mock(side_effect=AssertionError('must not launch Node'))
                with self.bound(t.fixture(), env={key: 'SECRET_SENTINEL'}, runner=runner):
                    result = t.h.real_research(str(self.input))
                runner.assert_not_called()
                self.assertEqual(result['failure_stage'], 'PROCESS_ENVIRONMENT')
                self.assertNotIn('SECRET_SENTINEL', json.dumps(result))

    def test_injection_added_after_prepare_blocks_model(self):
        def mutate():
            t.h.os.environ['NODE_PATH'] = 'SECRET_SENTINEL'
        result, calls = self.invocation(t.fixture(), mutate)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['failure_code'], 'NODE_INJECTION_ENVIRONMENT_REQUIRES_REVIEW')
        self.assertNotIn('SECRET_SENTINEL', json.dumps(result))

    def test_profile_failure_retains_only_safe_installation_facts(self):
        fs = t.fixture()
        runner = Mock(return_value=subprocess.CompletedProcess([], 2, '{"status_ok":false,"failure_reason":"SECRET_SENTINEL /private/literal"}', 'SECRET_SENTINEL'))
        with self.bound(fs, runner=runner):
            result = t.h.real_research(str(self.input))
        self.assertEqual(result['failure_stage'], 'PROFILE_COMPOSITION')
        self.assertEqual(set(result['installation_observations']['node']), {'path_sha256', 'sha256', 'bytes'})
        for private in ('SECRET_SENTINEL', '/private/literal', fs.node, fs.launcher):
            self.assertNotIn(private, json.dumps(result))

    def test_missing_selected_file_after_prepare_still_fail_closed(self):
        fs = t.fixture()
        result, calls = self.invocation(fs, lambda: fs.remove(fs.node))
        self.assertEqual(len(calls), 1)
        self.assertFalse(result['model_process_started'])
        self.assertTrue(result['installation_observations']['node']['sha256'])

    def test_stable_replay_keeps_input_and_transport_identity(self):
        a, _ = self.invocation(t.fixture(), healthy=True)
        b, _ = self.invocation(t.fixture(), healthy=True)
        self.assertEqual(a['input_request_sha256'], b['input_request_sha256'])
        self.assertEqual(a['prompt_transport']['launcher_binding'], b['prompt_transport']['launcher_binding'])
