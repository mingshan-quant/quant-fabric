"""Independent offline counterexamples, not authority or production acceptance.

Passing tests characterize currently accepted bad/ambiguous evidence. All writes
are synthetic temporary fixtures inside this directory; crypto/F remain doubles.
"""
import unittest
from unittest.mock import patch

import test_signed_recovery as T


@unittest.skip('r1 counterexample acceptance expectations superseded by r2 denial tests')
class IndependentCounterexamples(unittest.TestCase):
    def setUp(self):
        self.f = T.RecoveryTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_session_relabel_before_first_protected_observation_is_accepted(self):
        f = self.f
        before = {p: p.read_bytes() for p in (
            f.signature, f.f.ledger, f.f.state,
            f.attempt / 'invocation.json', f.attempt / 'launch-intent.json')}
        f.session = 'OTHER-SESSION-NOT-THE-SIGNING-SESSION'
        f.rows[0]['session_id'] = f.session
        f.result['session_id'] = f.session
        f.write_capture()
        proof = f.discover()
        self.assertEqual(proof['native_session_id'], f.session)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        f.f.F.register.assert_not_called()

    def test_history_signer_before_current_init_is_accepted(self):
        f = self.f
        init = dict(f.rows[0], timestamp=f.tool_result['timestamp'] + 1000)
        f.rows = [f.tool_use, f.tool_result, init, f.result]
        f.write_capture()
        proof = f.discover()
        self.assertEqual(proof['signature']['sha256'], T.R.sha(f.signature.read_bytes()))
        f.f.F.register.assert_not_called()

    def test_native_identity_gate_failure_still_enters_register(self):
        f = self.f
        event_path = f.control / 'event.json'
        f.put(event_path, f.event)
        failure = f.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING',
                                      'ValueError:native_template_identity')
        with patch.object(f.S, 'recover_native', side_effect=failure), \
                patch.object(f.S, 'native', side_effect=AssertionError('NO_MODEL_CALL')):
            result = f.S.process(f.root, event_path, f.config)
        self.assertEqual(result['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(f.f.F.register.call_count, 1)
        self.assertFalse(list(f.root.rglob('independent-final.txt')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
