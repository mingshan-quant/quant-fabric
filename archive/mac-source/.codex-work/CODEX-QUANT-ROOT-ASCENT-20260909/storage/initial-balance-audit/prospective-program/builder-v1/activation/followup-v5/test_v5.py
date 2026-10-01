"""Only v5 source verification and its existing registry transaction boundary."""
import ast
import copy
import json
from pathlib import Path
import unittest

import test_transactions as transactions

e = transactions.e
HERE = Path(__file__).resolve().parent
GUARD = HERE.parents[5]/'research/task-execution-pin-guard'
GUARD_RECEIPT_SHA = '1a0983bdf785a7825d6e1af560796ca194e12a35928eae714298fa8467bc4a9f'


class Verifier(unittest.TestCase):
    setUp = transactions.Tests.setUp
    tearDown = transactions.Tests.tearDown

    def prepare(self, source='candidate_main.py'):
        self.api.pins = {}
        self.api.check_modules = e.NativeAPI.check_modules.__get__(self.api)
        self.api.verify_claim_pin_guard = e.NativeAPI.verify_claim_pin_guard.__get__(self.api)
        path = self.root/e.CLAIM_API_PATH
        path.parent.mkdir(parents=True)
        path.write_bytes(e.read(GUARD/source))
        manifest = {'worker_version': '1.1.23.108', 'package_hash': 'a'*64, 'source_hash': 'b'*64}
        (self.root/e.WORKER_MANIFEST).write_bytes(e.encoded(manifest))
        identity = e.sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
        build = self.api.build_task
        def task(*args):
            value = build(*args)
            value['params']['require_cashflow_worker_identity']['manifest_identity_hash'] = identity
            return value
        self.api.build_task = task
        self.api.identity.update(manifest_identity_hash=identity, worker_version='V1.1.23.106')
        self.api.gate.update(dispatch_eligible=False, decision='DEFER_EXTERNAL_BLOCKER', blockers=['desired_worker_version_mismatch'])

    def run_wait(self, event=None):
        return e.run(self.root, e.sha(self.original), self.new_sha, self.api, self.directory,
                     self.observer, register_wait=True, old_sha=self.old_sha, io=e.FileIO(event))

    def test_exact_candidate_registration_is_not_admission_or_live_service_proof(self):
        self.prepare()
        before = e.canonical_rows(self.root)
        result = self.run_wait()
        self.assertEqual(result['status'], 'REGISTERED_NATIVE_OBSERVER_NO_ADMISSION')
        proof = result['claim_pin_guard_proof']
        self.assertEqual(proof['api_sha256'], e.CLAIM_API_SHA256)
        self.assertEqual((proof['entry_guard_line'], proof['atomic_guard_line']), (3685, 2079))
        self.assertEqual(proof['running_service_identity'], 'MAIN_EXTERNAL_DEPLOYMENT_RECEIPT_REQUIRED')
        self.assertFalse(proof['api_imported'] or result['admission'] or result['claim'])
        self.assertEqual(result['worker_identity']['observed_decision'], 'DEFER_EXTERNAL_BLOCKER')
        self.assertEqual(e.canonical_rows(self.root), before)

    def test_ee31_preimage_fails_before_preview_and_intent(self):
        self.prepare('preimage_main.py')
        with self.assertRaisesRegex(ValueError, 'CAS:main.py'):
            self.run_wait()
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)
        self.assertFalse(self.directory.exists())

    def test_source_removed_guard_comment_only_or_symlink_never_pass(self):
        self.prepare()
        path = self.root/e.CLAIM_API_PATH
        original = path.read_bytes()
        for raw in (b'# task_declared_runtime_pin_blockers\n', original.replace(b'pin_blockers = task_declared_runtime_pin_blockers', b'pin_blockers = removed_guard', 1)):
            path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'CAS:main.py'):
                self.run_wait()
            self.assertFalse(self.directory.exists())
        path.unlink()
        path.symlink_to(GUARD/'candidate_main.py')
        with self.assertRaisesRegex(ValueError, 'regular_file_required'):
            self.run_wait()

    def test_source_drift_during_preview_blocks_before_intent(self):
        self.prepare()
        self.api.preview_hook = lambda: (self.root/e.CLAIM_API_PATH).write_bytes(b'# drift\n')
        with self.assertRaisesRegex(ValueError, 'CAS:main.py'):
            self.run_wait()
        self.assertFalse((self.directory/'intent.json').exists())
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_source_drift_after_mutation_rolls_back_not_success(self):
        self.prepare()
        def event(label):
            if label == 'registry_enable:after_replace':
                (self.root/e.CLAIM_API_PATH).write_bytes(b'# drift\n')
        with self.assertRaises(e.ActivationFailure) as caught:
            self.run_wait(event)
        self.assertEqual(caught.exception.result['status'], 'ROLLED_BACK')
        self.assertEqual(e.read(self.root/e.REGISTRY), self.original)

    def test_missing_declaration_not_treated_as_verified(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'declared_task_pin_required'):
            self.api.verify_claim_pin_guard(self.root, {'params': {}})

    def test_change_scope_and_frozen_receipt_identity(self):
        receipt = json.loads(e.read(GUARD/'FINAL_RECEIPT.json', GUARD_RECEIPT_SHA))
        self.assertEqual(receipt['candidate_main_sha256'], e.CLAIM_API_SHA256)
        self.assertEqual(receipt['status'], 'FROZEN_STAGED_PENDING_SINGER_REVIEW')
        before = ast.parse((HERE.parent/'followup-v4/enable_v7.py').read_text())
        after = ast.parse((HERE/'enable_v7.py').read_text())
        functions = lambda tree: {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name, node in functions(before).items():
            expected = ast.dump(node).replace('v7_registry_activation_v4', 'v7_registry_activation_v5')
            self.assertEqual(expected, ast.dump(functions(after)[name]), name)
        classes = [next(n for n in t.body if isinstance(n, ast.ClassDef) and n.name == 'NativeAPI') for t in (before, after)]
        old, new = [functions(c) for c in classes]
        self.assertEqual({name for name in old if ast.dump(old[name]) != ast.dump(new[name])},
                         {'check_modules', 'verify_claim_pin_guard'})
        self.assertEqual(e.read(HERE/'test_transactions.py'), e.read(HERE.parent/'followup-v4/test_transactions.py'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
