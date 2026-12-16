"""Ordinary account live rule decision sources: which published rules a decision may use under the current entry
control, and how saved history pages are recovered.  The control and recovery file readers and the entry control check
are stand-ins; no account, venue, order, credential or real control file is touched."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import account_native_ordinary as O

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PACKAGE = 'a' * 64
CONTROL = Path('/srv/qf-guard/control.json')
STATE = Path('/srv/qf-guard/state')


def at(hours):
    return (NOW + timedelta(hours=hours)).isoformat().replace('+00:00', 'Z')


def rule(name, start, end):
    return {'package_sha256': name * 64, 'source_at': at(start), 'expires_at': at(end)}


class Sources(unittest.TestCase):
    def setUp(self):
        self.evaluator = object.__new__(O.LiveRuleEvaluator)
        self.evaluator.account = SimpleNamespace(binding={'run_id': 'run-1', 'package_sha256': PACKAGE},
                                                 guard=SimpleNamespace(control=CONTROL), owner=4321)
        self.rules = [rule('b', -5, 5), rule('c', -9, -1), rule('d', 1, 9), rule('e', -3, 7), rule('f', -8, -2)]
        self.revision = {'writer_run_id': 'run-1', 'writer_package_sha256': PACKAGE, 'staged_at': at(-1),
                         'rules': self.rules}
        self.control = {'live_rule_revision_sha256': O.h(self.revision), 'live_rule_exit_only_packages': ['c' * 64]}
        self.log = []
        for name, value in (('read_fixed', self.read), ('check_entry_control', self.check)):
            patcher = mock.patch.object(O, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def read(self, path, owner, maximum):
        self.log.append(('read', path, owner, maximum))
        return self.control

    def check(self, binding, control, *, now):
        self.log.append(('check', binding, control, now))

    def active(self):
        return [self.rules[0], self.rules[3]]

    def sources(self, active=None, pin=None, now=NOW):
        return self.evaluator._evaluation_sources(self.revision, O.h(self.revision) if pin is None else pin,
                                                  self.active() if active is None else active, now)

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(O.Blocked, '^' + reason + '$'):
            self.sources(**kwargs)

    def rehash(self):
        self.control['live_rule_revision_sha256'] = O.h(self.revision)

    def test_active_and_exit_only_rules_are_used_in_published_order(self):
        members, exit_only = self.sources()
        self.assertEqual(members, [self.rules[0], self.rules[1], self.rules[3]])
        self.assertEqual(exit_only, ['c' * 64])
        self.assertIs(exit_only, self.control['live_rule_exit_only_packages'])
        self.assertEqual(self.log, [('read', CONTROL, 4321, 50_000),
                                    ('check', self.evaluator.account.binding, self.control, NOW)])

    def test_no_exit_only_list_means_none(self):
        del self.control['live_rule_exit_only_packages']
        members, exit_only = self.sources()
        self.assertEqual((members, exit_only), (self.active(), []))

    def test_entry_control_refusals_come_first(self):
        def refuse(binding, control, *, now):
            raise O.Blocked('entry_blocked')
        self.control['live_rule_revision_sha256'] = 'x'
        with mock.patch.object(O, 'check_entry_control', refuse):
            self.refused('entry_blocked')

    def test_the_revision_must_be_the_one_the_control_names(self):
        self.refused('live_rule_decision_input_changed', pin='f' * 64)
        self.control['live_rule_revision_sha256'] = 'f' * 64
        self.refused('live_rule_decision_input_changed')
        del self.control['live_rule_revision_sha256']
        self.refused('live_rule_decision_input_changed')

    def test_the_pin_must_hash_the_revision(self):
        self.control['live_rule_revision_sha256'] = 'f' * 64
        self.refused('live_rule_decision_input_changed', pin='f' * 64)

    def test_the_revision_must_be_written_by_this_run(self):
        for key, value in (('writer_run_id', 'run-2'), ('writer_package_sha256', 'f' * 64)):
            with self.subTest(key=key):
                self.revision[key] = value
                self.rehash()
                self.refused('live_rule_decision_input_changed')
                self.setUp()

    def test_a_revision_staged_later_is_refused(self):
        self.revision['staged_at'] = at(1)
        self.rehash()
        self.refused('live_rule_decision_input_changed')
        self.revision['staged_at'] = at(0)
        self.rehash()
        self.assertEqual(self.sources()[0][0], self.rules[0])

    def test_active_rules_must_match_the_time_window(self):
        for active in ([self.rules[0]], [self.rules[3], self.rules[0]], self.active() + [self.rules[2]],
                       [dict(self.rules[0], extra=1), self.rules[3]], []):
            with self.subTest(active=active):
                self.refused('live_rule_decision_members_changed', active=active)
        self.assertEqual(self.sources(active=tuple(self.active()))[0][0], self.rules[0])

    def test_the_window_starts_inclusive_and_ends_exclusive(self):
        self.rules[:] = [rule('b', 0, 1), rule('c', -1, 0)]
        self.control['live_rule_exit_only_packages'] = ['c' * 64]
        self.rehash()
        members, _ = self.sources(active=[self.rules[0]])
        self.assertEqual(members, self.rules)

    def test_published_packages_must_be_unique(self):
        self.rules.append(rule('b', -4, 4))
        del self.control['live_rule_exit_only_packages']
        self.rehash()
        self.refused('live_rule_decision_members_changed', active=[self.rules[0], self.rules[3], self.rules[5]])

    def test_exit_only_packages_must_be_a_sorted_set_of_expired_rules(self):
        class Packages(list):
            pass
        cases = [('not a list', ('c' * 64,)), ('list subclass', Packages(['c' * 64])), ('not text', [1]), ('unsorted', ['f' * 64, 'c' * 64]),
                 ('repeated', ['c' * 64, 'c' * 64]), ('active', ['b' * 64]), ('future', ['d' * 64]),
                 ('unknown', ['9' * 64])]
        for name, value in cases:
            with self.subTest(name=name):
                self.control['live_rule_exit_only_packages'] = value
                self.refused('live_rule_exit_only_scope_changed')
        self.control['live_rule_exit_only_packages'] = ['c' * 64, 'f' * 64]
        members, exit_only = self.sources()
        self.assertEqual(members, [self.rules[0], self.rules[1], self.rules[3], self.rules[4]])

    def test_a_rule_that_never_opened_is_not_expired(self):
        self.rules[:] = [rule('b', -5, 5), rule('c', -1, -1), rule('d', -1, -2)]
        for package in ('c', 'd'):
            with self.subTest(package=package):
                self.control['live_rule_exit_only_packages'] = [package * 64]
                self.rehash()
                self.refused('live_rule_exit_only_scope_changed', active=[self.rules[0]])

    def test_a_text_subclass_is_not_a_package(self):
        class Text(str):
            pass
        self.control['live_rule_exit_only_packages'] = [Text('c' * 64)]
        self.refused('live_rule_exit_only_scope_changed')

    def test_times_need_a_zone(self):
        self.revision['staged_at'] = '2026-11-30T11:00:00'
        self.rehash()
        self.refused('timezone_required')


class HistoryRecovery(unittest.TestCase):
    def setUp(self):
        self.evaluator = object.__new__(O.LiveRuleEvaluator)
        self.evaluator.account = SimpleNamespace(guard=SimpleNamespace(state=str(STATE)))
        self.evaluator.receipt_limit = 123_456
        self.pages = {'BTC/USDT:USDT': [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]]}
        self.saved = {'decision_sha256': 'd' * 64, 'pages': self.pages, 'pages_sha256': O.h(self.pages)}
        self.error = None
        self.log = []
        patcher = mock.patch.object(O, 'read_fixed', self.read)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, path, owner, maximum):
        self.log.append(('read', path, owner, maximum))
        if self.error is not None:
            raise self.error
        return self.saved

    def recover(self, decision=None):
        return self.evaluator._history_recovery({'decision_sha256': 'd' * 64} if decision is None else decision)

    def test_pages_in_the_decision_are_used_without_reading(self):
        material = self.evaluator._history_recovery({'history_pages': self.pages})
        self.assertEqual(material, {'BTC/USDT:USDT': ((1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 12))})
        self.assertEqual(self.log, [])

    def test_saved_pages_are_read_when_the_decision_has_none(self):
        self.assertEqual(self.recover(), {'BTC/USDT:USDT': ((1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 12))})
        self.assertEqual(self.log, [('read', STATE / 'live_rule_history_recovery.json', os.geteuid(), 123_456)])

    def test_saved_pages_must_belong_to_this_decision_and_hash(self):
        cases = [dict(self.saved, decision_sha256='e' * 64), dict(self.saved, pages_sha256='0' * 64),
                 dict(self.saved, extra=1), {k: v for k, v in self.saved.items() if k != 'pages_sha256'},
                 dict(self.saved, pages=[], pages_sha256=O.h([])), [], 'saved', None]
        for saved in cases:
            with self.subTest(saved=saved):
                self.saved = saved
                self.assertIsNone(self.recover())

    def test_unreadable_saved_pages_are_not_recovered(self):
        for error in (FileNotFoundError('x'), PermissionError('x'), ValueError('x'), TypeError('x'), KeyError('x')):
            with self.subTest(error=error):
                self.error = error
                self.assertIsNone(self.recover())
        self.error = RuntimeError('x')
        with self.assertRaises(RuntimeError):
            self.recover()

    def test_a_decision_without_its_hash_is_not_recovered(self):
        self.assertIsNone(self.evaluator._history_recovery({}))

    def test_page_rows_must_be_six_column_lists(self):
        cases = [{'BTC': []}, {'BTC': [[1, 2, 3, 4, 5]]}, {'BTC': [[1, 2, 3, 4, 5, 6, 7]]}, {'BTC': [(1,) * 6]},
                 {'BTC': ([1] * 6,)}, {1: [[1] * 6]}, {'BTC': [[1] * 6] * 1501}, 'pages', [[1] * 6],
                 # A valid first row does not carry a later short, long or tuple row on the same page.
                 {'BTC': [[1] * 6, [1] * 5]}, {'BTC': [[1] * 6, [1] * 6, [1] * 7]}, {'BTC': [[1] * 6, (1,) * 6]},
                 {'BTC': [[1] * 6], 'ETH': [[1] * 6, [1] * 5]}]
        for pages in cases:
            with self.subTest(pages=str(pages)[:40]):
                self.assertIsNone(self.evaluator._history_recovery({'history_pages': pages}))
        material = self.evaluator._history_recovery({'history_pages': {'BTC': [[1] * 6] * 1500, 'ETH': [[2] * 6]}})
        self.assertEqual((len(material['BTC']), material['ETH']), (1500, ((2,) * 6,)))

    def test_empty_pages_recover_nothing(self):
        self.assertEqual(self.evaluator._history_recovery({'history_pages': {}}), {})


if __name__ == '__main__':
    unittest.main()
