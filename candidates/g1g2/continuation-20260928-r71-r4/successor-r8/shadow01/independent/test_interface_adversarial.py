"""Independent local-only A1 probes. Never runs a worker or economic strategy."""
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
B = D.parent
R7 = D / 'parentless-publication-r7'
sys.path[:0] = [str(HERE.parent / 'interface'), str(R7 / 'candidate'),
    str(R7 / 'source/10_scripts'),
    str(D / 'transport-r4/bundle/g1g2-ascent-20260926/research/candidate'),
    str(B / 'fresh-source/10_scripts'), str(B / 'fresh-report/10_scripts'),
    str(B / 'continuation-20260928-r71-r3/hub-readback')]
import research_proposal_interface as api
import research_development_supply as supply
import research_development_supply_contract as contract
import research_development_materializer as materializer
import research_material_projection as projection
import research_development_material_reopen as reopen
import deterministic_hypothesis_dsl as dsl

METRICS = {}


class AdversarialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix='.fixture-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        base = R7 / 'source/11_packages/research_supply/economic-loop-c01-governed-successor-06'
        self.policy = json.loads((base / 'policy.json').read_bytes())
        self.request = json.loads((base / 'requests/002/request.json').read_bytes())
        self.observations = json.loads((R7 / 'source' / self.policy['template']['path']).read_bytes())['model_observations']
        self.scope = self.request['context']['material_projection']['feature_scope']
        self.value = api.fixture(self.scope)
        task = R7 / 'source/11_packages/research_programs/economic-loop-c01-governed-r10-child-06-run-02/trial.task.json'
        self.params = json.loads(task.read_bytes())['params']
        start = int(datetime.strptime(self.params['timerange'].split('-')[0], '%Y%m%d').replace(tzinfo=timezone.utc).timestamp()*1000)
        self.manifest = {'requested_window': {'start_inclusive_ms': start - 240*3600000}}
        self.inputs = (dsl, self.params, self.manifest, self.policy['risk_limits'])

    def pinned(self):
        (self.root / '10_scripts').mkdir(exist_ok=True)
        modules = (api, supply, contract, materializer, projection, dsl)
        for module in modules:
            source = Path(module.__file__)
            (self.root / '10_scripts' / source.name).write_bytes(source.read_bytes())
        raw = contract.encoded(api.interface_descriptor(self.root))
        (self.root / 'interface.json').write_bytes(raw)
        policy = copy.deepcopy(self.policy)
        policy['proposal_interface'] = {'path': 'interface.json', 'sha256': contract.sha(raw)}
        return policy

    def model(self, value=None):
        return {'freqtrade_followup': {'execution_contract': copy.deepcopy(value or self.value),
            'experiment_kind': 'MECHANISM', 'fresh_reason': 'synthetic interface test',
            'parent_lineage': None, 'information_source': 'frozen fixture',
            'mechanism_relation': 'syntax fixture only'}}

    def test_01_frozen_legacy_request002_exact_bytes(self):
        old = contract.model_request(self.policy, 2, self.request['context'], self.observations)
        new = api.build_request(None, self.policy, 2, self.request['context'], self.observations)
        self.assertEqual(contract.encoded(new), contract.encoded(self.request['task']))
        self.assertEqual(contract.encoded(old), contract.encoded(new))
        METRICS['legacy002_transport'] = projection.request_transport_proof(new)

    def test_02_bound_public_build_api_replay_and_transport(self):
        policy = self.pinned()
        # Custody is separately tested below; this retained 002 context belongs
        # to the OLD policy, not a claim of successor07 full-binding qualification.
        with patch.object(api, 'validator_inputs', return_value=self.inputs):
            a = api.build_request(self.root, policy, 2, self.request['context'], self.observations)
            b = api.build_request(self.root, policy, 2, self.request['context'], self.observations)
        expected = projection.build_initial_material_request(policy, 2, self.request['context'], self.observations, api.grammar(self.scope))
        self.assertEqual(contract.encoded(a), contract.encoded(b))
        self.assertEqual(contract.encoded(a), contract.encoded(expected))
        self.assertEqual(a['params']['input_artifact'], self.request['task']['params']['input_artifact'])
        self.assertEqual(a['params']['require_research_profile'], self.request['task']['params']['require_research_profile'])
        self.assertIn(api.SCHEMA, a['params']['research_request'])
        METRICS['bound002_shape_transport'] = projection.request_transport_proof(a)

    def test_03_oversize_never_returns_a_task(self):
        policy = self.pinned()
        context = copy.deepcopy(self.request['context'])
        context['diagnostic_fixture'] = '\u754c' * 30000
        with patch.object(api, 'validator_inputs', return_value=self.inputs):
            with self.assertRaisesRegex(ValueError, 'prompt_resource_or_utf16_bound'):
                api.build_request(self.root, policy, 2, context, self.observations)

    def test_04_disk_mutation_and_reference_fault_are_engineering(self):
        policy = self.pinned()
        api.verify_interface(self.root, policy)
        source = self.root / '10_scripts/research_development_supply.py'
        source.write_bytes(source.read_bytes() + b'\n# fixture mutation\n')
        with self.assertRaises(api.InterfaceDrift):
            api.validate_received(self.root, policy, self.request, self.model())
        with patch.object(reopen, 'verify_initial_context', side_effect=ValueError('fixture custody hash mismatch')):
            with self.assertRaises(api.InterfaceDrift):
                api.validator_inputs(self.root, policy, self.request['context'])

    def test_05_exact_followup_and_strict_unknown_root(self):
        policy = self.pinned()
        with patch.object(api, 'validator_inputs', return_value=self.inputs):
            model = self.model(); model['freqtrade_followup']['annotation'] = 'extra'
            with self.assertRaisesRegex(ValueError, 'exact_followup_fields'):
                api.validate_received(self.root, policy, self.request, model)
            model = self.model(); model['freqtrade_followup']['execution_contract']['fees'] = .001
            with self.assertRaisesRegex(ValueError, 'dsl_unknown_field'):
                api.validate_received(self.root, policy, self.request, model)

    def test_06_nested_signal_and_multiply_dependency(self):
        self.value['features'].append({'name': 'mark_lag', 'source': {'kind': 'informative', 'column': 'mark_close', 'lag_buckets': 1}, 'transforms': []})
        self.value['features'].append({'name': 'combined', 'source': {'kind': 'feature', 'feature': 'shape_only'}, 'transforms': [{'op': 'multiply', 'feature': 'mark_lag'}]})
        self.value['signals']['enter_long'] = {'op': 'fresh_true', 'arg': {'op': 'all', 'args': [{'op': 'gt', 'feature': 'combined', 'value': 0}]}}
        api.strict_validate(self.value, *self.inputs)
        self.value['features'][-1]['transforms'] = []
        with self.assertRaisesRegex(ValueError, 'declared_features_not_executed:mark_lag'):
            api.strict_validate(self.value, *self.inputs)

    def test_07_lookback_is_same_original_strict_validator(self):
        self.value['features'][0]['transforms'] = [{'op': 'rolling_mean', 'window': 239, 'min_periods': 239}]
        self.value['features'].append({'name': 'next', 'source': {'kind': 'feature', 'feature': 'shape_only'}, 'transforms': [{'op': 'difference', 'periods': 2}]})
        self.value['signals']['enter_long']['feature'] = 'next'
        for validator in (api.strict_validate, materializer._validate_dsl):
            with self.assertRaisesRegex(ValueError, 'composed_lookback_exceeds_policy'):
                validator(self.value, *self.inputs)

    def test_08_dead_math_is_not_narrative_proof(self):
        # Passing syntactic reachability must not be described as prose/math proof.
        self.value['features'].append({'name': 'mark_lag', 'source': {'kind': 'informative', 'column': 'mark_close', 'lag_buckets': 1}, 'transforms': [{'op': 'multiply', 'value': 0}]})
        self.value['signals']['exit_short'] = {'op': 'gte', 'feature': 'mark_lag', 'value': 0}
        api.strict_validate(self.value, *self.inputs)
        self.assertIn('not proof of prose equivalence', api.RULES['narrative'])

    def test_09_stripped_optional_binding_reverts_to_legacy(self):
        policy = self.pinned(); policy.pop('proposal_interface')
        self.assertEqual(contract.encoded(api.build_request(None, policy, 2, self.request['context'], self.observations)), contract.encoded(self.request['task']))
        api.validate_received(None, policy, {}, {'invalid': 'still legacy'})

    def observer(self, injected):
        policy = self.pinned()
        request = copy.deepcopy(self.request); request['sequence'] = 1
        row = {'sequence': 1, 'request': request, 'directory': self.root / 'request'}
        registry = {'programs': [{'enabled': True}]}
        gov = types.ModuleType('research_development_governance'); gov.maybe_advance = lambda *args: None
        controller = types.ModuleType('research_program_controller'); controller.program_runtime = lambda *args: ({'status': 'EXHAUSTED'}, {})
        behavior = types.ModuleType('fresh_behavior_identity'); behavior.behavior_dsl = lambda x: x
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {'research_development_governance': gov, 'research_program_controller': controller, 'fresh_behavior_identity': behavior}))
            replacements = {'policy_from_registry': lambda *args: (policy, registry), 'lock': lambda *args: contextlib.nullcontext(),
                'rounds_at': lambda *args: [row], 'load': lambda *args: registry, 'checked': lambda *args: self.root / 'program',
                'planning_rounds': lambda *args: [row], 'decision': lambda *args: {'status': 'CONSUME', 'sequence': 1},
                'canonical_request': lambda *args: {}, 'received_proposal': lambda *args: {'status': 'RECEIVED', 'model': self.model(), 'reference': {}},
                'observed_execution_keys': lambda *args, **kwargs: set()}
            for name, value in replacements.items():
                stack.enter_context(patch.object(supply, name, value))
            writes = stack.enter_context(patch.object(supply, 'frozen'))
            stack.enter_context(patch.object(supply, 'publish_state'))
            stack.enter_context(patch.object(api, 'validate_received', side_effect=injected))
            if isinstance(injected, api.InterfaceDrift):
                with self.assertRaises(api.InterfaceDrift): supply.observer_candidate(self.root)
                writes.assert_not_called()
            else:
                supply.observer_candidate(self.root)
                self.assertEqual(writes.call_count, 1)
                self.assertEqual(json.loads(writes.call_args.args[1])['status'], 'PROPOSAL_REJECTED')

    def test_10_engineering_fault_does_not_settle(self):
        self.observer(api.InterfaceDrift('fixture drift'))

    def test_11_model_contract_failure_does_settle_as_proposal_only(self):
        self.observer(ValueError('dsl_unknown_field'))

    def test_12_loaded_materializer_mismatch_rejected(self):
        policy = self.pinned()
        stale = self.root / 'stale/research_development_materializer.py'; stale.parent.mkdir(); stale.write_text('# stale fixture\n')
        with patch.object(materializer, '__file__', str(stale)):
            with self.assertRaises(api.InterfaceDrift): api.verify_interface(self.root, policy)

    def test_13_loaded_interface_mismatch_must_be_rejected(self):
        policy = self.pinned()
        stale = self.root / 'stale/research_proposal_interface.py'; stale.parent.mkdir(); stale.write_text('# stale fixture\n')
        with patch.object(api, '__file__', str(stale)):
            with self.assertRaises(api.InterfaceDrift): api.verify_interface(self.root, policy)

    def test_14_loaded_supply_mismatch_must_be_rejected(self):
        policy = self.pinned()
        stale = self.root / 'stale/research_development_supply.py'; stale.parent.mkdir(); stale.write_text('# stale fixture\n')
        with patch.object(supply, '__file__', str(stale)):
            with self.assertRaises(api.InterfaceDrift): api.verify_interface(self.root, policy)


if __name__ == '__main__':
    receipt = HERE / 'interface-adversarial-r1.json'
    if receipt.exists(): raise SystemExit('receipt already exists; preserve original')
    modules = (api, supply, contract, materializer, projection, dsl, reopen)
    def pins():
        return {m.__name__: {'path': str(Path(m.__file__).resolve()), 'sha256': hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
    before = pins()
    capture = io.StringIO()
    result = unittest.TextTestRunner(stream=capture, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AdversarialTests))
    after = pins()
    body = {'scope': 'local synthetic/static interface review; no native qualification, models or economics',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'source_pins_before': before, 'source_pins_after': after, 'sources_unchanged_during_run': before == after,
        'mock_limits': 'bound build uses synthetic manifest/validator_inputs; observer stubs upstream custody/control and records writes in mocks; no successor07 full-binding proof',
        'metrics': METRICS, 'raw_unittest_output': capture.getvalue()}
    with receipt.open('x') as stream: json.dump(body, stream, indent=2); stream.write('\n')
    print(capture.getvalue(), end='')
    print(json.dumps({'receipt': str(receipt), 'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'sources_unchanged': before == after}))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
