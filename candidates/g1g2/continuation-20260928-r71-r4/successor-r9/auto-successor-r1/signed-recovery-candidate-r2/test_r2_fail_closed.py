"""Offline negative and replay probes. Fixtures and writes stay in r2."""
import unittest
from unittest.mock import patch

import signed_recovery as K
import test_signed_recovery as T


class FailClosedTests(unittest.TestCase):
    def setUp(self):
        self.f = T.RecoveryTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def assert_no_recovery(self):
        f = self.f
        before = f.snapshot()
        with self.assertRaisesRegex(ValueError, 'NO_DEPLOY:unproven_original_native_session_manifest_binding'):
            f.discover()
        self.assertEqual(f.snapshot(), before)
        f.f.F.register.assert_not_called()

    def test_unanchored_capture_denied_even_when_self_consistent(self):
        self.assert_no_recovery()

    def test_consistent_session_relabel_denied(self):
        f = self.f
        f.session = 'OTHER-SESSION-NOT-THE-SIGNING-SESSION'
        f.rows[0]['session_id'] = f.session
        f.result['session_id'] = f.session
        f.write_capture()
        self.assert_no_recovery()

    def test_posthoc_capture_binding_cannot_authorize(self):
        f = self.f
        manifest_path = f.capture / 'manifest.json'
        manifest = T.R.decode(manifest_path.read_bytes())
        manifest['expected_session_id'] = f.session
        f.receipt['manifest_sha256'] = f.put(manifest_path, manifest)['sha256']
        f.save_receipt()
        f.put(f.attempt / 'capture-binding.json', {
            'receipt': f.S.reference(f.root, f.capture / 'receipt.json'),
            'result_sha256': T.R.sha((f.capture / 'result.jsonl').read_bytes()),
            'request_sha256': T.R.sha((f.out / 'request.txt').read_bytes())})
        self.assert_no_recovery()

    def test_history_signer_before_init_denied_by_order_check(self):
        f = self.f
        f.rows = [f.tool_use, f.tool_result,
                  dict(f.rows[0], timestamp=f.tool_result['timestamp'] + 1000), f.result]
        f.write_capture()
        with self.assertRaisesRegex(ValueError, 'native_init_must_precede_history'):
            K.ordered_native_rows(f.rows, f.session, K.instant('2026-09-29T00:59:00+00:00'))
        self.assert_no_recovery()

    def test_identity_exception_does_not_enter_register(self):
        f = self.f
        event_path = f.control / 'event.json'
        f.put(event_path, f.event)
        failure = f.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING',
                                      'ValueError:settlement_receiver:native_template_identity')
        with patch.object(f.S, 'recover_native', side_effect=failure), \
                patch.object(f.S, 'native', side_effect=AssertionError('NO_MODEL_CALL')):
            with self.assertRaises(f.S.RecoveryPending):
                f.S.process(f.root, event_path, f.config)
        f.f.F.register.assert_not_called()
        self.assertFalse(list(f.root.rglob('independent-final.txt')))

    def test_eligible_terminal_failure_still_denied_before_register(self):
        f = self.f
        event_path = f.control / 'event.json'
        f.put(event_path, f.event)
        failure = f.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING',
                                      'ValueError:settlement_receiver:native_failure_preserved')
        with patch.object(f.S, 'recover_native', side_effect=failure), \
                patch.object(f.S, 'native', side_effect=AssertionError('NO_MODEL_CALL')):
            with self.assertRaisesRegex(ValueError, 'NO_DEPLOY'):
                f.S.process(f.root, event_path, f.config)
        f.f.F.register.assert_not_called()
        self.assertFalse((f.control / 'registration-intent.json').exists())

    def test_signed_recovery_intent_replay_denied_before_register(self):
        f = self.f
        proof_path = f.control / 'signed-recovery.json'
        f.put(proof_path, {'untrusted': 'legacy_candidate_proof'})
        f.put(f.control / 'registration-intent.json', {
            'event_id': f.event['event_id'], 'adapter': f.adapter_ref,
            'manifest': f.S.reference(f.root, f.manifest),
            'signature': f.S.reference(f.root, f.signature),
            'registry_event_id': f.event_id,
            'signed_recovery': f.S.reference(f.root, proof_path)})
        with self.assertRaises(f.S.RecoveryPending) as caught:
            f.finish(recovery=False)
        self.assertEqual(caught.exception.status, 'REGISTRATION_OUTCOME_UNKNOWN')
        f.f.F.register.assert_not_called()
        self.assertFalse((f.control / 'registration-result.json').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
