"""Isolated observer with actual canonical history and unchanged G pause logic.

Synthetic policy/registry references and program-state/authority adapters;
actual SQLite reader, classifier, G stop, observer persistence and decision path.
"""
import ast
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

import test_abstention as T
S, C, W = T.S, T.C, T.W
spec = importlib.util.spec_from_file_location('research_development_governance', T.HERE / 'research_development_governance.py')
G = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = G
spec.loader.exec_module(G)
RUNTIME = types.ModuleType('research_program_controller')
sys.modules['research_program_controller'] = RUNTIME


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=T.HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.policy = {'schema_version': C.SCHEMA, 'policy_id': 'isolated-child05', 'enabled': True,
            'not_before': '2026-09-20T00:00:00Z', 'expires_at': '2099-01-01T00:00:00Z',
            'sample_class': C.SAMPLE, 'research_only': True, 'no_real_funds': True,
            'no_automatic_promotion': True, 'no_automatic_economic_retry': True,
            'mission_source': 'fixture', 'template': 'fixture', 'review_consumer': 'existing-governance',
            'canonical_floor': 4558,
            'budget': {'max_proposals': 2, 'max_economic_executions': 1, 'max_model_seconds': 300,
                       'max_task_seconds': 1800, 'max_concurrent_executions': 1},
            'delegated_allocation': {'envelope': {'path': 'fixture-parent', 'sha256': '0' * 64},
                                     'parent_resource_allocation': {'path': 'fixture-parent', 'sha256': '0' * 64}}}
        self.policy_ref = self.put('fixture-policy.json', self.policy)
        self.registry = {'development_governance': {'enabled': True, **self.policy['delegated_allocation']['envelope']},
                         'development_supply': {'enabled': True, **self.policy_ref},
                         'programs': [{'enabled': True, **self.put('fixture-program.json', {'program_id': 'unchanged'})}]}
        self.put(str(S.REGISTRY), self.registry)
        self.directory = S.round_root(self.root, self.policy) / '001'
        self.directory.mkdir(parents=True)
        (self.directory / 'request.json').write_text(T.FIXTURE['request']['text'])
        self.old = json.loads((W / 'child05-failure-readback.json').read_text())['decision']
        self.put(str((self.directory / 'decision.json').relative_to(self.root)), self.old)
        self.old_bytes = (self.directory / 'decision.json').read_bytes()
        inbox = self.root / '03_evidence/inbox'
        inbox.mkdir(parents=True)
        (inbox / Path(T.FIXTURE['evidence']['path']).name).write_text(T.FIXTURE['evidence']['text'])
        dbpath = self.root / '14_ledgers/v8_canonical_core.sqlite3'
        dbpath.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.execute('CREATE TABLE outbox(payload_json TEXT,commit_seq INTEGER,ledger_path TEXT,ordinal INTEGER)')
            for i, row in enumerate(T.FIXTURE['canonical']):
                db.execute('INSERT INTO outbox VALUES (?,?,?,?)', (json.dumps(row['record']), row['commit_seq'],
                    str(self.root / '14_ledgers' / Path(row['ledger']).name), i))
        self.patch(S, 'policy_from_registry', lambda *a: (self.policy, self.registry))
        self.patch(S, 'rounds_at', self.rounds)
        self.patch(G, 'envelope', lambda *a: ({'schema_version': G.PARENT_SCHEMA}, self.policy))
        self.patch(G, 'verify_child', lambda *a: None)
        self.patch(G, 'recover_child_receipt', lambda *a: None)
        self.patch(RUNTIME, 'program_runtime', lambda *a: ({'status': 'BUDGET_COMPLETE'}, {}), create=True)
        for name in ('model_request', 'compact_context', 'validate_request'):
            self.patch(S, name, lambda *a, **kw: self.fail('must not prepare or admit another request'))

    def patch(self, module, name, value, **kwargs):
        p = patch.object(module, name, value, **kwargs)
        p.start()
        self.addCleanup(p.stop)

    def put(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(C.encoded(value))
        return {'path': rel, 'sha256': C.sha(path.read_bytes())}

    def rounds(self, *args):
        row = {'directory': self.directory, 'sequence': 1, 'request': copy.deepcopy(T.REQUEST)}
        path = self.directory / 'decision.json'
        if path.exists(): row['decision'] = json.loads(path.read_bytes())
        return [row]

    def test_historical_planning_disposition_observer_pause_replay(self):
        before = (self.root / S.REGISTRY).read_bytes()
        self.assertIsNone(S.observer_candidate(self.root))
        state = S.load(self.root / S.STATE)
        self.assertEqual(state['status'], 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')
        self.assertEqual(state['reopen_if'], T.EV['model_response']['data_limitations'])
        proof = S.load(S.checked(self.root, state['planning_disposition_reference']))
        self.assertEqual(proof['status'], 'HONEST_ABSTAIN')
        self.assertEqual(proof['planning_disposition']['original_decision_sha256'], C.sha(self.old_bytes))
        self.assertEqual(proof['planning_disposition']['source_reference']['commit_seq'], 4560)
        self.assertIs(proof['planning_disposition']['source_reference']['abstention_proof']['retry_authorized'], False)
        path = self.directory / 'planning-abstention-disposition.json'
        frozen = path.read_bytes()
        self.assertIsNone(S.observer_candidate(self.root))
        self.assertEqual(path.read_bytes(), frozen)
        self.assertEqual((self.directory / 'decision.json').read_bytes(), self.old_bytes)
        self.assertEqual((self.root / S.REGISTRY).read_bytes(), before)
        self.assertFalse((self.directory.parent / '002').exists())

    def test_planning_only_and_legacy_exemption(self):
        rounds = self.rounds()
        plan = S.planning_rounds(self.root, self.policy, rounds)
        self.assertEqual(plan[-1]['decision']['status'], 'HONEST_ABSTAIN')
        self.assertEqual(rounds[-1]['decision']['status'], 'EXECUTION_FAILURE')
        self.assertEqual((self.directory / 'decision.json').read_bytes(), self.old_bytes)
        self.assertFalse((self.directory / 'planning-abstention-disposition.json').exists())
        self.assertIs(S.planning_rounds(self.root, {}, rounds), rounds)

    def test_observer_new_unsettled_result_persists_abstention_conditions(self):
        (self.directory / 'decision.json').unlink()  # Isolated fixture only: simulate not-yet-settled result.
        self.assertIsNone(S.observer_candidate(self.root))
        decision = S.load(self.directory / 'decision.json')
        self.assertEqual(decision['status'], 'HONEST_ABSTAIN')
        self.assertEqual(decision['reopen_if'], T.EV['model_response']['data_limitations'])
        self.assertIs(decision['source_reference']['abstention_proof']['economic_evidence'], False)
        self.assertFalse((self.directory.parent / '002').exists())

    def test_durable_disposition_conflict_fails_not_overwrites(self):
        path = self.directory / 'planning-abstention-disposition.json'
        path.write_bytes(b'foreign-history')
        with self.assertRaisesRegex(ValueError, 'supply_immutable_conflict'):
            S.observer_candidate(self.root)
        self.assertEqual(path.read_bytes(), b'foreign-history')
        self.assertEqual((self.directory / 'decision.json').read_bytes(), self.old_bytes)

    def test_original_positive_functions_exact_ast_unchanged(self):
        names = ('verify_profile_proof', 'verify_completion_proof', 'completion_requirement', 'completion_usage')
        def functions(path):
            return {n.name: ast.dump(n) for n in ast.parse(Path(path).read_text()).body if isinstance(n, ast.FunctionDef) and n.name in names}
        self.assertEqual(functions(T.BASE.__file__), functions(S.__file__))

    def test_runtime_identity_mismatch_not_abstention(self):
        original = S.canonical_request
        for key in ('worker_version', 'source_hash', 'package_hash', 'manifest_identity_hash'):
            def bad(*args):
                history = original(*args)
                for row in history['evidence_index']:
                    if row.get('evidence_type') == 'deepseek_harness_real_research':
                        row['producer_attestation']['runtime_identity'][key] = 'wrong'
                return history
            with patch.object(S, 'canonical_request', side_effect=bad):
                self.assertEqual(S.planning_rounds(self.root, self.policy, self.rounds())[-1]['decision']['status'], 'EXECUTION_FAILURE')


if __name__ == '__main__':
    unittest.main(verbosity=2)
