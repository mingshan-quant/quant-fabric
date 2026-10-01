"""Offline evidence checks; no native execution or access to credentials."""
import hashlib
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


class PermissionEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = json.loads((HERE/'r1-permission-errors.json').read_text())

    def test_same_query_session_and_exact_four_errors(self):
        p = self.proof
        self.assertEqual(p['query_sha256'], '904e55b5c15a872e4824056f0961e4417ffa0234423125a32fd73973c04d91e6')
        self.assertEqual(p['native_session_id'], '20260909_205429_a32ebe')
        self.assertEqual([r['message_id'] for r in p['errors']], [92113, 92116, 92120, 92124])
        self.assertEqual(p['errors'][0]['exact_error_redacted'], p['errors'][2]['exact_error_redacted'])
        self.assertIn('arbitrary local Python', p['errors'][1]['exact_error_redacted'])
        self.assertIn('script execution via -e/-c flag', p['errors'][3]['exact_error_redacted'])
        self.assertTrue(all('without a user present to approve it' in r['exact_error_redacted'] for r in p['errors']))
        self.assertTrue(p['errors'][3]['trailing_non_error_content_omitted'])

    def test_no_execution_or_authority_claim(self):
        p = self.proof
        for key in ['model_calls_by_probe', 'hub_writes_by_probe', 'approval_changes']:
            self.assertEqual(p[key], 0)
        self.assertFalse(p['separate_acceptor_profile_or_recompute_authority_proven'])
        for row in p['errors']:
            self.assertNotIn('arguments', row)
            self.assertNotIn('content', row)

    def test_previous_runtime_evidence_and_stats_preserved(self):
        expected = {
            'r1-runtime-metadata.json': '3de324389ea6b28027da8352f0a775a1146bef9e53e3b336afd3f6b8eb2ce611',
            'r1-audit-receipt.json': '917807bf8bb37e97d98d4b729a3db0de3a126498a29e5e92f1a0acab8bef14c1',
        }
        for name, digest in expected.items():
            self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(), digest)
        main = json.loads((HERE/'r1-runtime-metadata.json').read_text())['matched_session_metadata'][0]
        self.assertEqual(main['api_call_count'], 5)
        self.assertEqual(main['input_tokens'], 57111)
        self.assertEqual(main['cache_read_tokens'], 172544)
        self.assertEqual(main['estimated_cost_usd'], 0.038119427)
        self.assertIsNone(main['actual_cost_usd'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
