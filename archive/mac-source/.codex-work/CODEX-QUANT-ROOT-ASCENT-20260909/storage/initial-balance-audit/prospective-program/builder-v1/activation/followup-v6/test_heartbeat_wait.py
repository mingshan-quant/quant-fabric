"""Three targeted WAIT vocabulary tests; no live auth, claim or registry write."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
INPUTS = HERE.parent/'followup-v4/inputs'
MISSION = HERE.parents[5]


def load(name, path, expected=None):
    raw = path.read_bytes()
    if expected is not None:
        assert hashlib.sha256(raw).hexdigest() == expected
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e = load('activation_v6', HERE/'enable_v7.py')
old = load('activation_v5', HERE.parent/'followup-v5/enable_v7.py',
           '118ae195f50eed282854baf1d5c1198c1a700f1c8de02de34ba9e272cbc5bde4')
native = load('native_dispatch', INPUTS/'10_scripts/worker_dispatch_gate.py',
              'b3559a151358afa66ee489f51eca472a49790e212da2bd557833e4eb1f2ddfad')


class HeartbeatWait(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='wait-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        path = INPUTS/'11_packages/research_programs/carry-cashflow-development-20260909-v7/baseline.task.json'
        raw = e.read(path, 'd6670a384783c8f3cb16235f354325818285d76b22700104cacbccbb0586cda0')
        self.task = json.loads(raw)
        self.assertEqual(self.task['task_type'], 'freqtrade_min_backtest')
        self.assertEqual(self.task['required_capabilities'], ['freqtrade_structured_backtest',
            'freqtrade_trade_cashflow_evidence_v1', 'freqtrade_native_execution_conformance_v1123_108'])
        manifest = e.read(MISSION/'worker-v108/local-worker-client_windows_v1_v108_manifest.json')
        target = self.root/e.WORKER_MANIFEST
        target.parent.mkdir(parents=True)
        target.write_bytes(manifest)
        self.now = datetime.now(timezone.utc)
        worker = {'worker_version': 'V1.1.23.106', 'package_hash': '6'*64, 'runtime_source_hash': '6'*64,
            'canonical_authoritative': True, 'startup_owner': 'task_scheduler_worker_host',
            'canonical_runtime_observed_at': (self.now-timedelta(minutes=10)).isoformat(),
            'capabilities': self.task['required_capabilities'][:2]}
        self.snapshots = {'manifest': json.loads(manifest),
            'latest_node_state': {'workers': {'local-01': worker}},
            'topology': {'active_worker_nodes': ['local-01']}, 'intervention': {},
            'durable': {'workers': {'local-01': {'blockers': ['heartbeat_stale']}}}}
        self.calls = []
        def dispatch(node, **kwargs):
            self.assertEqual(node, 'local-01')
            self.assertEqual(kwargs['task_type'], self.task['task_type'])
            self.assertEqual(kwargs['required_capabilities'], self.task['required_capabilities'])
            self.assertEqual(kwargs['required_version'], 'V1.1.23.108')
            self.assertEqual(kwargs['task_risk_class'], 'RESEARCH_EXECUTION')
            self.assertTrue(kwargs['require_idle'])
            result = native.evaluate_worker_dispatch(node, snapshots=self.snapshots, observed_at=self.now, **kwargs)
            self.calls.append(copy.deepcopy(result))
            return result
        self.api = SimpleNamespace(modules={'worker_dispatch_gate.py': SimpleNamespace(evaluate_worker_dispatch=dispatch)})
        self.api.worker_gate = e.NativeAPI.worker_gate.__get__(self.api)

    def test_actual_native_full_baseline_blockers_permit_wait_never_allow(self):
        before = copy.deepcopy(self.task)
        with self.assertRaisesRegex(ValueError, 'registration_wait_requires_worker_only_blockers'):
            old.wait_worker_check(self.api, self.task, self.root)
        result = e.wait_worker_check(self.api, self.task, self.root)
        expected = ['heartbeat_stale', 'desired_worker_version_mismatch', 'desired_package_hash_mismatch',
            'desired_runtime_source_hash_mismatch', 'required_worker_version_below_minimum',
            'missing_capabilities:freqtrade_native_execution_conformance_v1123_108', 'canonical_runtime_stale']
        self.assertEqual(result['observed_blockers'], expected)
        self.assertEqual(result['observed_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertTrue(result['registration_is_not_readiness'])
        self.assertFalse(self.calls[-1]['dispatch_eligible'])
        self.assertEqual(self.calls[0], self.calls[1])
        self.assertEqual(self.task, before)
        self.assertFalse((self.root/e.REGISTRY).exists())

    def test_stale_plus_native_governance_remains_refused(self):
        self.snapshots['intervention'] = {'nodes': {'local-01': {'status': 'ADMIN_RECOVERY_REQUIRED'}}}
        with self.assertRaisesRegex(ValueError, 'registration_wait_requires_worker_only_blockers'):
            e.wait_worker_check(self.api, self.task, self.root)
        self.assertIn('administrator_recovery_required', self.calls[-1]['blockers'])
        self.assertIn('heartbeat_stale', self.calls[-1]['blockers'])

    def test_stale_plus_auth_or_unknown_reason_remains_refused(self):
        # Negative fixture markers, not claims about an authentication receipt.
        for marker in ('authentication_required', 'credential_missing', 'unknown_wait_reason'):
            with self.subTest(marker=marker):
                self.snapshots['durable']['workers']['local-01']['blockers'] = ['heartbeat_stale', marker]
                with self.assertRaisesRegex(ValueError, 'registration_wait_requires_worker_only_blockers'):
                    e.wait_worker_check(self.api, self.task, self.root)
                self.assertIn(marker, self.calls[-1]['blockers'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
