"""When the native supervisor may look for an equivalent held TEST entry.

At each observation of a held TEST writer the rotation may pick a new entry
source for the position it still holds. The gate in front of that choice was
never run by a test (its callers patch it out): which writers qualify, the
three-close or expiry checkpoint, open trade and no open order, the blockers,
the five-second spacing, the 06:30-07:30 JST quiet hour, the previous choice
that still holds, and how each failure is recorded without stopping the
writer. A fake candidate list and a fake account root stand in for the rest.
Temporary files only; no exchange, key or order.
"""
from datetime import datetime, timedelta, timezone
import fcntl
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import executor.native_test_rotation as T
import executor.freqtrade_native_supervisor as N
import executor.account_native_root as R
from executor.account_gate_v1 import stamp
from producer.contract_v1 import ContractError


NOW = datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc)  # 10:00 JST
PACKAGE = 'a' * 64
CANDIDATE = {'package_sha256': 'c' * 64}


class HeldSelectionGate(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.supervisor = SimpleNamespace(consumer=SimpleNamespace(directory=self.directory),
                                          limits=SimpleNamespace(uid=0))
        self.writer = dict(run_id='run-a', package_sha256=PACKAGE, mode='DRYRUN', params_mode='OFFICIAL_SIDECAR',
                           account_gate_scope={}, expires_at=stamp(NOW + timedelta(hours=1)))
        self.snapshot = dict(completed_rounds=3, trades=[{'is_open': True}], orders=[{'ft_is_open': False}])
        self.control = {}
        self.asked = []
        self.candidate = None
        candidate = patch.object(T, '_candidate', side_effect=self.find)
        candidate.start()
        self.addCleanup(candidate.stop)

    def find(self, consumer, profile, now, rejected):
        self.asked.append((now, rejected))
        return self.candidate

    def run_gate(self, now=NOW):
        T._consider_held_test(self.supervisor, self.writer,
                              dict(native_snapshot=self.snapshot, control=self.control), now)

    def skipped(self, now=NOW):
        self.run_gate(now)
        self.assertEqual(self.asked, [])

    def test_qualifying_writer_asks_once_and_spaces_the_next_look(self):
        self.run_gate()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.supervisor._held_check_after, NOW.timestamp() + 5)
        self.assertEqual((self.supervisor._held_writer, self.supervisor._held_rejected), ('run-a', {}))
        self.run_gate(NOW + timedelta(seconds=4.999))
        self.assertEqual(len(self.asked), 1)
        self.run_gate(NOW + timedelta(seconds=5))
        self.assertEqual(len(self.asked), 2)

    def test_writers_and_positions_that_do_not_qualify_are_left_alone(self):
        cases = {
            'TEST mode': lambda: self.writer.update(mode='TEST'),
            'other params': lambda: self.writer.update(params_mode='FROZEN'),
            'daily role': lambda: self.writer.update(daily_execution_role='PROBE'),
            'account policy': lambda: self.writer.update(account_gate_scope={'account_policy': {}}),
            'two rounds before expiry': lambda: self.snapshot.update(completed_rounds=2),
            'no trade': lambda: self.snapshot.update(trades=[]),
            'closed trade': lambda: self.snapshot.update(trades=[{'is_open': False}]),
            'open order': lambda: self.snapshot.update(orders=[{'ft_is_open': False}, {'ft_is_open': True}]),
            'capacity blocker': lambda: self.control.update(capacity_blocker='slot'),
            'incompatible writer': lambda: setattr(self.supervisor, '_held_incompatible_writer', 'run-a'),
            'spaced': lambda: setattr(self.supervisor, '_held_check_after', NOW.timestamp() + 0.001),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.setUp()
                change()
                self.skipped()
                if name != 'spaced':
                    self.assertFalse(hasattr(self.supervisor, '_held_check_after'))

    def test_expiry_counts_as_the_checkpoint_and_spacing_ends_on_time(self):
        self.snapshot.update(completed_rounds=2)
        self.writer['expires_at'] = stamp(NOW)
        self.run_gate()
        self.assertEqual(len(self.asked), 1)
        self.setUp()
        self.supervisor._held_check_after = NOW.timestamp()
        self.supervisor._held_incompatible_writer = 'run-b'
        self.run_gate()
        self.assertEqual(len(self.asked), 1)

    def test_quiet_hour_is_0630_to_0730_tokyo(self):
        jst = timezone(timedelta(hours=9))
        for hour, minute, asked in ((6, 29, 1), (6, 30, 0), (7, 29, 0), (7, 30, 1)):
            with self.subTest(f'{hour}:{minute:02}'):
                self.setUp()
                now = datetime(2026, 12, 15, hour, minute, tzinfo=jst)
                self.writer['expires_at'] = stamp(now + timedelta(hours=1))
                self.run_gate(now)
                self.assertEqual(len(self.asked), asked)
                self.assertEqual(hasattr(self.supervisor, '_held_check_after'), bool(asked))

    def test_rejections_are_kept_per_writer(self):
        self.supervisor._held_writer, self.supervisor._held_rejected = 'run-a', {'x': 'held_TEST_entry_recipe_changed'}
        self.run_gate()
        self.assertEqual(self.asked[0][1], {'x': 'held_TEST_entry_recipe_changed'})
        self.setUp()
        self.supervisor._held_writer, self.supervisor._held_rejected = 'run-old', {'x': 'held_TEST_entry_recipe_changed'}
        self.run_gate()
        self.assertEqual(self.asked[0][1], {})
        self.assertEqual(self.supervisor._held_writer, 'run-a')

    def test_previous_choice_that_still_holds_is_kept(self):
        good = dict(entry_authority_version=1, writer_run_id='run-a', expires_at=stamp(NOW))
        for name, previous, asked in (('version', dict(good, entry_authority_version=2), 0),
                                      ('other writer', dict(good, writer_run_id='run-b'), 0),
                                      ('not expired', dict(good, expires_at=stamp(NOW + timedelta(seconds=1))), 0),
                                      ('expired now', good, 1)):
            with self.subTest(name):
                self.setUp()
                self.control['account_gate'] = {'entry_source': previous}
                self.run_gate()
                self.assertEqual(len(self.asked), asked)

    def test_malformed_previous_choice_is_logged_not_raised(self):
        self.control['account_gate'] = {'entry_source': ['not', 'a', 'dict']}
        with self.assertLogs(T.__name__, logging.WARNING) as logs:
            self.run_gate()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.supervisor._held_selection_error, 'native_rotation_held_TEST_invalid_entry_source')
        self.assertIn('native_rotation_held_TEST_invalid_entry_source', logs.output[0])


class HeldSelection(HeldSelectionGate):
    # The gate's own cases above already ran; here a candidate is found.
    locals().update({n: None for n in dir(HeldSelectionGate) if n.startswith('test')})

    def setUp(self):
        super().setUp()
        self.candidate = CANDIDATE
        (self.directory / 'single_bot.lock').write_bytes(b'')
        self.selected = PACKAGE
        read = patch.object(N, '_read', side_effect=lambda *a, **k: json.dumps({'selected_package_sha256': self.selected}))
        read.start()
        self.addCleanup(read.stop)
        self.root = Mock()
        root = patch.object(R, 'NativeAccountRoot', return_value=self.root)
        root.start()
        self.addCleanup(root.stop)

    def logged(self):
        with self.assertLogs(T.__name__, logging.WARNING) as logs:
            self.run_gate()
        return logs.output

    def test_candidate_is_selected_against_the_previous_choice(self):
        previous = dict(entry_authority_version=1, writer_run_id='run-a', expires_at=stamp(NOW))
        self.control['account_gate'] = {'entry_source': previous}
        self.run_gate()
        R.NativeAccountRoot.assert_called_once_with(self.supervisor.consumer, self.writer, worker_uid=0)
        self.root.select_equivalent_entry.assert_called_once_with(CANDIDATE, expected_previous=previous)
        self.assertFalse(hasattr(self.supervisor, '_held_selection_error'))

    def test_selection_that_changed_is_not_touched(self):
        self.selected = 'b' * 64
        self.assertIn('native_rotation_selection_changed', self.logged()[0])
        self.root.select_equivalent_entry.assert_not_called()

    def test_busy_or_missing_lock_is_deferred(self):
        with open(self.directory / 'single_bot.lock', 'rb') as held:
            fcntl.flock(held.fileno(), fcntl.LOCK_EX)
            self.assertIn('BlockingIOError', self.logged()[0])
        self.root.select_equivalent_entry.assert_not_called()
        (self.directory / 'single_bot.lock').unlink()
        self.supervisor._held_check_after = 0
        self.assertIn('FileNotFoundError', self.logged()[0])

    def test_changed_recipe_is_remembered_for_this_writer_only(self):
        self.root.select_equivalent_entry.side_effect = ContractError('held_TEST_entry_recipe_changed')
        with self.assertNoLogs(T.__name__, logging.WARNING):
            self.run_gate()
        self.assertEqual(self.supervisor._held_rejected, {CANDIDATE['package_sha256']: 'held_TEST_entry_recipe_changed'})
        self.assertFalse(hasattr(self.supervisor, '_held_incompatible_writer'))

    def test_changed_writer_support_stops_further_looks_at_this_writer(self):
        self.root.select_equivalent_entry.side_effect = ContractError('held_TEST_writer_support_changed')
        self.assertIn('held_TEST_writer_support_changed', self.logged()[0])
        self.assertEqual(self.supervisor._held_incompatible_writer, 'run-a')
        self.assertEqual(self.supervisor._held_rejected, {})
        self.supervisor._held_check_after = 0
        self.asked.clear()
        self.skipped()

    def test_other_errors_are_logged_once_per_reason(self):
        self.root.select_equivalent_entry.side_effect = ContractError('other_reason')
        self.assertIn('other_reason', self.logged()[0])
        self.assertEqual(self.supervisor._held_rejected, {})
        self.supervisor._held_check_after = 0
        with self.assertNoLogs(T.__name__, logging.WARNING):
            self.run_gate()
        self.root.select_equivalent_entry.side_effect = KeyError('x')
        self.supervisor._held_check_after = 0
        self.assertIn('KeyError', self.logged()[0])
        self.assertEqual(self.supervisor._held_selection_error, 'KeyError')


if __name__ == '__main__':
    unittest.main()
