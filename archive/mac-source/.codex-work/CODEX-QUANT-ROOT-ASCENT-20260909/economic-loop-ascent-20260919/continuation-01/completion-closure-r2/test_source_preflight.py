"""130 source-only preflight must expose policy without claiming model execution."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent / 'regression'))
from test_attestation import ProfileAttestation


class SourcePreflight(unittest.TestCase):
    setUp = ProfileAttestation.setUp
    tearDown = ProfileAttestation.tearDown
    bound = ProfileAttestation.bound
    invoke = ProfileAttestation.invoke

    def test_source_policy_survives_helper_projection(self):
        out, runner = self.invoke()
        identity = out['profile_identity']
        expected = {'contract': 'qf_structured_completion_v130', 'reasoning_effort': 'none',
                    'response_format': 'json_object', 'thinking': 'disabled'}
        self.assertTrue(out['status_ok'])
        self.assertEqual(identity['completion_policy'], expected)
        self.assertEqual(identity['completion_policy_sha256'], hashlib.sha256(
            json.dumps(expected, separators=(',', ':')).encode()).hexdigest())
        self.assertEqual(identity['completion_evidence_scope'], 'SOURCE_PREPARE_NOT_MODEL_WIRE')
        self.assertEqual(out['target_behavior'], 'NOT_RUN')
        self.assertFalse(out['execution_authorization'])

    def test_missing_policy_or_hash_rejected(self):
        for key in ('completion_policy', 'completion_policy_sha256'):
            with self.subTest(key=key):
                out, _ = self.invoke(profile_mutate=lambda p: p.pop(key))
                self.assertFalse(out['status_ok'])
                self.assertEqual(out['failure_code'], 'RESEARCH_PROFILE_PREFLIGHT_PROOF_INVALID')

    def test_wrong_or_legacy_policy_and_bad_hash_rejected(self):
        changes = [('completion_policy', {'contract': 'qf_structured_completion_v129',
                                         'reasoning_effort': 'low', 'response_format': 'json_object'}),
                   ('completion_policy_sha256', '0' * 64)]
        for key, value in changes:
            with self.subTest(key=key):
                out, _ = self.invoke(profile_mutate=lambda p: p.update({key: value}))
                self.assertFalse(out['status_ok'])
                self.assertEqual(out['failure_code'], 'RESEARCH_PROFILE_PREFLIGHT_PROOF_INVALID')


if __name__ == '__main__':
    unittest.main(defaultTest='SourcePreflight', verbosity=2)
