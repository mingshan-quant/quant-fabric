"""Same-control-path material successor tests; no live authority or execution.

Actual child05 raw/claim/profile plus real frozen market bundle recomputation.
Policy outer binding, parent authority and program state are isolated fixtures.
The added parent-code excerpt is a test material change, not an approved research
choice or proof that the live model's asserted deficiency has been resolved.
"""
import base64
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_abstention as T
import test_observer as O
S, C, G, W = T.S, T.C, O.G, T.W
import research_development_material_reopen as M


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


P = load_module('research_material_projection', W / 'build-r48-json-native-custody-r2/research_material_projection.py')
BASE_M = load_module('baseline_material_reopen', W.parent /
    'resume-governance-r9/fresh/20260920T041628901830Z/10_scripts/research_development_material_reopen.py')
ORIGINAL = {name: getattr(S, name) for name in ('rounds_at', 'model_request', 'validate_request')}
PACKAGE = W.parent.parent / 'research-input/correction-r1/package'
BUNDLE_REL = '11_packages/research_artifacts/qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.zip'
MANIFEST_REL = BUNDLE_REL[:-4] + '.json'
TASK_REL = '11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json'
CAPTURE = W.parent / 'material-reopen-r7/captures/20260920T021238343359Z.json'


class MaterialTests(unittest.TestCase):
    patch, put, rounds = O.ObserverTests.patch, O.ObserverTests.put, O.ObserverTests.rounds

    def setUp(self):
        O.ObserverTests.setUp(self)
        for name, function in ORIGINAL.items():
            self.patch(S, name, function)
        authority_rel = T.REQUEST['context']['governed_material']['authority_reference']['path']
        authority = (W.parent / 'MISSION.received.md').read_bytes()
        self.authority = self.raw(authority_rel, authority)
        self.assertEqual(self.authority, T.REQUEST['context']['governed_material']['authority_reference'])
        self.bundle = (PACKAGE / BUNDLE_REL).read_bytes()
        self.manifest = (PACKAGE / MANIFEST_REL).read_bytes()
        self.task = (PACKAGE / TASK_REL).read_bytes()
        self.inputs = {'bundle': self.raw(BUNDLE_REL, self.bundle),
                       'manifest': self.raw(MANIFEST_REL, self.manifest), 'task': self.raw(TASK_REL, self.task)}
        observations = [copy.deepcopy(T.EXPECTED['input_artifact']['observations'][0])]
        template = self.put('fixture-template.json', {'market_input': self.inputs['bundle'],
                                'sample_class': C.SAMPLE, 'model_observations': observations})
        self.policy.update(policy_id=T.EV['task_id'].rsplit('-idea-', 1)[0], asset='BTC/USDT:USDT',
            mission_source=self.authority, sop_source=self.authority, template=template,
            worker_version='1.1.23.132', worker_identity=copy.deepcopy(T.EXPECTED['require_research_worker_identity']),
            research_profile=copy.deepcopy(T.EXPECTED['require_research_profile']), prompt_contract=G.PROMPT)
        self.policy_ref = self.put(f"11_packages/research_supply/{self.policy['policy_id']}/policy.json", self.policy)
        self.registry['development_supply'] = dict(self.policy_ref, enabled=True)
        self.put(str(S.REGISTRY), self.registry)
        self.directory = S.round_root(self.root, self.policy) / '001'
        self.directory.mkdir(parents=True)
        self.request = copy.deepcopy(T.REQUEST)
        # Outer policy hash is synthetic; raw Worker task/input/nonce remain exact.
        self.request['policy_sha256'] = C.digest(self.policy)
        self.raw(str((self.directory / 'request.json').relative_to(self.root)), C.encoded(self.request))
        self.raw(str((self.directory / 'decision.json').relative_to(self.root)), self.old_bytes)
        self.old_projection = copy.deepcopy(T.REQUEST['context']['material_projection'])
        self.selected = copy.deepcopy(T.REQUEST['context']['governed_material'])
        self.selected['envelope_reference'] = copy.deepcopy(self.policy['delegated_allocation']['envelope'])
        self.patch(G, 'material_context', lambda *a: (copy.deepcopy(self.selected), copy.deepcopy(self.old_projection)))
        self.patch(G, 'inherited_feedback', lambda *a: [])
        self.patch(G, 'verify_child', lambda *a: ({'schema_version': G.PARENT_SCHEMA}, self.policy))
        self.patch(G, 'desired_worker_identity', lambda *a: copy.deepcopy(self.policy['worker_identity']))
        self.patch(S, 'compact_context', lambda *a: {
            'previous_proposals': [], 'development_results': [],
            'parent_lineage': self.request['context']['parent_lineage'],
            'no_protected_outcomes': True, 'independent_positive_claim': False})
        self.spec = {'contract': P.CONTRACT, 'authority_reference': self.authority,
            'expected_inputs': {k + '_sha256': self.inputs[k]['sha256'] for k in self.inputs},
            'selector': copy.deepcopy(self.old_projection['selector']),
            'parent_selectors': [copy.deepcopy(x['selector']) for x in self.old_projection['parent']['excerpts']] +
                [{'class': 'BTCBasisDislocationRelativeValueReversionV1', 'method': 'populate_indicators_mark_1h'}]}
        # Keep the unchanged production 24KB packet cap while exposing extra code.
        self.spec['selector']['bars'] = 230
        self.view = P.build_material_projection(self.bundle, self.manifest, self.task, self.spec)
        self.assertNotEqual(P.material_fingerprint(self.view), P.material_fingerprint(self.old_projection))
        self.projection_ref = self.put('fixture/projection.json', self.view)
        self.spec_ref = self.put('fixture/specification.json', self.spec)
        self.assertIsNone(S.observer_candidate(self.root))
        self.disposition = S.load(self.directory / 'planning-abstention-disposition.json')
        self.descriptor = {'schema_version': M.CORRECTED_SCHEMA,
            'policy_reference': self.policy_ref, 'policy_sha256': C.digest(self.policy),
            'authority_reference': self.authority, 'expires_at': self.policy['expires_at'], 'max_new_requests': 1,
            'source_sequence': 1, 'target_sequence': 2,
            'prior_request': self.ref(self.directory / 'request.json'),
            'prior_decision': self.ref(self.directory / 'decision.json'),
            'prior_abstention_disposition': self.ref(self.directory / 'planning-abstention-disposition.json'),
            'prior_evidence_sha256': T.FIXTURE['evidence']['sha256'],
            'addressed_limitation_sha256': M.limitation_digest(self.disposition['reopen_if'][-1]),
            'relevance_basis': 'NEW_MODEL_VISIBLE_RESEARCH_CONTEXT', 'request_contract': M.REQUEST_CONTRACT,
            'projection_reference': self.projection_ref, 'specification_reference': self.spec_ref,
            'source_inputs': self.inputs, 'material_fingerprint': P.material_fingerprint(self.view),
            'previous_material_fingerprint': P.material_fingerprint(self.old_projection)}
        self.save_descriptor()

    def raw(self, relative, data):
        p = self.root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return self.ref(p)

    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': C.sha(path.read_bytes())}

    def save_descriptor(self):
        self.descriptor_ref = self.put('fixture/descriptor.json', self.descriptor)
        self.registry['development_supply']['material_reopen'] = self.descriptor_ref
        self.put(str(S.REGISTRY), self.registry)

    def eligible(self):
        rounds = S.planning_rounds(self.root, self.policy, S.rounds_at(self.root, self.policy))
        now = C.timestamp('2026-09-21T00:00:00Z')
        choice = C.decision(self.policy, rounds, 'BUDGET_COMPLETE', now)
        return M.eligible(self.root, self.policy, self.registry, rounds, choice, now)

    def test_complete_v2_resolve_eligible_observer_reconstruct_governed_validation(self):
        proof = M.resolve(self.root, self.policy, self.descriptor_ref)
        self.assertEqual(self.eligible(), proof)
        S.verify_material_predecessor(self.root, self.policy, proof)
        self.assertEqual(proof['prior_decision']['status'], 'HONEST_ABSTAIN')
        first = S.observer_candidate(self.root)
        self.assertEqual(first['planned_task']['task_id'], self.policy['policy_id'] + '-idea-02')
        p = self.directory.parent / '002/request.json'
        frozen = p.read_bytes()
        request = S.load(p)
        self.assertEqual(request['context']['governed_material']['projection_reference'], self.projection_ref)
        old_view = T.EXPECTED['input_artifact']['observations'][-1]['projection']
        new_view = request['task']['params']['input_artifact']['observations'][-1]['projection']
        self.assertEqual(old_view['ohlcv']['rows'], new_view['ohlcv']['rows'])
        self.assertEqual(len(new_view['parent']['excerpts']), len(old_view['parent']['excerpts']) + 1)
        self.assertIn('populate_indicators_mark_1h', new_view['parent']['excerpts'][-1]['code'])
        self.assertEqual(M.reconstruct(self.root, self.policy, request), proof)
        G.validate_context(self.root, self.policy, request, self.registry)
        S.validate_request(request['task'], self.root)
        self.assertEqual(S.observer_candidate(self.root), first)
        self.assertEqual(p.read_bytes(), frozen)
        self.assertEqual((self.directory / 'decision.json').read_bytes(), self.old_bytes)
        self.assertEqual(len(S.rounds_at(self.root, self.policy)), 2)

    def test_wrong_descriptor_or_successor_hash_rejected(self):
        for key in ('prior_decision', 'prior_abstention_disposition', 'projection_reference'):
            original = copy.deepcopy(self.descriptor)
            self.descriptor[key]['sha256'] = '0' * 64
            self.save_descriptor()
            with self.assertRaisesRegex(ValueError, 'reference_hash'):
                self.eligible()
            self.descriptor = original
        self.save_descriptor()
        bad = dict(self.descriptor_ref, sha256='0' * 64)
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            M.resolve(self.root, self.policy, bad)

    def test_forged_successor_even_rehashed_rejected(self):
        path = self.directory / 'planning-abstention-disposition.json'
        value = S.load(path)
        value['reopen_if'] = ['forged reason']
        path.write_bytes(C.encoded(value))
        self.descriptor['prior_abstention_disposition'] = self.ref(path)
        self.save_descriptor()
        with self.assertRaisesRegex(ValueError, 'successor_binding'):
            M.resolve(self.root, self.policy, self.descriptor_ref)

    def test_material_unchanged_rejected(self):
        self.spec['parent_selectors'].pop()
        self.spec['selector'] = copy.deepcopy(self.old_projection['selector'])
        view = P.build_material_projection(self.bundle, self.manifest, self.task, self.spec)
        self.assertEqual(P.material_fingerprint(view), P.material_fingerprint(self.old_projection))
        self.descriptor.update(projection_reference=self.put('fixture/unchanged.json', view),
            specification_reference=self.put('fixture/unchanged-spec.json', self.spec),
            material_fingerprint=P.material_fingerprint(view))
        self.save_descriptor()
        with self.assertRaisesRegex(ValueError, 'material_unchanged'):
            self.eligible()

    def test_runtime_auth_nonce_failures_cannot_reopen(self):
        original = S.canonical_request
        for kind in ('runtime', 'auth', 'nonce'):
            def bad(*args):
                rows = original(*args)
                for row in rows['evidence_index']:
                    if row.get('evidence_type') != 'deepseek_harness_real_research': continue
                    a = row['producer_attestation']
                    if kind == 'runtime': a['runtime_identity']['source_hash'] = '0' * 64
                    if kind == 'auth': a['authenticated_scope'] = 'unbound'
                if kind == 'nonce': rows['tasks'][-1]['params']['challenge_nonce'] = 'wrong'
                return rows
            with patch.object(S, 'canonical_request', side_effect=bad), self.assertRaises(ValueError):
                M.resolve(self.root, self.policy, self.descriptor_ref)

    def test_wrong_scope_authority_or_expired_budget_rejected(self):
        original = copy.deepcopy(self.descriptor)
        for key, value in [('policy_sha256', '0' * 64), ('prior_evidence_sha256', '0' * 64),
                ('target_sequence', 3), ('addressed_limitation_sha256', '0' * 64),
                ('authority_reference', {'path': 'unknown', 'sha256': '0' * 64})]:
            self.descriptor = copy.deepcopy(original)
            self.descriptor[key] = value
            self.save_descriptor()
            with self.assertRaises(ValueError): self.eligible()
        self.descriptor = original
        self.save_descriptor()
        rows = S.planning_rounds(self.root, self.policy, S.rounds_at(self.root, self.policy))
        with self.assertRaisesRegex(ValueError, 'expired'):
            M.eligible(self.root, self.policy, self.registry, rows, {'status': 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE'},
                       C.timestamp(self.policy['expires_at']))

    def test_revocation_not_reconstruction_and_governed_old_projection_rejected(self):
        S.observer_candidate(self.root)
        request = S.load(self.directory.parent / '002/request.json')
        self.registry['development_supply']['material_reopen_revoked'] = [self.descriptor_ref['sha256']]
        self.put(str(S.REGISTRY), self.registry)
        M.reconstruct(self.root, self.policy, request)
        G.validate_context(self.root, self.policy, request, self.registry, False)
        S.validate_request(request['task'], self.root, for_admission=False)
        with self.assertRaisesRegex(ValueError, 'revoked'):
            G.validate_context(self.root, self.policy, request, self.registry)
        wrong = copy.deepcopy(request)
        wrong['context']['governed_material'] = self.selected
        with self.assertRaisesRegex(ValueError, 'material_context_changed'):
            G.validate_context(self.root, self.policy, wrong, self.registry, False)

    def test_v1_cannot_claim_failed_record_as_abstention(self):
        self.descriptor['schema_version'] = M.SCHEMA
        self.descriptor.pop('prior_abstention_disposition')
        self.save_descriptor()
        with self.assertRaisesRegex(ValueError, 'durable_abstain_required'):
            M.resolve(self.root, self.policy, self.descriptor_ref)

    def test_v2_relevance_label_mismatch_rejected(self):
        self.descriptor['relevance_basis'] = 'NEW_MODEL_VISIBLE_PER_BAR_OHLCV'
        self.save_descriptor()
        with self.assertRaisesRegex(ValueError, 'relevance_basis'):
            M.resolve(self.root, self.policy, self.descriptor_ref)

    def test_v1_legacy_resolve_and_frozen_request_exact_reconstruction(self):
        captured = json.loads(CAPTURE.read_bytes())
        for rel, entry in captured['files'].items():
            raw = base64.b64decode(entry['base64'], validate=True)
            self.assertEqual(C.sha(raw), entry['sha256'])
            self.raw(rel, raw)
        pid = 'economic-loop-supply-c01-20260919-repair4'
        base = self.root / f'11_packages/research_supply/{pid}'
        policy, request, decision = [S.load(base / name) for name in ('policy.json', 'requests/001/request.json', 'requests/001/decision.json')]
        template = S.load(S.checked(self.root, policy['template']))
        self.assertEqual(C.model_request(policy, 1, request['context'], template['model_observations']), request['task'])
        spec = copy.deepcopy(self.spec)
        spec['authority_reference'] = policy['mission_source']
        spec['parent_selectors'].pop()
        spec['selector']['bars'] = 48
        view = P.build_material_projection(self.bundle, self.manifest, self.task, spec)
        descriptor = {**self.descriptor, 'schema_version': M.SCHEMA, 'policy_reference': self.ref(base / 'policy.json'),
            'relevance_basis': 'NEW_MODEL_VISIBLE_PER_BAR_OHLCV',
            'policy_sha256': C.digest(policy), 'authority_reference': policy['mission_source'],
            'expires_at': policy['expires_at'], 'prior_request': self.ref(base / 'requests/001/request.json'),
            'prior_decision': self.ref(base / 'requests/001/decision.json'),
            'prior_evidence_sha256': decision['source_reference']['sha256'],
            'addressed_limitation_sha256': M.limitation_digest(decision['reopen_if'][0]),
            'projection_reference': self.put('fixture/v1-view.json', view),
            'specification_reference': self.put('fixture/v1-spec.json', spec),
            'material_fingerprint': P.material_fingerprint(view),
            'previous_material_fingerprint': C.digest({'schema_version': 'legacy_model_visible_observations_v1',
                'observations': request['task']['params']['input_artifact']['observations']})}
        descriptor.pop('prior_abstention_disposition', None)
        ref = self.put('fixture/v1-descriptor.json', descriptor)
        self.assertEqual(M.resolve(self.root, policy, ref), BASE_M.resolve(self.root, policy, ref))


if __name__ == '__main__':
    unittest.main(verbosity=2)
