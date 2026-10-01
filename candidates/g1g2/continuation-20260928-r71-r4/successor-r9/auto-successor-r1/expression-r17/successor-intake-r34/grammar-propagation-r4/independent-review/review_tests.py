"""Local independent review: original bytes, isolated pure helpers, no Hub actions."""
import ast
import copy
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
GRAMMAR = HERE.parent
EXPRESSION = GRAMMAR.parents[1]
TRANSITION = GRAMMAR / 'transition/candidate/10_scripts'
R3 = GRAMMAR.parent / 'remaining-review-r3'
sys.path[:0] = [str(GRAMMAR / 'candidate/10_scripts'), str(TRANSITION),
    str(EXPRESSION / 'candidate/10_scripts'), str(EXPRESSION / 'source/10_scripts')]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value

SOURCE_PATHS = [GRAMMAR / 'INTEGRATION.md', GRAMMAR / 'candidate-evidence.json',
    GRAMMAR / 'test_grammar_propagation.py']
SOURCE_PATHS += sorted((GRAMMAR / 'candidate/10_scripts').glob('*.py'))
SOURCE_PATHS += sorted(TRANSITION.glob('*.py'))
SOURCE_PATHS += [R3 / 'worker-proposal-evidence.json',
    R3 / 'economic-loop-c01-finite-governed-successor-11/requests/001/request.json',
    GRAMMAR / 'transition/baseline/decision001.json']
START = {str(p): sha(p.read_bytes()) for p in SOURCE_PATHS}

# Existing author suite reads fixtures at its own HERE; only its scratch dir is
# redirected. No source file or frozen fixture is changed.
builder = module('independently_loaded_builder_tests', GRAMMAR / 'test_grammar_propagation.py')
original_tempdir = tempfile.TemporaryDirectory
def scratch(*args, **kwargs):
    kwargs['dir'] = HERE
    return original_tempdir(*args, **kwargs)

builder_log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', scratch):
    builder_result = unittest.TextTestRunner(stream=builder_log, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(builder.GrammarTests))

# Rebind the four transition modules after the author's interface-only tests.
migration = module('research_supply_migration', TRANSITION / 'research_supply_migration.py')
reopen = module('research_development_material_reopen', TRANSITION / 'research_development_material_reopen.py')
supply = module('research_development_supply', TRANSITION / 'research_development_supply.py')
abstention = module('research_proposal_abstention', TRANSITION / 'research_proposal_abstention.py')
interface, material, projection = builder.interface, builder.material, builder.projection
material.reopen = reopen
REQUEST = builder.REQUEST
POLICY = builder.POLICY
PARAMS = REQUEST['task']['params']
EVIDENCE_BYTES = (R3 / 'worker-proposal-evidence.json').read_bytes()
assert sha(EVIDENCE_BYTES) == '282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87'
payload = json.loads(EVIDENCE_BYTES)
EVIDENCE = payload.get('evidence', payload)
DECISION = json.loads((GRAMMAR / 'transition/baseline/decision001.json').read_bytes())
OBSERVATIONS = {}
DEPENDENCIES = {name: {'path': str(Path(value.__file__).resolve()),
    'sha256': sha(Path(value.__file__).read_bytes())}
    for name, value in sorted(sys.modules.items())
    if name.startswith(('research_', 'deterministic_')) and getattr(value, '__file__', None)}

def scope():
    policy_id = POLICY['policy_id']
    directory = '11_packages/research_supply/' + policy_id + '/requests/001'
    return {'schema_version': migration.PROMPT_CAPABILITY_SCHEMA,
        'policy': {'path': '11_packages/research_supply/' + policy_id + '/policy.json',
            'sha256': '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863'},
        'expression_capability': copy.deepcopy(migration.EXPRESSION_CAPABILITY),
        'renderer_projection': {'template': POLICY['template'],
            'renderer': copy.deepcopy(builder.TEMPLATE['materializer']['dsl_source']),
            'baseline_interface': 'research_proposal_interface_v2',
            'baseline_material': 'research_material_contract_v2', 'renderer_math_changed': False},
        'original_source_pins': {'deterministic_hypothesis_dsl.py': builder.RENDERER_SHA},
        'replacement_source_pins': {'deterministic_hypothesis_dsl.py': builder.RENDERER_SHA},
        'reopen_basis': {
            'prior_request': {'path': directory + '/request.json', 'sha256': builder.REQUEST_SHA},
            'prior_decision': {'path': directory + '/decision.json', 'sha256': '3619a904a97e330acebf6de16fe862899f7f7573e36373a5857e66146ac5f1d4'},
            'prior_evidence': {'path': str(Path(DECISION['source_reference']['path']).relative_to('/opt/quant-fabric')), 'sha256': sha(EVIDENCE_BYTES)},
            'addressed_limitation_sha256': sha(EVIDENCE['model_response']['data_limitations'][0].encode()),
            'negative_interpretation_reference': {'path': directory + '/negative-unit-fixture.json', 'sha256': '4' * 64}}}

def verified_negative(ev=EVIDENCE, params=PARAMS):
    return abstention.verified_format_rejected_semantic_abstention_v2(ev, params, scope())

class IndependentTests(unittest.TestCase):
    def test_original_failure_and_new_negative_are_distinct(self):
        self.assertFalse(abstention.verified_null_execution_abstention(EVIDENCE, PARAMS))
        with self.assertRaisesRegex(ValueError, 'unverified_malformed_proposal'):
            abstention._classify(EVIDENCE, PARAMS)
        proof = verified_negative()
        self.assertIsInstance(proof, dict)
        self.assertEqual(proof['status'], 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION')
        self.assertFalse(proof['original_format_valid'])
        self.assertEqual(proof['original_status'], 'EXECUTION_FAILURE')
        self.assertFalse(proof['positive_admission'])
        self.assertFalse(proof['retry_authorized'])
        self.assertEqual(len(EVIDENCE['model_response']), 13)
        self.assertEqual(EVIDENCE['model_response']['type'], 'json_object')
        OBSERVATIONS['actual_negative_helper'] = proof

    def test_negative_input_usage_and_completion_mutations_rejected(self):
        mutations = [
            ('success_flag', lambda v: v.__setitem__('helper_execution_valid', True)),
            ('timeout', lambda v: v['probe'].__setitem__('timeout', True)),
            ('extra_model_key', lambda v: v['model_response'].__setitem__('unrequested', True)),
            ('wrong_type_marker', lambda v: v['model_response'].__setitem__('type', 'different')),
            ('missing_type_marker', lambda v: v['model_response'].pop('type')),
            ('positive_proposal', lambda v: v['model_response'].__setitem__('abstain', False)),
            ('nonce', lambda v: v['model_response'].__setitem__('challenge_nonce', 'wrong')),
            ('usage', lambda v: v['usage'].__setitem__('total_tokens', v['usage']['total_tokens'] + 1)),
            ('wire_retry', lambda v: v['research_artifact']['run']['profile_proof'].__setitem__('wire_requests', 2)),
            ('input_hash', lambda v: v.__setitem__('input_request_sha256', '0' * 64)),
        ]
        for label, mutate in mutations:
            with self.subTest(label=label):
                ev = copy.deepcopy(EVIDENCE)
                mutate(ev)
                self.assertIs(verified_negative(ev), False)
        OBSERVATIONS['negative_mutations_rejected'] = [label for label, _ in mutations]

    def test_new_prompt_params_cannot_reinterpret_old_response(self):
        changed = copy.deepcopy(PARAMS)
        changed['research_request'] += 'Prospective v3 prompt only.'
        self.assertIs(verified_negative(EVIDENCE, changed), False)
        self.assertIsInstance(verified_negative(), dict)

    def test_signed_basis_shape_is_incompatible_with_reopen_comparator(self):
        candidate_scope = scope()
        basis = candidate_scope['reopen_basis']
        negative = {'schema_version': 'research_original_format_negative_interpretation_v2',
            'status': 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
            'authority_scope': 'GOVERNANCE_ONLY', 'prior_request': basis['prior_request'],
            'prior_decision': basis['prior_decision']}
        mapping = {POLICY['template']['path']: builder.TEMPLATE,
            basis['prior_request']['path']: REQUEST,
            basis['prior_decision']['path']: DECISION,
            basis['negative_interpretation_reference']['path']: negative}
        import research_supply_versions as versions
        with patch.object(migration, 'reference', side_effect=lambda root, ref: mapping[ref['path']]), patch.object(versions, 'raw_file', return_value=EVIDENCE_BYTES):
            migration.verify_prompt_projection(Path('/opt/quant-fabric'), POLICY, candidate_scope)
        tree = ast.parse((TRANSITION / 'research_development_material_reopen.py').read_bytes())
        block = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and
            isinstance(n.test, ast.Name) and n.test.id == 'prompt_projection' and
            any(isinstance(x, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'expected_basis' for t in x.targets) for x in n.body))
        start = next(i for i, n in enumerate(block.body) if isinstance(n, ast.Assign))
        # Execute the exact candidate assignment, optional negative binding, and
        # comparator. Earlier custody/authority gates are not mocked as accepted.
        code = ast.Module(body=block.body[start:start+3], type_ignores=[])
        namespace = {'prior_ref': basis['prior_request'], 'decision_ref': basis['prior_decision'],
            'relevant': basis['addressed_limitation_sha256'], 'negative': negative,
            'descriptor': {'prior_governance_negative_interpretation': basis['negative_interpretation_reference']},
            'accepted': candidate_scope, 'require': reopen.require}
        with self.assertRaisesRegex(ValueError, 'prompt_projection_signed_relevance'):
            exec(compile(code, '<exact-reopen-comparison>', 'exec'), namespace)
        OBSERVATIONS['basis_difference'] = sorted(set(basis) - set(namespace['expected_basis']))
        self.assertEqual(OBSERVATIONS['basis_difference'], ['prior_evidence'])

    def test_initial_context_accepts_unbound_marker_current_gap(self):
        context = copy.deepcopy(REQUEST['context'])
        marker = json.loads((GRAMMAR / 'prospective-context-projection.json').read_bytes())
        context['request_grammar_projection'] = marker
        proof = {'context': REQUEST['context']['material_initial'],
            'projection': REQUEST['context']['material_projection']}
        with patch.object(reopen, 'initial_material', return_value=proof):
            self.assertEqual(reopen.verify_initial_context(HERE, POLICY, context), proof)
        with patch.object(material, 'verified_material', return_value=builder.material_summary()), patch.object(interface, 'validator_inputs', return_value=builder.INPUTS), patch.object(migration, 'renderer_reference', return_value=marker['renderer']), patch.object(interface, 'read_reference', return_value=Path(builder.dsl.__file__).read_bytes()):
            task = material.build_request(HERE, POLICY, 2, context, builder.TEMPLATE['model_observations'])
        self.assertIn('Request grammar projection', task['params']['research_request'])
        OBSERVATIONS['unbound_marker_counterexample'] = 'Initial context helper ignores matching unbound marker; builder consumes it. Upstream custody mocked, not a full admission bypass.'

    def test_reconstruct_ignores_marker_current_gap(self):
        proof = {'context': {'schema_version': reopen.CONTEXT, 'descriptor_reference': {'path': 'unit', 'sha256': '1' * 64}},
            'projection': REQUEST['context']['material_projection'], 'descriptor': {'target_sequence': 2},
            'feedback_correction': None, 'observed_execution_context': None,
            'expression_capability': None, 'expression_previous_abstention': None}
        context = {'material_reopen': proof['context'], 'material_projection': proof['projection'],
            'request_grammar_projection': {'arbitrary': 'unbound'}}
        with patch.object(reopen, 'resolve', return_value=proof):
            self.assertEqual(reopen.reconstruct(HERE, POLICY, {'context': context, 'sequence': 2}), proof)
        OBSERVATIONS['reconstruction_gap'] = 'Marker addition or mutation not compared to resolved proof; resolve mocked, only comparator tested.'

    def test_supply_dependency_and_marker_emission_not_implemented(self):
        self.assertFalse(hasattr(supply, 'verify_governance_format_negative'))
        raw = (TRANSITION / 'research_development_supply.py').read_bytes()
        self.assertEqual(sha(raw), sha((GRAMMAR / 'transition/baseline/research_development_supply.py').read_bytes()))
        self.assertNotIn('request_grammar_projection', raw.decode())
        OBSERVATIONS['supply_dependency'] = {'negative_verifier_present': False, 'marker_emitted': False}

    def test_existing_expression_context_is_not_new_prompt_marker(self):
        expression = migration.expression_context(scope())
        context = copy.deepcopy(REQUEST['context'])
        context['expression_capability'] = expression
        with patch.object(interface, 'verify_interface'), patch.object(interface, 'validator_inputs', return_value=builder.INPUTS), patch.object(projection, 'build_initial_material_request', return_value={}) as build, patch.object(projection, 'request_transport_proof'):
            interface.build_request(HERE, POLICY, 2, context, [])
        grammar = build.call_args.args[-1]
        self.assertNotIn('deterministic_hypothesis_dsl_v3', grammar)
        self.assertNotIn('No extra keys; in particular do not emit a type field.', grammar)
        OBSERVATIONS['interface_emission_without_marker'] = 'New expression_context alone advertises v2 on the interface route.'

    def test_limitation_causality_and_residuals_not_rewritten(self):
        limitations = EVIDENCE['model_response']['data_limitations']
        self.assertIn('cross-feature divide/ratio/subtract', limitations[0])
        self.assertTrue(any('NOT_PROVEN' in x for x in limitations[1:]))
        self.assertEqual(verified_negative()['reopen_if'], limitations)
        OBSERVATIONS['causality'] = {'addressable_by_grammar': limitations[0],
            'remaining_model_limitations': limitations[1:],
            'not_proven': 'No counterfactual model completion or success is inferred.'}

    def test_original_failure_planner_does_not_reach_reopen_gate(self):
        import research_development_supply_contract as contract
        rounds = [{'sequence': 1, 'request': REQUEST, 'decision': DECISION}]
        choose = contract.decision(POLICY, rounds, 'PROGRAM_COMPLETE',
            contract.timestamp(POLICY['not_before']))
        self.assertEqual(choose['status'], 'WAIT_SAME_CONTRACT_REPAIR')
        with patch.object(reopen, 'resolve', side_effect=AssertionError('not reachable')):
            self.assertIsNone(reopen.eligible(HERE, POLICY, {'development_supply': {
                'material_reopen': {'path': 'unit', 'sha256': '1' * 64}}}, rounds,
                choose, contract.timestamp(POLICY['not_before'])))
        OBSERVATIONS['planner_gate'] = 'Unchanged contract decision selects WAIT_SAME_CONTRACT_REPAIR; eligible only accepts WAIT_MATERIAL_INPUT_OR_GOVERNANCE.'

    def test_archival_canonical_task_adapter_rejects_rehashed_context(self):
        history = {'tasks': [copy.deepcopy(REQUEST['task'])]}
        supply.authenticate_archival_request(POLICY, REQUEST, history)
        changed = copy.deepcopy(REQUEST)
        changed['context']['request_grammar_projection'] = json.loads(
            (GRAMMAR / 'prospective-context-projection.json').read_bytes())
        changed['context_sha256'] = supply.digest(changed['context'])
        changed['task']['params']['challenge_nonce'] = supply.digest({
            'policy': supply.digest(POLICY), 'sequence': 1, 'context': changed['context']})[:32]
        with self.assertRaisesRegex(ValueError, 'supply_archival_executed_params'):
            supply.authenticate_archival_request(POLICY, changed, history)
        OBSERVATIONS['historical_replay'] = 'Frozen exact-task adapter passes; changed context plus recomputed nonce cannot match historical executed task. No real canonical database queried.'

review_log = io.StringIO()
review_result = unittest.TextTestRunner(stream=review_log, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(IndependentTests))
END = {str(p): sha(p.read_bytes()) for p in SOURCE_PATHS}
out = {'schema_version': 'independent_grammar_candidate_review_v1',
    'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'reviewer_role': 'INDEPENDENT_CODE_REVIEW_NOT_HERMES_SIGNER',
    'interpreter': sys.executable, 'python_version': sys.version,
    'inputs_before': START, 'inputs_after': END, 'inputs_unchanged': START == END,
    'loaded_dependency_pins': DEPENDENCIES,
    'builder_tests': {'run': builder_result.testsRun, 'failures': len(builder_result.failures),
        'errors': len(builder_result.errors), 'raw': builder_log.getvalue()},
    'independent_tests': {'run': review_result.testsRun, 'failures': len(review_result.failures),
        'errors': len(review_result.errors), 'raw': review_log.getvalue()},
    'observations': OBSERVATIONS, 'production_actions': False, 'hub_actions': False,
    'paid_calls': 0, 'signed': False, 'qualified': False,
    'limitations': ['No complete migration/signed Registry/reopen admission was run.',
        'Negative classifier is pure evidence interpretation, not producer authentication.',
        'Builder custody mocks and isolated comparison blocks are explicitly recorded.',
        'TemporaryDirectory and generated scratch inputs existed only under independent-review.']}
print(json.dumps(out, indent=2, sort_keys=True))
sys.exit(not (builder_result.wasSuccessful() and review_result.wasSuccessful() and START == END))
