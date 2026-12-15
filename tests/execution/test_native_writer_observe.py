"""NativeWriter.observe: one daily cycle as the original bot's database shows it.

The observation reads the bot's orders and trades and the bridge's bindings
of client ids to them, then reports each client's normalized order status,
the position the entry holds, whether anything open on the account is
foreign to the cycle, the risk numbers of the entry gate and, only when the
account is reconciled, a fresh quote within one percent of the mark. Each
case changes one input against doubles for the bot, gate and collector and
a real bindings database.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Blocked, stamp

PAIR, OTHER, DYN = 'ETH/USDT:USDT', 'BNB/USDT:USDT', 'SOL/USDT:USDT'
ENTRY, EXIT = 'qf-dp-entry', 'qf-dp-exit'
IDS = [ENTRY, EXIT]
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)
STRATEGY = 'DailyProbe'
GATE = dict(snapshot_sha256='S1', equity='1000', day_start_equity='990', peak_equity='1010',
            risk_date='2026-12-01', account_gate=dict(equity='2000', day_start_equity='1990',
                                                      peak_equity='2010', risk_day_utc='2026-11-30'))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE daily_native_bindings(request_id TEXT, order_id TEXT, trade_id INTEGER, pair TEXT)')
            c.execute('CREATE TABLE order_bindings(pair TEXT, order_id TEXT)')
            c.commit()
        self.binding = dict(run_id='R1', pairs=[PAIR, OTHER], strategy_class=STRATEGY)
        self.gate = dict(GATE)
        runtime = Mock(binding=self.binding, account=None, entry_block_reason=None,
                       config=dict(mode='LIVE', writer_id='W1', account_id='A1'))
        runtime.guard.db = self.db
        runtime.guard.allow.return_value = (True, None)
        runtime.clock.side_effect = lambda: NOW
        runtime.read_entry_gate.side_effect = lambda: self.gate
        self.runtime = runtime
        self.orders, self.trades = [], []
        self.collect = Mock(side_effect=lambda state, binding: dict(
            source='native_freqtrade_sqlite_readonly', orders=self.orders, trades=self.trades,
            snapshot_sha256='S1'))
        self.quote = dict(observed_at=stamp(NOW - timedelta(seconds=5)), mark='100', raw_sha256='Q1')
        self.quotes = Mock(side_effect=lambda pairs: {p: self.quote for p in pairs})
        self.bot = Mock()
        self.bot.exchange.get_rate.return_value = 100.5
        self.bot.wallets.get_available_stake_amount.return_value = 37.5
        self.writer = NativeWriter(runtime, self.bot, collect=self.collect, quotes=self.quotes,
                                   trade_get=None, commit=None, exit_check=None)

    def bind(self, request_id, order_id, trade_id=7, pair=PAIR, table='daily_native_bindings'):
        with closing(sqlite3.connect(self.db)) as c:
            if table == 'order_bindings':
                c.execute('INSERT INTO order_bindings VALUES(?,?)', (pair, order_id))
            else:
                c.execute('INSERT INTO daily_native_bindings VALUES(?,?,?,?)',
                          (request_id, order_id, trade_id, pair))
            c.commit()

    def trade(self, id=7, **kw):
        t = dict(id=id, pair=PAIR, enter_tag=ENTRY, is_short=False, strategy=STRATEGY,
                 is_open=True, amount='2')
        t.update(kw)
        self.trades.append(t)
        return t

    def order(self, order_id, side='buy', trade_id=7, **kw):
        o = dict(order_id=order_id, ft_trade_id=trade_id, ft_pair=PAIR, ft_order_side=side,
                 filled='2', amount='2', ft_is_open=False, status='closed')
        o.update(kw)
        self.orders.append(o)
        return o

    def filled_entry(self, **order):
        self.trade()
        self.order('o1', **order)
        self.bind(ENTRY, 'o1')

    def observe(self, pair=PAIR, ids=IDS):
        return self.writer.observe(pair=pair, client_ids=list(ids))


class Result(Base):
    def test_fresh_cycle_reports_an_empty_reconciled_ready_account(self):
        result = self.observe()
        self.assertIs(self.writer.last, result)
        self.assertEqual(result, dict(
            execution_path='FREQTRADE_NATIVE', mode='LIVE', pair=PAIR, run_id='R1', writer_id='W1',
            account_id='A1', observed_at='2026-12-01T01:00:30Z', orders={}, position_amount='0',
            position_entry_client_id=None, pending_entry=False, reconciled=True, market_ready=True,
            kill_switch=False, equity='1000', day_start_equity='990', peak_equity='1010',
            risk_day_utc='2026-12-01', snapshot_sha256='S1', cost_receipt='UNKNOWN', ask='100.5',
            quote_at=self.quote['observed_at'], quote_sha256='Q1', available_usdt='37.5'))
        self.runtime.lease.verify.assert_called_once_with()
        self.quotes.assert_called_once_with([PAIR])
        self.bot.exchange.get_rate.assert_called_once_with(PAIR, side='entry', is_short=False, refresh=True)
        self.runtime.guard.allow.assert_called_once_with(now=NOW)

    def test_with_an_account_risk_numbers_come_from_its_gate(self):
        self.runtime.account = Mock()
        result = self.observe()
        self.assertEqual((result['equity'], result['day_start_equity'], result['peak_equity'],
                          result['risk_day_utc']), ('2000', '1990', '2010', '2026-11-30'))

    def test_kill_switch_follows_the_entry_block_and_the_guard(self):
        self.runtime.entry_block_reason = 'held'
        self.assertIs(self.observe()['kill_switch'], True)
        self.setUp()
        self.runtime.guard.allow.return_value = (False, 'day_loss')
        self.assertIs(self.observe()['kill_switch'], True)

    def test_snapshot_from_another_collector_is_refused(self):
        self.collect.side_effect = lambda state, binding: dict(source='other')
        with self.assertRaisesRegex(Blocked, '^original_native_collector_required$'):
            self.observe()


class Inputs(Base):
    def test_two_distinct_client_ids_are_required(self):
        for ids in ([ENTRY], [ENTRY, ENTRY], [ENTRY, EXIT, 'third']):
            with self.subTest(ids=ids):
                with self.assertRaisesRegex(Blocked, '^daily_two_intent_ids$'):
                    self.observe(ids=ids)

    def test_pair_must_be_signed_and_fixed_runs_only_use_the_fixed_pairs(self):
        self.binding['pairs'] = [PAIR, DYN]
        for pair in (OTHER, DYN):
            with self.subTest(pair=pair):
                with self.assertRaisesRegex(Blocked, '^signed_pair_binding$'):
                    self.observe(pair=pair)
        self.binding['account_policy'] = dict(schema_version=2)
        self.assertEqual(self.observe(pair=DYN)['pair'], DYN)
        with self.assertRaisesRegex(Blocked, '^signed_pair_binding$'):
            self.observe(pair=OTHER)

    def test_binding_history_is_bounded_at_128_rows(self):
        for n in range(128):
            self.bind('old-%d' % n, 'x%d' % n)
        self.assertIs(self.observe()['reconciled'], True)
        self.bind('old-128', 'x128')
        with self.assertRaisesRegex(Blocked, '^daily_binding_history_bound$'):
            self.observe()

    def test_auto_pair_is_the_entry_s_bound_pair_or_a_chosen_one(self):
        self.writer._choose_pair = Mock(return_value=OTHER)
        self.trade(id=9, pair=PAIR, enter_tag='ordinary', is_open=True)
        self.trade(id=10, pair=OTHER, enter_tag='ordinary', is_open=False)
        self.assertEqual(self.observe(pair='AUTO')['pair'], OTHER)
        self.writer._choose_pair.assert_called_once_with(exclude={PAIR})
        self.setUp()
        self.writer._choose_pair = Mock(return_value=PAIR)
        self.bind(ENTRY, 'o-gone', pair=OTHER)
        self.assertEqual(self.observe(pair='AUTO')['pair'], OTHER)
        self.writer._choose_pair.assert_not_called()


class EntryStatus(Base):
    def entry(self):
        return self.observe()['orders'][ENTRY]

    def test_filled_entry_holds_the_trade_amount(self):
        self.filled_entry()
        result = self.observe()
        self.assertEqual(result['orders'], {ENTRY: dict(order_id='o1', order_ids=['o1'], trade_id=7,
                                                        status='FILLED', filled='2')})
        self.assertEqual((result['position_amount'], result['position_entry_client_id']), ('2', ENTRY))
        self.assertIs(result['reconciled'], True)
        self.assertIs(result['pending_entry'], False)

    def test_open_entry_is_open_or_partially_filled(self):
        for filled, status in (('0', 'OPEN'), ('1', 'PARTIALLY_FILLED')):
            with self.subTest(filled=filled):
                self.setUp()
                self.filled_entry(filled=filled, ft_is_open=True, status='open')
                result = self.observe()
                self.assertEqual(result['orders'][ENTRY]['status'], status)
                self.assertIs(result['pending_entry'], True)
                self.assertEqual(result['position_amount'], '2' if filled != '0' else '0')

    def test_ended_entry_status_follows_the_exchange(self):
        cases = (('1', '2', 'canceled', 'CANCELED'), ('0', '2', 'expired', 'EXPIRED'),
                 ('0', '2', 'rejected', 'REJECTED'), ('1', '2', 'closed', 'TERMINAL_PARTIAL'),
                 ('0', '2', 'closed', 'TERMINAL_PARTIAL'), ('0', '0', 'closed', 'TERMINAL_PARTIAL'))
        for filled, amount, status, expected in cases:
            with self.subTest(status=status, filled=filled, amount=amount):
                self.setUp()
                self.filled_entry(filled=filled, amount=amount, status=status)
                self.assertEqual(self.entry()['status'], expected)

    def test_closed_trade_or_unfilled_entry_holds_no_position(self):
        self.filled_entry()
        self.trades[0]['is_open'] = False
        result = self.observe()
        self.assertEqual((result['position_amount'], result['position_entry_client_id']), ('0', None))
        self.setUp()
        self.filled_entry(filled='0', status='canceled')
        self.assertEqual(self.observe()['position_amount'], '0')

    def test_unknown_status_is_refused(self):
        self.filled_entry(filled='1', status='new')
        with self.assertRaisesRegex(Blocked, '^native_order_status_unknown$'):
            self.observe()

    def test_a_binding_whose_order_or_trade_is_not_in_the_snapshot_is_skipped(self):
        self.bind(ENTRY, 'o-gone')
        self.trade()
        self.order('o2', trade_id=99)
        self.bind(ENTRY, 'o2', trade_id=99)
        self.assertEqual(self.observe()['orders'], {})

    def test_entry_identity_and_state_refusals(self):
        cases = dict(
            other_tag=(dict(enter_tag='other'), {}, 'original_daily_trade_identity'),
            other_trade_pair=(dict(pair=OTHER), {}, 'original_daily_trade_identity'),
            short=(dict(is_short=True), {}, 'original_daily_trade_identity'),
            other_strategy=(dict(strategy='Other'), {}, 'original_daily_trade_identity'),
            order_other_trade=({}, dict(ft_trade_id=8), 'original_daily_trade_identity'),
            order_other_pair=({}, dict(ft_pair=OTHER), 'original_daily_trade_identity'),
            sell_entry=({}, dict(ft_order_side='sell'), 'original_daily_order_side'),
            overfilled=({}, dict(filled='2.1'), 'native_order_state_unknown'),
            negative_fill=({}, dict(filled='-1'), 'native_order_state_unknown'),
            open_flag_text=({}, dict(ft_is_open='0'), 'native_order_state_unknown'),
            open_but_closed=({}, dict(ft_is_open=True), 'native_order_state_unknown'),
            closed_but_open_status=({}, dict(status='open'), 'native_order_state_unknown'))
        for name, (trade, order, reason) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.trade(**trade)
                self.order('o1', **order)
                self.bind(ENTRY, 'o1', trade_id=7)
                with self.assertRaisesRegex(Blocked, '^' + reason + '$'):
                    self.observe()

    def test_integer_open_flag_is_accepted(self):
        self.filled_entry(ft_is_open=0)
        self.assertEqual(self.entry()['status'], 'FILLED')

    def test_one_initial_entry_only(self):
        self.filled_entry()
        self.order('o1b')
        self.bind(ENTRY, 'o1b')
        with self.assertRaisesRegex(Blocked, '^one_initial_entry_only$'):
            self.observe()

    def test_entry_suffixed_bindings_are_not_entry_children(self):
        self.filled_entry()
        self.order('o1b')
        self.bind(ENTRY + '-1', 'o1b')
        self.assertEqual(self.entry()['order_ids'], ['o1'])


class ExitStatus(Base):
    def exit_child(self, rid, oid, trade_id=7, **kw):
        self.order(oid, side='sell', trade_id=trade_id, **kw)
        self.bind(rid, oid, trade_id=trade_id)

    def test_exit_children_sum_and_report_the_last_order(self):
        self.filled_entry()
        self.trades[0]['is_open'] = False
        self.exit_child(EXIT, 'o2', filled='1', amount='2', status='canceled')
        self.exit_child(EXIT + '-1', 'o3', filled='1', amount='1')
        result = self.observe()
        self.assertEqual(result['orders'][EXIT], dict(order_id='o3', order_ids=['o2', 'o3'], trade_id=7,
                                                      status='FILLED', filled='2'))
        self.assertEqual(result['position_amount'], '0')

    def test_exit_on_an_open_trade_is_a_terminal_partial_or_pending(self):
        self.filled_entry()
        self.exit_child(EXIT, 'o2', filled='1')
        self.assertEqual(self.observe()['orders'][EXIT]['status'], 'TERMINAL_PARTIAL')
        self.setUp()
        self.filled_entry()
        self.exit_child(EXIT, 'o2', filled='1', ft_is_open=True, status='open')
        self.assertEqual(self.observe()['orders'][EXIT]['status'], 'PARTIALLY_FILLED')

    def test_unfilled_exit_on_a_closed_trade_is_not_filled(self):
        self.filled_entry()
        self.trades[0]['is_open'] = False
        self.exit_child(EXIT, 'o2', filled='0', status='canceled')
        self.assertEqual(self.observe()['orders'][EXIT]['status'], 'CANCELED')

    def test_exit_children_must_share_one_trade_and_sell(self):
        self.filled_entry()
        self.trade(id=8)
        self.exit_child(EXIT, 'o2')
        self.exit_child(EXIT + '-1', 'o3', trade_id=8)
        with self.assertRaisesRegex(Blocked, '^exit_child_trade_mismatch$'):
            self.observe()
        self.setUp()
        self.filled_entry()
        self.order('o2', side='buy')
        self.bind(EXIT, 'o2')
        with self.assertRaisesRegex(Blocked, '^original_daily_order_side$'):
            self.observe()


class ForeignAndPending(Base):
    def test_unknown_open_order_makes_the_account_foreign(self):
        self.order('stray', ft_is_open=True, status='open', trade_id=50, ft_pair=OTHER)
        result = self.observe()
        self.assertEqual((result['reconciled'], result['market_ready']), (False, False))
        self.quotes.assert_not_called()
        self.assertNotIn('ask', result)

    def test_another_open_trade_is_foreign_for_a_diagnostic_role(self):
        self.trade(id=9, pair=OTHER, enter_tag='ordinary')
        self.assertIs(self.observe()['reconciled'], False)
        self.setUp()
        self.filled_entry()
        self.assertIs(self.observe()['reconciled'], True)

    def test_original_strategy_owns_its_own_open_trades_and_bound_orders(self):
        self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
        cases = dict(
            own_trade=(dict(pair=OTHER), None, True),
            other_strategy=(dict(pair=OTHER, strategy='Other'), None, False),
            unsigned_pair=(dict(pair='XRP/USDT:USDT'), None, False),
            bound_open_order=(None, True, True),
            unbound_open_order=(None, False, False))
        for name, (trade, bound, reconciled) in cases.items():
            with self.subTest(name):
                self.setUp()
                self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
                if trade is not None:
                    self.trade(id=9, enter_tag='ordinary', **trade)
                else:
                    self.order('ord', ft_is_open=True, status='open', trade_id=50, ft_pair=OTHER)
                    if bound:
                        self.bind(None, 'ord', pair=OTHER, table='order_bindings')
                self.assertIs(self.observe()['reconciled'], reconciled)

    def test_order_bindings_only_count_for_the_original_strategy(self):
        self.order('ord', ft_is_open=True, status='open', trade_id=50, ft_pair=OTHER)
        self.bind(None, 'ord', pair=OTHER, table='order_bindings')
        self.assertIs(self.observe()['reconciled'], False)

    def test_pending_entry_from_an_open_buy_or_another_trade_on_the_pair(self):
        self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
        self.order('ord', ft_is_open=True, status='open', trade_id=50)
        self.bind(None, 'ord', pair=PAIR, table='order_bindings')
        self.assertIs(self.observe()['pending_entry'], True)
        for pair, pending in ((PAIR, True), (OTHER, False)):
            with self.subTest(trade_pair=pair):
                self.setUp()
                self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
                self.trade(id=9, pair=pair, enter_tag='ordinary')
                self.assertIs(self.observe()['pending_entry'], pending)
        self.setUp()
        self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
        self.order('ord', ft_is_open=True, status='open', trade_id=50, ft_pair=OTHER)
        self.bind(None, 'ord', pair=OTHER, table='order_bindings')
        self.assertIs(self.observe()['pending_entry'], False)
        self.setUp()
        self.binding['account_execution_role'] = 'ORIGINAL_STRATEGY'
        self.order('ord', side='sell', ft_is_open=True, status='open', trade_id=50)
        self.bind(None, 'ord', pair=PAIR, table='order_bindings')
        self.assertIs(self.observe()['pending_entry'], False)


class Market(Base):
    def ready(self):
        return self.observe()['market_ready']

    def test_quote_age_is_zero_to_fifteen_seconds(self):
        for age, ready in ((0, True), (15, True), (16, False), (-1, False)):
            with self.subTest(age=age):
                self.quote['observed_at'] = stamp(NOW - timedelta(seconds=age))
                self.assertIs(self.ready(), ready)

    def test_rate_is_within_one_percent_of_the_mark(self):
        for rate, ready in ((99, True), (101, True), (98.99, False), (101.01, False)):
            with self.subTest(rate=rate):
                self.bot.exchange.get_rate.return_value = rate
                self.assertIs(self.ready(), ready)

    def test_gate_of_another_snapshot_keeps_the_quote_but_not_ready(self):
        self.gate['snapshot_sha256'] = 'S0'
        result = self.observe()
        self.assertIs(result['market_ready'], False)
        self.assertEqual(result['ask'], '100.5')

    def test_quote_failure_is_not_ready(self):
        self.quotes.side_effect = RuntimeError('down')
        result = self.observe()
        self.assertIs(result['market_ready'], False)
        self.assertNotIn('ask', result)


if __name__ == '__main__':
    unittest.main()
