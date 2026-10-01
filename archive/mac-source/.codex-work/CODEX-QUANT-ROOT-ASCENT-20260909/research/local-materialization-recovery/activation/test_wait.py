"""Original fifteen tests plus six bounded WAIT boundaries, real native gate."""
import copy
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import test_activation as original
import activate_v9_wait as successor
import wait_policy as wait

HERE = Path(__file__).resolve().parent
original.a.require(original.a.sha((HERE / 'test_activation.py').read_bytes()) ==
                   '981a216edfe0aef8b31a470d767347af887445cd785ca6075341ef653ba34053', 'original_test_changed')
original.a = successor
native = successor.load_module('pinned_native_wait_gate', original.past.NATIVE / 'worker_dispatch_gate.py',
                               successor.PINS['worker_dispatch_gate.py'])
NOW = datetime(2026, 9, 9, 18, 14, tzinfo=timezone.utc)


class WaitTests(original.Tests):
    def setUp(self):
        super().setUp()
        self.f = self.fixture()
        self.root = self.f.root
        self.task = json.loads((original.AREA / 'direction_control_repair.task.json').read_bytes())
        self.manifest = (original.D / 'worker-v109/local-worker-client_windows_v1_v109_manifest.json').read_bytes()
        self.write(wait.MANIFEST_PATH, self.manifest)
        self.write('14_ledgers/worker_upgrade_intervention_state.json', {'nodes': {}})
        self.write('14_ledgers/durable_worker_autonomy_state.json', {'status': 'DURABLE_AUTONOMY_PROVEN', 'workers': {}})
        self.write('09_configs/quant_fabric_topology_v1.json', {'retired_worker_nodes': []})
        self.worker = {'canonical_authoritative': True, 'worker_version': 'V1.1.23.108',
            'package_hash': wait.OLD_WORKER['package_hash'], 'runtime_source_hash': wait.OLD_WORKER['source_hash'],
            'manifest_identity_hash': wait.OLD_WORKER['manifest_identity_hash'],
            'runtime_instance_id': 'isolated-generation', 'startup_owner': 'task_scheduler_worker_host',
            'canonical_runtime_observed_at': '2026-09-09T18:01:00Z',
            'capabilities': [c for c in self.task['required_capabilities'] if c != successor.CAP]}
        self.save_worker()
        self.dispatch = SimpleNamespace(evaluate_worker_dispatch=lambda *args, **kwargs:
                                         native.evaluate_worker_dispatch(*args, **kwargs, observed_at=NOW))

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())

    def save_worker(self):
        self.write('14_ledgers/latest_node_state.json', {'workers': {'local-01': self.worker}})

    def check(self, dispatch=None):
        return wait.check_wait(dispatch or self.dispatch, self.task, self.root, original.past.old.read)

    def changed_gate(self, **updates):
        def evaluate(*args, **kwargs):
            result = self.dispatch.evaluate_worker_dispatch(*args, **kwargs)
            result.update(updates)
            return result
        return SimpleNamespace(evaluate_worker_dispatch=evaluate)

    def test_wait01_only_native_defer_not_allow_deny_or_empty(self):
        proof = self.check()
        self.assertEqual(proof['registration_state'], 'WAIT')
        self.assertEqual(proof['native_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertIs(proof['dispatch_eligible'], False)
        for updates in ({'decision': 'ALLOW'}, {'decision': 'DENY'}, {'decision': 'DEFER'},
                        {'dispatch_eligible': True}, {'blockers': []}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.check(self.changed_gate(**updates))

    def test_wait02_auth_governance_unknown_and_inflight_update_deny(self):
        for blocker in ('canonical_runtime_not_authoritative', 'untrusted_runtime_identity_conflict',
                        'authentication_failed', 'administrator_recovery_required',
                        'governance_source_missing', 'unknown_blocker', 'canonical_capabilities_missing'):
            with self.subTest(blocker=blocker), self.assertRaises(ValueError):
                self.check(self.changed_gate(blockers=['canonical_runtime_stale', blocker]))
        self.worker.update(current_task='isolated-native-updater', current_claim_id='isolated-update-claim')
        self.save_worker()
        with self.assertRaisesRegex(ValueError, 'wait_only_known_native_defer'):
            self.check()

    def test_wait03_exact_known108_or109_canonical_pins_only(self):
        before = copy.deepcopy(self.worker)
        for key, value in [('worker_version', 'V1.1.23.107'), ('package_hash', '0' * 64),
                           ('runtime_source_hash', successor.WORKER['source_hash']),
                           ('manifest_identity_hash', None), ('runtime_instance_id', ''),
                           ('startup_owner', 'unknown')]:
            self.worker = dict(before, **{key: value})
            self.save_worker()
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
        self.worker = dict(before, worker_version='V1.1.23.109', package_hash=successor.WORKER['package_hash'],
                           runtime_source_hash=successor.WORKER['source_hash'],
                           manifest_identity_hash=successor.WORKER['manifest_identity_hash'])
        self.save_worker()
        self.assertEqual(self.check()['registration_state'], 'WAIT')

    def test_wait04_exact_desired109_publication_and_gate_binding(self):
        self.write(wait.MANIFEST_PATH, self.manifest + b'\n')
        with self.assertRaises(ValueError):
            self.check()
        self.write(wait.MANIFEST_PATH, self.manifest)
        for update in ({'source_hashes': {'manifest': '0' * 64}}, {'desired_identity': {}},
                       {'desired_identity': {'worker_version': '1.1.23.108'}}):
            with self.assertRaises(ValueError):
                self.check(self.changed_gate(**update))
        self.task['params']['require_cashflow_worker_identity'] = wait.OLD_WORKER
        with self.assertRaises(ValueError):
            self.check()

    def test_wait05_only_expected_compact_capability_gap(self):
        self.assertIn('missing_capabilities:' + successor.CAP, self.check()['blockers'])
        before = copy.deepcopy(self.worker)
        self.worker['capabilities'] = self.worker['capabilities'][1:]
        self.save_worker()
        with self.assertRaises(ValueError):
            self.check()
        self.worker = dict(before, capabilities=[])
        self.save_worker()
        with self.assertRaises(ValueError):
            self.check()

    def test_wait06_recheck_generation_and_strict_default_receipt_truth(self):
        proof = self.check()
        with self.assertRaises(ValueError):
            successor.check_worker(self.dispatch, self.task, self.root)
        self.worker['runtime_instance_id'] = 'changed-generation'
        self.save_worker()
        with self.assertRaisesRegex(ValueError, 'wait_generation_or_blockers_changed'):
            wait.recheck_wait(self.dispatch, self.task, self.root, original.past.old.read, proof)
        self.worker['runtime_instance_id'] = 'isolated-generation'
        self.save_worker()
        wait.recheck_wait(self.dispatch, self.task, self.root, original.past.old.read, proof)
        self.f.intent.update(wait.wait_fields(proof), registration_wait=True)
        self.f.io = wait.WaitReceiptIO(self.f.io, self.f.old, proof)
        self.f.run()
        self.f.work()
        self.f.recover(True)
        receipt = json.loads((self.f.out / 'receipt.json').read_bytes())
        self.assertEqual(receipt['worker_registration_state'], 'WAIT')
        self.assertEqual(receipt['native_worker_gate_observation']['native_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertFalse(receipt['admission'] or receipt['claim'] or receipt['enqueue'])
        self.assertEqual(self.f.installs, ['after'])


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(original.Tests),
        unittest.TestSuite(WaitTests(name) for name in sorted(WaitTests.__dict__) if name.startswith('test_wait'))])
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    files = {name: successor.sha((HERE / name).read_bytes()) for name in (
        'activate_v9.py', 'activate_v9_wait.py', 'wait_policy.py', 'transaction_core_v2.py', 'test_activation.py', 'test_wait.py')}
    print(json.dumps({'schema': 'local_v9_register_wait_successor_tests_v1',
        'observed_at_utc': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
        'passed': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
        'files': files, 'desired_manifest_sha256': wait.MANIFEST_SHA,
        'strict_preimage_receipt_sha256': successor.sha((HERE / 'TEST_RECEIPT.json').read_bytes()),
        'output': output.getvalue(), 'scope': 'original15 plus six WAIT boundaries; real pinned native gate on isolated snapshots',
        'canonical_writes': 0, 'network_calls': 0, 'production_main_executed': False,
        'enqueue': False, 'formal_acceptance': False}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
