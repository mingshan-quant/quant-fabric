"""An unknown research job whose child is provably gone isolates only its own candidate.

Holdout state is not changed here: the candidate's job stays RECONCILE_REQUIRED
(unconfirmed), and no other candidate is recomputed or released.
"""
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO/'core/producer'), str(REPO/'producer')]
import loop as L
import supply_core as S
import consume_feedback as Feedback


def unknown(pid=4242, born=1.5):
    return {'status': 'RECONCILE_REQUIRED', 'pid': pid, 'born': born, 'candidate_hash': 'a'*64}


class QuarantinePredicate(unittest.TestCase):
    def test_isolated_only_when_child_provably_gone(self):
        with patch.object(S, 'process_alive', return_value=False) as alive:
            self.assertTrue(L._quarantined(unknown()))
        alive.assert_called_once_with(4242, 1.5)

    def test_still_blocks_when_child_alive_unknown_or_unrecorded(self):
        for answer in (True, None):
            with patch.object(S, 'process_alive', return_value=answer):
                self.assertFalse(L._quarantined(unknown()), answer)
        self.assertFalse(L._quarantined(dict(unknown(), pid=None)))
        self.assertFalse(L._quarantined(dict(unknown(), born=None)))

    def test_other_statuses_are_never_quarantined(self):
        for status in ('RESEARCHING', 'STARTING', 'RESERVED', 'RESULT_READY'):
            self.assertFalse(L._quarantined(dict(unknown(), status=status)))


class NativeRegisteredGate(unittest.TestCase):
    def jobs(self, last):
        return [{}]*96 + [last]

    def test_dead_child_does_not_stop_next_candidate(self):
        # Old code: this returned WAIT_RECOVERY through recover() for any RECONCILE_REQUIRED job.
        with patch.object(S, 'jobs', return_value=self.jobs(unknown())), \
                patch.object(S, 'process_alive', return_value=False), \
                patch.object(L, 'recover', side_effect=AssertionError('quarantined job recovered again')), \
                patch.object(Feedback, 'advance_bar_replay', return_value='PROGRESS') as replay:
            self.assertEqual(L._native_before_registered(Path('/nonexistent'), 'python'), ('PROGRESS', None))
        replay.assert_called_once()

    def test_alive_or_unknown_child_still_waits(self):
        for answer in (True, None):
            with patch.object(S, 'jobs', return_value=self.jobs(unknown())), \
                    patch.object(S, 'process_alive', return_value=answer), \
                    patch.object(L, 'recover', return_value=unknown()), \
                    patch.object(Feedback, 'advance_bar_replay', side_effect=AssertionError('ran past unknown')):
                self.assertEqual(L._native_before_registered(Path('/nonexistent'), 'python'), ('WAIT_RECOVERY', None))


class LocalReserveGate(unittest.TestCase):
    """Only the blocking decision is under test; later reservation steps may still fail."""

    def reserve(self, job):
        R = MagicMock()
        R._local_fields.return_value = ({}, {'candidate_hash': 'b'*64, 'param_id': 'P'})
        R.local_pointer.return_value = {'reservation_intent': None}
        state = {'supply': {'jobs': [job], 'last_batch': None}}
        with patch.object(S, 'lock', return_value=nullcontext()), \
                patch.object(S, 'state_locked', return_value=state), \
                patch.object(S, 'process_alive', return_value=False if job.get('pid') else None):
            try:
                L._local_reserve(tempfile.gettempdir(), R)
            except Exception as exc:  # noqa: BLE001 - only the blocking message matters here
                return str(exc)
        return None

    def test_dead_child_does_not_block_new_reservation(self):
        # Old code raised BlockingIOError('local_existing_child_requires_reconciliation').
        self.assertNotEqual(self.reserve(unknown()), 'local_existing_child_requires_reconciliation')

    def test_unknown_child_still_blocks_new_reservation(self):
        self.assertEqual(self.reserve(dict(unknown(), pid=None)), 'local_existing_child_requires_reconciliation')


if __name__ == '__main__':
    unittest.main()
