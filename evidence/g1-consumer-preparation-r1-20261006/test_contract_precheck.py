"""Synthetic contracts and manifest only. No model, Worker or economic evaluator."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import contract_precheck as C

HELPER = os.environ['QF_MATERIAL_CLOSURE_SOURCE']
MAP = json.loads(Path(os.environ['QF_PRECHECK_SOURCE_MAP']).read_text())
PAIR = {'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'candle_type': 'mark',
        'fmt': 'mark_{column}', 'method_name': 'populate_informative_0'}


def data():
    scope = {'candle': ['open', 'high', 'low', 'close', 'volume'], 'informative': ['mark_close'],
             'informative_pairs': [PAIR], 'sidecars': [],
             'native_mark_and_funding': 'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'}
    params = {'pair': 'BTC/USDT:USDT', 'timerange': '20250601-20260712',
              'informative_pairs': [{k: PAIR[k] for k in ('pair', 'timeframe', 'candle_type')}],
              'strategy_file_content': "@informative('1h', candle_type='mark', fmt='mark_{column}')\ndef populate_informative_0(self, dataframe, metadata):\n    return dataframe\n"}
    start = 1748736000000 - 240 * 3600000
    inputs = {'params': params, 'manifest': {'requested_window': {'start_inclusive_ms': start}},
              'limits': {'max_lookback_bars': 240, 'max_loss_fraction': 0.1,
                         'max_roi_fraction': 0.2, 'max_roi_minutes': 1440}, 'feature_scope': scope}
    dsl = C.closure(HELPER)
    with dsl.pure_closure(MAP) as (loaded, _, __):
        v = loaded['research_proposal_interface'].fixture(scope, True)
    v['features'] = [
        {'name': 'futures', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1}, 'transforms': []},
        {'name': 'mark', 'source': {'kind': 'informative', 'column': 'mark_close', 'lag_buckets': 1}, 'transforms': []},
        {'name': 'basis', 'source': {'kind': 'feature', 'feature': 'futures'}, 'transforms': [
            {'op': 'divide', 'feature': 'mark', 'zero_denominator_policy': 'propagate_missing_no_fill'},
            {'op': 'subtract', 'value': 1}]},
        {'name': 'basis_mean', 'source': {'kind': 'feature', 'feature': 'basis'}, 'transforms': [
            {'op': 'rolling_mean', 'window': 3, 'min_periods': 3, 'baseline_lag': 1}]},
        {'name': 'basis_std', 'source': {'kind': 'feature', 'feature': 'basis'}, 'transforms': [
            {'op': 'rolling_std', 'window': 3, 'min_periods': 3, 'baseline_lag': 1}]},
        {'name': 'alpha', 'source': {'kind': 'feature', 'feature': 'basis'}, 'transforms': [
            {'op': 'subtract', 'feature': 'basis_mean'},
            {'op': 'divide', 'feature': 'basis_std', 'zero_denominator_policy': 'propagate_missing_no_fill'}]}]
    v['signals'] = {'enter_long': {'op': 'gt', 'feature': 'alpha', 'value': 1},
                    'enter_short': None, 'exit_long': {'op': 'lt', 'feature': 'alpha', 'value': 0}, 'exit_short': None}
    return v, inputs


class Precheck(unittest.TestCase):
    def setUp(self):
        self.v, self.inputs = data()
        self.helper = C.closure(HELPER)

    def check(self, priors=None):
        return C.inspect_contract(self.helper, MAP, self.v, self.inputs, priors or [])

    def reject(self, text):
        result = self.check()
        self.assertEqual(result['outcome'], 'REJECTED', result)
        self.assertIn(text, result['reason'])

    def test_transitive_features_render_syntax_only(self):
        with unittest.mock.patch('subprocess.Popen', side_effect=AssertionError('NO_PROCESS')):
            result = self.check()
        self.assertEqual(result['outcome'], 'CONTRACT_VALID_LIMITED', result)
        self.assertFalse(result['research_result'])
        self.assertFalse(result['formal_claim'])
        self.assertEqual(result['provider_or_worker_calls'], 0)
        self.assertEqual(result['history_coverage'], 'SUPPLIED_RECORDS_ONLY_NOT_VERIFIED_COMPLETE')

    def test_old001_unused_mean_std_failure_shape(self):
        self.v['features'].pop()
        for n in ('enter_long', 'exit_long'):
            self.v['signals'][n]['feature'] = 'basis'
        self.reject('declared_features_not_executed:basis_mean,basis_std')

    def test_renaming_does_not_create_new_experiment(self):
        old = copy.deepcopy(self.v)
        mapping = {r['name']: 'renamed_' + r['name'] for r in self.v['features']}
        def rename(v):
            if isinstance(v, dict):
                return {k: mapping.get(x, x) if k in ('name', 'feature') and isinstance(x, str) else rename(x) for k, x in v.items()}
            if isinstance(v, list):
                return [rename(x) for x in v]
            return v
        self.v = rename(self.v)
        result = self.check([old])
        self.assertEqual(result['outcome'], 'REJECTED', result)
        self.assertIn('DUPLICATE_EXECUTABLE_SEMANTICS', result['reason'])

    def test_changed_threshold_is_retained(self):
        old = copy.deepcopy(self.v)
        self.v['signals']['enter_long']['value'] = 2
        self.assertEqual(self.check([old])['outcome'], 'CONTRACT_VALID_LIMITED')

    def test_future_bar_refused_by_real_dsl(self):
        self.v['features'][0]['source']['lag_buckets'] = 0
        self.reject('lag_buckets_out_of_range')

    def test_composed_lookback_not_window_alone(self):
        for row in self.v['features'][3:5]:
            row['transforms'][0].update(window=240, min_periods=240)
        self.reject('composed_lookback_exceeds_policy')

    def test_insufficient_startup_history(self):
        self.inputs['manifest']['requested_window']['start_inclusive_ms'] += 3600000
        self.reject('startup_history_insufficient')

    def test_undeclared_mark_feature_scope_refused(self):
        self.v['features'][1]['source']['column'] = 'mark_open'
        self.v['runtime_inputs']['informative_columns'] = ['mark_open']
        self.reject('proposal_feature_scope_columns')

    def test_funding_cannot_become_signal_feature(self):
        self.v['features'][0]['source']['column'] = 'funding_rate'
        self.reject('source_column_not_available')

    def test_source_drift_before_functions_execute(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'deterministic_hypothesis_dsl.py'
            path.write_bytes(Path(MAP[path.name]).read_bytes() + b'\n')
            mapping = {**MAP, path.name: str(path)}
            result = C.inspect_contract(self.helper, mapping, self.v, self.inputs, [])
            self.assertEqual(result['outcome'], 'REJECTED')
            self.assertIn('SOURCE_PIN_DRIFT', result['reason'])

    def test_real_cli_pinned_inputs_and_replay_no_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(name, value):
                raw = (json.dumps(value, sort_keys=True) + '\n').encode()
                (root / name).write_bytes(raw)
                return {'path': name, 'sha256': C.sha(raw)}
            job = {'schema': C.SCHEMA, 'candidate': write('candidate.json', self.v),
                   'validator_inputs': write('inputs.json', self.inputs), 'prior_contracts': []}
            write('job.json', job); write('source-map.json', MAP)
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            cmd = [sys.executable, '-B', str(Path(C.__file__)), '--data-root', tmp, '--closure-source', HELPER,
                   '--source-map', str(root / 'source-map.json'), '--job', str(root / 'job.json')]
            for _ in range(2):
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)['outcome'], 'CONTRACT_VALID_LIMITED')
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
            (root / 'candidate.json').write_text('{}')
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)

    def test_duplicate_json_and_escape_refused(self):
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_JSON_KEY'):
            C.parse(b'{"a":1,"a":2}')
        with tempfile.TemporaryDirectory() as tmp:
            job = {'schema': C.SCHEMA, 'candidate': {'path': '../escape.json', 'sha256': '0'*64},
                   'validator_inputs': {}, 'prior_contracts': []}
            with self.assertRaisesRegex(ValueError, 'INPUT_PATH'):
                C.run(tmp, HELPER, MAP, job)


if __name__ == '__main__':
    import unittest.mock
    unittest.main()
