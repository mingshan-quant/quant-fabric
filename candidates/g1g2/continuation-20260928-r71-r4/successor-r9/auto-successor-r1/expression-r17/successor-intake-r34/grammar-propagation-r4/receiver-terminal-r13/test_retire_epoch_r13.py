"""Local identity/negative tests only; no Hub authority or signature fixture."""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('retire_epoch_r13', HERE/'retire_epoch_r13.py')
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
QDIR = HERE.parent/'closure-r13'
sys.path.insert(0, str(QDIR))
import scoped_review_r13 as Q


class ExactHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.original = []
        for n in range(63):
            path = f'history/{n:02d}.json'
            self.write(path, {'unit': f'old-{n}'})
            self.original.append(R.ref(self.root, path))
        self.failed_path = 'old/h64/launch-intent.json'
        self.write(self.failed_path, {'unit': 'failed-h64'})
        self.failed = R.ref(self.root, self.failed_path)
        self.qual_path = 'new/h65/launch-intent.json'
        self.retired_path = 'old/h65/launch-intent.json'
        self.manifest_path = 'new/qualification/manifest.json'
        self.write(self.manifest_path, {'scope': 'EXACT_POST_REGISTRATION_TERMINAL_ONLY'})
        self.recovery = {'failed_intent': self.failed,
                         'retired_unspent_runtime_intent_path': self.retired_path}
        for name in ('old_resource', 'old_manifest', 'failed_capture', 'failed_outcome',
                     'failed_intent_copy', 'failed_invocation', 'failed_invocation_copy'):
            path = f'old/{name}.json'
            self.write(path, {'identity': name})
            self.recovery[name] = R.ref(self.root, path)
        self.resource_path = 'new/resource-v1.json'
        self.write(self.resource_path, {
            'limits': R.REVIEW_LIMITS,
            'recovery_contract': self.recovery,
            'historical_intents': sorted([*self.original, self.failed],
                                         key=lambda ref: ref['path']),
            'purposes': {'qualification': {'target_path': self.manifest_path}}})
        self.resource_ref = R.ref(self.root, self.resource_path)
        self.unit = 'qf-native-closure-r13-corrective-qualification'
        self.qualified = dict(at=datetime.now(timezone.utc).isoformat(), unit=self.unit,
            authorization_ref='manifest-sha256:' + R.ref(self.root, self.manifest_path)['sha256'],
            resource_revision=self.resource_ref,
            status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        self.write(self.qual_path, self.qualified)
        self.plan = dict(qualified_native_intent={'path': self.qual_path, 'unit': self.unit},
            failed_h64=self.failed, retired_old_runtime_intent_path=self.retired_path,
            recovery_contract=self.recovery, qualified_resource_revision=self.resource_ref,
            qualification={'manifest': R.ref(self.root, self.manifest_path)})
        self.inventory = {ref['path']: {'unit': 'retained'} for ref in self.original}
        self.inventory[self.failed_path] = {'unit': 'failed-h64'}
        self.inventory[self.qual_path] = self.qualified
        self.proof = {'retained_native_intents': self.original}

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative, value):
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(R.encode(value))

    def check(self):
        R.exact_native_inventory(self.root, self.inventory, self.proof, self.plan)

    def test_exact_63_failed_64_new_65(self):
        self.check()

    def test_old_runtime_or_h66_is_not_silently_allowed(self):
        self.write(self.retired_path, {'unit': 'old-runtime'})
        with self.assertRaisesRegex(ValueError, 'retired_old_runtime'):
            self.check()
        (self.root/self.retired_path).unlink()
        self.inventory['new/h66/launch-intent.json'] = {'unit': 'unexpected'}
        with self.assertRaisesRegex(ValueError, 'exact_63_plus_failed_h64_plus_new_h65'):
            self.check()

    def test_mutated_or_missing_history_fails(self):
        self.write(self.failed_path, {'unit': 'rewritten-h64'})
        with self.assertRaisesRegex(ValueError, 'failed_h64_debit_changed'):
            self.check()
        self.write(self.failed_path, {'unit': 'failed-h64'})
        self.inventory.pop(self.original[0]['path'])
        with self.assertRaisesRegex(ValueError, 'exact_63_plus_failed_h64_plus_new_h65'):
            self.check()

    def test_wrong_new_auth_or_unit_fails(self):
        for field, value in (('authorization_ref', 'manifest-sha256:wrong'),
                             ('unit', 'qf-native-old-h65-runtime')):
            changed = dict(self.qualified, **{field: value})
            self.write(self.qual_path, changed)
            self.inventory[self.qual_path] = changed
            with self.assertRaisesRegex(ValueError, 'qualified_native_intent_identity'):
                self.check()

    def test_public_driver_api_has_no_runtime_phase(self):
        for fn in (Q.purpose, Q.intent, Q.validate, Q.run):
            with self.assertRaisesRegex(ValueError, 'qualification_only'):
                fn('runtime')


class ConsumptionBoundary(unittest.TestCase):
    def test_atomic_stream_replacement_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / R.REVIEW / 'native/qualification/capture/unit/stdout.raw'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'a' * 262144)
            replacement = path.with_name('replacement.raw')
            replacement.write_bytes(b'b' * 262144)
            original_open = Path.open
            swapped = False

            class SwapDuringRead:
                def __init__(self, stream): self.stream = stream
                def __enter__(self): return self
                def __exit__(self, *args): return self.stream.__exit__(*args)
                def fileno(self): return self.stream.fileno()
                def read(self, size):
                    nonlocal swapped
                    value = self.stream.read(size)
                    if not swapped:
                        replacement.replace(path)
                        swapped = True
                    return value

            def intercept(current, *args, **kwargs):
                stream = original_open(current, *args, **kwargs)
                return SwapDuringRead(stream) if current == path else stream

            with patch.object(Path, 'open', intercept):
                with self.assertRaisesRegex(ValueError, 'native_stream_changed'):
                    R.chain_reference(root, path.relative_to(root))
            self.assertTrue(swapped)

    def test_three_field_receipt_cannot_replace_full_native_consumer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            consumer = root / R.REVIEW / 'consume_review_r13.py'
            consumer.parent.mkdir(parents=True)
            consumer.write_bytes(b'unit consumer fixture; not executable authority')
            manifest = {'files': [R.ref(root, consumer.relative_to(root))]}
            fake = SimpleNamespace(returncode=0, stdout=R.encode(dict(
                manifest={}, resource={}, registry_event_id='wrong')))
            with patch.object(R.subprocess, 'run', return_value=fake):
                with self.assertRaisesRegex(ValueError, 'complete_consumption_proof'):
                    R.verified_consumption_chain(root, manifest)
            with patch.object(R.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
                with self.assertRaisesRegex(ValueError, 'complete_native_actor_consumption_unverified'):
                    R.verified_consumption_chain(root, manifest)

    def test_long_native_stream_is_hashed_not_tail_truncated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / R.REVIEW / 'native/qualification/capture/a/b/stdout.raw'
            path.parent.mkdir(parents=True)
            data = b'x' * 2200000
            path.write_bytes(data)
            self.assertEqual(R.chain_reference(root, path.relative_to(root)),
                dict(path=str(path.relative_to(root)), sha256=R.digest(data)))

    def test_foreign_completion_on_owned_restart_has_no_new_registration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            active = root / R.ACTIVE
            active.parent.mkdir(parents=True)
            before = R.encode({'enabled': True})
            after = R.encode({'enabled': False})
            active.write_bytes(before)
            plan = {'original_H63_signature': {}, 'event_id': R.EVENT}
            reg, completion = b'our-registration', b'our-completion'
            with self.assertRaisesRegex(RuntimeError, 'intent'):
                R.phase_write(root, plan, before, after, reg, completion, failure_after='intent')
            foreign = root / R.CONTROL / 'completion.json'
            foreign.parent.mkdir(parents=True)
            foreign.write_bytes(b'foreign')
            with self.assertRaisesRegex(ValueError, 'append_conflict:completion.json'):
                R.phase_write(root, plan, before, after, reg, completion)
            self.assertFalse((root / R.CONTROL / 'registration-result.json').exists())
            self.assertEqual(active.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
