"""Isolated notice transitions; real channels and credentials are never used."""
import copy
import hashlib
import importlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

HUB = Path(__file__).resolve().parents[1] / 'runtime/hub'
sys.path.insert(0, str(HUB))
consumer = importlib.import_module('qf_knowledge_publication.consumer')


class NoticeEpisodes(unittest.TestCase):
    def setUp(self):
        self.stack = []
        for target, replacement in [
            ('_credential_age_days', lambda now: 1),
            ('_issuance_key', lambda: 'issuance-one'),
            ('_confirm_auth_failure', lambda: True),
            ('subprocess.run', None),
        ]:
            if replacement is None:
                guard = patch.object(consumer.subprocess, 'run', side_effect=AssertionError('REAL_PROCESS_FORBIDDEN'))
            else:
                guard = patch.object(consumer, target, replacement)
            guard.start(); self.stack.append(guard)
        net = patch.object(socket.socket, 'connect', side_effect=AssertionError('NETWORK_FORBIDDEN'))
        net.start(); self.stack.append(net)
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name).resolve() / 'state.json'
        self.sent = []

    def tearDown(self):
        for guard in reversed(self.stack):
            guard.stop()
        self.temp.cleanup()

    def persist(self, value):
        consumer.write_json(self.path, value)

    def send(self, text):
        # The event must have been durably claimed before any send.
        saved = json.loads(self.path.read_text())
        self.assertTrue(any(x['state'] == 'SENDING' for x in saved['notices']['attempts'].values()))
        self.sent.append(text)
        return True

    def transition(self, previous, status, generation, now, sender=None):
        result = {'status': status, 'credential_generation': generation}
        consumer._apply_notices(result, previous, now, allow_send=True,
                                persist=self.persist, sender=sender or self.send,
                                auth_probe=consumer._confirm_auth_failure)
        self.persist(result)
        return json.loads(self.path.read_text())

    def test_hourly_refresh_is_not_new_recovery(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1, 2, 3], 1)
        state = self.transition(state, 'VERIFIED', [1, 3, 4], 2)
        for n in range(3, 30):
            state = self.transition(state, 'VERIFIED', [1, n, 4], n)
        self.assertEqual(self.sent, [consumer.TEXT_AUTH, consumer.TEXT_RECOVERED])

    def test_new_fault_and_recovery_still_notify_even_same_file(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        state = self.transition(state, 'VERIFIED', [1], 2)
        first = state['notices']['auth_episode']['id']
        state = self.transition(state, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 3)
        state = self.transition(state, 'VERIFIED', [1], 4)
        self.assertNotEqual(first, state['notices']['auth_episode']['id'])
        self.assertEqual(len(self.sent), 4)

    def test_file_change_while_suspended_does_not_split_episode(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        for n in range(2, 8):
            state = self.transition(state, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [n], n)
        self.assertEqual(self.sent, [consumer.TEXT_AUTH])

    def test_r72_legacy_confirmation_migrates_without_send(self):
        legacy = {'status': 'VERIFIED', 'notices': {'suspended_gen': '[707330, old, 792]',
                  'auth_notice_confirmed_for': '[707330, old, 792]',
                  'recovery_confirmed_for': '[707330, refreshed, 791]'}}
        before = copy.deepcopy(legacy)
        state = self.transition(legacy, 'VERIFIED', [707330, 999, 791], 50)
        self.assertEqual(self.sent, [])
        self.assertEqual(legacy, before)
        self.assertEqual(state['notices']['recovery_confirmed_for'], before['notices']['recovery_confirmed_for'])
        self.assertTrue(state['notices']['auth_episode']['closed'])

    def test_legacy_active_fault_not_closed_by_older_confirmation(self):
        legacy = {'status': 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                  'notices': {'suspended_gen': '[2]', 'auth_notice_confirmed_for': '[2]',
                              'recovery_confirmed_for': '[1]'}}
        state = self.transition(legacy, 'VERIFIED', [3], 9)
        self.assertEqual(self.sent, [consumer.TEXT_RECOVERED])
        self.assertTrue(state['notices']['auth_episode']['closed'])

    def test_restart_replay_uses_persisted_confirmation(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        self.transition(state, 'VERIFIED', [2], 2)
        restored = json.loads(self.path.read_text())
        self.transition(restored, 'VERIFIED', [3], 3)
        self.assertEqual(len(self.sent), 2)

    def test_crash_after_external_effect_keeps_claim_no_retry(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        def crash(text):
            self.sent.append(text)
            raise SystemExit('simulated crash after delivery')
        with self.assertRaises(SystemExit):
            self.transition(state, 'VERIFIED', [2], 2, sender=crash)
        saved = json.loads(self.path.read_text())
        self.transition(saved, 'VERIFIED', [3], 3)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(json.loads(self.path.read_text())['notices']['attempts']['recovered']['state'], 'SENDING')

    def test_ambiguous_send_is_not_blindly_retried(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        state = self.transition(state, 'VERIFIED', [2], 2, sender=lambda text: False)
        state = self.transition(state, 'VERIFIED', [3], 3)
        self.assertEqual(self.sent, [consumer.TEXT_AUTH])
        self.assertEqual(state['notices']['attempts']['recovered']['state'], 'UNKNOWN')

    def test_fail_before_persistence_cannot_send(self):
        with self.assertRaises(OSError):
            consumer._apply_notices({'status': 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                                      'credential_generation': [1]}, {}, 1, allow_send=True,
                                      persist=lambda value: (_ for _ in ()).throw(OSError()), sender=self.send,
                                      auth_probe=lambda: True)
        self.assertEqual(self.sent, [])

    def test_ambiguous_recovery_does_not_hide_new_fault(self):
        state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        old_id = state['notices']['auth_episode']['id']
        state = self.transition(state, 'VERIFIED', [2], 2, sender=lambda text: False)
        self.assertTrue(state['notices']['auth_episode']['closed'])
        state = self.transition(state, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [3], 3)
        self.assertNotEqual(old_id, state['notices']['auth_episode']['id'])
        state = self.transition(state, 'VERIFIED', [4], 4)
        self.assertEqual(self.sent, [consumer.TEXT_AUTH, consumer.TEXT_AUTH, consumer.TEXT_RECOVERED])

    def test_missing_issuance_never_uses_hourly_file_as_identity(self):
        with patch.object(consumer, '_credential_age_days', return_value=7), \
                patch.object(consumer, '_issuance_key', return_value=None):
            state = self.transition({}, 'VERIFIED', [1], 1)
            state = self.transition(state, 'VERIFIED', [2], 2)
        self.assertEqual(self.sent, [])
        self.assertTrue(state['notice_results']['renewal_issuance_identity_missing'])

    def test_no_persistence_cannot_send(self):
        with self.assertRaises(consumer.ContractError):
            consumer._apply_notices({'status': 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                                      'credential_generation': [1]}, {}, 1, allow_send=True, sender=self.send)
        self.assertEqual(self.sent, [])

    def test_no_production_context_never_starts_process(self):
        self.assertFalse(consumer._send_notice(consumer.TEXT_AUTH, allow=True))
        self.assertFalse(consumer._send_notice(consumer.TEXT_RECOVERED, allow=False))
        result = {'status': 'VERIFIED', 'credential_generation': [2]}
        consumer._apply_notices(result, {'notices': {'suspended_gen': '[1]'}}, 3,
                                allow_send=True, persist=self.persist)
        self.assertEqual(self.sent, [])

    def test_injected_sender_without_injected_probe_cannot_reach_auth(self):
        with patch.object(consumer, '_confirm_auth_failure', side_effect=AssertionError('REAL_PROBE_FORBIDDEN')):
            with self.assertRaisesRegex(consumer.ContractError, 'ISOLATED_AUTH_PROBE_REQUIRED'):
                consumer._apply_notices({'status': 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                    'credential_generation': [1]}, {}, 1, allow_send=True,
                    persist=self.persist, sender=self.send)
        self.assertEqual(self.sent, [])

    def test_ambiguous_legacy_confirmation_is_not_fabricated_or_sent(self):
        for status in ('PUBLISH_FAILED', 'DEPENDENCY_BLOCKED', 'BACKOFF'):
            legacy = {'status': status, 'auth_state': 'UNKNOWN',
                      'notices': {'suspended_gen': '[2]', 'recovery_confirmed_for': '[1]'}}
            state = self.transition(legacy, 'VERIFIED', [3], 9)
            self.assertNotIn('recovery_episode_confirmed_for', state['notices'])
            self.assertTrue(state['notice_results']['legacy_episode_needs_reconciliation'])
            self.assertEqual(self.sent, [])

    def test_auth_probe_must_confirm_actual_failure(self):
        with patch.object(consumer, '_confirm_auth_failure', return_value=False):
            state = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        self.assertEqual(self.sent, [])
        self.assertTrue(state['notice_results']['auth_suspended_probe_not_failing'])

    def test_renewal_uses_issuance_not_refresh_metadata(self):
        with patch.object(consumer, '_credential_age_days', return_value=6.5):
            state = self.transition({}, 'VERIFIED', [1], 1)
            state = self.transition(state, 'VERIFIED', [2], 2)
            with patch.object(consumer, '_issuance_key', return_value='issuance-two'):
                state = self.transition(state, 'VERIFIED', [3], 3)
        self.assertEqual(self.sent, [consumer.TEXT_RENEWAL, consumer.TEXT_RENEWAL])

    def test_repeat_planning_does_not_mutate_old_state(self):
        old = self.transition({}, 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED', [1], 1)
        before = copy.deepcopy(old)
        consumer._maybe_notices({'status': 'VERIFIED', 'credential_generation': [2]}, old, 2)
        self.assertEqual(old, before)

    def test_fixture_tick_cannot_force_real_notifications(self):
        root = self.path.parent
        previous = {'schema': 'knowledge-consumer/v1', 'mission': consumer.MISSION,
                    'status': 'AUTH_SUSPENDED_CREDENTIAL_UNCHANGED',
                    'credential_generation': [1], 'auth_events': [{'at': 1, 'auth_state': 'CREDENTIAL_INVALID'}],
                    'notices': {'suspended_gen': '[1]'}}
        consumer.write_json(root / 'consumer-state.json', previous)
        proof = {'documents': [{'outcome': 'DEDUP_NOOP'}]}
        with patch.object(consumer, 'load_projection', return_value=({'revision': 1},
                [{'drive_file_id': '1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg'}])), \
                patch.object(consumer.publisher, 'authenticated_preflight'), \
                patch.object(consumer.publisher, 'publish_projection', return_value=proof), \
                patch.object(consumer, '_send_notice', side_effect=AssertionError('REAL_SEND_FORBIDDEN')):
            result = consumer.tick(directory=root, generation=lambda: [2], api_factory=lambda: object(),
                                   allow_send=True, now=10)
            again = consumer.tick(directory=root, generation=lambda: [3], api_factory=lambda: object(),
                                  allow_send=True, now=11)
        self.assertEqual(result['status'], 'VERIFIED')
        self.assertEqual(len(again['auth_events']), 2)
        self.assertNotIn('attempts', again['notices'])


if __name__ == '__main__':
    unittest.main()
