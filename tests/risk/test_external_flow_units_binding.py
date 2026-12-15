"""Binding tests for AccountGate's external-flow helpers.

_flows takes only complete USDT external-flow records inside (start, end],
once each; _rescaled scales a level only by flows after it was set and drops
an unclocked peak reading within FLOW_SETTLE_MS of a transfer; _anchor picks
the last balance that cannot already hold a transfer; and the cursor
accessors are LIVE-only.
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import FLOW_LATE_MS, FLOW_SETTLE_MS, AccountGate, GateError, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

T0 = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
D = Decimal


def record(tran, t, income, kind='TRANSFER', asset='USDT', **extra):
    return dict({'tranId': tran, 'time': t, 'incomeType': kind, 'income': income, 'asset': asset}, **extra)


class GateCase(unittest.TestCase):
    mode = 'LIVE'

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = T0
        self.gate = AccountGate(self.path, environment=self.mode, exchange='binance', account_id='acct',
                                policy=dynamic_policy() if self.mode == 'LIVE' else dict(LEGACY_POLICY),
                                clock=lambda: self.now)

    def flows(self, records, start, end, write=True):
        with self.gate.tx() as c:
            return self.gate._flows(c, records, start, end, write=write)

    def stored(self):
        with sqlite3.connect(self.path) as c:
            return c.execute('SELECT tran_id,income_type,time_ms,amount FROM account_gate_flows ORDER BY rowid').fetchall()


class Flows(GateCase):
    def test_incomplete_record_rejected(self):
        full = record(1, 50, '1')
        for key in full:
            with self.subTest(missing=key):
                with self.assertRaises(GateError) as caught:
                    self.flows([{k: v for k, v in full.items() if k != key}], 0, 100)
                self.assertEqual(str(caught.exception), 'external_flow_record')
        with self.assertRaises(GateError):
            self.flows([[full]], 0, 100)
        self.assertEqual(self.flows([dict(full, info='x')], 0, 100), [(50, D('1'), ('1', 'TRANSFER'))])

    def test_window_is_open_start_closed_end(self):
        got = self.flows([record('a', 10, '1'), record('b', 11, '2'), record('c', 20, '3'), record('d', 21, '4')], 10, 20)
        self.assertEqual([key[0] for _, _, key in got], ['b', 'c'])

    def test_only_usdt_external_flow_types(self):
        got = self.flows([record('a', 5, '1', kind='REALIZED_PNL'), record('b', 5, '1', asset='BNB'),
                          record('c', 5, '1', kind='COIN_SWAP_WITHDRAW')], 0, 10)
        self.assertEqual(got, [(5, D('1'), ('c', 'COIN_SWAP_WITHDRAW'))])

    def test_each_record_counted_once_and_sorted(self):
        records = [record(2, '7', -3.5), record(1, 7, '2'), record(1, 3, '1', kind='INTERNAL_TRANSFER')]
        got = self.flows(records, 0, 10)
        self.assertEqual(got, [(3, D('1'), ('1', 'INTERNAL_TRANSFER')), (7, D('2'), ('1', 'TRANSFER')),
                               (7, D('-3.5'), ('2', 'TRANSFER'))])
        self.assertEqual(self.stored(), [('2', 'TRANSFER', 7, '-3.5'), ('1', 'TRANSFER', 7, '2'),
                                         ('1', 'INTERNAL_TRANSFER', 3, '1')])
        self.assertEqual(self.flows(records, 0, 10), [])

    def test_read_only_mode_reports_unseen_without_writing(self):
        self.flows([record(1, 5, '1')], 0, 10)
        got = self.flows([record(1, 5, '1'), record(2, 6, '2')], 0, 10, write=False)
        self.assertEqual(got, [(6, D('2'), ('2', 'TRANSFER'))])
        self.assertEqual(len(self.stored()), 1)


class Rescaled(unittest.TestCase):
    rescaled = staticmethod(AccountGate._rescaled)

    def test_level_scales_only_for_flows_after_it_was_set(self):
        levels = self.rescaled([D(100), D(100), D(100)], [D(1000)], [(10, D(-500))], since=[9, 10, 11])
        self.assertEqual(levels, [D(50), D(100), D(100)])

    def test_flows_apply_in_order(self):
        levels = self.rescaled([D(100)], [D(100), D(200)], [(5, D(100)), (6, D(-100))])
        self.assertEqual(levels, [D(100)])
        self.assertEqual(self.rescaled([D(100)], [D(100)], [(5, D(100))]), [D(200)])

    def test_non_positive_equity_around_flow_rejected(self):
        for before, amount in ((D(0), D(1)), (D(-1), D(5)), (D(10), D(-10)), (D(10), D(-11))):
            with self.subTest(before=before, amount=amount):
                with self.assertRaises(GateError) as caught:
                    self.rescaled([D(1)], [before], [(5, amount)])
                self.assertEqual(str(caught.exception), 'external_flow_equity')
        self.assertEqual(self.rescaled([D(10)], [D(10)], [(5, D('-9.99'))]), [D('0.01')])

    def test_unclocked_peak_reading_within_settle_window_is_dropped(self):
        t = 1000
        since = [t, t + FLOW_SETTLE_MS, t + FLOW_SETTLE_MS + 1, t, t - 1]
        levels = self.rescaled([D(7)] * 5, [D(100)], [(t, D(100))], since=since, drop=4)
        self.assertEqual(levels, [D(0), D(0), D(7), D(0), D(14)])

    def test_clocked_or_non_peak_level_is_not_dropped(self):
        t = 1000
        levels = self.rescaled([D(7), D(7)], [D(100)], [(t, D(100))], since=[t, t], drop=1, known=[True, False])
        self.assertEqual(levels, [D(7), D(7)])

    def test_chain_gives_equity_before_each_flow(self):
        self.assertEqual(AccountGate._chain(D(100), [(1, D(5)), (2, D(-20)), (3, D(1))]), [D(100), D(105), D(85)])


class Anchor(GateCase):
    def equity(self, at_ms, equity, pos_ms=None):
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO account_gate_equity(scope,at_ms,equity,pos_ms) VALUES(?,?,?,?)',
                      (self.gate.scope, at_ms, equity, pos_ms))

    def flow(self, tran, time_ms, amount):
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO account_gate_flows(scope,tran_id,income_type,time_ms,amount) VALUES(?,?,?,?,?)',
                      (self.gate.scope, tran, 'TRANSFER', time_ms, amount))

    def anchor(self, t):
        with self.gate.tx() as c:
            return self.gate._anchor(c, t)

    def test_no_balance_before_transfer(self):
        self.equity(2000, '10')
        self.assertIsNone(self.anchor(2000))

    def test_last_balance_strictly_before_by_wallet_clock(self):
        self.equity(1000, '10')
        self.equity(3000, '20', pos_ms=1500)
        self.equity(4000, '30', pos_ms=2000)
        self.assertEqual(self.anchor(2000), (1500, '20', 3000))
        self.assertEqual(self.anchor(2001), (2000, '30', 4000))

    def test_unclocked_balance_with_no_ambiguous_transfer_anchors(self):
        self.equity(1000, '10')
        self.assertEqual(self.anchor(5000), (1000, '10', 1000))

    def test_unclocked_balance_that_may_miss_earlier_transfer_steps_back(self):
        base = 10 * FLOW_LATE_MS
        self.equity(base - 100, '50', pos_ms=base - 100)
        self.equity(base, '100')
        self.flow('x', base - 10, '40')
        # 100 - ... : read at base could be 100 without the +40 (before it 60 > 0), so it cannot anchor.
        self.assertEqual(self.anchor(base + 10), (base - 100, '50', base - 100))

    def test_unclocked_balance_that_cannot_miss_transfer_anchors(self):
        base = 10 * FLOW_LATE_MS
        self.equity(base - 100, '50', pos_ms=base - 100)
        self.equity(base, '10')
        self.flow('x', base - 10, '-20')
        # Without the -20 the balance would have been 10 + (-20) <= 0: impossible, so it holds it.
        self.assertEqual(self.anchor(base + 10), (base, '10', base))

    def test_balance_that_would_be_exactly_zero_without_transfer_anchors(self):
        base = 10 * FLOW_LATE_MS
        self.equity(base - 100, '50', pos_ms=base - 100)
        self.equity(base, '20')
        self.flow('x', base - 10, '-20')
        self.assertEqual(self.anchor(base + 10), (base, '20', base))

    def test_transfers_older_than_late_window_are_taken_as_shown(self):
        base = 10 * FLOW_LATE_MS
        self.equity(base - FLOW_LATE_MS - 100, '50', pos_ms=base - FLOW_LATE_MS - 100)
        self.equity(base, '100')
        self.flow('x', base - FLOW_LATE_MS - 1, '40')
        self.assertEqual(self.anchor(base + 10), (base, '100', base))


class Unnet(GateCase):
    G = 10_000

    def setUp(self):
        super().setUp()
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO account_gate_flow_cursor(scope,through_ms) VALUES(?,?)', (self.gate.scope, 50_000))
            # Netted at G: +100 on an equity-before of 900, so undo scales by 900/1000.
            c.execute('INSERT INTO account_gate_flows VALUES(?,?,?,?,?,?)',
                      (self.gate.scope, 'n', 'TRANSFER', self.G, '100', '900'))
            for at, value, pos in ((self.G - 1, '1000', None), (self.G, '2000', None), (self.G + 5, '3000', self.G - 2)):
                c.execute('INSERT INTO account_gate_peaks(scope,at_ms,value,pos_ms) VALUES(?,?,?,?)',
                          (self.gate.scope, at, value, pos))

    def unnet(self, new, *, day_start='500', day_ms=None):
        self.state = {'day_start_equity': day_start}
        with self.gate.tx() as c:
            return self.gate._unnet(c, [(t, D(a), ('k', 'TRANSFER')) for t, a in new], self.state, day_ms)

    def peaks(self):
        with sqlite3.connect(self.path) as c:
            return [(at, D(v)) for at, v in c.execute('SELECT at_ms,value FROM account_gate_peaks ORDER BY at_ms')]

    def equity_before(self):
        with sqlite3.connect(self.path) as c:
            return c.execute('SELECT equity_before FROM account_gate_flows WHERE tran_id=?', ('n',)).fetchone()[0]

    def test_earlier_late_transfer_undoes_netted_one_on_levels_before_it(self):
        redo = self.unnet([(self.G - 500, '7')])
        self.assertEqual(redo, [(self.G, D('100'), ('n', 'TRANSFER'))])
        self.assertEqual(self.peaks(), [(self.G - 1, D('900')), (self.G, D('2000')), (self.G + 5, D('2700'))])
        self.assertEqual(D(self.state['day_start_equity']), D('450'))
        self.assertIsNone(self.equity_before())

    def test_day_start_undone_only_if_set_before_netted_transfer(self):
        self.unnet([(self.G - 500, '7')], day_ms=self.G + 1)
        self.assertEqual(self.state['day_start_equity'], '500')
        self.setUp()
        self.unnet([(self.G - 500, '7')], day_ms=self.G - 1)
        self.assertEqual(D(self.state['day_start_equity']), D('450'))
        self.setUp()
        self.unnet([(self.G - 500, '7')], day_start=None)
        self.assertIsNone(self.state['day_start_equity'])

    def test_new_transfers_at_or_after_netted_one_change_nothing(self):
        for t in (self.G, self.G + 1):
            with self.subTest(t=t):
                self.setUp()
                self.assertEqual(self.unnet([(t, '7')]), [])
                self.assertEqual(self.equity_before(), '900')
                self.assertEqual(self.peaks()[0], (self.G - 1, D('1000')))

    def test_any_new_earlier_transfer_counts_even_beside_a_later_one(self):
        self.assertEqual(len(self.unnet([(self.G + 100, '7'), (self.G - 500, '3')])), 1)

    def test_balance_read_between_keeps_netted_transfer(self):
        for pos in (self.G - 500, self.G - 200):
            with self.subTest(pos=pos):
                self.setUp()
                with sqlite3.connect(self.path) as c:
                    c.execute('INSERT INTO account_gate_equity(scope,at_ms,equity,pos_ms) VALUES(?,?,?,?)',
                              (self.gate.scope, self.G - 100, '950', pos))
                self.assertEqual(self.unnet([(self.G - 500, '7')]), [])
        self.setUp()
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO account_gate_equity(scope,at_ms,equity,pos_ms) VALUES(?,?,?,?)',
                      (self.gate.scope, self.G - 600, '950', self.G - 600))
        self.assertEqual(len(self.unnet([(self.G - 500, '7')])), 1)

    def test_unbound_peak_and_crossings_are_undone_by_their_own_times(self):
        with sqlite3.connect(self.path) as c:
            c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=?,unbound_ms=?', ('1000', self.G - 1))
            c.execute('INSERT INTO account_gate_crossings(scope,at_ms,equity,peak,peak_ms,candidates) VALUES(?,?,?,?,?,?)',
                      (self.gate.scope, self.G, '700', '1000', self.G - 1, '[[%d, "1000", 0], [%d, "2000", 1]]' % (self.G - 1, self.G)))
            c.execute('INSERT INTO account_gate_crossings(scope,at_ms,equity,peak,peak_ms,candidates) VALUES(?,?,?,?,?,?)',
                      (self.gate.scope, self.G - 1, '700', '1000', self.G - 2, '[]'))
        self.unnet([(self.G - 500, '7')])
        with sqlite3.connect(self.path) as c:
            self.assertEqual(D(c.execute('SELECT unbound_peak FROM account_gate_flow_cursor').fetchone()[0]), D('900'))
            rows = {at: (D(peak), cands) for at, peak, cands in
                    c.execute('SELECT at_ms,peak,candidates FROM account_gate_crossings')}
        self.assertEqual(rows[self.G - 1], (D('1000'), '[]'))
        peak, cands = rows[self.G]
        self.assertEqual(peak, D('900'))
        self.assertEqual([[x[0], D(x[1]), x[2]] for x in json.loads(cands)],
                         [[self.G - 1, D('900'), 0], [self.G, D('2000'), 1]])

    def test_unbound_peak_set_at_or_after_netted_transfer_is_kept(self):
        with sqlite3.connect(self.path) as c:
            c.execute('UPDATE account_gate_flow_cursor SET unbound_peak=?,unbound_ms=?', ('1000', self.G))
        self.unnet([(self.G - 500, '7')])
        with sqlite3.connect(self.path) as c:
            self.assertEqual(c.execute('SELECT unbound_peak FROM account_gate_flow_cursor').fetchone()[0], '1000')


class CursorAccess(GateCase):
    def observe(self, flows):
        value = dict(environment='LIVE', exchange='binance', account_id='acct', source_kind='OWNER_ACCOUNT_ALL_WRITERS',
                     source_sha256='c' * 64, observed_at=stamp(self.now), equity='800', position_margin='0',
                     pair_notionals={}, unknown_orders=0, reconciled=True, execution_version='v1',
                     available_balance='800', reflected_client_order_ids=[])
        self.gate.observe_account(value, flows=flows)

    def test_cursor_and_seed_start_empty_then_follow_state(self):
        self.assertIsNone(self.gate.flow_cursor())
        self.assertIsNone(self.gate.flow_seed_ms())
        self.observe(None)
        self.assertEqual(self.gate.flow_seed_ms(), int(T0.timestamp() * 1000))
        self.assertIsNone(self.gate.flow_cursor())
        self.gate.apply_external_flows([], through_ms=int(T0.timestamp() * 1000) - 5, equity='800')
        self.assertEqual(self.gate.flow_cursor(), int(T0.timestamp() * 1000) - 5)


class CursorAccessTest(GateCase):
    mode = 'TEST'

    def test_cursor_accessors_are_live_only(self):
        for call in (self.gate.flow_cursor, self.gate.flow_seed_ms):
            with self.subTest(call=call.__name__):
                with self.assertRaises(GateError) as caught:
                    call()
                self.assertEqual(str(caught.exception), 'external_flow_cursor')


if __name__ == '__main__':
    unittest.main()
