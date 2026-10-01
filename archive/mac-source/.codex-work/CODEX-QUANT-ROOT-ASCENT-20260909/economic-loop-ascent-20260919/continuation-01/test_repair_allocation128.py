import copy
import importlib.util
import json
import unittest
from pathlib import Path
from repair_allocation128 import (HELPER_SHA256, MANIFEST_SHA256, TASK_ID, WORKER,
                                 preflight_index, reviewed_profile, sha, successor, verified_repair_proof)

B = Path(__file__).resolve().parent


class RepairAllocation128(unittest.TestCase):
    def setUp(self):
        self.old = json.loads((B/'supply-inputs/policy.json').read_bytes())
        stage = B/'worker-publication/targets/v128/stage-v128'
        manifests = [p for p in stage.rglob('*.json') if sha(p.read_bytes()) == MANIFEST_SHA256]
        self.assertEqual(len(manifests), 1)
        self.manifest = manifests[0].read_bytes()
        self.ev = {'task_id': TASK_ID, 'node_id': 'local-01', 'status_ok': True,
                   'attestation_scope': 'research_profile_v1', 'attestation': {
                       'status_ok': True, 'model_calls': 0, 'no_model_call': True,
                       'temporary_files_cleaned': True, 'persistent_config_changed': False,
                       'helper_sha256': HELPER_SHA256,
                       'profile_identity': reviewed_profile(self.old)}}
        task = {'task_id': TASK_ID, 'task_type': 'deepseek_harness_attestation',
                'target_node': 'local-01', 'claim_id': 'fixture-claim', '_v8_commit_seq': 4000,
                'status': 'claimed', 'params': {'attestation_scope': 'research_profile_v1',
                 'expected_worker_version': WORKER['version'], 'no_model_call': True}}
        self.index = {'task_id': TASK_ID, 'node_id': 'local-01', '_v8_commit_seq': 4001,
                      'stored_as': 'fixture128.json', 'evidence_type': 'deepseek_harness_attestation',
                      'producer_attestation': {
                          'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
                          'authenticated_scope': 'node_bound', 'conflicts': [], 'node_id': 'local-01',
                          'lineage': {'task_id': TASK_ID, 'claim_id': 'fixture-claim'},
                          'runtime_identity': dict(WORKER, worker_version=WORKER['version'])}}
        self.history = {'tasks': [task, dict(task, status='completed', _v8_commit_seq=4002)],
                        'evidence_index': [self.index]}
        self.rounds = [{'sequence': 1, 'decision': {'status': 'EXECUTION_FAILURE'},
                        'request': {'task': {'task_id': 'original-failed-request'}},
                        'request_reference': {'sha256': 'e'*64}}]

    def proof(self):
        raw = json.dumps(self.ev, sort_keys=True).encode()
        self.index['content_sha256'] = sha(raw)
        return verified_repair_proof(self.old, self.history, raw, self.manifest)

    def test_success_no_refund_no_reset_no_scope_change(self):
        before = copy.deepcopy(self.old)
        new = successor(self.old, self.rounds, WORKER, self.proof())
        self.assertEqual(self.old, before)
        self.assertEqual((new['budget']['max_proposals'], new['budget']['max_economic_executions'],
                          new['resource_bound']['maximum_reserved_worker_seconds']), (5, 4, 8700))
        for k in ('expires_at', 'not_before', 'template', 'risk_limits',
                  'mission_source', 'sop_source', 'canonical_floor'):
            self.assertEqual(new[k], self.old[k])
        self.assertEqual(new['same_contract_repair']['prior_decision'], self.rounds[0]['decision'])
        self.assertEqual(new['research_profile']['policy'], self.old['research_profile']['policy'])
        self.assertEqual(new['research_profile']['contract'], self.old['research_profile']['contract'])
        self.assertEqual(new['research_profile'], reviewed_profile(self.old))

    def test_replay_same_bytes(self):
        a = successor(self.old, self.rounds, WORKER, self.proof())
        b = successor(self.old, self.rounds, WORKER, self.proof())
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_budget_drift(self):
        proof = self.proof()
        for key, value in [('max_proposals', 7), ('max_economic_executions', 5), ('max_model_seconds', 301)]:
            old = copy.deepcopy(self.old); old['budget'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                successor(old, self.rounds, WORKER, proof)

    def test_wrong_round_or_already_repaired(self):
        for rounds in ([], self.rounds*2, [dict(self.rounds[0], decision={'status': 'PROGRAM_PUBLISHED'})]):
            with self.assertRaises(ValueError): successor(self.old, rounds, WORKER, self.proof())
        old = copy.deepcopy(self.old); old['policy_id'] += '-repair1'
        with self.assertRaises(ValueError): successor(old, self.rounds, WORKER, self.proof())

    def test_wrong_successor_identity(self):
        with self.assertRaises(ValueError):
            successor(self.old, self.rounds, dict(WORKER, version='1.1.23.125'), self.proof())

    def test_successor_rejects_weakened_proof(self):
        for key, val in [('status_ok', False), ('no_model_call', False), ('model_calls', 1),
                         ('model_calls', False), ('persistent_config_changed', True),
                         ('helper_sha256', 'a'*64), ('scope', 'paired_v1123_63'),
                         ('producer_attestation_status', 'DECLARED')]:
            p = self.proof(); p[key] = val
            with self.subTest(key=key), self.assertRaises(ValueError): successor(self.old, self.rounds, WORKER, p)

    def test_failed_task(self):
        self.history['tasks'][-1]['status'] = 'failed'
        with self.assertRaisesRegex(ValueError, 'not_completed'): self.proof()

    def test_request_scope(self):
        self.history['tasks'][-1]['params']['attestation_scope'] = 'paired_v1123_63'
        with self.assertRaisesRegex(ValueError, 'request_scope'): self.proof()

    def test_unverified_authentication(self):
        for key, value in [('attestation_status', 'DECLARED'), ('authenticated_scope', None),
                           ('runtime_identity_match', False), ('conflicts', ['conflict'])]:
            original = copy.deepcopy(self.index['producer_attestation'])
            self.index['producer_attestation'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.proof()
            self.index['producer_attestation'] = original

    def test_wrong_claim(self):
        self.index['producer_attestation']['lineage']['claim_id'] = 'stale-claim'
        with self.assertRaisesRegex(ValueError, 'claim_binding'): self.proof()

    def test_wrong_runtime_hash(self):
        self.index['producer_attestation']['runtime_identity']['source_hash'] = 'a'*64
        with self.assertRaisesRegex(ValueError, 'runtime_binding'): self.proof()

    def test_proof_failure_model_config_cleanup_helper(self):
        for key, value in [('status_ok', False), ('model_calls', 1), ('model_calls', False),
                           ('no_model_call', False), ('persistent_config_changed', True),
                           ('temporary_files_cleaned', False), ('helper_sha256', 'a'*64)]:
            original = copy.deepcopy(self.ev['attestation'])
            self.ev['attestation'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.proof()
            self.ev['attestation'] = original

    def test_profile_drift(self):
        self.ev['attestation']['profile_identity']['policy']['tools'] = ['shell']
        with self.assertRaisesRegex(ValueError, 'profile_identity'): self.proof()

    def test_old_profile_and_unreviewed_pin_rejected(self):
        for value in (copy.deepcopy(self.old['research_profile']),
                      dict(reviewed_profile(self.old), pins_sha256='a'*64)):
            self.ev['attestation']['profile_identity'] = value
            with self.assertRaisesRegex(ValueError, 'profile_identity'): self.proof()

    def test_successor_profile_cannot_weaken_policy(self):
        proof = self.proof()
        proof['reviewed_profile']['policy']['tools'] = ['shell']
        with self.assertRaisesRegex(ValueError, 'profile_drift'):
            successor(self.old, self.rounds, WORKER, proof)

    def test_mutated_evidence_or_manifest(self):
        self.proof()
        with self.assertRaisesRegex(ValueError, 'evidence_hash'):
            verified_repair_proof(self.old, self.history, b'{}', self.manifest)
        with self.assertRaisesRegex(ValueError, 'manifest_bytes'):
            verified_repair_proof(self.old, self.history, b'{}', self.manifest+b' ')

    def test_duplicate_evidence_conflict(self):
        self.proof()
        self.history['evidence_index'].append(dict(self.index))
        self.proof()
        self.history['evidence_index'][-1]['content_sha256'] = 'a'*64
        with self.assertRaisesRegex(ValueError, 'evidence_conflict'): preflight_index(self.history)

    def test_evidence_path_escape(self):
        self.index['stored_as'] = '../wrong.json'
        with self.assertRaisesRegex(ValueError, 'evidence_path'): self.proof()

    def test_import_has_no_io_and_validation_precedes_first_write(self):
        spec = importlib.util.spec_from_file_location('activation128', B/'activate_repaired_supply128.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        code = module.REMOTE_CODE
        self.assertLess(code.index('repair_proof=verified_repair_proof'), code.index('io.frozen('))
        self.assertLess(code.index('validate_policy(new'), code.index('io.replace_checked('))
        self.assertIn("registry['development_supply']=", code)
        self.assertNotIn('v1123_63', code)
        compile(code, '<remote128-not-executed>', 'exec')

    def test_actual_failed126_record_cannot_authorize_repair(self):
        rows = json.loads((B/'preflight126-raw-inspection.json').read_bytes())
        self.assertEqual(len(rows), 1)
        self.ev = rows[0]['raw']
        self.assertEqual(self.ev['attestation']['failure_code'], 'QF_REVIEWED_RUNTIME_HASH_MISMATCH')
        self.assertEqual(self.ev['attestation']['model_calls'], 0)
        # Even a completed outer task must not promote a failed inner proof.
        with self.assertRaisesRegex(ValueError, 'failed_or_wrong_scope'):
            self.proof()


if __name__ == '__main__':
    unittest.main(verbosity=2)
