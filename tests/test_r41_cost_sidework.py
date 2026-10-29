"""Optional cost IO cannot replace original feedback/upload; no real credentials."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
P = (ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'
sys.path.insert(0, str(P))
import supply_core as S
spec = importlib.util.spec_from_file_location('cost_loop_candidate', P/'loop.py')
L = importlib.util.module_from_spec(spec);spec.loader.exec_module(L)


class Sidework(unittest.TestCase):
    def run_tick(self, effect):
        rows, calls = [], []
        feedback = {'state': 'ORIGINAL_FEEDBACK_OK', 'old11_unchanged': True}
        modules = {
            'refresh_hub_status': SimpleNamespace(refresh=lambda *a, **kw: {'original': True}),
            'consume_feedback': SimpleNamespace(consume=lambda *a: feedback),
            'pack_new': SimpleNamespace(upload_once=lambda *a: calls.append('full-upload') or {'ok': True}),
            'result_delivery': SimpleNamespace(upload_once=lambda *a: calls.append('light-upload') or {'ok': True}),
        }
        if effect != 'missing':
            def costs(*args):
                calls.append('cost-receive')
                if isinstance(effect, Exception):
                    raise effect
                return effect
            modules['consume_cost_observation'] = SimpleNamespace(consume=costs)
        else:
            modules['consume_cost_observation'] = None
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, modules), \
                patch.object(S, 'observe', side_effect=lambda root, **kw: rows.append(kw)):
            L.SideWork(directory).tick()
        return rows, calls, feedback

    def test_cost_failure_preserves_original_feedback_and_both_uploads(self):
        for effect in ('missing', ValueError('synthetic-cost-failure')):
            with self.subTest(effect=type(effect).__name__):
                rows, calls, expected = self.run_tick(effect)
                self.assertEqual(rows[0], {'hub_feedback': expected})
                self.assertEqual(rows[1]['cost_feedback']['state'], 'COST_BRANCH_WAIT')
                self.assertFalse(rows[1]['cost_feedback']['blocks_original_research'])
                self.assertEqual(calls[-2:], ['full-upload', 'light-upload'])
                self.assertEqual(len([x for x in rows if 'hub_feedback' in x]), 1)

    def test_reception_does_not_mark_application_or_schedule_work(self):
        value = {'state': 'COST_RECEIVED_WAITING', 'received': 1, 'applied': 0,
                 'blocks_original_research': False}
        rows, calls, feedback = self.run_tick(value)
        self.assertEqual(rows[0], {'hub_feedback': feedback})
        self.assertEqual(rows[1], {'cost_feedback': value})
        self.assertEqual(calls, ['cost-receive', 'full-upload', 'light-upload'])

    def test_cost_status_and_failure_status_write_errors_do_not_block_uploads(self):
        rows, calls = [], []
        def observe(root, **value):
            if 'cost_feedback' in value:
                raise OSError('synthetic-cost-partition-write')
            rows.append(value)
        modules = {
            'refresh_hub_status': SimpleNamespace(refresh=lambda *a, **k: {}),
            'consume_feedback': SimpleNamespace(consume=lambda *a: {'old11': 'UNCHANGED'}),
            'consume_cost_observation': SimpleNamespace(consume=lambda *a: {'received': 1, 'applied': 0}),
            'pack_new': SimpleNamespace(upload_once=lambda *a: calls.append('full-upload') or {}),
            'result_delivery': SimpleNamespace(upload_once=lambda *a: calls.append('light-upload') or {}),
        }
        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules, modules), \
                patch.object(S, 'observe', side_effect=observe):
            L.SideWork(root).tick()
        self.assertEqual(calls, ['full-upload', 'light-upload'])
        self.assertEqual(rows[0], {'hub_feedback': {'old11': 'UNCHANGED'}})
        self.assertFalse(any('cost_feedback' in row for row in rows))


if __name__ == '__main__':
    unittest.main()
