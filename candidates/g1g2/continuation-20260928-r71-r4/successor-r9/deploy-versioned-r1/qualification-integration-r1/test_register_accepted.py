import contextlib
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import handoff as H
import register_accepted as A


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=H.HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root / H.OUTPUT_REL / 'test-only'
        self.run.mkdir(parents=True)
        self.signature = self.root / '15_hub_acceptance/test-only.json'
        self.signature.parent.mkdir()
        self.ledger = self.root / '14_ledgers/canonical_delivery_registry.jsonl'
        self.ledger.parent.mkdir()
        self.scope = {key: {'fixture': key} for key in H.BINDINGS}
        native = self.run / 'native.json'
        H.save(native, dict(policy=dict(policy_id='TEST_ONLY_NO_AUTHORITY')))
        self.scope['decision'] = H.reference(self.root, native)
        H.save(self.run / 'manifest.json', dict(qualification_bindings=self.scope, files=[]))
        H.save(self.run / 'prepared.json', dict(manifest=H.reference(self.root, self.run / 'manifest.json'),
            helper_sha256=A.HANDOFF_SHA, inputs={}))
        self.identity = dict(manifest_path=str(self.run / 'manifest.json'),
                             manifest_sha256=H.digest(H.read(self.run / 'manifest.json')),
                             active_root_sha256='a' * 64, delivery_id='test', delivery_identity='b' * 64)
        self.sig = dict(**self.identity, decision='ACCEPTED_WITH_NOTES', reviewed_by='cloud-hub-01 / Hermes',
            reviewed_at='TEST_ONLY', p0_snapshot_sha256='0' * 64, p1_snapshot_sha256='1' * 64, p2_snapshot_sha256='2' * 64)
        H.save(self.signature, self.sig)
        self.row = dict(**self.identity, event_id='test-event', event_type='CANONICAL_ACCEPTED',
            status='CANONICAL_ACCEPTED', source='signed_hub_acceptance_v3', canonical_accepted=True,
            canonical_revalidation_required=False, acceptance_evidence_path=str(self.signature),
            acceptance_evidence_sha256=H.digest(H.read(self.signature)), canonical_decision=self.sig['decision'])
        self.row.update({k: self.sig[k] for k in ('reviewed_by', 'reviewed_at', 'p0_snapshot_sha256',
                                                'p1_snapshot_sha256', 'p2_snapshot_sha256')})
        H.save(self.ledger, (json.dumps(self.row, sort_keys=True) + '\n').encode())
        self.state = self.ledger.parent / 'canonical_delivery_registry_state.json'
        H.save(self.state, dict(deliveries=[self.row]))
        self.args = types.SimpleNamespace(manifest=self.run / 'manifest.json',
            manifest_sha256=self.identity['manifest_sha256'], prepared_sha256=H.digest(H.read(self.run / 'prepared.json')),
            signature=self.signature, signature_sha256=H.digest(H.read(self.signature)), event_id='test-event')
        self.held = False

        @contextlib.contextmanager
        def locks(paths):
            self.held = True
            try:
                yield lambda: self.assertTrue(self.held)
            finally:
                self.held = False

        self.result = dict(status='REGISTERED_READ_BACK_NOT_ACCEPTANCE', acceptance=False, economic_evidence=False)
        self.F = types.SimpleNamespace(__file__=str(self.root / '10_scripts/research_development_finite_allocation.py'),
            qualification=Mock(side_effect=lambda *a, **k: self.assertTrue(self.held)),
            read_decision=Mock(return_value={}), register=Mock(side_effect=self.register))
        self.R = types.SimpleNamespace(__file__=str(self.root / '10_scripts/canonical_delivery_registry.py'), ROOT=self.root,
            acceptance_contract_errors=Mock(return_value=[]), root_sha256=lambda: 'a' * 64,
            manifest_identity=Mock(return_value=self.identity))
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        for item in (patch.object(A, 'ROOT', self.root), patch.object(A, 'HUB', self.root / H.HUB_REL),
                     patch.object(H, 'validate', return_value=(self.scope, [])),
                     patch.object(A, 'pinned_module', side_effect=[types.SimpleNamespace(LOCKS=[], active_tasks=lambda: []),
                         types.SimpleNamespace(existing_locks=locks)] * 4),
                     patch.object(A.importlib, 'import_module', side_effect=lambda n: self.F if n.startswith('research_') else self.R),
                     patch.dict(A.os.environ), patch.object(A.sys, 'path', list(A.sys.path))):
            stack.enter_context(item)

    def register(self, root, bindings):
        self.assertTrue(self.held)
        self.assertEqual(set(bindings), {'decision', 'receiving', 'qualification'})
        return dict(self.result)

    def test_exact_event_and_original_register_same_input_replay(self):
        with contextlib.redirect_stdout(io.StringIO()):
            A.apply(self.args)
            self.result.update(replay=True, registry_mutated=False)
            replay = A.apply(self.args)
        self.assertTrue(replay['replay'])
        out = self.run / 'registration-r1'
        self.assertEqual(H.read(out / 'accepted-registry-event.json'), H.read(self.ledger))
        q = H.decode(H.read(out / 'registration-qualification.json'))
        self.assertEqual(set(q), H.BINDINGS | {'schema_version', 'policy_id', 'adapter_qualification'})
        self.assertFalse(H.decode(H.read(out / 'registered-receipt.json'))['acceptance'])
        self.assertEqual(self.F.register.call_args_list[0], self.F.register.call_args_list[1])
        self.state.write_bytes(H.encoded(dict(deliveries=[{**self.row, 'canonical_accepted': False}])))
        with self.assertRaisesRegex(ValueError, 'current_registry_state_mismatch'):
            A.apply(self.args)
        self.assertEqual(self.F.register.call_count, 2)

    def test_invalid_signature_stops_before_outputs(self):
        self.R.acceptance_contract_errors.return_value = ['signature_mismatch']
        with self.assertRaisesRegex(ValueError, 'original_signature_verification_failed'):
            A.apply(self.args)
        self.F.register.assert_not_called()
        self.assertFalse((self.run / 'registration-r1').exists())

    def test_event_mismatch_missing_and_projection_fail_closed(self):
        for change, error in (({'acceptance_evidence_sha256': 'f' * 64}, 'event_signature'),
                              ({'manifest_sha256': 'f' * 64}, 'event_identity'),
                              ({'event_type': 'projection'}, 'canonical_event_required'),
                              ({'event_id': 'not-requested'}, 'registry_event_not_found')):
            with self.subTest(change=change):
                self.ledger.write_bytes((json.dumps({**self.row, **change}, sort_keys=True) + '\n').encode())
                with self.assertRaisesRegex(ValueError, error):
                    A.select_event(self.ledger, 'test-event', self.sig, H.reference(self.root, self.signature), self.identity)
        self.F.register.assert_not_called()

    def test_post_register_write_failure_preserves_intent_and_stdout(self):
        freeze = A.freeze
        def failing(path, value):
            if path.name == 'registered-receipt.json':
                raise OSError('TEST_DISK_FULL')
            return freeze(path, value)
        with patch.object(A, 'freeze', side_effect=failing), contextlib.redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaisesRegex(OSError, 'TEST_DISK_FULL'):
                A.apply(self.args)
        self.assertTrue((self.run / 'registration-r1/registration-attempt.json').exists())
        self.assertIn('REGISTERED_READ_BACK_NOT_ACCEPTANCE', stdout.getvalue())
        self.F.register.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
