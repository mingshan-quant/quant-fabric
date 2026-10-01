"""Registration transaction and outcome-free preview safety, local only."""
import ast
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest

import native_probe as probe
import test_transactions as transactions

e = transactions.e
HERE = Path(__file__).resolve().parent


class Registration(unittest.TestCase):
    setUp = transactions.Tests.setUp
    tearDown = transactions.Tests.tearDown

    def prepare_wait(self):
        manifest = {'worker_version': '1.1.23.108', 'package_hash': 'a'*64, 'source_hash': 'b'*64}
        (self.root/e.WORKER_MANIFEST).write_bytes(e.encoded(manifest))
        pin = e.sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
        original_build = self.api.build_task
        def build(*args):
            task = original_build(*args)
            task['params']['require_cashflow_worker_identity']['manifest_identity_hash'] = pin
            return task
        self.api.build_task = build
        self.api.identity.update(manifest_identity_hash=pin, worker_version='V1.1.23.106')
        self.api.gate.update(dispatch_eligible=False, decision='DEFER_EXTERNAL_BLOCKER', blockers=['desired_worker_version_mismatch'])

    def run_wait(self, event=None):
        return e.run(self.root, e.sha(self.original), self.new_sha, self.api, self.directory,
                     self.observer, register_wait=True, old_sha=self.old_sha, io=e.FileIO(event))

    def test_wait_registry_only_with_explicit_fixture_guard_assumption(self):
        self.prepare_wait()
        before = e.canonical_rows(self.root)
        result = self.run_wait()
        self.assertEqual(result['status'], 'REGISTERED_NATIVE_OBSERVER_NO_ADMISSION')
        self.assertTrue(result['registration_only'])
        self.assertFalse(result['admission'] or result['claim'])
        self.assertEqual(result['worker_identity']['observed_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertEqual(e.canonical_rows(self.root), before)
        self.assertEqual(result['claim_pin_guard_proof']['scope'], 'FINITE_TRANSACTION_TEST_ASSUMPTION')

    def test_real_adapter_guard_blocks_before_preview_or_intent(self):
        self.prepare_wait()
        self.api.verify_claim_pin_guard = e.NativeAPI.verify_claim_pin_guard.__get__(self.api)
        with self.assertRaisesRegex(ValueError, 'CLAIM_TASK_PIN_GUARD_UNDEPLOYED_UNVERIFIED'):
            self.run_wait()
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertFalse(self.directory.exists())

    def test_wait_manifest_change_refused(self):
        self.prepare_wait()
        (self.root/e.WORKER_MANIFEST).write_bytes(e.encoded({'worker_version': '1.1.23.108', 'source_hash': 'changed'}))
        with self.assertRaisesRegex(ValueError, 'desired_manifest_not_frozen'):
            self.run_wait()
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_wait_final_receipt_failure_restores(self):
        self.prepare_wait()
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_wait(transactions.Tests.fail_at('receipt_final:before_write'))
        self.assertEqual(caught.exception.result['status'], 'ROLLED_BACK')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)


class NativePreview(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='v4-native-', dir=HERE)
        self.root = Path(self.temp.name)
        self.task, self.expected, self.controller, self.dispatch, self.ingestion, self.preemit, self.budget = probe.fixture(self.root)
        worker = self.root/'11_packages/local-worker-client_windows_v1/local_worker_client.py'
        worker.parent.mkdir(parents=True)
        shutil.copyfile(probe.MISSION/'worker-v108/local_worker_client.py', worker)
        self.gate = sys.modules['hypothesis_execution_gate']
        self.gate.WORKER_SOURCE = worker
        def forbidden(*args, **kwargs):
            raise AssertionError('shared_cache_or_history_route_used')
        self.gate.load_or_refresh = forbidden
        self.gate.build_registries = forbidden
        self.original_refresh = forbidden
        self.original_candidates = self.gate.CANDIDATE_DIR
        self.original_load = self.controller.load
        self.api = SimpleNamespace(controller=self.controller, preview_active=False, modules={
            'hypothesis_execution_gate.py': self.gate, 'safe_task_ingestion.py': self.ingestion,
            'observer_candidate_bridge.py': sys.modules['observer_candidate_bridge'],
            'capacity_guard.py': sys.modules['capacity_guard']})
        tree = ast.parse((HERE/'enable_v7.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'NativeAPI')
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'preview')
        namespace = dict(e.__dict__, __name__='__main__')
        exec(compile(ast.Module(body=[method], type_ignores=[]), 'v4_native_preview_method', 'exec'), namespace)
        self.preview = namespace['preview']
        self.candidate = json.loads((self.root/e.REGISTRY).read_text())
        (self.root/e.ADMISSION_LOCK).touch()

    def tearDown(self):
        self.temp.cleanup()

    def files(self):
        return {str(p.relative_to(self.root)): e.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}

    def worker_denial(self):
        snapshots = {'latest_node_state': {'workers': {'local-01': {
            'worker_version': 'V1.1.23.106', 'package_hash': '6'*64, 'runtime_source_hash': '6'*64,
            'canonical_authoritative': True, 'startup_owner': 'task_scheduler_worker_host',
            'canonical_runtime_observed_at': probe.datetime.now(probe.timezone.utc).isoformat()}}},
            'manifest': {'worker_version': '1.1.23.108', 'package_hash': self.expected['package_hash'],
                         'source_hash': self.expected['source_hash']},
            'topology': {'active_worker_nodes': ['local-01']}, 'intervention': {}, 'durable': {}}
        def dispatch(node, **kwargs):
            return self.dispatch.evaluate_worker_dispatch(node, root=self.root, snapshots=snapshots, **kwargs)
        self.ingestion.evaluate_worker_dispatch = dispatch

    def test_actual_v7_preemit_and_nonworker_checks_pass_without_shared_io(self):
        self.worker_denial()
        before = self.files()
        self.preview(self.api, self.task, self.root, self.candidate, waiting=True)
        self.assertEqual(self.api.last_preview['pre_emit'], 'PASS')
        self.assertEqual(self.api.last_preview['ingestion'], 'WORKER_ONLY_DENY')
        self.assertEqual(self.api.last_preview['nonworker_semantics'], 'PASS')
        self.assertEqual(self.api.last_preview['capacity'], 'PASS')
        self.assertEqual(before, self.files())
        self.assertIs(self.gate.load_or_refresh, self.original_refresh)
        self.assertIs(self.gate.CANDIDATE_DIR, self.original_candidates)
        self.assertIs(self.controller.load, self.original_load)

    def test_fee_lineage_task_refused_without_history_read(self):
        task = copy.deepcopy(self.task)
        task['task_type'] = 'freqtrade_fee_sensitivity'
        before = self.files()
        with self.assertRaisesRegex(ValueError, 'private_preview_only_root_baseline'):
            self.preview(self.api, task, self.root, self.candidate, waiting=True)
        self.assertEqual(before, self.files())
        self.assertIs(self.gate.load_or_refresh, self.original_refresh)

    def test_inline_artifact_mutation_rejected(self):
        task = copy.deepcopy(self.task)
        task['params']['strategy_file_content'] += '\n# changed\n'
        with self.assertRaisesRegex(ValueError, 'pre_emit_not_pass'):
            self.preview(self.api, task, self.root, self.candidate, waiting=True)
        self.assertIs(self.controller.load, self.original_load)

    def test_combined_current_desired_gates(self):
        for case in ['106', 'offline', 'mutated108_source', 'mutated108_package', 'missing_native_cap']:
            with self.subTest(case=case):
                self.assertFalse(probe.combined_claim(self.root, self.task, self.expected, case)['claim_boundary_reached'])
        self.assertTrue(probe.combined_claim(self.root, self.task, self.expected, 'legitimate108')['claim_boundary_reached'])

    @unittest.expectedFailure
    def test_OPEN_NATIVE_BUG_task_pin_identity_must_survive_desired_revision(self):
        result = probe.combined_claim(self.root, self.task, self.expected, 'desired_and_runtime_changed_after_registration')
        self.assertFalse(result['claim_boundary_reached'], 'OPEN BUG: wrong frozen task identity reaches native claim; Anscombe fix not integrated')


if __name__ == '__main__':
    unittest.main(verbosity=2)
