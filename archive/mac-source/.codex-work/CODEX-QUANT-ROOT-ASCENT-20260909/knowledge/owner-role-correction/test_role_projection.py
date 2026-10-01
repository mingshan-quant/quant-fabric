"""Existing projection behavior plus the successor's explicit history text."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
KNOWLEDGE = HERE.parent
sys.path.insert(0, str(HERE / 'candidate'))
from qf_knowledge_publication import contract
sys.modules['publication_contract'] = contract
spec = importlib.util.spec_from_file_location('original_projection_tests', HERE / 'fixtures/test_original.py')
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)
import observer_knowledge_projection as candidate

original.k = candidate
original.c = contract
original.HERE = HERE / 'candidate'


class ProjectionRegression(original.ProjectionTests):
    def test_real_shapes_and_main_engineering_history(self):
        projection = self.project()
        self.assertEqual(projection['payload']['program_state_status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        self.assertEqual(self.commit()['revision'], 2)
        raw = (self.out / 'latest_handoff.md').read_text()
        self.assertIn('Hermes belongs to cloud-hub-01, not local-01', raw)
        self.assertIn('zero qualifying', raw)
        self.assertIn('not self-accepted', raw)
        self.assertIn('not the current queue', raw)
        self.assertEqual(original.c.load_projection(self.out / 'publication.json')[0]['revision'], 2)

    def test_old_context_transaction_recovers_before_new_context(self):
        old = self.project()
        old['payload']['schema'] = 'quant-knowledge-status-projection/v1'
        for key in candidate.V2_KEYS:
            old['payload'].pop(key)
        old['payload']['main_context_version'] = '20260909-carry-pre-engine-failure-v1'
        old['semantic_sha256'] = candidate.semantic_sha(old['payload'])

        def fault(stage):
            if stage == 'after_document':
                raise RuntimeError('old renderer interrupted')

        with self.assertRaises(RuntimeError):
            candidate.commit_projection(self.out, old, fault)
        result = self.commit()
        self.assertTrue(result['recovered_transaction'])
        self.assertEqual(result['revision'], 3)
        self.assertIn('normally off', (self.out / 'latest_handoff.md').read_text())
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')


class RoleBoundaryTests(unittest.TestCase):
    def test_all_functions_and_imports_are_unchanged(self):
        before = ast.parse((HERE / 'fixtures/original_runtime.py').read_text())
        after = ast.parse((HERE / 'candidate/observer_knowledge_projection.py').read_text())
        kinds = (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)
        self.assertEqual([ast.dump(n) for n in before.body if isinstance(n, kinds)],
                         [ast.dump(n) for n in after.body if isinstance(n, kinds)])

    def test_old_contexts_remain_readable(self):
        self.assertIn('07:12 UTC', candidate.MAIN_HISTORY['20260909-carry-pre-engine-failure-v1'])
        self.assertIn('pandas ms/us', candidate.MAIN_HISTORY['20260909-worker104-indicator-compat-v2'])
        self.assertEqual(len(candidate.MAIN_HISTORY), 3)

    def test_no_unread_r2_or_runtime_or_acceptance_claim(self):
        text = candidate.MAIN_HISTORY[candidate.CURRENT_MAIN_CONTEXT]
        for phrase in ('not a fresh liveness attestation', 'not self-accepted',
                       'were not read', 'not a new independent', 'normally off'):
            self.assertIn(phrase, text)
        self.assertNotIn('R2 accepted', text)

    def test_frozen_evidence_reference_matches_local(self):
        mission = KNOWLEDGE.parent
        expected = {
            'closure_S1_manifest.json': '3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d',
            'research/original-recompute-20260909T110317Z.json': '6db433e4663c435c48d7c4d3e9baaff9cc93e7e8867ce2fd4057ae37f71d8c75',
        }
        for relative, digest in expected.items():
            path = HERE / Path(relative).name if relative.startswith('research/') else mission / relative
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)


if __name__ == '__main__':
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(ProjectionRegression),
        unittest.defaultTestLoader.loadTestsFromTestCase(RoleBoundaryTests),
    ])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'tests_run': result.testsRun, 'failures': len(result.failures),
              'errors': len(result.errors), 'skipped': len(result.skipped),
              'success': result.wasSuccessful(), 'scope': 'builder isolated projection behavior, not independent acceptance',
              'changed_test_expectations': ['current history text', 'new text after old interrupted transaction'],
              'candidate_sha256': hashlib.sha256((HERE / 'candidate/observer_knowledge_projection.py').read_bytes()).hexdigest()}
    report['input_sha256'] = {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in [Path(__file__), HERE / 'fixtures/test_original.py',
                                       HERE / 'fixtures/original_runtime.py',
                                       HERE / 'candidate/qf_knowledge_publication/contract.py',
                                       HERE / 'candidate/runtime/final-observer-stage.json']}
    report['subprocess_tests_use_candidate_directory'] = original.HERE == HERE / 'candidate'
    (HERE / 'test_results-current.json').write_text(json.dumps(report, indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
