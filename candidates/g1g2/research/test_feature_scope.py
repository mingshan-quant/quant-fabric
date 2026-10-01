"""Network-free replay of retained exposed material, never an economic run."""
import base64
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[1]
PRIOR = MISSION/'economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure'
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE/'candidate'))
FRESH_DEPS = HERE.parent/'fresh-dependencies/10_scripts'
sys.path.insert(1, str(FRESH_DEPS))
FRESH_REPORT = HERE.parent/'fresh-report/10_scripts'
sys.path.insert(2, str(FRESH_REPORT))
sys.path.append(str(PRIOR/'build-r9/candidate'))
sys.path.append(str(PRIOR.parents[1]/'supply-materializer'))


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


import research_material_projection as P
import research_development_supply_contract as C
FRESH = HERE.parent/'fresh-source/10_scripts'
OLD_P = module('old_projection', FRESH/'research_material_projection.py')
OLD_C = module('old_contract', FRESH/'research_development_supply_contract.py')
M = module('fresh_materializer', FRESH_DEPS/'research_development_materializer.py')
DSL = module('fresh_dsl', FRESH_DEPS/'deterministic_hypothesis_dsl.py')
F = json.loads((PRIOR/'material-source.json').read_bytes())
INITIAL = json.loads((PRIOR/'successor-initial.json').read_bytes())
POLICY_PATH = HERE.parent/'fresh-dependencies/11_packages/research_supply/economic-loop-c01-governed-successor-05/policy.json'
POLICY = json.loads(POLICY_PATH.read_bytes())


def reference(ref):
    body = base64.b64decode(F['files'][ref['path']]['base64'], validate=True)
    assert P.sha(body) == ref['sha256']
    return body


class FeatureScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = [reference(F['descriptor']['source_inputs'][k]) for k in ('bundle', 'manifest', 'task')]
        cls.v1 = json.loads(reference(F['descriptor']['specification_reference']))
        registry = json.loads((FRESH.parent/'09_configs/research_programs_v1.json').read_bytes())
        pointer = registry['development_supply']
        assert P.sha(POLICY_PATH.read_bytes()) == pointer['sha256']
        descriptor = json.loads((HERE.parent/'fresh-dependencies'/pointer['initial_material']['path']).read_bytes())
        assert descriptor['policy_reference'] == {k: pointer[k] for k in ('path', 'sha256')}
        assert all(P.sha(raw) == descriptor['source_inputs'][kind]['sha256']
                   for kind, raw in zip(('bundle', 'manifest', 'task'), cls.raw))

    def setUp(self):
        for target in ('socket.socket.connect', 'subprocess.Popen'):
            guard = patch(target, side_effect=AssertionError('test external side effect forbidden'))
            guard.start()
            self.addCleanup(guard.stop)
        self.spec = copy.deepcopy(self.v1)
        self.spec['contract'] = P.FEATURE_CONTRACT
        self.spec['selector']['bars'] = 48
        self.spec['feature_bindings'] = [{'kind': 'informative', 'component': 'mark',
            'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'candle_type': 'mark',
            'fmt': 'mark_{column}', 'method_name': 'populate_informative_0', 'columns': ['close']}]

    def build(self):
        return P.build_material_projection(*self.raw, self.spec)

    def test_v1_bytes_preserved(self):
        self.assertEqual(P.encoded(P.build_material_projection(*self.raw, self.v1)),
                         OLD_P.encoded(OLD_P.build_material_projection(*self.raw, self.v1)))
        self.assertEqual(C.typed_dsl_guidance_v2(), OLD_C.typed_dsl_guidance_v2())

    def test_v2_recomputes_and_has_source_values(self):
        projection = self.build()
        self.assertEqual(projection, P.verify_material_projection(projection, *self.raw, self.spec))
        material = projection['feature_materials'][0]
        with zipfile.ZipFile(io.BytesIO(self.raw[0])) as archive:
            rows = json.loads(archive.read(material['member_path']))[-48:]
        self.assertEqual(material['rows'], [[r[0], r[4]] for r in rows])
        self.assertEqual(projection['feature_scope']['informative'], ['mark_close'])
        self.assertTrue(material['not_new_independent_source'])
        self.assertEqual(material['time_semantics']['signal_lag_min_bars'], 1)

    def test_new_guidance_and_old_guidance_do_not_conflict(self):
        guidance = C.typed_dsl_guidance_v2(self.build()['feature_scope'])
        self.assertIn('mark_close', guidance)
        self.assertIn('kind:informative', guidance)
        self.assertNotIn('Native mark/funding serve costs, not proposal features', guidance)
        self.assertIn('Funding remains settlement-cost input', guidance)

    def test_wrong_hash_fails_before_projection(self):
        self.spec['expected_inputs']['bundle_sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'bundle_hash'):
            self.build()

    def test_mutated_projection_fails_recompute(self):
        projection = self.build()
        projection['feature_materials'][0]['rows'][0][1] += 1
        projection['material_fingerprint'] = P.material_fingerprint(projection)
        with self.assertRaisesRegex(ValueError, 'projection_recompute_mismatch'):
            P.verify_material_projection(projection, *self.raw, self.spec)

    def test_market_time_and_renderer_mismatches(self):
        for field, value in [('pair', 'ETH/USDT:USDT'), ('timeframe', '5m'),
                             ('fmt', 'unbound_{column}'), ('method_name', 'populate_entry_trend'),
                             ('columns', ['unknown']), ('columns', ['close', 'close']),
                             ('columns', [['close']]), ('columns', [None])]:
            with self.subTest(field=field, value=value):
                original = self.spec['feature_bindings'][0][field]
                self.spec['feature_bindings'][0][field] = value
                with self.assertRaises(ValueError):
                    self.build()
                self.spec['feature_bindings'][0][field] = original

    def test_funding_not_silently_promoted_from_costs(self):
        self.spec['feature_bindings'][0]['component'] = 'funding'
        self.spec['feature_bindings'][0]['candle_type'] = 'funding_rate'
        with self.assertRaisesRegex(ValueError, 'feature_consumer_not_reviewed'):
            self.build()

    def test_future_window_fails(self):
        self.spec['selector']['end_exclusive_ms'] += 3600000
        with self.assertRaisesRegex(ValueError, 'selector_must_be_frozen_research_end'):
            self.build()

    def test_no_implicit_declaration(self):
        self.spec['feature_bindings'] = []
        with self.assertRaisesRegex(ValueError, 'reviewed_feature_binding_count'):
            self.build()

    def test_repeat_restart_identity_stable(self):
        one = P.encoded(self.build())
        other = module('restart_projection', HERE/'candidate/research_material_projection.py')
        self.assertEqual(one, other.encoded(other.build_material_projection(*self.raw, self.spec)))

    def test_only_selected_columns_change_material_identity(self):
        before = self.build()
        self.spec['feature_bindings'][0]['columns'] = ['open', 'close']
        after = self.build()
        self.assertNotEqual(before['material_fingerprint'], after['material_fingerprint'])

    def test_invalid_scope_cannot_change_prompt_permission(self):
        with self.assertRaisesRegex(ValueError, 'guidance_feature_scope_contract'):
            C.typed_dsl_guidance_v2({'informative': ['funding_future'], 'sidecars': []})

    def test_fresh_hub_consumer_accepts_declared_mark_and_rejects_zero_lag(self):
        projection = self.build()
        scope = projection['feature_scope']
        contract = {
            'schema_version': 'deterministic_hypothesis_dsl_v2', 'research_only': True,
            'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
            'timeframe': '1h', 'startup_candle_count': 240, 'can_short': True,
            'runtime_inputs': {'informative_columns': scope['informative'],
                'informative_pairs': scope['informative_pairs'], 'sidecar_fields': [],
                'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                    'missing_value_policy': 'propagate_missing_no_fill',
                    'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}},
            'features': [{'name': 'mark_change', 'source': {'kind': 'informative',
                'column': 'mark_close', 'lag_buckets': 1}, 'transforms': [{'op': 'difference', 'periods': 1}]}],
            'signals': {'enter_long': {'op': 'gt', 'feature': 'mark_change', 'value': 0},
                'enter_short': None, 'exit_long': {'op': 'lt', 'feature': 'mark_change', 'value': 0}, 'exit_short': None},
            'risk': {'stoploss': -0.05, 'minimal_roi': {'0': 0.05}},
        }
        manifest, task = [json.loads(raw) for raw in self.raw[1:]]
        accepted = M._validate_dsl(contract, DSL, task['params'], manifest, POLICY['risk_limits'])
        source = DSL.render_strategy_source('OfflineParityOnly', accepted)
        self.assertIn('mark_close', source)
        compile(source, '<isolated-rendered-strategy>', 'exec')
        contract['features'][0]['source']['lag_buckets'] = 0
        with self.assertRaises(ValueError):
            M._validate_dsl(contract, DSL, task['params'], manifest, POLICY['risk_limits'])

    def test_full_model_request_transport_is_preflighted_without_model_call(self):
        self.spec['authority_reference'] = copy.deepcopy(POLICY['mission_source'])
        projection = self.build()
        pref = {'path': 'isolated/projection.json', 'sha256': P.sha(P.encoded(projection))}
        binding = {'schema_version': 'research_supply_initial_material_v1',
            'descriptor_reference': {'path': 'isolated/descriptor.json', 'sha256': 'd'*64},
            'projection_reference': pref, 'authority_reference': POLICY['mission_source'],
            'material_fingerprint': P.material_fingerprint(projection),
            'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
        context = {'material_initial': binding, 'material_projection': projection}
        # Import-only existing descriptor schema, without production filesystem access.
        import types
        with patch.dict(sys.modules, {'research_development_material_reopen':
                types.SimpleNamespace(INITIAL_SCHEMA='research_supply_initial_material_v1')}):
            task = C.model_request(POLICY, 1, context, [])
            self.assertEqual(task, C.model_request(POLICY, 1, context, []))
        proof = P.request_transport_proof(task)
        self.assertLessEqual(proof['prompt_utf8_bytes'], 27000)
        self.assertLess(proof['conservative_argv_utf16_units'], 30000)
        self.assertIn('kind:informative', task['params']['research_request'])
        self.assertIn('mark_close', P.worker130_prompt(task['params'], proof['input_sha256']))

    def test_accepted_rejected_round_lossless_view_is_preserved(self):
        projection = P.build_material_projection(*self.raw, self.v1)
        pref = {'path': 'isolated/projection.json', 'sha256': P.sha(P.encoded(projection))}
        context = {'previous_proposals': [{'decision': 'PROPOSAL_REJECTED', 'reason': 'format rejection retained'}],
                   'material_initial': {'descriptor_reference': pref}, 'material_projection': projection}
        args = (POLICY, 2, context, [], C.typed_dsl_guidance_v2(), projection, pref, 'material_initial')
        task = P.compose_material_request(*args)
        self.assertEqual(task, OLD_P.compose_material_request(*args))
        obs = task['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(obs['contract'], 'development_model_material_lossless_grid_v1')
        self.assertEqual(obs['transport_view']['omitted_values'], 0)

    def test_accepted_benign_annotation_normalization_is_preserved(self):
        model = {'abstain': False, 'mechanism_class': 'fixture', 'hypothesis': 'fixture only',
                 'uncertainty': 'unvalidated', 'falsifiers': ['test only'],
                 'freqtrade_followup': {'execution_contract': {'features': []}, 'experiment_kind': 'MECHANISM',
                     'fresh_reason': 'different information, untested development question',
                     'information_source': 'fixture', 'annotation': 'inert explanatory text'}}
        kw = {'prior_keys': set(), 'validate_dsl': lambda c: c, 'entry_feasibility': False}
        actual = C.normalize_proposal(model, **kw)
        self.assertEqual(actual, OLD_C.normalize_proposal(model, **kw))
        self.assertNotIn('annotation', actual)

    def test_renderer_labels_and_custody_do_not_create_material_novelty(self):
        before = self.build()
        self.spec['feature_bindings'][0]['method_name'] = 'populate_informative_renamed'
        after = self.build()
        self.assertEqual(before['material_fingerprint'], after['material_fingerprint'])
        renamed = copy.deepcopy(after)
        renamed['feature_materials'][0]['member_path'] = 'new_custody_location.json'
        renamed['feature_materials'][0]['member_sha256'] = 'a'*64
        renamed['feature_materials'][0]['source']['acquired_at'] = 'new observation time'
        self.assertEqual(P.material_fingerprint(renamed), after['material_fingerprint'])
        # Semantic equality never waives exact frozen-source custody verification.
        with self.assertRaisesRegex(ValueError, 'projection_recompute_mismatch'):
            P.verify_material_projection(renamed, *self.raw, self.spec)

    def test_column_order_does_not_create_material_novelty(self):
        self.spec['feature_bindings'][0]['columns'] = ['open', 'close']
        before = self.build()
        self.spec['feature_bindings'][0]['columns'].reverse()
        after = self.build()
        self.assertNotEqual(before['feature_materials'][0]['rows'], after['feature_materials'][0]['rows'])
        self.assertEqual(before['material_fingerprint'], after['material_fingerprint'])

    def test_governed_v2_full_branch_and_aligned_transport(self):
        import types
        self.spec['selector']['bars'] = 120
        projection = self.build()
        policy = copy.deepcopy(POLICY)
        envelope = {'path': 'isolated/envelope.json', 'sha256': 'e'*64}
        policy['prompt_contract'] = 'isolated_governed_contract'
        policy['delegated_allocation'] = {'envelope': envelope, 'parent_resource_allocation': envelope}
        pref = {'path': 'isolated/projection.json', 'sha256': P.sha(P.encoded(projection))}
        binding = {'schema_version': 'isolated_governed_context', 'request_contract': policy['prompt_contract'],
            'envelope_reference': envelope, 'projection_reference': pref,
            'authority_reference': projection['authority_reference'],
            'material_fingerprint': projection['material_fingerprint'],
            'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
        context = {'governed_material': binding, 'material_projection': projection}
        with patch.dict(sys.modules, {'research_development_governance': types.SimpleNamespace(
                CONTEXT=binding['schema_version'], PROMPT=policy['prompt_contract'])}):
            task = C.model_request(policy, 1, context, [])
            self.assertEqual(task, C.model_request(policy, 1, context, []))
        visible = task['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(visible['selector']['bars'], 96)
        feature = visible['feature_materials'][0]
        self.assertEqual([r[0] for r in feature['rows']], [r[0] for r in visible['ohlcv']['rows']])
        self.assertEqual(feature['rows_sha256'], P.digest(P.normalized_numbers(feature['rows'])))
        self.assertIn('typed_material_guidance_v3', task['params']['research_request'])
        self.assertIn('kind:informative', task['params']['research_request'])
        P.request_transport_proof(task)

    def test_request_scope_is_enforced_on_untrusted_response(self):
        scope = self.build()['feature_scope']
        contract = {'runtime_inputs': {'informative_pairs': scope['informative_pairs'],
                    'informative_columns': ['mark_close'], 'sidecar_fields': []},
                    'features': [{'source': {'kind': 'informative', 'column': 'mark_close'}}]}
        C.validate_proposal_feature_scope(contract, scope)
        for column in ['mark_open', 'funding_rate', 'future_close']:
            with self.subTest(column=column):
                bad = copy.deepcopy(contract)
                bad['runtime_inputs']['informative_columns'] = [column]
                bad['features'][0]['source']['column'] = column
                with self.assertRaisesRegex(ValueError, 'proposal_feature_scope_columns'):
                    C.validate_proposal_feature_scope(bad, scope)
        bad = copy.deepcopy(contract)
        bad['runtime_inputs']['informative_pairs'][0]['pair'] = 'ETH/USDT:USDT'
        with self.assertRaisesRegex(ValueError, 'proposal_feature_scope_runtime_binding'):
            C.validate_proposal_feature_scope(bad, scope)

    def test_current_consumer_binds_scope_from_frozen_request(self):
        import ast
        tree = ast.parse((HERE/'candidate/research_development_supply.py').read_text())
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == 'normalize_proposal']
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn('feature_scope', {k.arg for k in call.keywords})


if __name__ == '__main__':
    unittest.main(verbosity=2)
