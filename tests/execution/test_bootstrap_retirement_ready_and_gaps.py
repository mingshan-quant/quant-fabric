"""Freqtrade bootstrap helpers: the signed retirement exit that waits for every live wire row to be adopted, the
observation gap counters, and the reason code kept from an entry gate detail.  The live wire database is a temporary
SQLite file; no engine, venue, account, order or credential is touched."""
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
from unittest import mock
import unittest

from executor import freqtrade_bootstrap as B


class Guard:
    def __init__(self, plan):
        self.plan, self.calls = plan, 0

    def active_retirement(self):
        self.calls += 1
        return self.plan


def trade(orders=False, stop_orders=False):
    return SimpleNamespace(has_open_orders=orders, has_open_sl_orders=stop_orders)


class RetirementReady(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / 'live_wire.sqlite3'
        self.bot = SimpleNamespace(_qf_live_wire=SimpleNamespace(db=self.db))
        self.plan = {'plan': 'retire'}

    def table(self, *states):
        with sqlite3.connect(self.db) as connection:
            connection.execute('CREATE TABLE live_wire_v1 (id INTEGER PRIMARY KEY, state TEXT)')
            connection.executemany('INSERT INTO live_wire_v1 (state) VALUES (?)', [(s,) for s in states])
        connection.close()

    def ready(self, guard=None, open_trade=None):
        return B.signed_retirement_ready(self.bot, open_trade or trade(), guard or Guard(self.plan))

    def test_the_plan_is_returned_once_every_wire_row_is_adopted(self):
        self.table()
        self.assertIs(self.ready(), self.plan)
        self.db.unlink()
        self.table('ADOPTED', 'ADOPTED_NO_ORDER', 'ADOPTED')
        self.assertIs(self.ready(), self.plan)

    def test_any_other_wire_state_holds_the_exit(self):
        for state in ('PENDING', 'SENT', 'adopted', 'ADOPTED ', 'UNCERTAIN'):
            with self.subTest(state=state):
                if self.db.exists():
                    self.db.unlink()
                self.table('ADOPTED', state)
                self.assertIsNone(self.ready())

    def test_an_unadopted_row_holds_the_exit_wherever_it_sits(self):
        for states in (('PENDING', 'ADOPTED', 'ADOPTED_NO_ORDER'), ('ADOPTED', 'SENT', 'ADOPTED_NO_ORDER'),
                       ('ADOPTED_NO_ORDER', 'ADOPTED', 'UNCERTAIN', 'ADOPTED'), ('SENT', 'PENDING', 'ADOPTED')):
            with self.subTest(states=states):
                if self.db.exists():
                    self.db.unlink()
                self.table(*states)
                self.assertIsNone(self.ready())

    def test_no_active_plan_means_no_exit(self):
        self.table()
        guard = Guard(None)
        self.assertIsNone(self.ready(guard))
        self.assertEqual(guard.calls, 1)

    def test_open_orders_or_stop_orders_hold_the_exit(self):
        self.table()
        for open_trade in (trade(orders=True), trade(stop_orders=True), trade(True, True)):
            with self.subTest(trade=vars(open_trade)):
                self.assertIsNone(self.ready(open_trade=open_trade))

    def test_open_orders_are_checked_before_the_database(self):
        with mock.patch.object(B.sqlite3, 'connect', side_effect=AssertionError('database read')):
            self.assertIsNone(self.ready(open_trade=trade(orders=True)))
            self.assertIsNone(self.ready(Guard(None)))

    def test_an_unreadable_database_holds_the_exit_without_creating_it(self):
        self.assertIsNone(self.ready())
        self.assertFalse(self.db.exists())
        with sqlite3.connect(self.db) as connection:
            connection.execute('CREATE TABLE other (x)')
        connection.close()
        self.assertIsNone(self.ready())

    def test_the_database_is_opened_read_only_with_a_short_timeout(self):
        self.table()
        real = sqlite3.connect
        calls = []

        def connect(*args, **kwargs):
            calls.append((args, kwargs))
            return real(*args, **kwargs)
        with mock.patch.object(B.sqlite3, 'connect', connect):
            self.assertIs(self.ready(), self.plan)
        self.assertEqual(calls, [((self.db.as_uri() + '?mode=ro',), {'uri': True, 'timeout': .2})])

    def test_the_database_is_closed_after_the_read(self):
        self.table('ADOPTED')
        opened = []
        real = sqlite3.connect

        def connect(*args, **kwargs):
            opened.append(real(*args, **kwargs))
            return opened[-1]
        with mock.patch.object(B.sqlite3, 'connect', connect):
            self.ready()
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute('SELECT 1')

    def test_other_errors_are_not_hidden(self):
        with mock.patch.object(B.sqlite3, 'connect', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.ready()

    def test_the_exit_reason_name(self):
        self.assertEqual(B.SIGNED_RETIREMENT_EXIT_REASON, 'qf_signed_retirement')


class Gaps(unittest.TestCase):
    def test_no_counter_is_kept_without_a_store(self):
        with mock.patch.object(B, 'stamp', side_effect=AssertionError('stamped')):
            self.assertIsNone(B._entry_gap(None, 'ANALYSIS', 'SAMPLE_UNAVAILABLE'))

    def test_each_kind_counts_separately_and_the_last_gap_is_recorded(self):
        gaps = {}
        with mock.patch.object(B, 'stamp', side_effect=['T1', 'T2', 'T3']):
            B._entry_gap(gaps, 'ANALYSIS', 'SAMPLE_UNAVAILABLE')
            B._entry_gap(gaps, 'ANALYSIS', 'FILTERED')
            B._entry_gap(gaps, 'CALLBACK', 'NO_RECEIVER')
        self.assertEqual(gaps, {'ANALYSIS': 2, 'CALLBACK': 1, 'last_reason': 'NO_RECEIVER',
                                'last_kind': 'CALLBACK', 'last_at': 'T3'})

    def test_an_empty_store_is_still_a_store(self):
        gaps = {}
        with mock.patch.object(B, 'stamp', return_value='T'):
            B._entry_gap(gaps, 'CALLBACK', 'R')
        self.assertEqual(gaps['CALLBACK'], 1)

    def test_the_counter_stops_at_the_largest_signed_32_bit_value(self):
        for start, after in ((2**31 - 3, 2**31 - 2), (2**31 - 2, 2**31 - 1), (2**31 - 1, 2**31 - 1),
                             (2**40, 2**31 - 1)):
            with self.subTest(start=start):
                gaps = {'ANALYSIS': start}
                with mock.patch.object(B, 'stamp', return_value='T'):
                    B._entry_gap(gaps, 'ANALYSIS', 'R')
                self.assertEqual(gaps['ANALYSIS'], after)

    def test_the_time_is_the_current_utc_stamp(self):
        gaps = {}
        B._entry_gap(gaps, 'ANALYSIS', 'R')
        self.assertRegex(gaps['last_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$')


class Reason(unittest.TestCase):
    def test_kept_codes(self):
        for value, code in (('PASS', 'PASS'), ('PASS:anything', 'PASS'), ('a_b', 'a_b'), ('ab_c9_d', 'ab_c9_d'),
                            ('ordinary_x:detail:more', 'ordinary_x'), ('a_' + 'x' * 100, 'a_' + 'x' * 100),
                            ('A_B', 'A_B'), ('WAIT_ROOT_1', 'WAIT_ROOT_1'), ('A' + '_B' * 12, 'A' + '_B' * 12)):
            with self.subTest(value=value):
                self.assertEqual(B.entry_observation_reason(value), code)

    def test_unknown_codes(self):
        for value in ('', ':a_b', 'a_', 'A_B\n', 'pass', 'PASS ', 'abc', 'ABC', 'a_' + 'x' * 101, 'A' + '_B' * 13, 'Ab_c',
                      'a_B', '1a_b', 'a-b', 'a_b\n', ' a_b', 'A_b', 'A__B', None, b'a_b', 7, ['a_b']):
            with self.subTest(value=value):
                self.assertEqual(B.entry_observation_reason(value), 'UNKNOWN')

    def test_only_text_is_read(self):
        class Code:
            def __str__(self):
                return 'PASS'
        self.assertEqual(B.entry_observation_reason(Code()), 'UNKNOWN')

    def test_a_text_subclass_is_text(self):
        class Text(str):
            pass
        self.assertEqual(B.entry_observation_reason(Text('a_b:detail')), 'a_b')


if __name__ == '__main__':
    unittest.main()
