"""Offline assertions over the exact r1 sanitized runtime observation."""
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


class R1Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proof = json.loads((HERE/'r1-runtime-metadata.json').read_text())
        cls.session = cls.proof['matched_session_metadata'][0]

    def test_exact_identity_and_non_success(self):
        p = self.proof
        self.assertTrue(p['host_identity_verified'])
        self.assertEqual(p['query_sha256'], '904e55b5c15a872e4824056f0961e4417ffa0234423125a32fd73973c04d91e6')
        self.assertEqual(p['receipt_sha256'], '428585b24321eeb0e019042365015598c48eb284eae988d23ae5d3b908d7a390')
        self.assertEqual(p['exact_query_matched_sessions'], ['20260909_205429_a32ebe'])
        self.assertEqual(p['unmatched_cli_candidates_not_opened'], 0)
        self.assertEqual(p['receipt']['status'], 'TIME_OR_OUTPUT_BOUND_REACHED')
        self.assertEqual(p['receipt']['returncode'], 130)
        self.assertEqual(p['stdout_bytes'], 0)
        self.assertTrue(p['stdout_hash_matches'])
        self.assertFalse(p['started_pid_exists'])
        self.assertFalse(p['receipt']['canonical_acceptance'])

    def test_recorded_main_plus_auxiliary_usage(self):
        s = self.session
        rows = s['native_usage_rows']
        self.assertEqual({r['task'] for r in rows}, {'', 'title_generation'})
        for key in ['api_call_count', 'input_tokens', 'output_tokens', 'cache_read_tokens', 'reasoning_tokens']:
            self.assertEqual(sum(r[key] for r in rows), s['native_usage_totals'][key])
        self.assertEqual(s['api_call_count'], 5)
        self.assertEqual(s['native_usage_totals']['api_call_count'], 6)
        self.assertIsNone(s['actual_cost_usd'])
        self.assertEqual(s['cost_status'], 'estimated')
        self.assertEqual(s['estimated_cost_usd'], 0.038119427)

    def test_tools_began_but_execution_errors_not_success(self):
        s = self.session
        self.assertEqual(sum(r['rows'] for r in s['tool_name_counts']), 17)
        self.assertEqual(s['message_count'], 23)
        results = s['execution_result_shapes']
        self.assertEqual(len(results), 4)
        self.assertTrue(all({'approval', 'blocked'} <= set(r['error_terms_present']) for r in results))
        errors = [e for e in self.proof['matched_log_events'] if e['path'].endswith('/agent.log')
                  and e.get('tool_result', {}).get('status') == 'returned error']
        self.assertEqual(len(errors), 4)

    def test_budget_lifecycle_and_no_final_assistant(self):
        notices = [e['run_budget_wrapup'] for e in self.proof['matched_log_events'] if 'run_budget_wrapup' in e]
        self.assertEqual(notices, [{'budget_seconds': 240, 'elapsed_seconds': 232}])
        messages = self.session['message_metadata_no_content']
        self.assertEqual(messages[-1]['role'], 'tool')
        self.assertTrue(all(m.get('calls') for m in messages if m['role'] == 'assistant'))
        self.assertGreater(self.proof['elapsed_seconds'], 270)
        self.assertLess(self.proof['elapsed_seconds'], 276)
        self.assertFalse(self.proof['stderr_recorded'])

    def test_no_content_or_credentials_in_projection(self):
        forbidden = {'content', 'arguments', 'tool_calls', 'reasoning', 'reasoning_content',
                     'system_prompt', 'model_config', 'api_key', 'billing_base_url', 'password'}
        def check(value):
            if isinstance(value, dict):
                self.assertFalse(forbidden & value.keys())
                for child in value.values():
                    check(child)
            elif isinstance(value, list):
                for child in value:
                    check(child)
        check(self.proof)
        self.assertEqual(self.proof['hub_writes_by_probe'], 0)
        self.assertEqual(self.proof['model_calls_by_probe'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
