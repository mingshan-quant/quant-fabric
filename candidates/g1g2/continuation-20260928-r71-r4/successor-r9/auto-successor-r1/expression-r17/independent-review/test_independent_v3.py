"""Independent synthetic-only review. No market files or service entrypoints."""
import copy
import importlib.util
import math
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'candidate/10_scripts'), str(ROOT / 'source/10_scripts')]
import deterministic_hypothesis_dsl as dsl
import research_development_materializer as mat
import research_proposal_interface as interface
import research_consumer_bootstrap as bootstrap


def load_old(name):
    spec = importlib.util.spec_from_file_location('independent_old_' + name,
        ROOT / 'source/10_scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


OLD = load_old('deterministic_hypothesis_dsl')
OLD_MAT = load_old('research_development_materializer')
PARAMS = {'pair': 'BTC/USDT:USDT', 'timerange': '20250111-20250115',
    'strategy_file_content': '@informative("1h", candle_type="mark", fmt="mark_{column}")\ndef x(): pass',
    'informative_pairs': [{'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'candle_type': 'mark'}]}
MANIFEST = {'requested_window': {'start_inclusive_ms': 1735689600000}}
LIMITS = {'max_lookback_bars': 240, 'max_loss_fraction': .1,
    'max_roi_fraction': .2, 'max_roi_minutes': 4320}


def transform(op, **operand):
    result = {'op': op, **operand}
    if op == 'divide':
        result['zero_denominator_policy'] = 'propagate_missing_no_fill'
    return result


def contract(op='divide', operand=None):
    return {'schema_version': dsl.SCHEMA_VERSION_V3,
        'research_only': True, 'live_forbidden': True, 'deploy_forbidden': True,
        'dry_run_forbidden': True, 'timeframe': '1h', 'startup_candle_count': 240,
        'can_short': True,
        'runtime_inputs': {'informative_columns': ['mark_close'], 'sidecar_fields': [],
            'informative_pairs': [{'pair': 'BTC/USDT:USDT', 'timeframe': '1h',
                'candle_type': 'mark', 'fmt': 'mark_{column}', 'method_name': 'populate_informative_mark'}],
            'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                'missing_value_policy': 'propagate_missing_no_fill',
                'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}},
        'features': [
            {'name': 'rhs', 'source': {'kind': 'informative', 'column': 'mark_close', 'lag_buckets': 1}, 'transforms': []},
            {'name': 'answer', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1},
                'transforms': [transform(op, **({'feature': 'rhs'} if operand is None else operand))]}],
        'signals': {'enter_long': {'op': 'gt', 'feature': 'answer', 'value': 0},
            'enter_short': None, 'exit_long': {'op': 'lt', 'feature': 'answer', 'value': 0}, 'exit_short': None},
        'risk': {'stoploss': -.05, 'minimal_roi': {'0': .05}}}


def validate(value, limits=None):
    return mat._validate_dsl(value, dsl, PARAMS, MANIFEST, limits or LIMITS)


def strategy(value):
    package = types.ModuleType('freqtrade')
    mod = types.ModuleType('freqtrade.strategy')
    mod.IStrategy = object
    mod.informative = lambda *a, **k: lambda f: f
    sys.modules['freqtrade'] = package
    sys.modules['freqtrade.strategy'] = mod
    ns = {}
    exec(dsl.render_strategy_source('IndependentProof', value), ns)
    return ns['IndependentProof']()


def evaluate(value, left, right, index=None):
    frame = pd.DataFrame({'close': left, 'mark_close': right, 'volume': 1.}, index=index)
    obj = strategy(value)
    out = obj.populate_indicators(frame, {})
    return obj, out


class IndependentTests(unittest.TestCase):
    def test_arithmetic_matrix_no_fill(self):
        cases = [(-3., -2.), (0., 1.), (1., 0.), (1., -0.),
            (np.nan, 2.), (2., np.nan), (np.inf, 1.), (1., np.inf),
            (-np.inf, 2.), (2., -np.inf), (1e308, 1e308),
            (-1e308, 1e308), (1e308, 1e-308), (1e-308, 1e308), (4., 2.)]
        for op in ('add', 'subtract', 'divide'):
            value = contract(op)
            validate(value)
            left, right = zip(*cases)
            obj, out = evaluate(value, [*left, 7.], [*right, 1.], index=list(range(100, 116)))
            expected = [np.nan]
            for a, b in cases:
                if not math.isfinite(a) or not math.isfinite(b) or (op == 'divide' and b == 0):
                    expected.append(np.nan)
                else:
                    x = a+b if op == 'add' else a-b if op == 'subtract' else a/b
                    expected.append(x if math.isfinite(x) else np.nan)
            with self.subTest(op=op):
                np.testing.assert_allclose(out.answer, expected, equal_nan=True)
                entries = obj.populate_entry_trend(out.copy(), {})
                exits = obj.populate_exit_trend(out.copy(), {})
                self.assertTrue((entries.loc[out.answer.isna(), 'enter_long'] == 0).all())
                self.assertTrue((exits.loc[out.answer.isna(), 'exit_long'] == 0).all())
                self.assertFalse(np.isinf(out.answer).any())

    def test_constant_matrix_and_tail_recovery(self):
        for op in ('add', 'subtract', 'divide'):
            for scalar in (-2., 2., 1e308, 1e-308):
                with self.subTest(op=op, scalar=scalar):
                    value = contract(op, {'value': scalar})
                    validate(value)
                    left = [np.nan, np.inf, -np.inf, 1e308, 2., 3.]
                    _, out = evaluate(value, left, [1.]*6)
                    expected = [np.nan]
                    for x in left[:-1]:
                        if not math.isfinite(x):
                            expected.append(np.nan)
                            continue
                        z = x+scalar if op == 'add' else x-scalar if op == 'subtract' else x/scalar
                        expected.append(z if math.isfinite(z) else np.nan)
                    np.testing.assert_allclose(out.answer, expected, equal_nan=True)

    def test_missing_operand_does_not_become_finite_after_clip_log(self):
        value = contract()
        value['features'][1]['transforms'] += [{'op': 'clip', 'lower': 1, 'upper': 3}, {'op': 'log', 'floor': 1e-12}]
        _, out = evaluate(value, [1., 2., 3., 4.], [0., np.nan, np.inf, 1.])
        self.assertTrue(out.answer.isna().all())

    def test_prior_self_forward_and_unknown_all_ops(self):
        for op in ('add', 'subtract', 'divide'):
            for name in ('answer', 'future', 'unknown'):
                with self.subTest(op=op, name=name):
                    value = contract(op, {'feature': name})
                    if name == 'future':
                        value['features'].append({'name': name, 'source': {'kind': 'feature', 'feature': 'rhs'}, 'transforms': []})
                    with self.assertRaisesRegex(dsl.ContractError, 'feature_not_prior'):
                        validate(value)

    def test_raw_lag_and_feature_lag_fields(self):
        for lag in (0, -1, True, 1.5, '1'):
            value = contract('add')
            value['features'][0]['source']['lag_buckets'] = lag
            with self.subTest(lag=lag), self.assertRaises(ValueError):
                validate(value)
        value = contract('add')
        value['features'][1]['source'] = {'kind': 'feature', 'feature': 'rhs', 'lag_buckets': 1}
        with self.assertRaisesRegex(ValueError, 'source_unknown_field'):
            validate(value)

    def test_operand_shape_and_scalar_rejections(self):
        for op in ('add', 'subtract', 'divide'):
            for operand in ({}, {'feature': 'rhs', 'value': 1}, {'feature': ''},
                    {'feature': 'rhs', 'lag_buckets': 1}, {'value': True}, {'value': '2'},
                    {'value': None}, {'value': np.nan}, {'value': np.inf}, {'value': -np.inf}):
                value = contract(op)
                value['features'][1]['transforms'] = [transform(op, **operand)]
                with self.subTest(op=op, operand=operand), self.assertRaises(dsl.ContractError):
                    validate(value)

    def test_divide_policy_and_signed_zero_constant(self):
        for scalar in (0, 0., -0.):
            with self.subTest(scalar=scalar), self.assertRaisesRegex(dsl.ContractError, 'zero_constant_denominator'):
                validate(contract('divide', {'value': scalar}))
        for policy in (None, 'ffill', 'clamp', 'propagate_missing_no_fill '):
            value = contract()
            value['features'][1]['transforms'][0]['zero_denominator_policy'] = policy
            with self.subTest(policy=policy), self.assertRaisesRegex(dsl.ContractError, 'policy_invalid'):
                validate(value)

    def test_age_before_after_arithmetic_boundary(self):
        for op in ('add', 'subtract', 'divide'):
            value = contract(op)
            value['features'][0]['source']['lag_buckets'] = 7
            value['features'][0]['transforms'] = [{'op': 'difference', 'periods': 3}]
            value['features'][1]['source']['lag_buckets'] = 2
            value['features'][1]['transforms'].insert(0, {'op': 'difference', 'periods': 4})
            value['features'][1]['transforms'].append({'op': 'rolling_mean', 'window': 3, 'baseline_lag': 2})
            limits = {**LIMITS, 'max_lookback_bars': 14}
            validate(value, limits)
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
                validate(value, {**limits, 'max_lookback_bars': 13})

    def test_inherited_age_transitive_graph_and_runtime_lag(self):
        for op in ('add', 'subtract', 'divide'):
            value = contract(op)
            value['features'][0]['source']['lag_buckets'] = 3
            value['features'].insert(1, {'name': 'derived', 'source': {'kind': 'feature', 'feature': 'rhs'},
                'transforms': [{'op': 'difference', 'periods': 2}]})
            value['features'][2]['transforms'][0]['feature'] = 'derived'
            interface.strict_validate(value, dsl, PARAMS, MANIFEST, {**LIMITS, 'max_lookback_bars': 5})
            with self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
                validate(value, {**LIMITS, 'max_lookback_bars': 4})
            left = np.arange(20., 30.)
            right = np.arange(2., 12.)**2
            _, out = evaluate(value, left, right)
            a = pd.Series(left).shift(1)
            b = pd.Series(right).shift(3).diff(2)
            expected = a+b if op == 'add' else a-b if op == 'subtract' else a/b
            pd.testing.assert_series_equal(out.answer, expected.rename('answer'))

    def test_graph_marks_operand_used_and_constants_do_not(self):
        for op in ('add', 'subtract', 'divide'):
            interface.strict_validate(contract(op), dsl, PARAMS, MANIFEST, LIMITS)
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, 'declared_features_not_executed:rhs'):
                interface.strict_validate(contract(op, {'value': 2}), dsl, PARAMS, MANIFEST, LIMITS)

    def test_nested_not_is_rejected_on_all_sides_and_versions(self):
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2, dsl.SCHEMA_VERSION_V3):
            for side in ('enter_long', 'enter_short', 'exit_long', 'exit_short'):
                value = contract('multiply') if version != dsl.SCHEMA_VERSION_V3 else contract()
                value['schema_version'] = version
                value['signals'][side] = {'op': 'fresh_true', 'arg': {'op': 'any', 'args': [
                    {'op': 'not', 'arg': {'op': 'gt', 'feature': 'answer', 'value': 0}}]}}
                with self.subTest(version=version, side=side), self.assertRaisesRegex(ValueError, 'negated_missing_signal_not_supported'):
                    validate(value)

    def test_renderer_not_unsafe_but_materializer_boundary_holds(self):
        value = contract()
        value['signals']['enter_long'] = {'op': 'not', 'arg': value['signals']['enter_long']}
        obj, out = evaluate(value, [1., 2., 3.], [0., np.nan, 1.])
        self.assertTrue(out.answer.isna().all())
        self.assertTrue((obj.populate_entry_trend(out, {}).enter_long == 1).all())
        with self.assertRaisesRegex(ValueError, 'negated_missing_signal_not_supported'):
            validate(value)

    def test_schema_legacy_ops_rejected_by_both_layers(self):
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            for op in ('add', 'subtract', 'divide'):
                value = contract(op)
                value['schema_version'] = version
                with self.assertRaisesRegex(dsl.ContractError, 'op_not_allowed'):
                    dsl.validate_execution_contract(value)
                with self.assertRaisesRegex(dsl.ContractError, 'op_not_allowed'):
                    validate(value)

    def test_v1_v2_all_legacy_transform_render_bytes(self):
        transforms = [{'op': 'abs'}, {'op': 'clip', 'lower': -1, 'upper': 3},
            {'op': 'log', 'floor': 1e-12}, {'op': 'multiply', 'feature': 'rhs'},
            {'op': 'multiply', 'value': -2}, {'op': 'difference', 'periods': 2},
            {'op': 'pct_change', 'periods': 2}, {'op': 'rolling_mean', 'window': 3},
            {'op': 'rolling_std', 'window': 3}, {'op': 'rolling_z', 'window': 3, 'baseline_lag': 1}]
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            for sequence in ([t] for t in transforms):
                value = contract('multiply')
                value['schema_version'] = version
                value['features'][1]['transforms'] = sequence
                for short in (True, False):
                    value['can_short'] = short
                    with self.subTest(version=version, sequence=sequence, short=short):
                        self.assertEqual(dsl.render_strategy_source('LegacyIndependent', value).encode(),
                            OLD.render_strategy_source('LegacyIndependent', value).encode())
            value['features'][1]['transforms'] = transforms
            self.assertEqual(dsl.render_strategy_source('LegacyIndependent', value).encode(),
                OLD.render_strategy_source('LegacyIndependent', value).encode())

    def test_old_validation_error_contracts(self):
        changes = [lambda v: v.update(schema_version='unknown'),
            lambda v: v.update(research_only=False),
            lambda v: v['features'][0]['source'].update(lag_buckets=0),
            lambda v: v['features'][1]['transforms'][0].update(feature='answer'),
            lambda v: v['signals']['enter_long'].update(feature='unknown'),
            lambda v: v['risk'].update(stoploss=0)]
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            for change in changes:
                value = contract('multiply')
                value['schema_version'] = version
                change(value)
                errors = []
                for module in (OLD, dsl):
                    try:
                        module.validate_execution_contract(value)
                    except ValueError as exc:
                        errors.append((type(exc).__name__, str(exc)))
                self.assertEqual(len(errors), 2)
                self.assertEqual(errors[0], errors[1])

    def test_regression_old_multiply_ambiguous_exact_error(self):
        value = contract('multiply', {'feature': 'rhs', 'value': 2})
        value['schema_version'] = dsl.SCHEMA_VERSION_V2
        def reason(module):
            try:
                module._validate_dsl(value, dsl, PARAMS, MANIFEST, LIMITS)
            except ValueError as exc:
                return str(exc)
            self.fail('ambiguous multiply accepted')
        old = reason(OLD_MAT)
        self.assertEqual(old, 'multiply_ambiguous')
        self.assertEqual(reason(mat), old)

    def test_new_arithmetic_huge_json_integer_contract_error(self):
        for op in ('add', 'subtract', 'divide'):
            for scalar in (10**400, -(10**400)):
                value = contract(op, {'value': scalar})
                for layer, call in (
                        ('dsl', lambda: dsl.validate_execution_contract(value)),
                        ('materializer', lambda: validate(value)),
                        ('interface', lambda: interface.strict_validate(value, dsl, PARAMS, MANIFEST, LIMITS))):
                    with self.subTest(op=op, sign=scalar > 0, layer=layer):
                        with self.assertRaises(dsl.ContractError) as raised:
                            call()
                        self.assertEqual(str(raised.exception),
                            'feature_answer.transform_0.arithmetic_constant_out_of_range')

    def test_scalar_overflow_fix_does_not_change_old_versions(self):
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            value = contract('multiply', {'value': 10**400})
            value['schema_version'] = version
            for module in (OLD, dsl):
                with self.subTest(version=version, module=module.__name__), self.assertRaises(OverflowError):
                    module.validate_execution_contract(value)
            for op in ('add', 'subtract', 'divide'):
                value = contract(op, {'value': 10**400})
                value['schema_version'] = version
                with self.subTest(version=version, op=op), self.assertRaisesRegex(dsl.ContractError, 'op_not_allowed'):
                    dsl.validate_execution_contract(value)

    def test_future_prefix_replay_and_inputs_not_mutated(self):
        for op in ('add', 'subtract', 'divide'):
            value = contract(op)
            original = copy.deepcopy(value)
            validate(value)
            self.assertEqual(value, original)
            _, out = evaluate(value, [2.]*12, [1.]*12)
            _, changed = evaluate(value, [2.]*8+[999.]*4, [1.]*8+[3.]*4)
            pd.testing.assert_frame_equal(out.loc[:8, ['rhs', 'answer']], changed.loc[:8, ['rhs', 'answer']])
            _, again = evaluate(value, [2.]*12, [1.]*12)
            pd.testing.assert_frame_equal(out, again)

    def test_legacy_materializer_schema_migration_unchanged(self):
        for version in (dsl.SCHEMA_VERSION, dsl.SCHEMA_VERSION_V2):
            value = contract('multiply')
            value['schema_version'] = version
            self.assertEqual(validate(value), OLD_MAT._validate_dsl(value, OLD, PARAMS, MANIFEST, LIMITS))

    def test_old_dsl_pin_rejects_v3(self):
        with self.assertRaisesRegex(OLD.ContractError, 'execution_contract_schema_invalid'):
            mat._validate_dsl(contract(), OLD, PARAMS, MANIFEST, LIMITS)
        with self.assertRaisesRegex(ValueError, 'dsl_version'):
            OLD_MAT._validate_dsl(contract(), dsl, PARAMS, MANIFEST, LIMITS)

    def test_source_pin_rejects_each_replacement(self):
        import hashlib
        for name in ('deterministic_hypothesis_dsl.py', 'research_development_materializer.py', 'research_proposal_interface.py'):
            pin = hashlib.sha256((ROOT/'source/10_scripts'/name).read_bytes()).hexdigest()
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, 'research_bootstrap:source_identity:'):
                bootstrap.checked(ROOT/'candidate/10_scripts'/name, pin, 524288)

    def test_interface_guidance_still_advertises_v2(self):
        scope = {'informative_pairs': PARAMS['informative_pairs'], 'informative': ['mark_close'],
            'sidecars': [], 'native_mark_and_funding': 'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'}
        text = interface.grammar(scope)
        self.assertIn('deterministic_hypothesis_dsl_v2', text)
        self.assertNotIn('deterministic_hypothesis_dsl_v3', text)
        self.assertNotIn('zero_denominator_policy', text)
        self.assertEqual(interface.fixture(scope)['schema_version'], dsl.SCHEMA_VERSION_V2)

    def test_old_interface_descriptor_semantics_rejected(self):
        old_interface = load_old('research_proposal_interface')
        old_descriptor = old_interface.interface_descriptor(ROOT/'source')
        with patch('research_supply_migration.descriptor', return_value=old_descriptor):
            with self.assertRaisesRegex(interface.InterfaceDrift, 'source_or_contract_drift'):
                interface.verify_interface(ROOT/'source', {'proposal_interface': {'path': 'synthetic', 'sha256': '0'*64}})

    def test_current_migration_allowlist_excludes_new_implementations(self):
        import research_supply_migration as migration
        changed = {'deterministic_hypothesis_dsl.py', 'research_development_materializer.py', 'research_proposal_interface.py'}
        self.assertFalse(changed <= migration.CHANGED)
        self.assertEqual(changed - migration.CHANGED,
            {'deterministic_hypothesis_dsl.py', 'research_development_materializer.py'})

    def test_explicit_v3_guidance_and_legacy_guidance_bytes(self):
        scope = {'informative_pairs': PARAMS['informative_pairs'], 'informative': ['mark_close'],
            'sidecars': [], 'native_mark_and_funding': 'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'}
        old_interface = load_old('research_proposal_interface')
        self.assertEqual(interface.grammar(scope), old_interface.grammar(scope))
        guidance = interface.grammar(scope, expression_v3=True)
        self.assertIn('deterministic_hypothesis_dsl_v3', guidance)
        self.assertIn('zero_denominator_policy:propagate_missing_no_fill', guidance)
        self.assertIn('Interface research_proposal_interface_v2', guidance)

    def test_material_template_renderer_pin_guard(self):
        import hashlib
        import research_material_contract as material
        old_pin = hashlib.sha256((ROOT/'source/10_scripts/deterministic_hypothesis_dsl.py').read_bytes()).hexdigest()
        new_pin = hashlib.sha256((ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py').read_bytes()).hexdigest()
        spec = {'sources': [{'path': '10_scripts/deterministic_hypothesis_dsl.py', 'sha256': new_pin}]}
        template = {'materializer': {'dsl_source': {'path': '10_scripts/deterministic_hypothesis_dsl.py', 'sha256': old_pin}}}
        fake_module = types.SimpleNamespace(__file__=str(ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py'))
        with patch.object(material.legacy, 'verify_interface'), patch.object(material, 'descriptor', return_value=spec), \
                patch('research_supply_migration.descriptor', return_value=spec), \
                patch.object(material.importlib, 'import_module', return_value=fake_module), \
                patch.object(material.reopen, 'json_reference', return_value=template), \
                patch.object(material.reopen, 'read_reference') as read:
            with self.assertRaisesRegex(ValueError, 'material_contract:template_renderer_mismatch'):
                material.verify_binding(ROOT/'source', {'proposal_interface': {}, 'template': {}})
            read.assert_not_called()


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(IndependentTests)
    if os.environ.get('INDEPENDENT_NUMERICAL_ONLY') == '1':
        deferred = {'test_old_dsl_pin_rejects_v3', 'test_source_pin_rejects_each_replacement',
            'test_interface_guidance_still_advertises_v2', 'test_old_interface_descriptor_semantics_rejected',
            'test_current_migration_allowlist_excludes_new_implementations',
            'test_material_template_renderer_pin_guard', 'test_explicit_v3_guidance_and_legacy_guidance_bytes'}
        suite = unittest.TestSuite(t for t in suite if t._testMethodName not in deferred)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    for test, trace in result.expectedFailures:
        print('CONFIRMED_FINDING:', test.id())
        print(trace)
    sys.exit(not result.wasSuccessful())
