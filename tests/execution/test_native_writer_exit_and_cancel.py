"""NativeWriter exit, cancel and the ORM trade they act on.

A cycle is found by its entry or exit client in the guard database; the
trade is the one the journal maps to the entry client, checked against
the ORM. An exit sells the whole remaining amount once, with no open
order on the trade. A partial exit that ended in a known terminal state
gets the next stable child client; an unknown, open or unbound one is
returned instead of a new order; at most 16 children. A cancel acts on
the one original order the journal bound, as queried from the exchange,
under the bot's exit lock. Each case changes one input against doubles
for the bot, journal and collector.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Blocked

PAIR = 'BTC/USDT:USDT'
ENTRY, EXIT = 'qf-dp-entry', 'qf-dp-exit'
CYCLE = dict(cycle='C1', entry_id=ENTRY, exit_id=EXIT)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE daily_probe_cycles(body TEXT)')
            c.execute('INSERT INTO daily_probe_cycles VALUES(?)', (json.dumps(CYCLE),))
            c.execute('INSERT INTO daily_probe_cycles VALUES(?)',
                      (json.dumps(dict(cycle='C0', entry_id='other-entry', exit_id='other-exit')),))
            c.commit()
        self.journal = Mock()
        self.journal.attach_snapshot.side_effect = lambda s: self.rows
        self.priors = {}
        self.journal.lookup.side_effect = lambda rid: self.priors.get(rid)
        self.journal.dispatch_once.return_value = 'DISPATCHED'
        self.runtime = Mock(journal=self.journal, binding=dict(run_id='R'))
        self.runtime.guard.db = self.db
        self.runtime.guard.state = 'STATE'
        self.rows = [dict(request_id=ENTRY, trade_id=7, pair=PAIR)]
        self.orders = []
        self.snapshot = lambda: dict(source='native_freqtrade_sqlite_readonly', orders=self.orders)
        self.collect = Mock(side_effect=lambda state, binding: self.snapshot())
        self.trade = SimpleNamespace(id=7, pair=PAIR, enter_tag=ENTRY, is_short=False,
                                     is_open=True, amount=2.0, orders=[])
        self.trade_get = Mock(side_effect=lambda tid: self.trade)
        self.bot = Mock()
        self.bot._exit_lock = threading.Lock()
        self.commit = Mock()
        self.writer = NativeWriter(self.runtime, self.bot, collect=self.collect, quotes=None,
                                   trade_get=self.trade_get, commit=self.commit,
                                   exit_check=Mock(return_value='EXIT_CHECK'))

    def order(self, oid, *, status='closed', is_open=False, side='sell', trade_id=7):
        return dict(order_id=oid, ft_trade_id=trade_id, ft_order_side=side,
                    ft_is_open=is_open, status=status)


class CycleAndTrade(Base):
    def test_cycle_is_found_by_entry_or_exit_client_once(self):
        self.assertEqual(self.writer._cycle(ENTRY), CYCLE)
        self.assertEqual(self.writer._cycle(EXIT), CYCLE)
        for name, request, extra in (('missing', 'nobody', None),
                                     ('duplicate', ENTRY, dict(cycle='C2', entry_id=ENTRY, exit_id='x'))):
            with self.subTest(name):
                if extra:
                    with closing(sqlite3.connect(self.db)) as c:
                        c.execute('INSERT INTO daily_probe_cycles VALUES(?)', (json.dumps(extra),))
                        c.commit()
                with self.assertRaisesRegex(Blocked, '^existing_daily_cycle_required$'):
                    self.writer._cycle(request)

    def test_trade_is_the_ORM_trade_the_journal_maps_to_the_entry(self):
        trade, s = self.writer._trade(CYCLE)
        self.assertIs(trade, self.trade)
        self.trade_get.assert_called_once_with(7)
        self.runtime.lease.verify.assert_called_once_with()
        self.collect.assert_called_once_with('STATE', self.runtime.binding)
        self.journal.attach_snapshot.assert_called_once_with(s)

    def test_trade_refusals(self):
        cases = dict(
            no_entry_row=('rows', [dict(request_id=EXIT, trade_id=7, pair=PAIR)], 'native_entry_mapping_unknown'),
            no_ORM_trade=('trade', None, 'native_ORM_trade_binding'),
            other_id=('id', 8, 'native_ORM_trade_binding'),
            other_pair=('pair', 'ETH/USDT:USDT', 'native_ORM_trade_binding'),
            other_tag=('enter_tag', 'other', 'native_ORM_trade_binding'),
            short=('is_short', True, 'native_ORM_trade_binding'))
        for name, (field, value, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                if field == 'rows':
                    self.rows = value
                elif field == 'trade':
                    self.trade = None
                else:
                    setattr(self.trade, field, value)
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.writer._trade(CYCLE)

    def test_snapshot_must_come_from_the_original_collector(self):
        self.snapshot = lambda: dict(source='other', orders=[])
        with self.assertRaisesRegex(Blocked, '^original_native_collector_required$'):
            self.writer._trade(CYCLE)
        self.journal.attach_snapshot.assert_not_called()


class Exit(Base):
    def exit(self, **kw):
        args = dict(client_id=EXIT, pair=PAIR, amount='2', reduce_only=True)
        args.update(kw)
        return self.writer.exit_once(**args)

    def test_first_exit_sells_the_whole_remaining_amount_under_the_exit_lock(self):
        held = []
        self.bot.execute_trade_exit.side_effect = lambda *a, **k: held.append(self.bot._exit_lock.locked()) or 'SOLD'
        self.bot.exchange.get_rate.return_value = 101.5
        self.journal.dispatch_once.side_effect = lambda **k: k['call_native']()
        self.orders = [self.order('o-entry', side='buy')]
        self.assertEqual(self.exit(), 'SOLD')
        self.assertEqual(held, [True])
        kwargs = self.journal.dispatch_once.call_args.kwargs
        self.assertEqual({k: v for k, v in kwargs.items() if k != 'call_native'},
                         dict(request_id=EXIT, cycle_id='C1', kind='EXIT', pair=PAIR,
                              params={'amount': '2'}))
        self.bot.exchange.get_rate.assert_called_once_with(PAIR, side='exit', is_short=False, refresh=True)
        self.bot.execute_trade_exit.assert_called_once_with(
            self.trade, 101.5, 'EXIT_CHECK', exit_tag=EXIT, ordertype='market',
            skip_custom_exit_price=True)

    def test_exit_refusals(self):
        cases = dict(
            not_reduce_only=(dict(reduce_only=False), None, 'native_exit_actual_remaining_only'),
            truthy_reduce_only=(dict(reduce_only=1), None, 'native_exit_actual_remaining_only'),
            other_pair=(dict(pair='ETH/USDT:USDT'), None, 'native_exit_actual_remaining_only'),
            less_than_remaining=(dict(amount='1.9'), None, 'native_exit_actual_remaining_only'),
            nothing_remaining=(dict(amount='0'), 0.0, 'native_exit_actual_remaining_only'),
            open_order_on_trade=(dict(), 'open', 'native_exit_existing_open_order'))
        for name, (kw, change, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                if change == 0.0:
                    self.trade.amount = 0.0
                elif change == 'open':
                    self.orders = [self.order('o-x', status='open', is_open=True),
                                   self.order('o-other', status='open', is_open=True, trade_id=9)]
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.exit(**kw)
                self.journal.dispatch_once.assert_not_called()

    def test_open_order_of_another_trade_does_not_block_the_exit(self):
        self.orders = [self.order('o-other', status='open', is_open=True, trade_id=9)]
        self.assertEqual(self.exit(), 'DISPATCHED')


class PartialExitChildren(Base):
    def dispatch(self):
        return self.writer._dispatch_exit(CYCLE, self.trade, '2', 'CALLBACK')

    def bound(self, rid, oid, **order):
        self.priors[rid] = dict(request_id=rid, state='BOUND', original_order_id=oid)
        self.orders.append(self.order(oid, **order))

    def dispatched_as(self, rid, kind):
        kwargs = self.journal.dispatch_once.call_args.kwargs
        self.assertEqual((kwargs['request_id'], kwargs['kind'], kwargs['call_native']),
                         (rid, kind, 'CALLBACK'))
        self.assertEqual(kwargs['params'], {'amount': '2'})

    def test_terminal_partial_exits_get_the_next_child(self):
        for status in ('closed', 'canceled', 'expired', 'rejected'):
            with self.subTest(status):
                self.setUp()
                self.bound(EXIT, 'o1', status=status)
                self.assertEqual(self.dispatch(), 'DISPATCHED')
                self.dispatched_as(EXIT + '-1', 'EXIT:1')

    def test_children_that_never_created_an_order_are_skipped(self):
        self.priors[EXIT] = dict(state='NO_CREATE', original_order_id=None)
        self.bound(EXIT + '-1', 'o1')
        self.dispatch()
        self.dispatched_as(EXIT + '-2', 'EXIT:2')

    def test_sixteen_children_are_allowed_and_a_seventeenth_is_refused(self):
        for chain in ('NO_CREATE', 'TERMINAL'):
            with self.subTest(chain):
                self.setUp()
                for n in range(16):
                    rid = EXIT if n == 0 else '%s-%d' % (EXIT, n)
                    if chain == 'NO_CREATE':
                        self.priors[rid] = dict(state='NO_CREATE', original_order_id=None)
                    else:
                        self.bound(rid, 'o%d' % n)
                self.dispatch()
                self.dispatched_as(EXIT + '-16', 'EXIT:16')
                self.journal.dispatch_once.reset_mock()
                if chain == 'NO_CREATE':
                    self.priors[EXIT + '-16'] = dict(state='NO_CREATE', original_order_id=None)
                else:
                    self.bound(EXIT + '-16', 'o16')
                with self.assertRaisesRegex(Blocked, '^native_partial_exit_child_cap$'):
                    self.dispatch()
                self.journal.dispatch_once.assert_not_called()

    def test_unknown_open_or_unbound_predecessor_is_returned_without_a_new_order(self):
        cases = dict(
            order_not_in_snapshot=dict(state='BOUND', original_order_id='gone'),
            not_bound=dict(state='DISPATCHED', original_order_id='o1'),
            no_create_with_order=dict(state='NO_CREATE', original_order_id='o1'))
        for name, prior in cases.items():
            with self.subTest(name):
                self.setUp()
                self.orders = [self.order('o1')]
                self.priors[EXIT] = prior
                self.assertEqual(self.dispatch(), dict(prior, resubmission=False))
                self.journal.dispatch_once.assert_not_called()
        with self.subTest('open'):
            self.setUp()
            self.bound(EXIT, 'o1', status='open', is_open=True)
            self.assertEqual(self.dispatch(), dict(self.priors[EXIT], resubmission=False))
            self.journal.dispatch_once.assert_not_called()

    def test_closed_or_empty_trade_returns_the_last_exit(self):
        for field, value in (('is_open', False), ('amount', 0.0)):
            with self.subTest(field):
                self.setUp()
                setattr(self.trade, field, value)
                self.bound(EXIT, 'o1')
                self.assertIs(self.dispatch(), self.priors[EXIT])
                self.journal.dispatch_once.assert_not_called()

    def test_predecessor_must_be_a_sell_of_this_trade_in_a_known_state(self):
        cases = dict(
            other_trade=(dict(trade_id=9), 'native_exit_child_binding'),
            buy=(dict(side='buy'), 'native_exit_child_binding'),
            unknown_status=(dict(status='new'), 'native_exit_predecessor_unknown'))
        for name, (order, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.bound(EXIT, 'o1', **order)
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.dispatch()
                self.journal.dispatch_once.assert_not_called()


class Cancel(Base):
    def setUp(self):
        super().setUp()
        self.priors[ENTRY] = dict(original_order_id='o-entry')
        self.orm = SimpleNamespace(order_id='o-entry')
        self.trade.orders = [SimpleNamespace(order_id='o-other'), self.orm]
        self.bot.exchange.fetch_order.return_value = dict(id='o-entry')
        held = []
        self.held = held
        self.bot.handle_cancel_enter.side_effect = lambda *a, **k: held.append(self.bot._exit_lock.locked()) or 'CANCELED'
        self.commit.side_effect = lambda: held.append(('commit', self.bot._exit_lock.locked()))

    def cancel(self, pair=PAIR):
        return self.writer.cancel_once(client_id=ENTRY, pair=pair)

    def test_cancel_acts_on_the_one_bound_original_order_under_the_exit_lock(self):
        self.assertEqual(self.cancel(), dict(original_order_id='o-entry', cancel_result='CANCELED',
                                             reconciled=False))
        self.bot.exchange.fetch_order.assert_called_once_with('o-entry', PAIR)
        self.bot.handle_cancel_enter.assert_called_once_with(
            self.trade, dict(id='o-entry'), self.orm, 'R39_DAILY_DISABLE_OR_HOLD', replacing=False)
        self.assertEqual(self.held, [True, ('commit', True)])

    def test_cancel_refusals(self):
        cases = dict(
            no_intent=('intent', None, 'native_cancel_original_ID_unknown'),
            no_original_id=('intent', dict(original_order_id=None), 'native_cancel_original_ID_unknown'),
            other_pair=('pair', 'ETH/USDT:USDT', 'native_cancel_original_ID_unknown'),
            not_in_ORM=('orm', [SimpleNamespace(order_id='o-other')], 'native_cancel_original_ORM_order_unknown'),
            twice_in_ORM=('orm', 'twice', 'native_cancel_original_ORM_order_unknown'),
            query_changed=('fetch', dict(id='o-new'), 'native_cancel_query_ID_changed'))
        for name, (field, value, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                pair = PAIR
                if field == 'intent':
                    self.priors[ENTRY] = value
                elif field == 'pair':
                    pair = value
                elif field == 'orm':
                    self.trade.orders = [self.orm, SimpleNamespace(order_id='o-entry')] if value == 'twice' else value
                else:
                    self.bot.exchange.fetch_order.return_value = value
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.cancel(pair)
                self.bot.handle_cancel_enter.assert_not_called()
                self.commit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
