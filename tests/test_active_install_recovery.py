"""Replay the actual API recovery function without API imports or side effects."""
import ast
import fcntl
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock


class TerminalPath(Exception):
    pass


class ActiveInstallRecoveryTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / 'runtime/api/main.py'
        node = next(n for n in ast.parse(source.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'recover_stale_current_task_if_needed')
        self.now = datetime.now(timezone.utc)
        self.task = {'task_id': 'fixed-install', 'task_type': 'install_freqtrade_native_windows',
                     'status': 'running', 'running_at': (self.now-timedelta(seconds=657)).isoformat(),
                     'params': {}, 'lease_fencing_required': True, 'claim_id': 'original-claim',
                     'lease_expires_at': (self.now+timedelta(seconds=880)).isoformat()}
        self.truth = {'release_current_task': False, 'has_result': False, 'has_evidence': False}
        self.result = {}
        self.has_evidence = False
        self.write = Mock(side_effect=TerminalPath)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.state = {'current_task': 'fixed-install', 'heartbeat_ok': True}
        self.ns = {'datetime': datetime, 'timezone': timezone, 'uuid': __import__('uuid'),
                   'fcntl': fcntl, 'TASK_CLAIM_LOCK': Path(scratch.name) / 'task_claim.lock',
                   'PROJECT_ROOT': Path(scratch.name), 'v8_project_pending': lambda **kw: None,
                   'worker_state_info': lambda node: dict(self.state),
                   'parse_iso': lambda s: datetime.fromisoformat(s) if s else None,
                   'latest_task_states': lambda: {'fixed-install': self.task},
                   'task_completion_truth': lambda *a: self.truth,
                   'latest_result_time': lambda *a: None,
                   'latest_evidence_time': lambda *a: None,
                   'task_latest_result': lambda *a: self.result,
                   'task_has_evidence': lambda *a: self.has_evidence,
                   'INSTALL_TASK_TYPES': {'install_freqtrade_native_windows'},
                   'STALE_CURRENT_TASK_SECONDS': 600,
                   'write_recovery_evidence': self.write}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), self.ns)

    def invoke(self):
        return self.ns['recover_stale_current_task_if_needed'](
            'local-01', {'current_task': 'fixed-install', 'heartbeat_ok': True})

    def held(self):
        self.assertIsNone(self.invoke())
        self.write.assert_not_called()

    def test_exact_live_lease_counterexample_without_result(self):
        self.task['params'] = {'versioned_upgrade': {'attempt_id': 'onsite-001'}}
        self.held()

    def test_type_alone_is_not_prior_success(self):
        for k in ('lease_fencing_required', 'claim_id', 'lease_expires_at'):
            self.task.pop(k)
        self.held()

    def test_each_claim_indicator_blocks_heuristic_even_with_prior_evidence(self):
        self.has_evidence = True
        original = dict(self.task)
        for indicator in ('lease_fencing_required', 'claim_id', 'lease_expires_at'):
            self.task = {k: v for k, v in original.items()
                         if k not in ('lease_fencing_required', 'claim_id', 'lease_expires_at') or k == indicator}
            with self.subTest(indicator=indicator):
                self.held()

    def test_expired_lease_is_not_child_process_termination(self):
        self.task['lease_expires_at'] = (self.now-timedelta(seconds=10)).isoformat()
        self.has_evidence = True
        self.held()

    def test_versioned_install_without_fence_cannot_use_legacy_heuristic(self):
        for k in ('lease_fencing_required', 'claim_id', 'lease_expires_at'):
            self.task.pop(k)
        self.task['params'] = {'versioned_upgrade': {}}
        self.has_evidence = True
        self.held()

    def test_real_terminal_truth_still_releases_fenced_claim(self):
        self.truth = {'release_current_task': True, 'truth_source': 'result',
                      'release_status': 'completed'}
        with self.assertRaises(TerminalPath):
            self.invoke()
        self.assertEqual(self.write.call_args.kwargs['evidence_type'], 'current_task_terminal_release')

    def test_legacy_unfenced_known_residual_behavior_preserved(self):
        for k in ('lease_fencing_required', 'claim_id', 'lease_expires_at'):
            self.task.pop(k)
        self.has_evidence = True
        with self.assertRaises(TerminalPath):
            self.invoke()
        self.assertEqual(self.write.call_args.kwargs['evidence_type'], 'stale_current_task_recovery')

    def test_noninstall_is_not_heuristic_release(self):
        for k in ('lease_fencing_required', 'claim_id', 'lease_expires_at'):
            self.task.pop(k)
        self.task['task_type'] = 'freqtrade_min_backtest'
        self.has_evidence = True
        self.held()


if __name__ == '__main__':
    unittest.main()
