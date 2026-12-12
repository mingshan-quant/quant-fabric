"""An unknown research job whose child is provably gone isolates only its own candidate.

Holdout state is not changed here: the candidate's job stays RECONCILE_REQUIRED
(unconfirmed), and no other candidate is recomputed or released. The third
isolation inside 24 h stops the whole queue again. The end-to-end proof that the
next candidate is registered lives in test_r55_native_fresh_catalogue.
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

NOW = 1_800_000_000.0


def unknown(pid=4242, born=1.5, h='a'):
    return {'status': 'RECONCILE_REQUIRED', 'pid': pid, 'born': born, 'candidate_hash': h*64, 'item': '10100'}


def recorded(*hashes, at=NOW):
    return {'research_isolations': [dict(candidate_hash=h*64, item='10100', attempt_id=None, pid=4242, born=1.5, at=at)
                                    for h in hashes]}


class Isolation(unittest.TestCase):
    def test_recorded_only_when_child_provably_gone(self):
        state = {}
        with patch.object(S, 'process_alive', return_value=False) as alive:
            self.assertTrue(S.record_isolation(state, unknown(), NOW))
            self.assertFalse(S.record_isolation(state, unknown(), NOW))  # once per candidate
            self.assertTrue(S.isolated(state, unknown(), NOW))
        alive.assert_called_with(4242, 1.5)
        self.assertEqual(state['research_isolations'][0]['outcome'], 'UNKNOWN_UNCONFIRMED_NOT_RECOMPUTED')

    def test_alive_unknown_or_unrecorded_child_never_isolates(self):
        for answer in (True, None):
            with patch.object(S, 'process_alive', return_value=answer):
                state = {}
                self.assertFalse(S.record_isolation(state, unknown(), NOW), answer)
                self.assertFalse(S.isolated(recorded('a'), unknown(), NOW), answer)
        with patch.object(S, 'process_alive', return_value=False):
            self.assertFalse(S.record_isolation({}, dict(unknown(), pid=None), NOW))
            self.assertFalse(S.record_isolation({}, dict(unknown(), born=None), NOW))
            self.assertFalse(S.isolated({}, unknown(), NOW))  # dead but never recorded

    def test_other_statuses_are_never_isolated(self):
        with patch.object(S, 'process_alive', return_value=False):
            for status in ('RESEARCHING', 'STARTING', 'RESERVED', 'RESULT_READY'):
                self.assertFalse(S.record_isolation({}, dict(unknown(), status=status), NOW))
                self.assertFalse(S.isolated(recorded('a'), dict(unknown(), status=status), NOW))

    def test_third_isolation_in_24h_stops_every_unknown_job(self):
        with patch.object(S, 'process_alive', return_value=False):
            state = recorded('a', 'b', at=NOW - 3600)
            self.assertTrue(S.isolated(state, unknown(h='a'), NOW))
            self.assertTrue(S.record_isolation(state, unknown(h='c'), NOW))
            for h in 'abc':
                self.assertFalse(S.isolated(state, unknown(h=h), NOW), h)
            self.assertFalse(S.record_isolation(state, unknown(h='d'), NOW))
            # Attribution already written stays valid while the queue is stopped.
            self.assertTrue(S.isolated(state, unknown(h='a'), NOW, honor_stop=False))
            # Outside the window the stop lifts without anyone editing state.
            self.assertTrue(S.isolated(state, unknown(h='a'), NOW + 86400 + 1))

    def test_isolation_belongs_to_one_exact_attempt(self):
        with patch.object(S, 'process_alive', return_value=False):
            state = {}
            job = dict(unknown(), attempt_id='A1')
            self.assertTrue(S.record_isolation(state, job, NOW))
            self.assertEqual(S.isolation_event(state, job)['attempt_id'], 'A1')
            for k, v in (('attempt_id', 'A2'), ('item', '10101'), ('pid', 1), ('born', 2.5)):
                self.assertIsNone(S.isolation_event(state, dict(job, **{k: v})), k)
                self.assertFalse(S.isolated(state, dict(job, **{k: v}), NOW), k)
            # The event outlives the status: a late result does not erase it.
            self.assertIsNotNone(S.isolation_event(state, dict(job, status='LOCAL_RESULT_READY')))

    def test_bad_book_refuses(self):
        with self.assertRaisesRegex(ValueError, 'research_isolation_book'):
            S.isolation_stopped({'research_isolations': [{'candidate_hash': 'a'*64}]}, NOW)


class NativeRegisteredGate(unittest.TestCase):
    def run_gate(self, job, alive, **patches):
        state = {'supply': {'jobs': [{}]*96 + [job]}}
        with patch.object(S, 'jobs', return_value=[{}]*96 + [job]), \
                patch.object(S, 'lock', return_value=nullcontext()), \
                patch.object(S, 'state_locked', return_value=state), \
                patch.object(S, 'save_state') as save, \
                patch.object(S, 'process_alive', return_value=alive), \
                patch.object(L, 'recover', **patches['recover']), \
                patch.object(Feedback, 'advance_bar_replay', **patches['replay']):
            return L._native_before_registered(Path('/nonexistent'), 'python'), state, save

    def test_dead_child_is_recorded_and_does_not_stop_next_candidate(self):
        # Old code: this returned WAIT_RECOVERY through recover() for any RECONCILE_REQUIRED job.
        result, state, save = self.run_gate(unknown(), False,
            recover={'side_effect': AssertionError('isolated job recovered again')},
            replay={'return_value': 'PROGRESS'})
        self.assertEqual(result, ('PROGRESS', None))
        self.assertEqual([e['candidate_hash'] for e in state['research_isolations']], ['a'*64])
        save.assert_called_once()

    def test_alive_or_unknown_child_still_waits(self):
        for answer in (True, None):
            result, state, _ = self.run_gate(unknown(), answer,
                recover={'return_value': unknown()},
                replay={'side_effect': AssertionError('ran past unknown')})
            self.assertEqual(result, ('WAIT_RECOVERY', None))
            self.assertNotIn('research_isolations', state)


class LocalReserveGate(unittest.TestCase):
    """Only the blocking decision is under test; later reservation steps may still fail."""

    def reserve(self, job):
        R = MagicMock()
        R._local_fields.return_value = ({}, {'candidate_hash': 'b'*64, 'param_id': 'P'})
        R.local_pointer.return_value = {'reservation_intent': None}
        state = {'supply': {'jobs': [{}]*96 + [job], 'last_batch': None}}
        with patch.object(S, 'lock', return_value=nullcontext()), \
                patch.object(S, 'state_locked', return_value=state), \
                patch.object(S, 'save_state'), \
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
