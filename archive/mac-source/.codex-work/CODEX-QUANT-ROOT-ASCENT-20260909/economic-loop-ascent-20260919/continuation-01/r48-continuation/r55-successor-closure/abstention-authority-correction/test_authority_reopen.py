"""Real retained authority chain, local fixtures only; no research authorization.

Do not mock material_context, verify_child, envelope, inherited_feedback,
rounds_at, resolve, renderer or validation. Economic runtime selection and its
already-observed compact research summary are fixture adapters, not new evidence.
"""
import base64
import copy
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
W = HERE.parent
A = W / 'abstention-correction'
FIXTURE = json.loads((HERE / 'actual-authority-fixture.json').read_bytes())
SUPPLEMENT = json.loads((HERE / 'actual-authority-supplement.json').read_bytes())
RAW = json.loads((A / 'actual-fixture.json').read_bytes())


def decode(item):
    value = base64.b64decode(item['base64'], validate=True)
    assert hashlib.sha256(value).hexdigest() == item['sha256']
    assert len(value) == item['bytes']
    return value


def module(name, raw, origin):
    result = types.ModuleType(name)
    result.__file__ = str(origin)
    sys.modules[name] = result
    exec(compile(raw, str(origin), 'exec'), result.__dict__)
    return result


# Captured source dependencies are exact read-only Hub bytes, not installed code.
modules = {}
for name in ('research_development_supply_contract', 'research_development_supply',
             'research_development_material_reopen', 'research_material_projection',
             'research_proposal_guidance', 'research_proposal_rejection',
             'research_proposal_abstention', 'research_development_governance',
             'research_development_feedback'):
    file = name + '.py'
    candidate = HERE / file
    data = candidate.read_bytes() if name in {'research_development_supply', 'research_development_governance'} else decode(FIXTURE['sources'][file])
    modules[name] = module(name, data, candidate if candidate.exists() else HERE / 'captured-source' / file)
C = modules['research_development_supply_contract']
S = modules['research_development_supply']
G = modules['research_development_governance']
M = modules['research_development_material_reopen']
P = modules['research_material_projection']
RUNTIME = types.ModuleType('research_program_controller')
sys.modules['research_program_controller'] = RUNTIME


class Clock(datetime):
    current = datetime(2026, 9, 21, 1, 10, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.current if tz else cls.current.replace(tzinfo=None)


class AuthorityReopenTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.original_files = {**FIXTURE['files'], **SUPPLEMENT['files']}
        for rel, item in self.original_files.items():
            self.write(rel, decode(item))
        self.policy = S.load(self.root / FIXTURE['policy_path'])
        self.registry = S.load(self.root / S.REGISTRY)
        self.directory = S.round_root(self.root, self.policy) / '001'
        self.request = S.load(self.directory / 'request.json')
        self.old_request = (self.directory / 'request.json').read_bytes()
        self.old_decision = (self.directory / 'decision.json').read_bytes()
        self.assertEqual(hashlib.sha256(self.old_request).hexdigest(), RAW['request']['sha256'])
        self.write('03_evidence/inbox/' + Path(RAW['evidence']['path']).name, RAW['evidence']['text'].encode())
        dbpath = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        dbpath.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute('CREATE TABLE outbox(payload_json TEXT,commit_seq INTEGER,ledger_path TEXT,ordinal INTEGER)')
            for i, row in enumerate(RAW['canonical']):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(row['record']), row['commit_seq'],
                    str(self.root / '14_ledgers' / Path(row['ledger']).name), i))
        self.binding, self.projection = G.material_context(self.root, self.policy)
        self.assertEqual(self.binding, FIXTURE['material_binding'])
        self.assertEqual(G.inherited_feedback(self.root, self.policy), FIXTURE['inherited_feedback'])
        self.assertNotEqual(self.policy['mission_source'], self.binding['authority_reference'])
        Clock.current = datetime(2026, 9, 21, 1, 10, tzinfo=timezone.utc)
        self.patch(S, 'datetime', Clock)
        self.patch(RUNTIME, 'program_runtime', lambda *a: ({'status': 'BUDGET_COMPLETE'}, {}), create=True)
        # Receipt recovery is outside this authority edge; actual verify_child runs.
        self.patch(G, 'recover_child_receipt', lambda *a: None)
        self.patch(S, 'compact_context', self.compact_context)
        self.assertIsNone(S.observer_candidate(self.root))
        self.assertFalse((self.directory.parent / '002').exists())
        self.disposition = S.load(self.directory / 'planning-abstention-disposition.json')
        self.make_descriptor()

    def patch(self, obj, key, value, **kw):
        p = patch.object(obj, key, value, **kw)
        p.start()
        self.addCleanup(p.stop)

    def write(self, rel, raw):
        p = self.root / rel
        assert not Path(rel).is_absolute() and '..' not in Path(rel).parts
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return {'path': rel, 'sha256': C.sha(raw)}

    def put(self, rel, value):
        return self.write(rel, C.encoded(value))

    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': C.sha(path.read_bytes())}

    def compact_context(self, program, selection, evidence, rounds, root):
        context = copy.deepcopy(self.request['context'])
        for key in ('governed_material', 'material_projection', 'material_reopen'):
            context.pop(key, None)
        # Keep the authentic already-consumed economic summary; do not evaluate it.
        context['previous_proposals'] = [S.compact_proposal_feedback({
            'status': r['decision']['status'], 'reason': r['decision'].get('reason'),
            'reopen_if': r['decision'].get('reopen_if')}) for r in rounds if r.get('decision')]
        return context

    def make_descriptor(self):
        value, _ = G.verify_child(self.root, self.policy)
        self.origin_policy = G.read(self.root, value['material_source_policy'])
        self.origin_ref = value['material_descriptor']
        self.origin_proof = M.resolve(self.root, self.origin_policy, self.origin_ref)
        prior = self.origin_proof['descriptor']
        self.spec = M.json_reference(self.root, prior['specification_reference'])
        self.spec['authority_reference'] = copy.deepcopy(self.policy['mission_source'])
        self.spec['selector']['bars'] = 230
        self.spec['parent_selectors'].append({'class': 'BTCBasisDislocationRelativeValueReversionV1',
                                             'method': 'populate_indicators_mark_1h'})
        self.inputs = copy.deepcopy(prior['source_inputs'])
        self.new_projection = self.rebuild_projection()
        self.descriptor = {'schema_version': M.CORRECTED_SCHEMA,
            'policy_reference': self.ref(self.root / FIXTURE['policy_path']), 'policy_sha256': C.digest(self.policy),
            'authority_reference': copy.deepcopy(self.policy['mission_source']), 'expires_at': self.policy['expires_at'],
            'max_new_requests': 1, 'source_sequence': 1, 'target_sequence': 2,
            'prior_request': self.ref(self.directory / 'request.json'), 'prior_decision': self.ref(self.directory / 'decision.json'),
            'prior_abstention_disposition': self.ref(self.directory / 'planning-abstention-disposition.json'),
            'prior_evidence_sha256': RAW['evidence']['sha256'],
            'addressed_limitation_sha256': M.limitation_digest(self.disposition['reopen_if'][-1]),
            'relevance_basis': 'NEW_MODEL_VISIBLE_RESEARCH_CONTEXT', 'request_contract': M.REQUEST_CONTRACT,
            'source_inputs': self.inputs, 'previous_material_fingerprint': P.material_fingerprint(self.projection)}
        self.save_material()

    def rebuild_projection(self):
        return P.build_material_projection(*(M.read_reference(self.root, self.inputs[k]) for k in ('bundle','manifest','task')), self.spec)

    def save_material(self):
        self.descriptor.update(projection_reference=self.put('test-only/new-projection.json', self.new_projection),
            specification_reference=self.put('test-only/specification.json', self.spec),
            material_fingerprint=P.material_fingerprint(self.new_projection))
        self.save_descriptor()

    def save_descriptor(self):
        self.descriptor_ref = self.put('test-only/reopen-descriptor.json', self.descriptor)
        self.registry['development_supply']['material_reopen'] = self.descriptor_ref
        self.put(str(S.REGISTRY), self.registry)

    def eligible(self):
        rows = S.planning_rounds(self.root, self.policy, S.rounds_at(self.root, self.policy))
        choose = C.decision(self.policy, rows, 'BUDGET_COMPLETE', Clock.current)
        return M.eligible(self.root, self.policy, self.registry, rows, choose, Clock.current)

    def assert_history_unchanged(self):
        for rel, item in self.original_files.items():
            if rel == str(S.REGISTRY): continue  # Local fixture opt-in only.
            self.assertEqual(C.sha((self.root / rel).read_bytes()), item['sha256'], rel)

    def test_actual_authority_domains_and_old_frozen_request(self):
        self.assertEqual(self.binding['authority_reference'], self.request['context']['governed_material']['authority_reference'])
        self.assertEqual(self.binding['envelope_reference'], self.policy['delegated_allocation']['envelope'])
        G.validate_context(self.root, self.policy, self.request, self.registry, False)
        template = S.load(S.checked(self.root, self.policy['template']))
        self.assertEqual(C.model_request(self.policy, 1, self.request['context'], template['model_observations']), self.request['task'])
        with self.assertRaisesRegex(ValueError, 'supply_request_already_resolved'):
            S.validate_request(self.request['task'], self.root, for_admission=False)
        self.assert_history_unchanged()

    def test_old_deployment_reproduces_authority_scope_failure(self):
        old_s = types.ModuleType('old_supply'); old_s.__file__ = 'captured-old-supply.py'
        old_g = types.ModuleType('old_governance'); old_g.__file__ = 'captured-old-governance.py'
        exec(compile(decode(FIXTURE['sources']['research_development_supply.py']), old_s.__file__, 'exec'), old_s.__dict__)
        exec(compile(decode(FIXTURE['sources']['research_development_governance.py']), old_g.__file__, 'exec'), old_g.__dict__)
        with patch.dict(sys.modules, research_development_supply=old_s, research_development_governance=old_g), \
             patch.object(old_s, 'datetime', Clock), patch.object(old_s, 'compact_context', self.compact_context), \
             patch.object(old_g, 'recover_child_receipt', lambda *a: None):
            old_binding, _ = old_g.material_context(self.root, self.policy)
            self.assertEqual(old_binding, self.binding)
            with self.assertRaisesRegex(ValueError, 'material_projection:governed_material_scope'):
                old_s.observer_candidate(self.root)
        self.assertFalse((self.directory.parent / '002').exists())
        self.assert_history_unchanged()

    def test_real_authority_resolve_observer_governed_validation_replay(self):
        proof = self.eligible()
        self.assertEqual(proof['context']['authority_reference'], self.policy['mission_source'])
        first = S.observer_candidate(self.root)
        self.assertEqual(first['planned_task']['task_id'], self.policy['policy_id'] + '-idea-02')
        path = self.directory.parent / '002/request.json'
        raw = path.read_bytes(); request = json.loads(raw)
        binding = request['context']['governed_material']
        self.assertEqual(binding['authority_reference'], self.policy['mission_source'])
        self.assertEqual(request['context']['material_projection']['authority_reference'], binding['authority_reference'])
        self.assertEqual(binding['envelope_reference'], self.binding['envelope_reference'])
        self.assertEqual(M.reconstruct(self.root, self.policy, request), proof)
        G.validate_context(self.root, self.policy, request, self.registry)
        S.validate_request(request['task'], self.root)
        self.assertEqual([r['sequence'] for r in S.rounds_at(self.root, self.policy)], [1, 2])
        Clock.current += timedelta(minutes=7)
        self.assertNotEqual(request['created_at'], Clock.current.isoformat())
        self.assertEqual(S.observer_candidate(self.root), first)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual([r['sequence'] for r in S.rounds_at(self.root, self.policy)], [1, 2])
        self.assert_history_unchanged()

    def test_third_and_stale_authority_domains_rejected(self):
        original = copy.deepcopy(self.descriptor)
        third = self.write('test-only/third-authority.txt', b'NOT AN ALLOCATION')
        for authority in (third, self.binding['authority_reference']):
            self.descriptor = dict(copy.deepcopy(original), authority_reference=authority)
            self.save_descriptor()
            with self.assertRaisesRegex(ValueError, 'existing_authority_only'):
                self.eligible()
        self.assert_history_unchanged()

    def test_cross_authority_projection_rejected(self):
        self.spec['authority_reference'] = copy.deepcopy(self.binding['authority_reference'])
        self.new_projection = self.rebuild_projection()
        self.save_material()
        with self.assertRaisesRegex(ValueError, 'projection_authority'):
            self.eligible()

    def test_wrong_hash_predecessor_and_identity_rejected(self):
        original = copy.deepcopy(self.descriptor)
        for key in ('prior_request', 'prior_decision', 'prior_abstention_disposition', 'projection_reference'):
            self.descriptor = copy.deepcopy(original)
            self.descriptor[key]['sha256'] = '0' * 64
            self.save_descriptor()
            with self.assertRaisesRegex(ValueError, 'reference_hash'):
                self.eligible()
        self.descriptor = dict(copy.deepcopy(original), policy_sha256='0' * 64)
        self.save_descriptor()
        with self.assertRaisesRegex(ValueError, 'immutable_policy_binding'):
            self.eligible()
        self.assert_history_unchanged()

    def test_new_projection_window_tamper_rejected(self):
        self.new_projection['market']['research_timerange'] = '20990101-20990102'
        self.save_material()
        with self.assertRaises(ValueError):
            self.eligible()

    def test_unchanged_material_under_owner_authority_rejected(self):
        self.spec['selector'] = copy.deepcopy(self.projection['selector'])
        self.spec['parent_selectors'].pop()
        self.new_projection = self.rebuild_projection()
        self.assertEqual(P.material_fingerprint(self.new_projection), P.material_fingerprint(self.projection))
        self.save_material()
        with self.assertRaisesRegex(ValueError, 'material_unchanged'):
            self.eligible()

    def test_new_request_foreign_binding_and_revoked_admission_rejected(self):
        S.observer_candidate(self.root)
        request = S.load(self.directory.parent / '002/request.json')
        for key, value in [('authority_reference', self.binding['authority_reference']),
                           ('envelope_reference', self.policy['mission_source'])]:
            wrong = copy.deepcopy(request)
            wrong['context']['governed_material'][key] = value
            with self.assertRaisesRegex(ValueError, 'material_context_changed'):
                G.validate_context(self.root, self.policy, wrong, self.registry)
        self.registry['development_supply']['material_reopen_revoked'] = [self.descriptor_ref['sha256']]
        with self.assertRaisesRegex(ValueError, 'revoked'):
            G.validate_context(self.root, self.policy, request, self.registry)
        G.validate_context(self.root, self.policy, request, self.registry, False)
        self.assert_history_unchanged()

    def test_real_retained_v1_descriptor_and_old_request_compatibility(self):
        proof = M.resolve(self.root, self.origin_policy, self.origin_ref)
        self.assertEqual(proof['descriptor']['schema_version'], M.SCHEMA)
        self.assertEqual(proof['context']['authority_reference'], self.binding['authority_reference'])
        old_request = proof['prior_request']
        template = S.load(S.checked(self.root, self.origin_policy['template']))
        self.assertEqual(C.model_request(self.origin_policy, old_request['sequence'], old_request['context'],
                                        template['model_observations']), old_request['task'])
        self.assert_history_unchanged()


if __name__ == '__main__':
    unittest.main(verbosity=2)
