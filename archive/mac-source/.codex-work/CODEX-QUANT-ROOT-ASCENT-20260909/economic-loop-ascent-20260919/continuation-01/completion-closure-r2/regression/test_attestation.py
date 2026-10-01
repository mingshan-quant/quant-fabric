import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import test_transport as t


class ProfileAttestation(unittest.TestCase):
    setUp = t.TransportTests.setUp
    tearDown = t.TransportTests.tearDown
    bound = t.TransportTests.bound

    def invoke(self, fs=None, mutate=None, profile_mutate=None, rc=0, system=True, env=None):
        fs = fs or t.fixture()
        roots = []
        def prepare(cmd, **kw):
            self.assertEqual(cmd[-1], 'prepare')
            self.assertTrue(cmd[1].endswith('qf_research_profile_guard.mjs'))
            self.assertEqual(kw['timeout'], 20)
            self.assertFalse(kw['shell'])
            data = json.loads(kw['input'])
            root = Path(data['root']); roots.append(root)
            overlay = root/'research-only-overlay.json'; overlay.write_text('[]')
            profile = {'status_ok': True, 'contract': 'qf_research_only_profile_v122',
                       'model_calls': 0, 'provider_config_changed': False,
                       'credentials_read_or_copied': False, 'target_behavior': 'NOT_RUN',
                       'actual_execution': 'MODEL_FREE_SOURCE_CHECK',
                       'overlay': str(overlay), 'overlay_sha256': hashlib.sha256(overlay.read_bytes()).hexdigest(),
                       'guard_sha256': hashlib.sha256(t.SOURCE.with_name('qf_research_profile_guard.mjs').read_bytes()).hexdigest(),
                       'pins_sha256': hashlib.sha256(t.SOURCE.with_name('qf_research_profile_pins.json').read_bytes()).hexdigest(),
                       'policy': {'contract': 'qf_research_only_profile_v122', 'max_requests': 1,
                                  'max_tokens': 8192, 'max_output_bytes': 131072, 'timeout_seconds': 240,
                                  'tools': [], 'retries': 0},
                       'untrusted_config': 'SECRET_SENTINEL', 'disabled_plugins': ['C:/PRIVATE_SENTINEL/plugin.js']}
            profile.update(completion_policy=t.h.STRUCTURED_COMPLETION_POLICY,
                completion_policy_sha256=hashlib.sha256(json.dumps(t.h.STRUCTURED_COMPLETION_POLICY,separators=(',',':')).encode()).hexdigest())
            if mutate: mutate(fs)
            if profile_mutate: profile_mutate(profile)
            return subprocess.CompletedProcess(cmd, rc, json.dumps(profile), 'SECRET_STDERR')
        runner = Mock(side_effect=prepare)
        with self.bound(fs, env=env, runner=runner), patch.object(t.h, '_is_system_process', return_value=system):
            out = t.h.research_profile_attestation()
        for root in roots:
            self.assertFalse(root.exists())
        serialized = json.dumps(out)
        for secret in ('SECRET_SENTINEL', 'PRIVATE_SENTINEL', 'SECRET_STDERR', fs.launcher, fs.node):
            self.assertNotIn(secret, serialized)
        self.assertEqual(out['model_calls'], 0)
        self.assertFalse(out['agent_started'])
        self.assertFalse(out['model_process_started'])
        self.assertFalse(out['execution_authorization'])
        self.assertLessEqual(runner.call_count, 1)
        return out, runner

    def test_success_is_model_free_and_temporary_cleanup_proven(self):
        out, runner = self.invoke()
        self.assertTrue(out['status_ok'])
        self.assertEqual(out['schema_version'], 'qf_research_profile_preflight_v1')
        self.assertEqual(out['scope'], 'research_profile_v1')
        self.assertTrue(out['temporary_files_created'])
        self.assertTrue(out['temporary_files_cleaned'])
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(out['profile_identity']['policy']['tools'], [])

    def test_system_token_required_before_discovery(self):
        out, runner = self.invoke(system=False)
        self.assertFalse(out['status_ok'])
        self.assertEqual(out['failure_stage'], 'PROCESS_IDENTITY')
        runner.assert_not_called()

    def test_injection_rejected_before_prepare(self):
        out, runner = self.invoke(env={'NODE_OPTIONS': 'SECRET_SENTINEL'})
        self.assertFalse(out['status_ok'])
        runner.assert_not_called()

    def test_unreviewed_wrapper_still_fails_without_node(self):
        out, runner = self.invoke(fs=t.fixture(True))
        self.assertEqual(out['failure_code'], 'CMD_LAUNCHER_GRAMMAR_UNREVIEWED')
        runner.assert_not_called()

    def test_nonzero_prepare_never_passes(self):
        out, runner = self.invoke(rc=2)
        self.assertFalse(out['status_ok'])
        self.assertEqual(out['failure_stage'], 'PROFILE_COMPOSITION')
        self.assertTrue(out['temporary_files_cleaned'])

    def test_public_pin_audit_retained_without_model_or_persistent_writes(self):
        audit = {'schema':'qf_reviewed_source_audit_v1','packages':[], 'mismatches':2}
        out, runner = self.invoke(rc=2,profile_mutate=lambda p:p.update(
            status_ok=False,failure_reason='QF_REVIEWED_RUNTIME_HASH_MISMATCH',public_source_audit=audit))
        self.assertEqual(out['public_source_audit'],audit)
        self.assertFalse(out['status_ok'])
        self.assertEqual(out['failure_code'],'QF_REVIEWED_RUNTIME_HASH_MISMATCH')
        self.assertTrue(out['temporary_files_cleaned'])
        self.assertEqual(runner.call_count,1)

    def test_identity_mutation_after_prepare_rejected(self):
        out, runner = self.invoke(mutate=lambda fs: fs.put(fs.node, b'MZ changed'))
        self.assertEqual(out['failure_code'], 'RESEARCH_INSTALLATION_CHANGED_AFTER_PREPARE')
        self.assertTrue(out['temporary_files_cleaned'])

    def test_proof_integrity_matrix(self):
        changes = [('model_calls', True), ('model_calls', 1), ('provider_config_changed', True),
                   ('credentials_read_or_copied', True), ('target_behavior', 'RAN'),
                   ('actual_execution', 'AGENT'), ('overlay_sha256', 'f'*64),
                   ('guard_sha256', 'f'*64), ('pins_sha256', 'f'*64), ('overlay', '/PRIVATE_SENTINEL'),
                   ('policy', {'tools': []}), ('contract', 'unknown')]
        for key, value in changes:
            with self.subTest(key=key, value=value):
                out, runner = self.invoke(profile_mutate=lambda p: p.update({key: value}))
                self.assertFalse(out['status_ok'])

    def test_cli_routes_only_to_new_attestation(self):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['helper', '--mode', 'research_profile_attestation']), \
             patch.object(t.h, 'research_profile_attestation', return_value={'schema_version':'qf_research_profile_preflight_v1'}) as called, \
             patch.object(t.h, 'real_research', side_effect=AssertionError('no model')), \
             patch.object(sys, 'stdout', output):
            t.h.main()
        called.assert_called_once_with()
        self.assertEqual(json.loads(output.getvalue())['schema_version'], 'qf_research_profile_preflight_v1')
