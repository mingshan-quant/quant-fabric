"""Run the frozen route against rebased Main ingestion, preserving its guards."""
import ast
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

import test_native_route as fixture

BASE = Path(__file__).resolve().parents[1]
HANDOFF = BASE / 'handoff-20260909-0925'
SOURCE = HANDOFF / 'rebased/safe_task_ingestion.py'
spec = importlib.util.spec_from_file_location('safe_task_ingestion', SOURCE)
current = importlib.util.module_from_spec(spec)
spec.loader.exec_module(current)
sys.modules['safe_task_ingestion'] = current
fixture.ingestion = current
capacity_spec = importlib.util.spec_from_file_location('capacity_guard', HANDOFF / 'main-baseline/capacity_guard.py')
capacity = importlib.util.module_from_spec(capacity_spec)
capacity_spec.loader.exec_module(capacity)
sys.modules['capacity_guard'] = capacity


class CurrentMainRoute(fixture.NativeRoute):
    def setUp(self):
        super().setUp()
        self.capacity_sample = {'at': 1700000000, 'device': 1, 'total_bytes': 100 * 1024**3,
            'used_bytes': 20 * 1024**3, 'available_bytes': 80 * 1024**3,
            'inodes': 10000000, 'free_inodes': 8000000, 'recovery_floor_bytes': 4 * 1024**3}
        self.use_patch(capacity, 'sample', lambda root: self.capacity_sample)
        for name in ('safe_task_ingestion.py', 'observer_candidate_bridge.py'):
            shutil.copy2(HANDOFF / 'rebased' / name, self.root / '10_scripts' / name)
        policy = fixture.g.read_json(self.root / fixture.a.POLICY)
        policy['code_sha256'].update({name: fixture.g.sha(self.root / '10_scripts' / name)
            for name in ('safe_task_ingestion.py', 'observer_candidate_bridge.py')})
        fixture.dump(self.root / fixture.a.POLICY, policy)

    def test_recovery_normalization_keeps_idle_and_closed_flags_guard(self):
        requested_idle, validated = [], []
        def dispatch(*args, **kwargs):
            requested_idle.append(kwargs.get('require_idle'))
            return {'dispatch_eligible': True, 'blockers': []}
        def custody(rec, root):
            validated.append(True)
            if rec['params'].get('live_forbidden') is not True or rec['params'].get('deploy_forbidden') is not True:
                raise ValueError('fixture_recovery_closed_flags_missing')
        module = fixture.stub('original_export_custody', validate_recovery_task=custody)
        task = {'task_id': 'fixture-original-export-recovery', 'task_type': 'freqtrade_original_export_recovery',
                'target_node': 'local-01', 'params': {}}
        with patch.object(current, 'evaluate_worker_dispatch', dispatch):
            with self.assertRaisesRegex(ValueError, 'recovery_closed_flags_missing'):
                current.normalize_task(task, 'fixture', False)
        self.assertTrue(validated)
        self.assertIs(requested_idle[0], True)
        self.assertNotIn('live_forbidden', task['params'])

    def test_rebase_preserves_main_recovery_statements(self):
        baseline = ast.parse((HANDOFF / 'main-baseline/safe_task_ingestion.py').read_text())
        updated = ast.parse(SOURCE.read_text())
        original = next(n for n in baseline.body if isinstance(n, ast.FunctionDef) and n.name == 'normalize_task')
        preserved = next(n for n in updated.body if isinstance(n, ast.FunctionDef) and n.name == 'normalize_task')
        self.assertEqual(ast.dump(original, include_attributes=False), ast.dump(preserved, include_attributes=False))
        guard = next(n for n in updated.body if isinstance(n, ast.FunctionDef) and n.name == 'validate_task_semantics')
        text = ast.unparse(guard)
        self.assertIn('validate_recovery_task(rec, ROOT)', text)
        self.assertIn("validate_development(ROOT, rec)['status']", text)

    def test_native_capacity_rejection_survives_development_hook(self):
        task = self.publish()
        fixture.gate.annotate_task(task)
        self.capacity_sample.update(used_bytes=97 * 1024**3, available_bytes=3 * 1024**3)
        result = current.ingest_tasks([task], write_evidence=False)
        self.assertFalse(result['manifest']['ingested'])
        self.assertIn('capacity_admission_blocked', [e['error'] for e in result['manifest']['errors']])
        self.assertFalse(result['manifest']['canonical_transaction'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
