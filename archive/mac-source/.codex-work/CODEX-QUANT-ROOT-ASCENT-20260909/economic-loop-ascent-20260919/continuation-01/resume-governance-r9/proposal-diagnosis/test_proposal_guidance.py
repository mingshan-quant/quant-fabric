"""Offline prompt, actual-raw, renderer and materializer qualification only."""
import ast
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import re
import sys
import tempfile
import types
import unittest
import zipfile
from unittest.mock import patch

import numpy as np
import pandas as pd

from audit_history import HERE, C, FRESH, canonical, sha
from proposal_guidance import CONTRACT, typed_dsl_guidance_v4

sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE / 'preimage'), str(FRESH / '10_scripts'), str(C / 'grammar-r6/preimage')]
import deterministic_hypothesis_dsl as dsl
import research_development_supply_contract as supply
import research_development_materializer as materializer
import research_material_projection as projection
import research_proposal_feasibility as feasibility


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


fixture_inputs = module(C / 'supply-materializer/fixture_inputs.py', 'retained_fixture')


def actual(suffix):
    return json.loads((HERE / 'fixtures' / ('economic-loop-supply-c01-20260919' + suffix + '.json')).read_bytes())


def skeleton():
    text = typed_dsl_guidance_v4(supply.typed_dsl_guidance_v2())
    return json.JSONDecoder().raw_decode(text.split('Typed skeleton (syntax, not research): ', 1)[1])[0]


def strict(contract):
    _, template, policy, _ = fixture_inputs.inputs()
    task = json.loads(Path(template['task']['path']).read_bytes())
    manifest = json.loads(Path(template['artifact_manifest']['path']).read_bytes())
    return materializer._validate_dsl(contract, dsl, task['params'], manifest, policy['risk_limits'])


def strategy(source):
    fake = types.ModuleType('freqtrade.strategy')
    fake.IStrategy = object
    fake.informative = lambda *a, **k: lambda f: f
    scope = {}
    with patch.dict(sys.modules, {'freqtrade': types.ModuleType('freqtrade'), 'freqtrade.strategy': fake}):
        exec(compile(source, '<local-renderer-qualification>', 'exec'), scope)
    return next(value for value in scope.values() if isinstance(value, type) and hasattr(value, 'DSL_CONTRACT'))()


def relative_contract(window=7, lag=1):
    contract = skeleton()
    contract['features'] = [
        {'name': 'observed_x', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1}, 'transforms': []},
        {'name': 'relative_z', 'source': {'kind': 'feature', 'feature': 'observed_x'},
         'transforms': [{'op': 'rolling_z', 'window': window, 'min_periods': window, 'baseline_lag': lag}]}]
    contract['signals']['enter_long'] = {'op': 'all', 'args': [
        {'op': 'is_finite', 'feature': 'relative_z'}, {'op': 'lt', 'feature': 'relative_z', 'value': 0}]}
    contract['signals']['exit_long'] = {'op': 'gte', 'feature': 'relative_z', 'value': 0}
    return contract


class GuidanceTests(unittest.TestCase):
    def test_retained_material_rows_and_selector_are_outcome_blind(self):
        case = actual('-repair4-idea-02')
        value = case['request']['context']['material_projection']
        _, template, _, _ = fixture_inputs.inputs()
        bundle = Path(template['artifact_bundle']['path']).read_bytes()
        self.assertEqual(sha(bundle), value['custody']['bundle_sha256'])
        manifest = json.loads(Path(template['artifact_manifest']['path']).read_bytes())
        with zipfile.ZipFile(Path(template['artifact_bundle']['path'])) as archive:
            counts = {}
            for component in manifest['components']:
                raw = archive.read(component['artifact_path'])
                self.assertEqual(sha(raw), component['sha256'])
                rows = json.loads(raw)
                counts[component['component']] = len(rows)
                self.assertTrue(all(b[0]-a[0] == component['expected_cadence_ms'] for a, b in zip(rows, rows[1:])))
                if component['component'] == 'ohlcv':
                    chosen = [r for r in rows if r[0] < value['selector']['end_exclusive_ms']][-value['selector']['bars']:]
                    self.assertEqual(chosen, value['ohlcv']['rows'])
        self.assertEqual(sorted(counts.values()), [1248, 9984, 9984])
        self.assertEqual(value['selector']['mode'], 'fixed_end_contiguous')
        self.assertEqual(value['time_semantics']['historical_as_of_revision_availability'], 'NOT_PROVEN_BY_RETAINED_ARCHIVE')

    def test_all_six_actual_request_tasks_reconstruct_byte_identically(self):
        for file in sorted((HERE / 'fixtures').glob('*.json')):
            case = json.loads(file.read_bytes())
            request, policy = case['request'], case['policy']
            before = canonical(case)
            task = supply.model_request(policy, request['sequence'], request['context'],
                                        request['task']['params']['input_artifact']['observations'][:1])
            self.assertEqual(supply.encoded(task), supply.encoded(request['task']), file.name)
            self.assertEqual(canonical(case), before)

    def test_six_requests_five_calls_no_history_rewrite(self):
        history = json.loads((HERE / 'HISTORY.json').read_bytes())
        self.assertEqual((history['actual_requests'], history['actual_model_calls']), (6, 5))
        self.assertEqual([x['previous_proposal_count'] for x in history['attempts']], [0, 0, 0, 0, 0, 1])
        self.assertEqual([x['visible_ohlcv_rows'] for x in history['attempts']], [0, 0, 0, 0, 0, 241])

    def test_guidance_is_pure_optin_and_legacy_function_unchanged(self):
        old = supply.typed_dsl_guidance_v2()
        new = typed_dsl_guidance_v4(old)
        self.assertNotEqual(old, new)
        self.assertEqual(old, supply.typed_dsl_guidance_v2())
        self.assertEqual(new, typed_dsl_guidance_v4(old))
        self.assertIn('Only finite numeric constants on right', new)
        self.assertIn('zero scale yields missing', new)
        self.assertIn('EVERY feature, even unused', new)
        self.assertNotIn('deterministic_hypothesis_dsl_v3', new)
        self.assertEqual(strict(skeleton()), skeleton())

    def test_guidance_anchor_drift_fails_closed(self):
        for value in (None, '', supply.typed_dsl_guidance_v2().replace('Typed skeleton: ', 'changed')):
            with self.assertRaises(ValueError):
                typed_dsl_guidance_v4(value)

    def test_new_prefix_transport_and_bound_input_preservation(self):
        case = actual('-repair4-idea-02')
        before = canonical(case)
        request, policy = case['request'], copy.deepcopy(case['policy'])
        policy['prompt_contract'] = CONTRACT  # In-memory preview, no reservation/publication.
        task = projection.build_material_request(policy, request['sequence'], request['context'],
                    request['task']['params']['input_artifact']['observations'][:1],
                    typed_dsl_guidance_v4(supply.typed_dsl_guidance_v2()))
        proof = projection.request_transport_proof(task)
        self.assertLessEqual(proof['prompt_utf8_bytes'], projection.MAX_PROMPT_UTF8)
        self.assertLess(proof['conservative_argv_utf16_units'], projection.MAX_ARGV_UTF16)
        old = request['task']['params']
        self.assertEqual(task['params']['input_artifact'], old['input_artifact'])
        self.assertNotEqual(task['params']['challenge_nonce'], old['challenge_nonce'])
        self.assertNotEqual(task['params']['supply_policy_sha256'], old['supply_policy_sha256'])
        for key in ('require_research_profile', 'require_research_worker_identity', 'timeout_seconds', 'freqtrade_reference'):
            self.assertEqual(task['params'][key], old[key])
        self.assertEqual(before, canonical(case))

    def test_no_legacy_composer_silently_opted_in(self):
        case = actual('-repair4-idea-02')
        text = supply.model_request(case['policy'], 2, case['request']['context'],
                                   case['request']['task']['params']['input_artifact']['observations'][:1])['params']['research_request']
        self.assertNotIn('Capabilities and research discipline:', text)


class ActualResponseTests(unittest.TestCase):
    def test_aborted_turns_have_no_convertible_proposal(self):
        for suffix in ('-idea-01', '-repair1-idea-01', '-repair2-idea-01'):
            value = actual(suffix)['raw']['model_response']
            self.assertEqual(value, {})
            with self.assertRaisesRegex(ValueError, 'abstain_boolean'):
                supply.normalize_proposal(value, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)

    def test_actual_prose_signals_rejected_not_repaired(self):
        value = actual('-repair3-idea-01')['raw']['model_response']
        before = canonical(value)
        self.assertIsInstance(value['freqtrade_followup']['execution_contract']['signals'], str)
        with self.assertRaisesRegex(ValueError, 'signals_missing'):
            supply.normalize_proposal(value, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        self.assertEqual(before, canonical(value))

    def test_honest_abstain_ignores_attached_draft(self):
        value = actual('-repair4-idea-01')['raw']['model_response']
        before = canonical(value)
        def forbidden(_):
            self.fail('ABSTAIN must not compile a draft')
        normalized = supply.normalize_proposal(value, prior_keys=set(), validate_dsl=forbidden)
        self.assertTrue(normalized['abstain'])
        self.assertEqual(normalized['reopen_if'], value['data_limitations'][:8])
        self.assertEqual(before, canonical(value))

    def test_latest_literal_and_distinct_lookback_failure_preserved(self):
        value = actual('-repair4-idea-02')['raw']['model_response']
        before = canonical(value)
        contract = value['freqtrade_followup']['execution_contract']
        self.assertEqual(contract['signals']['enter_short']['args'][0], {'feature': 'vol120', 'op': 'lt', 'value': 0.0})
        dsl.validate_execution_contract(contract)
        with self.assertRaises(feasibility.ImpossibleEntries):
            supply.normalize_proposal(value, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        with self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
            strict(contract)
        self.assertEqual(before, canonical(value))

    def test_prose_changes_cannot_change_ast_or_rendered_source(self):
        base = actual('-repair4-idea-01')['raw']['model_response']
        contract = base['freqtrade_followup']['execution_contract']
        source = dsl.render_strategy_source('InertSyntaxOnly', contract)
        for text in ('compare x to another feature', 'hold for six hours', 'rolling log-return volatility', ''):
            edited = copy.deepcopy(base)
            edited['hypothesis'] = text
            self.assertEqual(source, dsl.render_strategy_source('InertSyntaxOnly', edited['freqtrade_followup']['execution_contract']))


class ExistingCapabilityTests(unittest.TestCase):
    def test_generic_contract_materializes_with_unchanged_costs_and_window(self):
        proposal, template, policy, parent = fixture_inputs.inputs()
        proposal['execution_contract'] = relative_contract()
        proposal['execution_key'] = supply.digest(supply.semantic_dsl(proposal['execution_contract']))
        model = {key: proposal[key] for key in ('hypothesis', 'uncertainty', 'falsifiers')}
        model.update(abstain=False, mechanism_class=proposal['mechanism'],
                     freqtrade_followup={key: proposal[key] for key in ('execution_contract', 'experiment_kind',
                         'fresh_reason', 'parent_lineage', 'information_source', 'mechanism_relation')})
        normalized = supply.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        self.assertEqual(normalized['execution_contract'], proposal['execution_contract'])
        self.assertEqual(normalized['execution_key'], proposal['execution_key'])
        path = HERE / 'preimage/deterministic_hypothesis_dsl.py'
        template['dsl_source'] = {'path': str(path), 'sha256': sha(path.read_bytes())}
        before = canonical([proposal, template, policy, parent])
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root = Path(temp)
            result = materializer.build_proposal_package(proposal, template, policy, parent, root)
            again = materializer.build_proposal_package(proposal, template, policy, parent, root)
            self.assertEqual(result, again)
            task = json.loads((root / result['task']['path']).read_bytes())
            old = json.loads(Path(template['task']['path']).read_bytes())
            for key in ('cost_model', 'fee', 'slippage_assumption', 'stress_slippage_assumption',
                        'timerange', 'require_trade_cashflows', 'require_native_execution_contract_v1',
                        'require_cashflow_worker_identity'):
                self.assertEqual(task['params'][key], old['params'][key])
            for row in result['files']:
                self.assertEqual(sha((root / row['path']).read_bytes()), row['sha256'])
            self.assertFalse(task['params']['independent_mechanism_increment'])
        self.assertEqual(before, canonical([proposal, template, policy, parent]))

    def test_direct_feature_operand_absent_in_validator_and_renderer(self):
        contract = relative_contract()
        for expression in ({'op': 'lt', 'feature': 'observed_x', 'value': 'relative_z'},
                           {'op': 'lt', 'feature': 'observed_x', 'other_feature': 'relative_z'}):
            contract['signals']['enter_long'] = expression
            with self.assertRaises(ValueError):
                strict(contract)
        contract['signals']['enter_long'] = {'op': 'lt', 'feature': 'observed_x', 'value': 0, 'other_feature': 'relative_z'}
        dsl.validate_execution_contract(contract)  # Broad compiler ignores the extra key, NOT capability.
        with self.assertRaisesRegex(ValueError, 'expression_unknown_field'):
            strict(contract)

    def test_arbitrary_subtract_and_divide_not_supported(self):
        for op in ('subtract', 'divide', 'ratio'):
            contract = relative_contract()
            contract['features'][1]['transforms'] = [{'op': op, 'feature': 'observed_x'}]
            with self.assertRaisesRegex(ValueError, 'op_not_allowed'):
                strict(contract)

    def test_composed_240_boundary_and_prior_feature_inheritance(self):
        self.assertEqual(strict(relative_contract(239, 1)), relative_contract(239, 1))
        with self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
            strict(relative_contract(240, 1))
        contract = relative_contract(239, 1)
        contract['features'][0]['transforms'] = [{'op': 'pct_change', 'periods': 1}]
        with self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
            strict(contract)

    def test_scalar_rolling_z_has_usable_generic_conversion(self):
        # Synthetic mathematical qualification, never historical alpha testing.
        rng = random.Random(19)
        for window in (2, 7, 31):
            for lag in (1, 3):
                contract = strict(relative_contract(window, lag))
                engine = strategy(dsl.render_strategy_source('GenericPredicate', contract))
                frame = pd.DataFrame({'close': [rng.uniform(1, 100) for _ in range(300)], 'volume': 1.0})
                frame.loc[90, 'close'] = np.nan
                data = engine.populate_indicators(frame.copy(), {})
                x = frame.close.shift(1)
                mean = x.rolling(window, min_periods=window).mean().shift(lag)
                scale = x.rolling(window, min_periods=window).std().shift(lag)
                finite = np.isfinite(data.relative_z) & np.isfinite(scale) & (scale > 0)
                expected = finite & (x < mean)
                pd.testing.assert_series_equal(engine._condition(data, contract['signals']['enter_long']), expected, check_names=False)
                self.assertGreater(int(expected.sum()), 0)

    def test_rolling_z_not_equivalent_at_zero_scale(self):
        contract = relative_contract(3)
        engine = strategy(dsl.render_strategy_source('ZeroScalePredicate', contract))
        frame = pd.DataFrame({'close': [5.0, 5.0, 5.0, 4.0, 4.0], 'volume': 1.0})
        data = engine.populate_indicators(frame.copy(), {})
        self.assertTrue(math.isnan(data.relative_z.iloc[4]))
        self.assertTrue(data.observed_x.iloc[4] < 5.0)
        self.assertFalse(engine._condition(data, contract['signals']['enter_long']).iloc[4])

    def test_missing_propagates_pct_change_and_std_nonnegative(self):
        contract = skeleton()
        contract['features'][0]['transforms'] += [{'op': 'rolling_std', 'window': 3, 'min_periods': 3}]
        engine = strategy(dsl.render_strategy_source('NoFillPredicate', strict(contract)))
        frame = pd.DataFrame({'close': [1., 2., 3., 4., np.nan, 6., 7., 8., 9., 10.], 'volume': 1.0})
        data = engine.populate_indicators(frame.copy(), {})
        self.assertTrue(data.x.iloc[5:9].isna().all())
        self.assertTrue((data.x.dropna() >= 0).all())

    def test_worker_receives_exact_same_rendered_bytes_and_behavior(self):
        worker = C / 'worker-publication/targets/v130/stage-v130/local_worker_client.py'
        tree = ast.parse(worker.read_bytes())
        names = {'_safe_strategy_filename', '_deploy_strategy_payload_file'}
        methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual(len(methods), 2)
        cls = ast.ClassDef(name='WorkerSlice', bases=[], keywords=[], body=methods, decorator_list=[])
        root = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
        def forbidden(*a, **k):
            raise AssertionError('no network')
        scope = {'Path': Path, 're': re, 'hashlib': hashlib, 'urlopen': forbidden, 'Request': forbidden}
        exec(compile(root, '<pinned-worker-methods>', 'exec'), scope)
        contract = strict(relative_contract())
        source = dsl.render_strategy_source('WorkerParityOnly', contract)
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            receipt = scope['WorkerSlice']()._deploy_strategy_payload_file(
                {'strategies_path': Path(temp)}, {'strategy_file_content': source,
                 'strategy_file_sha256': sha(source.encode())}, 'WorkerParityOnly')
            received = Path(receipt['target_path']).read_bytes()
            self.assertTrue(receipt['sha256_ok'])
            self.assertEqual(received, source.encode())
            a, b = strategy(source), strategy(received.decode())
            frame = pd.DataFrame({'close': np.sin(np.arange(100)) + 10, 'volume': 1.0})
            left, right = a.populate_indicators(frame.copy(), {}), b.populate_indicators(frame.copy(), {})
            pd.testing.assert_frame_equal(left, right)
            pd.testing.assert_series_equal(a._condition(left, contract['signals']['enter_long']),
                                           b._condition(right, contract['signals']['enter_long']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
