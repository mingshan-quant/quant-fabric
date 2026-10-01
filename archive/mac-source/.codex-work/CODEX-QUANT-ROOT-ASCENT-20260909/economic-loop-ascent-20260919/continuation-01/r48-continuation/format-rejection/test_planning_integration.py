"""Local isolated S/G integration; real raw proposal, synthetic canonical DB.

No live canonical/auth acceptance claim. Governance authority/material adapters
are mocked; received_proposal, SQLite history, classifier, decisions, locks,
child reservation, registry CAS and replay receipt validation execute unchanged.
"""
import copy
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import test_research_proposal_rejection as raw

HERE = Path(__file__).resolve().parent
W = HERE.parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


C = module('research_development_supply_contract', W / 'preimage/research_development_supply_contract.py')
M = module('research_development_material_reopen', W.parent /
           'resume-governance-r9/fresh/20260920T041628901830Z/10_scripts/research_development_material_reopen.py')
S = module('research_development_supply', W / 'dedup-delta/research_development_supply.py')
G = module('research_development_governance', W / 'dedup-delta/research_development_governance.py')
RUNTIME = types.ModuleType('research_program_controller')
sys.modules['research_program_controller'] = RUNTIME
NOW = C.timestamp('2026-09-20T22:30:00Z')


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix='isolated-integration-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.task = copy.deepcopy(json.loads(raw.REQUEST_PATH.read_text())['task'])
        self.worker = copy.deepcopy(raw.EXPECTED['require_research_worker_identity'])
        self.ref = self.put('fixture/parent.json', {'schema_version': G.PARENT_SCHEMA, 'synthetic_authority': True})
        self.current = {
            'schema_version': C.SCHEMA, 'enabled': True,
            'policy_id': 'economic-loop-c01-governed-r10-child-03',
            'not_before': '2026-09-20T00:00:00Z', 'expires_at': '2026-09-22T00:00:00Z',
            'sample_class': C.SAMPLE, 'research_only': True, 'no_real_funds': True,
            'no_automatic_promotion': True, 'no_automatic_economic_retry': True,
            'mission_source': self.ref, 'sop_source': self.ref, 'template': self.ref,
            'review_consumer': 'SYNTHETIC_EXISTING_GOVERNANCE', 'canonical_floor': 1,
            'budget': {'max_proposals': 2, 'max_economic_executions': 1,
                       'max_model_seconds': 300, 'max_task_seconds': 1800, 'max_concurrent_executions': 1},
            'resource_bound': {'maximum_reserved_worker_seconds': 2400},
            'worker_identity': self.worker, 'worker_version': self.worker['version'],
            'delegated_allocation': {'envelope': self.ref, 'parent_resource_allocation': self.ref,
                                     'child_index': 3, 'prior_policies': []}}
        self.current_ref = self.put('fixture/current-policy.json', self.current)
        self.program_ref = self.put('fixture/terminal-program.json', {'program_id': 'unchanged-economic-program'})
        self.registry = {'development_governance': {'enabled': True, **self.ref},
                         'development_supply': {'enabled': True, **self.current_ref},
                         'programs': [{'enabled': True, **self.program_ref}], 'unrelated': {'preserve': True}}
        self.put(str(S.REGISTRY), self.registry)
        self.decisions = copy.deepcopy(raw.RAW['decisions'])
        self.rounds = []
        for seq, decision in enumerate(self.decisions, 1):
            task = copy.deepcopy(self.task)
            task['task_id'] = task['task_id'].rsplit('-', 1)[0] + f'-{seq:02d}'
            request = {'task': task, 'sequence': seq, 'policy_sha256': C.digest(self.current),
                       'budget_reservation': 'counts_even_if_never_executed'}
            directory = S.round_root(self.root, self.current) / f'{seq:03d}'
            self.put(str((directory / 'request.json').relative_to(self.root)), request)
            self.put(str((directory / 'decision.json').relative_to(self.root)), decision)
        self.rounds = S.rounds_at(self.root, self.current)
        self.old_decision_bytes = [(r['directory'] / 'decision.json').read_bytes() for r in self.rounds]
        self.ev_path = self.root / '03_evidence/inbox/actual-child03-idea02.json'
        self.put(str(self.ev_path.relative_to(self.root)), {'evidence': raw.EV})
        self.claim = self.decisions[1]['source_reference']['claim_id']
        runtime = {'worker_version': self.worker['version'], **{k: self.worker[k] for k in (
            'source_hash', 'package_hash', 'manifest_identity_hash')}}
        self.history = {'tasks': [
            {'task_id': self.task['task_id'], 'status': 'claimed', 'claim_id': self.claim,
             'params': self.task['params'], '_v8_commit_seq': 4530},
            {'task_id': self.task['task_id'], 'status': 'failed', 'claim_id': self.claim,
             'params': self.task['params'], '_v8_commit_seq': 4533}],
            'evidence_index': [{'task_id': self.task['task_id'], 'evidence_type': 'deepseek_harness_real_research',
                'content_sha256': C.sha(self.ev_path.read_bytes()), 'stored_as': self.ev_path.name,
                '_v8_commit_seq': 4532, 'producer_attestation': {
                    'attestation_status': 'VERIFIED', 'runtime_identity_match': True,
                    'authenticated_scope': 'node_bound', 'conflicts': [], 'runtime_identity': runtime,
                    'lineage': {'claim_id': self.claim, 'task_id': self.task['task_id']}}}]}
        self.write_history()
        self.value = {'schema_version': G.PARENT_SCHEMA, 'delegation_id': 'economic-loop-c01-governed-r10',
                      'max_children': 6, 'child_caps': {'max_proposals': 2, 'max_economic_runs': 1}}
        self.base = copy.deepcopy(self.current)
        self.base.pop('delegated_allocation')
        self.selection = 'BUDGET_COMPLETE'
        self.patch(RUNTIME, 'program_runtime', lambda *a: ({'status': self.selection}, {}), create=True)
        self.patch(G, 'envelope', lambda *a: (self.value, self.base))
        self.patch(G, 'verify_child', lambda *a: (self.value, self.base))
        self.patch(G, 'desired_worker_identity', lambda *a: copy.deepcopy(self.worker))
        self.patch(G, 'inherited_feedback', lambda *a: [])
        self.patch(G, 'material_context', lambda *a: {})
        original_recover = G.recover_child_receipt
        self.patch(G, 'recover_child_receipt', lambda root, value, current, rb:
                   None if current['policy_id'] == self.current['policy_id']
                   else original_recover(root, value, current, rb))

    def patch(self, target, name, value, **kwargs):
        p = patch.object(target, name, value, **kwargs)
        p.start()
        self.addCleanup(p.stop)

    def put(self, path, value):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(C.encoded(value))
        return {'path': str(p.relative_to(self.root)), 'sha256': C.sha(p.read_bytes())}

    def write_history(self):
        p = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        p.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(p)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS outbox (payload_json TEXT, commit_seq INTEGER, ledger_path TEXT, ordinal INTEGER)')
            db.execute('DELETE FROM outbox')
            for name, rows in self.history.items():
                for ordinal, row in enumerate(rows):
                    v = copy.deepcopy(row)
                    seq = v.pop('_v8_commit_seq')
                    db.execute('INSERT INTO outbox VALUES (?,?,?,?)',
                               (json.dumps(v), seq, str(self.root / '14_ledgers' / (name + '.jsonl')), ordinal))

    def receive(self):
        history = S.canonical_request(self.root, self.task['task_id'], 1)
        return S.received_proposal(self.root, self.rounds[-1]['request'], history)

    def planning(self):
        return S.planning_rounds(self.root, self.current, self.rounds)

    def assert_history_unchanged(self):
        self.assertEqual([r['decision'] for r in self.rounds], self.decisions)
        self.assertEqual([(r['directory'] / 'decision.json').read_bytes() for r in self.rounds], self.old_decision_bytes)
        self.assertEqual(S.canonical_request(self.root, self.task['task_id'], 1)['tasks'][-1]['status'], 'failed')

    def test_actual_raw_via_sqlite_claim_binding_returns_negative_proof(self):
        result = self.receive()
        self.assertEqual(result['status'], 'PROPOSAL_REJECTED')
        self.assertEqual(result['reference']['commit_seq'], 4532)
        self.assertEqual(result['reference']['rejection_proof']['usage']['completion_tokens'], 2095)
        self.assertIs(result['reference']['economic_evidence'], False)
        self.assert_history_unchanged()

    def test_planning_ephemeral_original_hash_and_repeat_stable(self):
        original = copy.deepcopy(self.rounds)
        plan = self.planning()
        self.assertEqual(plan, self.planning())
        self.assertEqual(self.rounds, original)
        self.assertEqual(plan[-1]['decision']['status'], 'PROPOSAL_REJECTED')
        d = plan[-1]['decision']['planning_disposition']
        self.assertEqual(d['original_decision_sha256'], C.sha(self.old_decision_bytes[-1]))
        self.assertIs(d['reservation_refunded'], False)
        self.assertIs(d['history_unchanged'], True)
        self.assert_history_unchanged()

    def test_legacy_no_parent_never_reads_or_reclassifies(self):
        for p in ({}, {'delegated_allocation': {'child_index': 3}}):
            with patch.object(S, 'canonical_request', side_effect=AssertionError('must not query')):
                self.assertIs(S.planning_rounds(self.root, p, self.rounds), self.rounds)

    def test_only_last_failed_proposal_is_eligible(self):
        for status in ('PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'PROPOSAL_REJECTED'):
            rows = copy.deepcopy(self.rounds)
            rows[-1]['decision']['status'] = status
            with patch.object(S, 'canonical_request', side_effect=AssertionError('must not query')):
                self.assertIs(S.planning_rounds(self.root, self.current, rows), rows)

    def test_runtime_mismatch_keeps_execution_failure_and_no_advance(self):
        original = copy.deepcopy(self.history)
        for key in ('worker_version', 'source_hash', 'package_hash', 'manifest_identity_hash'):
            self.history = copy.deepcopy(original)
            self.history['evidence_index'][0]['producer_attestation']['runtime_identity'][key] = 'wrong'
            self.write_history()
            self.assertEqual(self.receive()['status'], 'EXECUTION_FAILURE')
            self.assertIs(self.planning(), self.rounds)
            before = (self.root / S.REGISTRY).read_bytes()
            G.maybe_advance(self.root, NOW)
            self.assertEqual((self.root / S.REGISTRY).read_bytes(), before)
        self.assert_history_unchanged()

    def test_auth_or_claim_mismatch_raises_no_conversion(self):
        original = copy.deepcopy(self.history)
        for key, value in [('attestation_status', 'DECLARED'), ('runtime_identity_match', False),
                           ('authenticated_scope', 'unbound'), ('conflicts', ['conflict'])]:
            self.history = copy.deepcopy(original)
            self.history['evidence_index'][0]['producer_attestation'][key] = value
            self.write_history()
            with self.assertRaisesRegex(ValueError, 'authenticated_claim_binding'):
                self.planning()
            self.assert_history_unchanged()
        self.history = copy.deepcopy(original)
        self.history['tasks'][-1]['claim_id'] = 'wrong'
        self.write_history()
        with self.assertRaisesRegex(ValueError, 'authenticated_claim_binding'):
            self.planning()

    def test_changed_evidence_bytes_fail_before_classifier(self):
        self.ev_path.write_bytes(self.ev_path.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'proposal_evidence_hash'):
            self.planning()
        self.assert_history_unchanged()

    def test_changed_executed_input_fails_before_classifier(self):
        self.history['tasks'][-1]['params'] = copy.deepcopy(self.task['params'])
        self.history['tasks'][-1]['params']['challenge_nonce'] = 'changed'
        self.write_history()
        with self.assertRaisesRegex(ValueError, 'executed_request_changed'):
            self.planning()

    def test_missing_result_or_still_running_never_reclassified(self):
        self.history['evidence_index'] = []
        self.write_history()
        self.assertIs(self.planning(), self.rounds)
        self.history['tasks'][-1]['status'] = 'claimed'
        self.write_history()
        self.assertIs(self.planning(), self.rounds)

    def test_two_consumed_rounds_stay_exhausted_not_refunded_or_retried(self):
        plan = self.planning()
        choice = C.decision(self.current, plan, 'BUDGET_COMPLETE', NOW)
        self.assertEqual(choice['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
        self.assertEqual(choice['proposals_reserved'], 2)
        self.assertEqual(choice['programs_published'], 0)
        self.assertIs(choice['no_refund_or_automatic_budget_refill'], True)
        self.assertEqual(len(S.rounds_at(self.root, self.current)), 2)
        self.assert_history_unchanged()

    def test_existing_governance_reserves_child4_full_caps_once(self):
        old_registry = copy.deepcopy(self.registry)
        G.maybe_advance(self.root, NOW)
        registry = S.load(self.root / S.REGISTRY)
        child = S.load(S.checked(self.root, registry['development_supply']))
        self.assertEqual(child['delegated_allocation']['child_index'], 4)
        self.assertEqual(child['resource_bound']['maximum_reserved_worker_seconds'], 2400)
        self.assertEqual(child['budget']['max_proposals'], 2)
        self.assertEqual(child['budget']['max_economic_executions'], 1)
        self.assertEqual(registry['programs'], old_registry['programs'])
        self.assertEqual(registry['unrelated'], old_registry['unrelated'])
        directory = G.child_path(self.root, self.value, 4).parent
        self.assertTrue((directory / 'predecessor-rejection-disposition.json').exists())
        self.assertEqual(S.load(directory / 'publication.json')['status'], 'PUBLISHED')
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        G.maybe_advance(self.root, NOW)
        G.maybe_advance(self.root, NOW)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)
        self.assert_history_unchanged()

    def test_parent_ceiling_still_stops(self):
        self.value['max_children'] = 3
        before = (self.root / S.REGISTRY).read_bytes()
        G.maybe_advance(self.root, NOW)
        self.assertEqual((self.root / S.REGISTRY).read_bytes(), before)
        self.assertFalse(G.child_path(self.root, self.value, 4).exists())

    def test_running_or_failed_economic_program_never_reopened(self):
        for status in ('RUNNING', 'EXECUTION_FAILURE', 'PROGRAM_FAILED'):
            self.selection = status
            before = (self.root / S.REGISTRY).read_bytes()
            G.maybe_advance(self.root, NOW)
            self.assertEqual((self.root / S.REGISTRY).read_bytes(), before)
            self.assertFalse(G.child_path(self.root, self.value, 4).exists())
        self.assert_history_unchanged()

    def test_disabled_governance_does_not_allocate(self):
        self.registry['development_governance']['enabled'] = False
        self.put(str(S.REGISTRY), self.registry)
        before = (self.root / S.REGISTRY).read_bytes()
        G.maybe_advance(self.root, NOW)
        self.assertEqual((self.root / S.REGISTRY).read_bytes(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
