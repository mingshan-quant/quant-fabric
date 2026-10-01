"""Offline universal-proof counterexamples, never an economic experiment."""
import ast
import copy
import hashlib
import importlib.util
import json
import math
import random
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / 'candidate'), str(HERE / 'dependencies')]
import deterministic_hypothesis_dsl as dsl
import research_proposal_feasibility as f
import research_development_supply_contract as candidate


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


legacy = module(HERE / 'preimage/research_development_supply_contract.py', 'r8_legacy')
ACTUAL = json.loads((HERE / 'fixtures/actual-model-response.json').read_bytes())


def contract(transforms=None, expression=None):
    return {'schema_version': 'deterministic_hypothesis_dsl_v2', 'research_only': True,
            'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
            'timeframe': '1h', 'startup_candle_count': 240, 'can_short': True,
            'runtime_inputs': {'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                'missing_value_policy': 'propagate_missing_no_fill', 'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}},
            'features': [{'name': 'x', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1},
                          'transforms': transforms or []}],
            'signals': {'enter_long': expression or {'op': 'lt', 'feature': 'x', 'value': 0},
                        'enter_short': None, 'exit_long': None, 'exit_short': None},
            'risk': {'stoploss': -0.05, 'minimal_roi': {'0': 0.05}}}


def analyze(value):
    return f.analyze_validated_contract(dsl.validate_execution_contract(value))


def predicate(op, value=0, name='x'):
    return {'op': op, 'feature': name, 'value': value}


class BoundsTests(unittest.TestCase):
    def test_std_negative_entry_proved_impossible(self):
        for lag in (0, 1, 7):
            for value in (0, -1e-300, -100):
                c = contract([{'op': 'rolling_std', 'window': 120, 'baseline_lag': lag}], predicate('lt', value))
                self.assertTrue(analyze(c)['reject'])

    def test_abs_negative_entry_proved_impossible(self):
        self.assertTrue(analyze(contract([{'op': 'abs'}]))['reject'])

    def test_zero_and_rare_std_thresholds_remain_legal(self):
        for op, threshold in [('eq', 0), ('lte', 0), ('lt', 1e-300), ('gt', 1e200)]:
            with self.subTest(op=op, threshold=threshold):
                self.assertFalse(analyze(contract([{'op': 'rolling_std', 'window': 2}], predicate(op, threshold)))['reject'])

    def test_clip_closed_boundary_exact(self):
        transform = [{'op': 'clip', 'lower': -2.0, 'upper': 3.0}]
        for op, threshold in [('lt', -2), ('gt', 3), ('lte', -3), ('gte', 4), ('eq', 4)]:
            self.assertTrue(analyze(contract(transform, predicate(op, threshold)))['reject'])
        for op, threshold in [('eq', -2), ('eq', 3), ('lte', -2), ('gte', 3), ('lt', 3)]:
            self.assertFalse(analyze(contract(transform, predicate(op, threshold)))['reject'])

    def test_one_sided_clip_and_abs_composition(self):
        self.assertTrue(analyze(contract([{'op': 'clip', 'upper': -2}, {'op': 'abs'}], predicate('lt', 2)))['reject'])
        self.assertTrue(analyze(contract([{'op': 'clip', 'lower': 2}], predicate('lt', 2)))['reject'])

    def test_later_clip_can_invalidate_nonnegative_bound(self):
        self.assertFalse(analyze(contract([{'op': 'abs'}, {'op': 'clip', 'upper': -1}], predicate('lt', 0)))['reject'])

    def test_feature_reference_inherits_only_proved_bound(self):
        c = contract([{'op': 'abs'}], predicate('lt', 0, 'y'))
        c['features'].append({'name': 'y', 'source': {'kind': 'feature', 'feature': 'x'}, 'transforms': []})
        self.assertTrue(analyze(c)['reject'])

    def test_mean_always_unknown_even_from_clipped_or_positive_input(self):
        for lower, upper in [(-1, 1), (0, 1), (1, 2), (-2, -1), (0, 0), (1e100, 2e100)]:
            for op, threshold in [('lt', lower), ('gt', upper), ('eq', lower), ('lt', 0)]:
                c = contract([{'op': 'clip', 'lower': lower, 'upper': upper},
                              {'op': 'rolling_mean', 'window': 3}], predicate(op, threshold))
                self.assertFalse(analyze(c)['reject'])
                self.assertEqual(analyze(c)['features']['x']['bound'], {'lower': None, 'upper': None, 'missing_possible': True})

    def test_unmodeled_transform_resets_bound(self):
        for row in [{'op': 'difference', 'periods': 1}, {'op': 'pct_change', 'periods': 1},
                    {'op': 'rolling_z', 'window': 3}, {'op': 'log', 'floor': 1e-12}]:
            self.assertFalse(analyze(contract([{'op': 'abs'}, row]))['reject'])

    def test_multiply_sign_and_zero_do_not_infer_finite_magnitude(self):
        self.assertTrue(analyze(contract([{'op': 'abs'}, {'op': 'multiply', 'value': 2}]))['reject'])
        self.assertFalse(analyze(contract([{'op': 'abs'}, {'op': 'multiply', 'value': -2}]))['reject'])
        self.assertFalse(analyze(contract([{'op': 'multiply', 'value': 0}], predicate('eq', 0)))['reject'])
        self.assertTrue(analyze(contract([{'op': 'multiply', 'value': 0}], predicate('gt', 0)))['reject'])

    def test_raw_candle_or_unknown_range_not_assumed_positive(self):
        self.assertFalse(analyze(contract())['reject'])
        c = contract(); c['features'][0]['source']['column'] = 'custom_column'
        self.assertFalse(analyze(c)['reject'])

    def test_string_number_coercion_is_unknown_not_false_proof(self):
        self.assertFalse(analyze(contract([{'op': 'abs'}], predicate('lt', '0')))['reject'])


class BooleanTests(unittest.TestCase):
    def test_all_false_child_proves_whole_false(self):
        c = contract([{'op': 'abs'}], {'op': 'all', 'args': [predicate('lt', 0), {'op': 'is_finite', 'feature': 'x'}]})
        self.assertTrue(analyze(c)['reject'])

    def test_any_false_plus_unknown_is_not_rejected(self):
        self.assertFalse(analyze(contract([{'op': 'abs'}], {'op': 'any', 'args': [predicate('lt', 0), predicate('gt', 1e90)]}))['reject'])

    def test_any_all_false_is_impossible(self):
        self.assertTrue(analyze(contract([{'op': 'abs'}], {'op': 'any', 'args': [predicate('lt', 0), predicate('eq', -1)]}))['reject'])

    def test_not_inverts_false_including_nan(self):
        c = contract([{'op': 'abs'}], {'op': 'not', 'arg': predicate('lt', 0)})
        self.assertFalse(analyze(c)['reject'])
        c['signals']['enter_long'] = {'op': 'not', 'arg': c['signals']['enter_long']}
        self.assertTrue(analyze(c)['reject'])

    def test_fresh_true_false_is_false_but_true_can_fire_first_row(self):
        self.assertTrue(analyze(contract([{'op': 'abs'}], {'op': 'fresh_true', 'arg': predicate('lt', 0)}))['reject'])
        self.assertFalse(analyze(contract([{'op': 'abs'}], {'op': 'fresh_true', 'arg': {'op': 'not', 'arg': predicate('lt', 0)}}))['reject'])

    def test_one_unknown_active_side_preserved(self):
        c = contract([{'op': 'abs'}]); c['signals']['enter_short'] = predicate('gt', 3)
        self.assertFalse(analyze(c)['reject'])
        c['signals']['enter_short'] = predicate('lt', -1)
        self.assertTrue(analyze(c)['reject'])

    def test_disabled_short_is_not_an_active_escape(self):
        c = contract([{'op': 'abs'}]); c['signals']['enter_short'] = predicate('gt', 3); c['can_short'] = False
        self.assertTrue(analyze(c)['reject'])
        c['signals']['enter_long'] = None
        self.assertFalse(analyze(c)['reject'])  # No vacuous all(active) proof.

    def test_exit_impossibility_does_not_reject_valid_entry(self):
        c = contract([{'op': 'abs'}], predicate('gt', 1)); c['signals']['exit_long'] = predicate('lt', 0)
        self.assertFalse(analyze(c)['reject'])


class IntegrationTests(unittest.TestCase):
    def test_actual_normalization_before_after_no_mutation(self):
        model = copy.deepcopy(ACTUAL); before = json.dumps(model, sort_keys=True)
        old = legacy.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        self.assertFalse(old['abstain'])
        with self.assertRaises(f.ImpossibleEntries) as cm:
            candidate.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        proof = cm.exception.proof
        self.assertEqual(proof['contract'], 'research_entry_impossibility_v1')
        self.assertTrue(proof['active_entries']['enter_short']['proven_impossible'])
        self.assertEqual(proof['atomic_witnesses'][0]['feature'], 'vol120')
        self.assertEqual(before, json.dumps(model, sort_keys=True))

    def test_complete_machine_failure_proof_survives_reason_truncation(self):
        try:
            candidate.normalize_proposal(ACTUAL, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        except f.ImpossibleEntries as exc:
            record = f.normalization_failure_record(exc)
        self.assertLessEqual(len(record['reason']), 500)
        self.assertEqual(record['proposal_feasibility'], analyze(ACTUAL['freqtrade_followup']['execution_contract']))
        self.assertEqual(record['status'], 'PROPOSAL_REJECTED')
        self.assertEqual(f.normalization_failure_record(ValueError('old_error')), {'status': 'PROPOSAL_REJECTED', 'reason': 'old_error'})

    def test_unknown_proposal_old_output_identical_and_dedup_preserved(self):
        model = copy.deepcopy(ACTUAL); model['freqtrade_followup']['execution_contract'] = contract()
        expected = legacy.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        actual = candidate.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        self.assertEqual(actual, expected)
        with self.assertRaisesRegex(ValueError, 'duplicate_executable'):
            candidate.normalize_proposal(model, prior_keys={actual['execution_key']}, validate_dsl=dsl.validate_execution_contract)

    def test_abstain_untouched(self):
        model = {'abstain': True, 'data_limitations': ['Need genuinely new material']}
        self.assertEqual(candidate.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract),
                         legacy.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract))

    def test_existing_dsl_shape_safety_runs_first(self):
        model = copy.deepcopy(ACTUAL); model['freqtrade_followup']['execution_contract']['signals'] = 'prose'
        with self.assertRaisesRegex(dsl.ContractError, 'signals_missing'):
            candidate.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)

    def test_replay_proof_identity(self):
        c = ACTUAL['freqtrade_followup']['execution_contract']
        self.assertEqual(analyze(c), analyze(copy.deepcopy(c)))

    def test_r7_request_and_all_other_contract_functions_unchanged(self):
        before = ast.parse((HERE/'preimage/research_development_supply_contract.py').read_text())
        after = ast.parse((HERE/'candidate/research_development_supply_contract.py').read_text())
        funcs = lambda tree: {n.name:ast.dump(n, include_attributes=False) for n in tree.body
                            if isinstance(n, ast.FunctionDef) and n.name != 'normalize_proposal'}
        self.assertEqual(funcs(before), funcs(after))

    def test_receiver_patch_only_failure_proof_and_durable_recovery(self):
        old = (HERE/'preimage/research_development_supply.py').read_text()
        new = (HERE/'candidate/research_development_supply.py').read_text()
        expected = old.replace("                result.update(status='PROPOSAL_REJECTED',reason=str(exc)[:500])",
            "                from research_proposal_feasibility import normalization_failure_record\n                result.update(normalization_failure_record(exc))", 1)
        expected = expected.replace("            proposal=normalize_proposal(received['model'],prior_keys=set(),validate_dsl=validate_execution_contract)",
            "            # A new pre-publication diagnostic cannot retroactively veto an\n            # already-owned durable publication being recovered under its pins.\n            proposal=normalize_proposal(received['model'],prior_keys=set(),validate_dsl=validate_execution_contract,entry_feasibility=False)")
        self.assertEqual(expected, new)

    def test_durable_publication_recovery_retains_legacy_normalization(self):
        expected = legacy.normalize_proposal(ACTUAL, prior_keys=set(), validate_dsl=dsl.validate_execution_contract)
        actual = candidate.normalize_proposal(ACTUAL, prior_keys=set(), validate_dsl=dsl.validate_execution_contract, entry_feasibility=False)
        self.assertEqual(actual, expected)

    def test_observer_persists_proof_once_then_budget_wait_no_publication(self):
        receiver = module(HERE/'candidate/research_development_supply.py', 'r8_receiver_fixture')
        packet_path = HERE.parent/'material-chain/20260920T024732535273Z.json'
        packet_bytes = packet_path.read_bytes()
        self.assertEqual(hashlib.sha256(packet_bytes).hexdigest(), '7a49e99ee4f72e6058ad9f10234c0b69600929f93be2b600975f0548672b9c55')
        packet = json.loads(packet_bytes)
        policy_raw = (HERE.parent/'independent-review-04-custody/repair4_policy.json').read_bytes()
        policy = json.loads(policy_raw)
        self.assertEqual(hashlib.sha256(policy_raw).hexdigest(), 'ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e')
        with tempfile.TemporaryDirectory(prefix='.observer-test-', dir=HERE) as name:
            root = Path(name)
            program_bytes = candidate.encoded({'fixture': 'quiescent_existing_program'})
            receiver.frozen(root/'program.json', program_bytes)
            registry = {'programs': [{'path':'program.json', 'sha256':candidate.sha(program_bytes), 'enabled':True}]}
            receiver.frozen(root/receiver.REGISTRY, candidate.encoded(registry))
            base = receiver.round_root(root, policy)
            first_request = candidate.encoded({'sequence':1, 'policy_sha256':candidate.digest(policy)})
            first_decision = candidate.encoded({'status':'HONEST_ABSTAIN', 'reopen_if':['fixture prior material gap']})
            receiver.frozen(base/'001/request.json', first_request)
            receiver.frozen(base/'001/decision.json', first_decision)
            request_bytes = candidate.encoded(packet['request']['value'])
            receiver.frozen(base/'002/request.json', request_bytes)
            reference = {'path':packet['raw'][0]['path'], 'sha256':packet['raw'][0]['sha256']}
            publication = types.ModuleType('research_development_publication')
            publication.publish_program = Mock(side_effect=AssertionError('no economic publication allowed'))
            publication.ProposalInputError = ValueError
            controller = types.ModuleType('research_program_controller')
            controller.program_runtime = Mock(return_value=({'status':'PROGRAM_COMPLETE'}, {}))
            with patch.dict(sys.modules, research_program_controller=controller, research_development_publication=publication), \
                 patch.object(receiver, 'policy_from_registry', return_value=(policy, registry)), \
                 patch.object(receiver, 'canonical_request', return_value={'fixture_authenticated_history':True}), \
                 patch.object(receiver, 'received_proposal', return_value={'status':'RECEIVED', 'model':copy.deepcopy(ACTUAL), 'reference':reference}) as received, \
                 patch.object(receiver, 'observed_execution_keys', return_value=set()):
                self.assertIsNone(receiver.observer_candidate(root))
                raw = (base/'002/decision.json').read_bytes()
                decision = json.loads(raw)
                self.assertEqual(decision['status'], 'PROPOSAL_REJECTED')
                self.assertEqual(decision['source_reference'], reference)
                self.assertEqual(decision['proposal_feasibility'], analyze(ACTUAL['freqtrade_followup']['execution_contract']))
                self.assertIsNone(receiver.observer_candidate(root))
                self.assertEqual((base/'002/decision.json').read_bytes(), raw)
                self.assertEqual(json.loads((root/receiver.STATE).read_bytes())['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
                self.assertEqual(received.call_count, 1)
                publication.publish_program.assert_not_called()
            self.assertEqual((base/'001/request.json').read_bytes(), first_request)
            self.assertEqual((base/'001/decision.json').read_bytes(), first_decision)
            self.assertEqual((base/'002/request.json').read_bytes(), request_bytes)
            self.assertFalse(any(base.rglob('publication*.json')))
            self.assertFalse((base/'003').exists())
        self.assertEqual(packet_path.read_bytes(), packet_bytes)


try:
    import numpy as np
    import pandas as pd
except ImportError:
    np = pd = None


def rendered_runtime(c):
    # Compile only these unchanged trusted renderer methods, not model Python.
    tree = ast.parse(dsl.render_strategy_source('ReviewedFixture', c))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    names = {'_source_series', '_transform', '_condition', 'populate_indicators', 'populate_entry_trend'}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    scope = {'pd': pd, 'np': np, 'DataFrame': pd.DataFrame}
    exec(compile(ast.Module(body=methods, type_ignores=[]), '<exact-DSL-renderer-methods>', 'exec'), scope)
    return type('Fixture', (), {k:scope[k] for k in names} | {'DSL_CONTRACT': c})()


@unittest.skipIf(pd is None, 'behavior tests require existing bundled pandas, no install')
class RenderedBehaviorTests(unittest.TestCase):
    def evaluate(self, c, values):
        runtime = rendered_runtime(c)
        frame = pd.DataFrame({'close': values, 'volume': np.ones(len(values))})
        with np.errstate(all='ignore'):
            frame = runtime.populate_indicators(frame, {})
            return runtime.populate_entry_trend(frame, {})

    def test_std_zero_edge_and_nan_not_are_really_possible(self):
        values = [4.0]*16
        c = contract([{'op': 'rolling_std', 'window': 2}], predicate('eq', 0))
        self.assertGreater(self.evaluate(c, values).enter_long.sum(), 0)
        c['signals']['enter_long'] = {'op': 'not', 'arg': predicate('lt', 0)}
        self.assertEqual(self.evaluate(c, [float('nan')]*16).enter_long.sum(), 16)

    def test_clip_equal_boundary_and_rare_threshold_are_possible(self):
        c = contract([{'op': 'clip', 'lower': -2, 'upper': 3}], predicate('eq', 3))
        self.assertGreater(self.evaluate(c, [100.0]*16).enter_long.sum(), 0)
        c = contract([{'op': 'abs'}], predicate('gt', 1e100))
        self.assertGreater(self.evaluate(c, [1e101]*16).enter_long.sum(), 0)

    def test_mean_boundary_roundoff_is_not_a_rejection(self):
        rng = random.Random(719)
        for lo, hi in [(0.1, 0.3), (-0.3, -0.1), (-1e100, 1e100), (0, 0)]:
            for op, threshold in [('lt', lo), ('gt', hi), ('eq', lo)]:
                c = contract([{'op': 'clip', 'lower': lo, 'upper': hi}, {'op': 'rolling_mean', 'window': 7}], predicate(op, threshold))
                self.assertFalse(analyze(c)['reject'])
                self.evaluate(c, [rng.uniform(-3, 3) for _ in range(128)])

    def test_seeded_bound_and_boolean_fuzz_no_false_rejection(self):
        rng = random.Random(20260920)
        transforms = [[], [{'op': 'abs'}], [{'op': 'rolling_std', 'window': 3}],
            [{'op': 'clip', 'lower': -2, 'upper': 3}], [{'op': 'abs'}, {'op': 'difference', 'periods': 1}],
            [{'op': 'abs'}, {'op': 'multiply', 'value': -2}],
            [{'op': 'clip', 'lower': -1, 'upper': 2}, {'op': 'rolling_mean', 'window': 3}],
            [{'op': 'abs'}, {'op': 'clip', 'upper': -1}],
            [{'op': 'clip', 'lower': 0, 'upper': 0}], [{'op': 'abs'}, {'op': 'multiply', 'value': 0}]]
        for case in range(300):
            threshold = rng.choice([-3, -2, -1e-300, -0.0, 0.0, 1e-300, 1, 3, 4, 1e100])
            expr = predicate(rng.choice(['eq', 'lt', 'lte', 'gt', 'gte']), threshold)
            if case % 4 == 0: expr = {'op':'not', 'arg':expr}
            if case % 5 == 0: expr = {'op':'fresh_true', 'arg':expr}
            if case % 6 == 0: expr = {'op':rng.choice(['all','any']), 'args':[expr, predicate('gt', 2)]}
            c = contract(copy.deepcopy(rng.choice(transforms)), expr)
            values = [rng.choice([-0.0, 0.0, float('nan'), -math.inf, math.inf, -1e150, 1e150, rng.uniform(-10,10)]) for _ in range(64)]
            frame = self.evaluate(c, values)
            if analyze(c)['reject']:
                self.assertEqual(int(frame.enter_long.sum()), 0, (case, c))


if __name__ == '__main__':
    unittest.main(verbosity=2)
