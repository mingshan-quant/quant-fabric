"""Actual frozen child05 input/output; no Worker, model or economic execution."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
W = HERE.parent
sys.path[:0] = [str(HERE), str(W / 'format-rejection'), str(W / 'dedup-delta'), str(W / 'preimage')]
import research_development_supply as S
import research_development_supply_contract as C
import research_proposal_abstention as A
spec = importlib.util.spec_from_file_location('accepted_supply_baseline', W / 'dedup-delta/research_development_supply.py')
BASE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BASE)

FIXTURE = json.loads((HERE / 'actual-fixture.json').read_text())
EV = json.loads(FIXTURE['evidence']['text'])
REQUEST = json.loads(FIXTURE['request']['text'])
EXPECTED = REQUEST['task']['params']
WORKER = W.parent / 'resume-governance-r9/native-export-recovery/package132/stage-v132/deepseek_harness_canary.py'
tree = ast.parse(WORKER.read_text())
function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'real_research_response_errors')
namespace = {'json': json}
exec(compile(ast.Module(body=[function], type_ignores=[]), str(WORKER), 'exec'), namespace)
schema_errors = namespace['real_research_response_errors']


def reseal(ev):
    ev['research_artifact']['parsed_response'] = copy.deepcopy(ev['model_response'])
    ev['model_output_sha256'] = A._sha(A._json(ev['model_response'], sort_keys=True))
    ev['output_envelope_sha256'] = A._sha(A._json(ev['research_artifact'], sort_keys=True))


class AbstentionTests(unittest.TestCase):
    def test_actual_hash_bound_custody_and_proof(self):
        self.assertEqual(hashlib.sha256(FIXTURE['evidence']['text'].encode()).hexdigest(), FIXTURE['evidence']['sha256'])
        self.assertEqual(hashlib.sha256(FIXTURE['request']['text'].encode()).hexdigest(), FIXTURE['request']['sha256'])
        proof = A.verified_null_execution_abstention(EV, EXPECTED)
        self.assertEqual(proof['status'], 'HONEST_ABSTAIN')
        self.assertEqual(proof['reopen_if'], EV['model_response']['data_limitations'])
        self.assertEqual(proof['completion_verification']['usage']['completion_tokens'], 1491)
        for flag in ('positive_admission', 'economic_evidence', 'retry_authorized', 'refund_authorized'):
            self.assertIs(proof[flag], False)

    def test_worker_null_failure_vs_omitted_optional_field(self):
        model = copy.deepcopy(EV['model_response'])
        self.assertEqual(schema_errors(model), ['execution_contract_not_object'])
        del model['freqtrade_followup']['execution_contract']
        self.assertEqual(schema_errors(model), [])
        self.assertEqual(C.normalize_proposal(model, prior_keys=set(), validate_dsl=lambda _: self.fail('DSL called')),
                         {'abstain': True, 'reopen_if': model['data_limitations']})

    def test_positive_verifier_unchanged_and_original_failed_flag_passed(self):
        with self.assertRaisesRegex(ValueError, 'proposal_enforced_profile_proof'):
            S.verify_profile_proof(EV, EXPECTED)
        original = S.verify_completion_proof
        def observe(ev, profile, proof):
            self.assertIs(ev, EV)
            self.assertIs(ev['helper_execution_valid'], False)
            self.assertIs(ev['status_ok'], False)
            return original(ev, profile, proof)
        with patch.object(S, 'verify_completion_proof', side_effect=observe) as call:
            self.assertTrue(A.verified_null_execution_abstention(EV, EXPECTED))
            self.assertEqual(call.call_count, 1)

    def test_actual_canonical_auth_claim_and_runtime_caller_boundary(self):
        history = {k: [] for k in ('tasks', 'evidence_index')}
        for row in FIXTURE['canonical']:
            name = Path(row['ledger']).stem
            if name in history:
                history[name].append(dict(copy.deepcopy(row['record']), _v8_commit_seq=row['commit_seq']))
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp)
            inbox = root / '03_evidence/inbox'
            inbox.mkdir(parents=True)
            (inbox / Path(FIXTURE['evidence']['path']).name).write_text(FIXTURE['evidence']['text'])
            # The existing authenticated receiver must still fail, not become positive.
            self.assertEqual(BASE.received_proposal(root, REQUEST, history)['status'], 'EXECUTION_FAILURE')
            got = S.received_proposal(root, REQUEST, history)
            self.assertEqual(got['status'], 'HONEST_ABSTAIN')
            self.assertEqual(got['reference']['commit_seq'], 4560)
            for row in history['evidence_index']:
                if row.get('evidence_type') == 'deepseek_harness_real_research':
                    runtime = row['producer_attestation']['runtime_identity']
                    pinned = EXPECTED['require_research_worker_identity']
                    self.assertEqual(runtime['worker_version'], pinned['version'])
                    for k in ('source_hash', 'package_hash', 'manifest_identity_hash'):
                        self.assertEqual(runtime[k], pinned[k])
                    row['producer_attestation']['authenticated_scope'] = 'unbound'
            with self.assertRaisesRegex(ValueError, 'proposal_authenticated_claim_binding'):
                S.received_proposal(root, REQUEST, history)

    def test_other_errors_and_non_null_contract_not_converted(self):
        for value in ({}, [], '', 0, False):
            ev = copy.deepcopy(EV)
            ev['model_response']['freqtrade_followup']['execution_contract'] = value
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False)
        for errors in ([], ['execution_contract_not_object', 'hypothesis_not_string'], ['other_failure']):
            ev = copy.deepcopy(EV)
            ev['response_schema_errors'] = ev['research_artifact']['response_schema_errors'] = errors
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False)

    def test_non_abstention_or_empty_reopen_rejected(self):
        for key, value in [('abstain', False), ('abstain', 1), ('abstain', 'true'),
                           ('data_limitations', []), ('data_limitations', ['']), ('data_limitations', [None]),
                           ('non_fixture_guard', False), ('evidence_used', [3]), ('hypothesis', {})]:
            ev = copy.deepcopy(EV)
            ev['model_response'][key] = value
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False, (key, value))

    def test_missing_required_top_level_facts_fail_closed(self):
        for key in ('input_binding_valid', 'research_profile_guard_valid', 'helper_execution_valid',
                    'model_response', 'research_artifact', 'probe', 'response_schema_errors',
                    'usage', 'model_output_sha256', 'output_envelope_sha256'):
            ev = copy.deepcopy(EV)
            del ev[key]
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False, key)

    def test_completed_guard_failures_not_promoted(self):
        mutations = [('completed', False), ('failure', 'AUTH_ERROR'), ('finish_kind', 'length'),
                     ('turn_end_kind', 'error'), ('structured_output_valid', False),
                     ('request_attempts', 2), ('wire_requests', 2), ('tool_schemas', 1),
                     ('response_sha256', '0' * 64), ('output_tokens', 0)]
        for key, value in mutations:
            ev = copy.deepcopy(EV)
            ev['research_artifact']['run']['profile_proof'][key] = value
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False, key)

    def test_timeout_transport_and_bindings_fail_closed(self):
        for target, key, value in [('run', 'returncode', 1), ('run', 'timeout', True),
                ('run', 'structured_decode_error', 'decode_error'), ('run', 'model_input_binding_valid', False),
                ('probe', 'timeout', True), ('probe', 'returncode', 1), ('probe', 'stderr', 'auth failure')]:
            ev = copy.deepcopy(EV)
            obj = ev['research_artifact']['run'] if target == 'run' else ev['probe']
            obj[key] = value
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False, (target, key))
        for key, value in [('challenge_nonce', 'different'), ('research_request', 'different'), ('dedup_key', 'other')]:
            expected = copy.deepcopy(EXPECTED)
            expected[key] = value
            self.assertIs(A.verified_null_execution_abstention(EV, expected), False, key)

    def test_usage_route_and_pins_fail_closed(self):
        for version in ('1.1.23.133', '1.1.23.131', None):
            expected = copy.deepcopy(EXPECTED)
            expected['require_research_worker_identity']['version'] = version
            self.assertIs(A.verified_null_execution_abstention(EV, expected), False, version)
        for location, key, value in [('proof', 'selected_provider', 'other'), ('proof', 'selected_model', 'other'),
                ('pre', 'guard_sha256', '0' * 64), ('pre', 'pins_sha256', '0' * 64),
                ('usage', 'usage_records', 2), ('usage', 'usage_decode_errors', ['bad']),
                ('usage', 'usage_attribution_errors', ['foreign']), ('usage', 'total_tokens', 0)]:
            ev = copy.deepcopy(EV)
            run = ev['research_artifact']['run']
            obj = run['profile_proof'] if location == 'proof' else run['profile_preflight'] if location == 'pre' else ev['usage']
            obj[key] = value
            if location == 'usage': ev['research_artifact']['usage'] = copy.deepcopy(obj)
            reseal(ev)
            self.assertIs(A.verified_null_execution_abstention(ev, EXPECTED), False, (location, key))

    def test_pure_replay_no_old_failed_record_or_charge_mutation(self):
        before = copy.deepcopy((EV, EXPECTED, FIXTURE))
        first = A.verified_null_execution_abstention(EV, EXPECTED)
        self.assertEqual(first, A.verified_null_execution_abstention(EV, EXPECTED))
        self.assertEqual((EV, EXPECTED, FIXTURE), before)
        self.assertEqual([r['record']['status'] for r in FIXTURE['canonical'] if Path(r['ledger']).name == 'results.jsonl'], ['failed'])

    def test_honest_abstention_waits_not_second_request(self):
        policy = {'schema_version': C.SCHEMA, 'policy_id': 'isolated-child05', 'enabled': True,
            'not_before': '2026-09-20T00:00:00Z', 'expires_at': '2026-09-22T00:00:00Z',
            'sample_class': C.SAMPLE, 'research_only': True, 'no_real_funds': True,
            'no_automatic_promotion': True, 'no_automatic_economic_retry': True,
            'mission_source': 'fixture', 'template': 'fixture', 'review_consumer': 'fixture-governance',
            'budget': {'max_proposals': 2, 'max_economic_executions': 1, 'max_model_seconds': 300,
                       'max_task_seconds': 1800, 'max_concurrent_executions': 1}}
        proof = A.verified_null_execution_abstention(EV, EXPECTED)
        rounds = [{'sequence': 1, 'decision': {'status': proof['status'], 'reopen_if': proof['reopen_if']}}]
        choice = C.decision(policy, rounds, 'BUDGET_COMPLETE', C.timestamp('2026-09-21T00:00:00Z'))
        self.assertEqual(choice['status'], 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')
        self.assertEqual(choice['reopen_if'], proof['reopen_if'])
        self.assertEqual(rounds[0]['decision']['status'], 'HONEST_ABSTAIN')


if __name__ == '__main__':
    unittest.main(verbosity=2)
