import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / '10_scripts'))
import research_material_projection as P
import research_material_contract as C
from research_development_supply_contract import digest


class LosslessFiniteTransport(unittest.TestCase):
    def setUp(self):
        self.ref = {'path': 'delta.json', 'sha256': 'd' * 64}
        self.policy = dict(policy_id='finite-test', asset='BTC/USDT:USDT',
            not_before='2026-09-01T00:00:00Z', worker_version='1.1.23.132',
            worker_identity={}, research_profile={}, budget={'max_model_seconds': 240},
            material_contract={}, finite_allocation=dict(
                schema_version='research_finite_allocation_v1', decision_id='d', resource_id='r'))
        self.context = dict(material_reopen=dict(schema_version='supply_material_reopen_context_v1',
                observed_execution_context_reference=self.ref),
            observed_execution_context=dict(schema_version='observed_execution_context_v1',
                reference=self.ref, contract_reference={'path': 'contract.json', 'sha256': 'c' * 64},
                semantic_execution_sha256='e' * 64,
                execution_contract={'risk': {'stoploss': -0.05, 'minimal_roi': {'0': 0.1}}},
                independent_economic_evidence=False),
            parent_evidence_refs=[{'path': 'evidence.json', 'sha256': 'f' * 64}],
            development_results=[{'native': -12.0, 'slippage_net': -18.0, 'trades': 846}])
        rows = [[10000000 + i * 3600000, float(i), float(i + 1)] for i in range(48)]
        self.projection = dict(contract='source', ohlcv=dict(columns=['timestamp', 'open', 'close'], rows=rows),
            feature_materials=[dict(columns=['timestamp', 'mark'], rows=[[r[0], r[1] + 0.5] for r in rows])],
            parent={'excerpts': [dict(semantic_ast='tree', source_code='exact inert source')]},
            material_fingerprint='m')
        self.pref = {'path': 'projection.json', 'sha256': 'a' * 64}

    def task(self):
        return P.compose_material_request(self.policy, 2, self.context, [], '',
            self.projection, self.pref, 'material_reopen')

    def test_every_row_value_timestamp_and_source_preserved(self):
        original = copy.deepcopy(self.projection)
        task = self.task()
        observed = task['params']['input_artifact']['observations'][-1]
        view = observed['projection']
        ts = view['transport_view']['timestamp_ms']
        for name, old in [('ohlcv', original['ohlcv']), ('feature', original['feature_materials'][0])]:
            current = view['ohlcv'] if name == 'ohlcv' else view['feature_materials'][0]
            restored = [[ts['start_ms'] + i * ts['cadence_ms']] + row for i, row in enumerate(current['rows'])]
            self.assertEqual(restored, old['rows'])
        self.assertEqual(view['parent']['excerpts'][0]['source_code'], 'exact inert source')
        self.assertEqual(observed['projection_reference'], self.pref)
        self.assertEqual(self.projection, original)

    def test_full_feedback_retained_and_custody_resolvable(self):
        before = copy.deepcopy(self.context)
        text = self.task()['params']['research_request']
        feedback = json.loads(text[text.index('{'):])
        self.assertEqual(feedback['development_results'], before['development_results'])
        self.assertEqual(feedback['observed_execution_context']['execution_contract'],
            before['observed_execution_context']['execution_contract'])
        for path in feedback['material_feedback_projection']['relocated_control_fields']:
            value = before
            for key in path.strip('/').split('/'):
                value = value[key]
            self.assertIsNotNone(value)
        self.assertEqual(self.context, before)

    def test_wrong_grid_rejected_without_fill(self):
        self.projection['feature_materials'][0]['rows'][0][0] += 1
        with self.assertRaisesRegex(ValueError, 'lossless_feature_grid_alignment'):
            self.task()

    def test_finite_v4_only_no_domain_inheritance(self):
        self.assertTrue(P.lossless_v2_enabled(self.policy, self.context))
        for key in ('delegated_allocation', 'operational_allocation', 'same_contract_repair'):
            changed = dict(self.policy, **{key: {}})
            self.assertFalse(P.lossless_v2_enabled(changed, self.context))
        for key in ('finite_allocation', 'material_contract'):
            changed = copy.deepcopy(self.policy)
            changed.pop(key)
            self.assertFalse(P.lossless_v2_enabled(changed, self.context))
        changed = copy.deepcopy(self.context)
        changed['material_reopen']['observed_execution_context_reference'] = dict(self.ref, sha256='b' * 64)
        self.assertFalse(P.lossless_v2_enabled(self.policy, changed))

    def test_out_of_scope_grammar_byte_identical(self):
        old = HERE.parent / 'finite-migration-r8/10_scripts/research_material_contract.py'
        if not old.exists():
            old = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r8/10_scripts/research_material_contract.py')
        spec = importlib.util.spec_from_file_location('old_contract_test', old)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        material = {'verified_archive_coverage': {'projection_sha256': 'a' * 64,
            'source_inputs_sha256': {'task': 'b' * 64}, 'members': [{'sha256': 'c' * 64}]}}
        scope = {'ohlcv': ['close'], 'informative': [], 'informative_pairs': [], 'sidecars': [],
            'native_mark_and_funding': 'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'}
        self.assertEqual(C.grammar(scope, material), module.grammar(scope, material))
        self.assertIn('a' * 64, C.grammar(scope, material))
        self.assertNotIn('a' * 64, C.grammar(scope, material, True))

    def test_oversized_real_request_still_fails(self):
        self.context['development_results'][0]['reason'] = 'X' * 40000
        with self.assertRaisesRegex(ValueError, 'prompt_resource_or_utf16_bound'):
            self.task()


if __name__ == '__main__':
    unittest.main()
