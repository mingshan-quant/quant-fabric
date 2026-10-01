"""Synthetic source counterexamples and development-receipt arithmetic, no engine run."""
import ast
import io
import hashlib
import json
from pathlib import Path
import unittest
from analyze import H, load, analyze


def extract(text, names, namespace):
    nodes = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<captured-function>', 'exec'), namespace)
    return namespace


class AuditTests(unittest.TestCase):
    def test_exact_accounting_and_no_protected_scope(self):
        a = analyze()
        self.assertEqual(a['paired']['equations_checked'], 2628)
        self.assertEqual(a['paired']['event_to_arm_total_checks'], 32)
        self.assertEqual(len(a['freqtrade_development']), 2)
        self.assertFalse(a['protected_oos_read'])

    def test_86_is_not_economic_trial_denominator(self):
        a = analyze()['lineage_projection']
        self.assertEqual(a['rows'], 86)
        self.assertEqual(a['unique_candidate_ids'], 36)
        self.assertEqual(a['decision'], {'HISTORICAL_SUPERSEDED': 50, 'TERMINAL': 30, 'WAIT_NO_CONTRACT': 5, 'WAIT_NO_CHANGE': 1})

    def panel(self, stamps, oi):
        text = load('sources')['files']['/opt/quant-fabric/10_scripts/build_research_supply.py']['text']
        ns = extract(text, ['fnum', 'rnd', 'build_panel'], {'N_WINDOWS': 24})
        series = {'basis': {}, 'open_interest': {}, 'taker_buy_sell': {}}
        for i, ts in enumerate(stamps):
            series['basis'][ts] = {'futuresPrice': 100 + 10*i}
            series['open_interest'][ts] = {'sumOpenInterest': oi[i]}
            series['taker_buy_sell'][ts] = {'buySellRatio': 1}
        return ns['build_panel'](series)[0]

    def test_ret_1h_gap_counterexample_actual_source(self):
        panel = self.panel([0, 7200000], [100, 110])
        self.assertEqual(panel[0]['ret_1h'], 0.1)
        self.assertNotEqual(panel[1]['ts'] - panel[0]['ts'], 3600000)

    def test_missing_oi_counterexample_actual_source(self):
        panel = self.panel([0, 3600000, 7200000], [100, None, 130])
        self.assertIsNone(panel[1]['oi_delta'])
        self.assertEqual(panel[2]['oi_delta'], 30)

    def test_hourly_complete_control(self):
        panel = self.panel([0, 3600000], [100, 110])
        self.assertEqual(panel[0]['ret_1h'], .1)
        self.assertEqual(panel[1]['oi_delta'], 10)

    def test_terminal_frontier_ignores_new_reviewed_operator_counterexample(self):
        text = load('final-scope')['files']['/opt/quant-fabric/10_scripts/v81_information_gain_controller.py']['text']
        state = {'phase': 'ORTHOGONAL_FRONTIER_EXHAUSTED', 'family_trials': [{'operator_id': 'old'}]}
        class ReadOnlyState:
            def exists(self): return True
            def read_text(self, encoding): return json.dumps(state)
        writes = []
        ns = {'STATE': ReadOnlyState(), 'LATEST_REPORT': 'in-memory-report', 'json': json,
              'CONTROLLER_VERSION': 'captured', 'now_iso': lambda: 'synthetic',
              'operator_ids': lambda: ['old', 'new-reviewed-distinct-mechanism'],
              'write_json': lambda p, v: writes.append((p, v)),
              'build_precommit': lambda: self.fail('must not evaluate outcomes in this test')}
        extract(text, ['remaining_operator_ids', '_refresh_locked'], ns)
        self.assertEqual(ns['remaining_operator_ids'](state), ['new-reviewed-distinct-mechanism'])
        result = ns['_refresh_locked']()
        self.assertIsNone(result['candidate'])
        self.assertEqual(result['status'], 'ORTHOGONAL_FRONTIER_EXHAUSTED')
        self.assertEqual(len(writes), 1)
        self.assertEqual(state['family_trials'], [{'operator_id': 'old'}])

    def test_proposal_not_authority_and_no_spent_replay(self):
        p = json.loads((H/'proposed-cap.json').read_bytes())
        self.assertTrue(p['proposal_hash_is_not_authority'])
        self.assertEqual(p['proposed_cap']['maximum_actual_executions'], 2)
        self.assertEqual(p['proposed_cap']['automatic_retries'], 0)
        self.assertEqual(p['proposed_cap']['model_calls'], 0)
        self.assertEqual(p['proposed_cap']['max_total_execution_wall_seconds'], 240)
        self.assertEqual(p['mechanism_independence_increment'], 0)

    def test_exact_data_only_common_cohort(self):
        p = json.loads((H/'proposed-cap.json').read_bytes())
        r = next(r for r in load('detail')['selected_results'] if r['task_id'].endswith('-118-001'))
        events = r['details']['paired_result']['result']['cases']['base']['events']
        cohort = [{'event_id': e['event_id'], 'event_timestamp_ms': e['event_timestamp_ms']} for e in events
                  if e['event_timestamp_ms'] + 14*3600000 < 1789228800000]
        self.assertEqual(len(cohort), 69)
        digest = hashlib.sha256(json.dumps(cohort, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(digest, p['sample_rules']['common_cohort_sha256'])


if __name__ == '__main__':
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AuditTests))
    receipt = {'schema': 'read_only_audit_test_receipt_v1', 'tests': result.testsRun,
               'failures': len(result.failures), 'errors': len(result.errors),
               'passed': result.wasSuccessful(), 'output': output.getvalue(),
               'scope': 'Captured actual pure source functions, synthetic fixtures, existing development arithmetic; no production or economic rerun'}
    with (H/'tests-r2.json').open('x') as stream:
        json.dump(receipt, stream, indent=2)
    print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
