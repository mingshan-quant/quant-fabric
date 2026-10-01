"""Synthetic unit tests only. NOT signing, acceptance, or production adoption."""
import copy
from datetime import datetime, timezone
import unittest

import candidate as C


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.docs = {}
        self.base = '11_packages/research_supply/p'
        self.policy = {'policy_id': 'p', 'expires_at': '2026-10-06T05:55:45Z',
                       'budget': {'max_proposals': 2, 'max_economic_executions': 1},
                       'finite_allocation': {'schema_version': 'research_finite_allocation_v1',
                                             'decision_id': 'd', 'resource_id': 'r'}}
        self.policy_ref = self.put(self.base + '/policy.json', self.policy)
        self.predecessor = {'path': '11_packages/research_programs/old/program.json', 'sha256': '0' * 64, 'enabled': True}
        self.requests = []
        for n, status in [(1, 'HONEST_ABSTAIN'), (2, 'PROPOSAL_REJECTED')]:
            directory = self.base + '/requests/' + str(n).zfill(3)
            request = {'sequence': n, 'policy_sha256': C.digest(self.policy),
                       'task': {'task_id': 'idea-' + str(n)}, 'predecessor_program': self.predecessor}
            self.requests.append(self.put(directory + '/request.json', request))
            self.put(directory + '/decision.json', {'status': status})
        self.source = self.put('03_evidence/inbox/result.json', {'synthetic': True})
        self.original = self.reference(self.base + '/requests/002/decision.json')
        self.spec = {'schema_version': 'proposal_layout_resume_v1', 'policy': self.policy_ref,
                     'expires_at': self.policy['expires_at'], 'request': self.requests[1],
                     'original_decision': self.original, 'source': self.source}
        self.layout_ref = self.put('04_reports/layout-plan.json', self.spec)
        self.proxy = self.base + '/requests/002/corrections/layout-v1/' + self.layout_ref['sha256']
        self.trace = {'qualification_reference': self.layout_ref, 'original_decision': self.original,
                      'original_request': self.requests[1], 'source': self.source,
                      'economic_evidence': False, 'same_proposal_sequence': 2, 'task_id': 'idea-2'}
        self.docs[self.proxy + '/request.json'] = self.docs[self.requests[1]['path']]
        self.derivation = self.put(self.proxy + '/derivation.json', self.trace)
        self.program = self.put('11_packages/research_programs/run-02/active-program.json',
                                {'supply_request_task_id': 'idea-2', 'enabled': True,
                                 'registered': True, 'package_manifest_sha256': 'a' * 64})
        pointer = dict(self.policy_ref, enabled=True, proposal_layout_resume=self.layout_ref)
        before = {'schema_version': 'governed_research_program_registry_v1',
                  'development_supply': pointer, 'programs': [self.predecessor]}
        before_ref = self.put(self.proxy + '/program-registry.preimage.json', before)
        after = copy.deepcopy(before)
        after['programs'][0].update(enabled=False, historical_economic_result_preserved=True,
                                   completed_followed_by=self.program)
        after['programs'].append(dict(self.program, enabled=True))
        self.registry_ref = self.put(C.REGISTRY, after)
        self.put(self.proxy + '/program-registry.successor.json', after)
        self.receipt = {'schema_version': 'development_supply_publication_v1', 'program': self.program,
                        'request_task_id': 'idea-2', 'policy_sha256': C.digest(self.policy),
                        'registry_before_sha256': before_ref['sha256'],
                        'registry_after_sha256': self.registry_ref['sha256'],
                        'task_owner': 'observer_candidate_bridge', 'economic_acceptance': False,
                        'task_write': False}
        self.put(self.proxy + '/publication-intent.json', self.receipt)
        self.receipt = dict(self.receipt, status='PUBLISHED')
        self.put(self.proxy + '/publication.json', self.receipt)
        self.put(self.proxy + '/prepublication-validation.json',
                 {'program': self.program, 'validated_before_cas': True,
                  'package_manifest_sha256': 'a' * 64,
                  'registry_after_sha256': self.registry_ref['sha256'],
                  'admission_preview': {'semantic_admission': 'PASS'}})
        self.decision = {'status': 'PROGRAM_PUBLISHED', 'program': self.receipt,
                         'source_reference': {'layout_derivation': self.derivation,
                                              'sha256': self.source['sha256'], 'task_id': 'idea-2'}}
        self.put(self.proxy + '/decision.json', self.decision)
        self.put('14_ledgers/research_program_state.json', {'programs': []})
        self.put('14_ledgers/research_development_supply_state.json',
                 {'policy_id': 'p', 'status': 'WAIT_BOUNDED_ALLOCATION_REVIEW'})
        self.at = datetime(2026, 10, 1, tzinfo=timezone.utc)

    def put(self, path, value):
        self.docs[path] = C.encoded(value)
        return self.reference(path)

    def reference(self, path):
        return {'path': path, 'sha256': C.sha(self.docs[path])}

    def run_resolver(self, **options):
        kwargs = {'verify_layout': lambda *args: copy.deepcopy(self.trace),
                  'terminal_status': lambda _: 'BUDGET_COMPLETE'}
        kwargs.update(options)
        return C.resolve(self.policy_ref, self.docs, self.requests, self.registry_ref, self.at, **kwargs)

    def test_effective_publication_and_identity(self):
        snapshot = copy.deepcopy(self.docs)
        result = self.run_resolver()
        self.assertEqual(result['published_programs'], [self.program])
        self.assertEqual(result['lineage'][1]['original_decision'], self.original)
        self.assertEqual(result['event']['decisions'][1], self.reference(self.proxy + '/decision.json'))
        stable = {k: result['event'][k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
        self.assertEqual(result['event']['event_id'], C.sha(C.encoded(stable)))
        self.assertEqual(self.docs, snapshot)

    def test_raw_policy_hash_is_not_semantic_digest(self):
        self.assertNotEqual(self.policy_ref['sha256'], self.receipt['policy_sha256'])
        self.run_resolver()

    def test_no_latest_file(self):
        self.put(self.base + '/requests/002/corrections/layout-v1/' + 'f' * 64 + '/decision.json',
                 {'status': 'PROGRAM_PUBLISHED', 'program': 'poison'})
        self.assertEqual(self.run_resolver()['published_programs'], [self.program])

    def test_unsigned_verifier_absent(self):
        with self.assertRaisesRegex(ValueError, 'signed_accepted_layout_verifier_required'):
            self.run_resolver(verify_layout=None)

    def test_rejected_or_identity_wrong_authority(self):
        for reason in ('unsigned', 'unaccepted', 'identity_wrong', 'scope_conflict'):
            def denied(*_, reason=reason):
                raise ValueError(reason)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.run_resolver(verify_layout=denied)

    def test_wrong_trace(self):
        with self.assertRaisesRegex(ValueError, 'authenticated_trace_identity'):
            self.run_resolver(verify_layout=lambda *_: {})

    def test_duplicate_or_missing_sequence(self):
        self.requests = [self.requests[1], self.requests[1]]
        with self.assertRaisesRegex(ValueError, 'duplicate_or_missing_sequence'):
            self.run_resolver()

    def test_replay_and_frozen_history(self):
        result = self.run_resolver()
        with self.assertRaisesRegex(ValueError, 'replay'):
            self.run_resolver(received_event_ids=[result['event']['event_id']])
        with self.assertRaisesRegex(ValueError, 'frozen_event_preserved'):
            self.run_resolver(frozen_event=result['event'])

    def test_not_terminal(self):
        with self.assertRaisesRegex(ValueError, 'published_program_not_terminal'):
            self.run_resolver(terminal_status=lambda _: 'WAIT_QUALIFICATION')

    def test_missing_publication(self):
        del self.docs[self.proxy + '/publication.json']
        with self.assertRaisesRegex(ValueError, 'missing_or_unbounded'):
            self.run_resolver()

    def test_conflict_source(self):
        self.decision['source_reference']['task_id'] = 'wrong'
        self.put(self.proxy + '/decision.json', self.decision)
        with self.assertRaisesRegex(ValueError, 'effective_source_identity'):
            self.run_resolver()

    def test_competing_original_publication(self):
        self.put(self.base + '/requests/002/publication.json', self.receipt)
        with self.assertRaisesRegex(ValueError, 'competing_publication'):
            self.run_resolver()

    def test_prevalidation_conflict(self):
        path = self.proxy + '/prepublication-validation.json'
        value = C.decode(self.docs[path]); value['validated_before_cas'] = False
        self.put(path, value)
        with self.assertRaisesRegex(ValueError, 'prepublication_proof'):
            self.run_resolver()

    def test_original_hash_change(self):
        self.put(self.original['path'], {'status': 'HONEST_ABSTAIN'})
        with self.assertRaisesRegex(ValueError, 'original_rejection_identity'):
            self.run_resolver()

    def test_duplicate_json_key(self):
        with self.assertRaisesRegex(ValueError, 'duplicate_json_key'):
            C.decode(b'{"status": "A", "status": "B"}')

    def test_program_projection_busy(self):
        self.put('14_ledgers/research_program_state.json', {'programs': [{'status': 'RUNNING'}]})
        with self.assertRaisesRegex(ValueError, 'program_in_flight'):
            self.run_resolver()

    def test_supply_projection_waits_for_main(self):
        self.put('14_ledgers/research_development_supply_state.json', {'policy_id': 'p', 'status': 'RUNNING'})
        with self.assertRaisesRegex(ValueError, 'supply_not_settled'):
            self.run_resolver()

    def make_supplement(self, **overrides):
        resolved = self.run_resolver()
        old = dict(resolved['event'], decisions=[r['original_decision'] for r in resolved['lineage']])
        raw = C.encoded(old)
        ref = {'path': '09_configs/research_settlement_receiver_state/' + old['event_id'] + '/event.json',
               'sha256': C.sha(raw)}
        options = {'received_event_ids': [old['event_id']]}
        options.update(overrides)
        verify = options.pop('verify', lambda payload, proof: proof == {'synthetic_signed_scope': C.digest(payload)})
        # Capture the exact payload once; this is a fixture, not acceptance.
        capture = []
        C.supplement(raw, ref, resolved, {}, lambda payload, _: capture.append(payload) or True,
                     received_event_ids=[old['event_id']])
        qualification = options.pop('qualification', {'synthetic_signed_scope': C.digest(capture[0])})
        result = C.supplement(raw, ref, resolved, qualification, verify, **options)
        self.assertEqual(raw, C.encoded(old))
        return result, resolved

    def test_received_old_event_then_legal_correction_same_identity(self):
        result, resolved = self.make_supplement()
        self.assertEqual(result['logical_event_id'], resolved['event']['event_id'])
        self.assertNotEqual(result['original_decisions'], result['effective_decisions'])
        self.assertEqual(result['version'], 1)
        self.assertFalse(result['effects']['new_event'])
        self.assertFalse(result['effects']['resource_reset'])

    def test_supplement_replay(self):
        result, _ = self.make_supplement()
        with self.assertRaisesRegex(ValueError, 'supplement_replay'):
            self.make_supplement(prior_supplement_ids=[result['supplement_id']])

    def test_supplement_same_version_conflict(self):
        result, _ = self.make_supplement()
        with self.assertRaisesRegex(ValueError, 'supplement_version_conflict'):
            self.make_supplement(prior_supplements=[dict(result, supplement_id='other')])

    def test_supplement_signature_scope_boundary(self):
        for qualification in ({}, {'consumer_migration_accepted': True},
                              {'synthetic_signed_scope': 'wrong_identity'}):
            with self.subTest(proof=qualification), self.assertRaisesRegex(ValueError, 'scope_not_signed_accepted'):
                self.make_supplement(qualification=qualification)
        with self.assertRaisesRegex(ValueError, 'signed_source_qualification_required'):
            self.make_supplement(verify=None)

    def test_supplement_requires_original_received(self):
        with self.assertRaisesRegex(ValueError, 'original_receipt_required'):
            self.make_supplement(received_event_ids=[])


if __name__ == '__main__':
    unittest.main()
