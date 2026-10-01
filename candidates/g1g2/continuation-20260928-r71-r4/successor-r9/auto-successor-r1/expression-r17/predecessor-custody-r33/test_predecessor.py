"""Focused synthetic custody failures, not production signature qualification."""
import ast
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'source/10_scripts/research_development_finite_allocation.py'
NEW = HERE / 'research_development_finite_allocation.py'


def function(path, context):
    tree = ast.parse(path.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == 'settled_predecessor')
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), context)
    return context['settled_predecessor']


class PredecessorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.base = Path('11_packages/research_supply/economic-loop-c01-finite-test')
        self.original = self.root / self.base / 'requests/001'
        self.layout_ref = {'path': '04_reports/layout.json', 'sha256': 'a' * 64}
        self.origin = {'path': str(self.base / 'requests/001/decision.json'), 'sha256': 'b' * 64}
        self.folder = self.original / 'corrections/layout-v1' / self.layout_ref['sha256']
        self.folder.mkdir(parents=True)
        self.source = {'path': '03_evidence/input.json', 'claim_id': 'claim', 'sha256': 'c' * 64}
        self.derived_source = {**self.source, 'layout_derivation': {'path': 'derivation.json', 'sha256': 'd' * 64}}
        self.received = {'status': 'RECEIVED', 'reference': copy.deepcopy(self.source)}
        self.program_ref = {'path': '11_packages/program.json', 'sha256': 'e' * 64}
        self.publication = {'program': self.program_ref}
        (self.folder / 'publication.json').write_text(json.dumps(self.publication))
        (self.root / self.base / 'registration-intent.json').write_text(json.dumps({'initial_material_reference': 'material'}))
        self.request = {'task': {'task_id': 'task'}, 'sequence': 1}
        self.row = {'directory': self.folder, 'request': self.request, 'sequence': 1,
                    'correction_origin': self.origin,
                    'decision': {'status': 'PROGRAM_PUBLISHED', 'source_reference': self.derived_source,
                                 'program': self.publication}}
        self.policy = {'canonical_floor': 0, 'expires_at': '2999-01-01T00:00:00+00:00',
                       'budget': {'max_proposals': 1, 'max_economic_executions': 1}}
        self.ref = {'path': str(self.base / 'policy.json'), 'sha256': 'f' * 64}
        self.registry = {'development_supply': {'enabled': True, **self.ref, 'initial_material': 'material'}}
        self.layout = types.ModuleType('research_proposal_layout_resume')
        self.layout.qualification = lambda root, policy: (self.layout_ref, {'original_decision': self.origin})
        self.layout.model_for_round = lambda root, policy, request, received, folder: {
            **received, 'reference': copy.deepcopy(self.derived_source)}
        self.supply = types.ModuleType('research_development_supply')
        self.supply.rounds_at = lambda root, policy: [self.row]
        self.supply.validate_request = lambda task, root, **kwargs: None
        self.supply.canonical_request = lambda root, task, floor: 'history'
        self.supply.received_proposal = lambda root, request, history: self.received
        self.supply.visible_publication_for_recovery = lambda *args: True
        self.controller = types.ModuleType('research_program_controller')
        self.controller.program_runtime = lambda *args: ({'status': 'BUDGET_COMPLETE'}, {})
        modules = {m.__name__: m for m in (self.layout, self.supply, self.controller)}
        self.module_patch = patch.dict('sys.modules', modules)
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)
        def require(ok, reason):
            if not ok:
                raise ValueError('finite_allocation:' + reason)
        def object_ref(root, ref):
            if ref == self.ref:
                return self.policy
            if ref == self.program_ref:
                return {'program': 'fixture'}
            raise ValueError('unknown_reference')
        self.context = {'require': require, 'physical': lambda root, rel: root / rel,
                        'old07': lambda root: {'path': 'historical', 'sha256': '0' * 64},
                        'object_ref': object_ref, 'directory': lambda policy: self.base,
                        'verify_policy': lambda *args, **kwargs: None,
                        'legacy': types.SimpleNamespace(decode=json.loads),
                        'versions': types.SimpleNamespace(raw_file=lambda path, **kwargs: path.read_bytes()),
                        'TERMINALS': {'PROGRAM_PUBLISHED', 'HONEST_ABSTAIN', 'EXECUTION_FAILURE', 'PROPOSAL_REJECTED'},
                        'QUIESCENT': {'BUDGET_COMPLETE', 'PROGRAM_COMPLETE', 'PROGRAM_EXPIRED'},
                        'datetime': datetime, 'timezone': timezone,
                        'timestamp': datetime.fromisoformat}

    def run_candidate(self):
        return function(NEW, dict(self.context))(self.root, self.ref, self.registry)

    def test_original_rejects_qualified_layout_candidate_preserves_source(self):
        before = copy.deepcopy(self.received)
        with self.assertRaisesRegex(ValueError, 'predecessor_unsettled_request'):
            function(OLD, dict(self.context))(self.root, self.ref, self.registry)
        self.assertIsNone(self.run_candidate())
        self.assertEqual(self.received, before)

    def test_plain_round_still_works(self):
        (self.original / 'publication.json').write_text(json.dumps(self.publication))
        self.row['directory'] = self.original
        self.row.pop('correction_origin')
        self.row['decision']['source_reference'] = self.source
        self.assertIsNone(self.run_candidate())

    def test_no_qualification_is_rejected(self):
        self.layout.qualification = lambda *args: None
        with self.assertRaisesRegex(ValueError, 'correction_qualification'):
            self.run_candidate()

    def test_wrong_proxy_path_rejected(self):
        self.row['directory'] = self.folder.parent / ('9' * 64)
        with self.assertRaisesRegex(ValueError, 'correction_identity'):
            self.run_candidate()

    def test_wrong_or_missing_origin_rejected(self):
        for value in (None, {'path': 'other', 'sha256': 'b' * 64}):
            self.row['correction_origin'] = value
            with self.assertRaisesRegex(ValueError, 'correction_identity'):
                self.run_candidate()

    def test_model_reader_derivation_failure_propagates(self):
        def fail(*args):
            raise ValueError('layout_resume:derivation_trace')
        self.layout.model_for_round = fail
        with self.assertRaisesRegex(ValueError, 'derivation_trace'):
            self.run_candidate()

    def test_stale_original_source_does_not_pass_effective_decision(self):
        self.layout.model_for_round = lambda root, policy, request, received, folder: received
        with self.assertRaisesRegex(ValueError, 'predecessor_unsettled_custody'):
            self.run_candidate()

    def test_reference_conflict_rejected(self):
        self.row['decision']['source_reference'] = {**self.derived_source, 'claim_id': 'wrong'}
        with self.assertRaisesRegex(ValueError, 'predecessor_unsettled_custody'):
            self.run_candidate()

    def test_nonterminal_sequence_and_status_rejected(self):
        self.row['sequence'] = 2
        with self.assertRaisesRegex(ValueError, 'predecessor_unsettled_request'):
            self.run_candidate()
        self.row['sequence'] = 1
        self.row['decision']['status'] = 'RUNNING'
        with self.assertRaisesRegex(ValueError, 'predecessor_unsettled_request'):
            self.run_candidate()

    def test_current_pointer_mismatch_rejected(self):
        self.registry['development_supply']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'current_predecessor'):
            self.run_candidate()

    def test_publication_missing_or_conflicting_rejected(self):
        self.row['decision']['program'] = {'different': True}
        with self.assertRaisesRegex(ValueError, 'publication_identity'):
            self.run_candidate()
        self.row['decision']['program'] = self.publication
        (self.folder / 'publication.json').unlink()
        with self.assertRaisesRegex(ValueError, 'unsettled_publication'):
            self.run_candidate()

    def test_running_program_or_economic_cap_zero_rejected(self):
        self.controller.program_runtime = lambda *args: ({'status': 'RUNNING'}, {})
        with self.assertRaisesRegex(ValueError, 'program_not_quiescent'):
            self.run_candidate()
        self.controller.program_runtime = lambda *args: ({'status': 'BUDGET_COMPLETE'}, {})
        self.policy['budget']['max_economic_executions'] = 0
        with self.assertRaisesRegex(ValueError, 'predecessor_economic_cap'):
            self.run_candidate()

    def test_base_directory_cannot_claim_correction(self):
        self.row['directory'] = self.original
        with self.assertRaisesRegex(ValueError, 'unexpected_correction_origin'):
            self.run_candidate()

    def test_replay_purely_checks_no_mutation(self):
        before = copy.deepcopy((self.row, self.registry, self.policy))
        self.run_candidate()
        self.run_candidate()
        self.assertEqual((self.row, self.registry, self.policy), before)

    def test_all_other_ast_nodes_unchanged(self):
        def retained(path):
            tree = ast.parse(path.read_text())
            tree.body = [n for n in tree.body if not (isinstance(n, ast.FunctionDef)
                         and n.name == 'settled_predecessor')]
            return ast.dump(tree, include_attributes=False)
        self.assertEqual(retained(OLD), retained(NEW))


if __name__ == '__main__':
    unittest.main()
