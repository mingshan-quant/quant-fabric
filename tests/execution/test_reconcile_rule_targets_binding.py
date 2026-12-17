"""Each reconciled target row follows from one input at a time.

reconcile_rule_targets explains every symbol's delta from the exchange
position, its one open Trade and its one working order.  The venue
reconciliation itself is a stand-in here; each case changes one trade,
order, protection or limit and checks the row's state and quantities.
"""
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import executor.live_net_targets as N
from executor.account_gate_v1 import stamp
from producer.contract_v1 import ContractError

PAIR, VENUE = 'ETH/USDT:USDT', 'ETHUSDT'
A, B = 'a' * 64, 'b' * 64
TRADE = 7
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


def at(minutes):
    return stamp(NOW + timedelta(minutes=minutes))


def open_trade(trade_id=TRADE):
    return dict(id=trade_id, pair=PAIR, is_open=True)


def closed_trade(trade_id, minutes, reason='stop_loss'):
    # Freqtrade keeps UTC close times without a zone suffix.
    closed = (NOW + timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S')
    return dict(id=trade_id, pair=PAIR, is_open=False, exit_reason=reason, close_date=closed)


class ReconcileRuleTargets(unittest.TestCase):
    def setUp(self):
        self.targets = dict(targets={PAIR: '2'}, contributions={A: {PAIR: '2'}},
                            entry_boundaries={A: {PAIR: at(-120)}})
        self.trades, self.orders, self.open_orders = [], [], []
        self.quantities = {}

    def working(self, order_id, side, amount, filled='0', *, native_side=None, trade_id=TRADE):
        self.open_orders.append(dict(symbol=VENUE, orderId=order_id, side=side, origQty=amount, executedQty=filled))
        self.orders.append(dict(ft_pair=PAIR, order_id=order_id, ft_is_open=True, ft_trade_id=trade_id,
                                ft_order_side=native_side or side.lower()))

    def row(self, *, unknown=(), **kwargs):
        snapshot = dict(trades=self.trades, orders=self.orders)
        venue = dict(open_orders=self.open_orders, quantities=self.quantities)
        with patch.object(N, 'reconcile', return_value={'reconciled': True}):
            rows = N.reconcile_rule_targets(self.targets, snapshot, venue, target_trade_ids={TRADE},
                                            unknown_pairs=set(unknown), **kwargs)
        return rows[PAIR]

    # -- one Trade and one working order explain the delta ----------------------------------
    def test_flat_account_opens_to_target(self):
        row = self.row()
        self.assertEqual((row['state'], row['residual_quantity'], row['trade_id']), ('OPEN', '2', None))

    def test_working_order_within_the_delta_is_awaited(self):
        self.trades.append(open_trade())
        self.quantities[PAIR] = '1'
        self.working(11, 'BUY', '1')
        row = self.row()
        self.assertEqual((row['state'], row['in_flight_quantity'], row['residual_quantity'], row['order_ids']),
                         ('WAIT_ORDER', '1', '0', ['11']))

    def test_filled_part_of_a_working_order_is_not_counted_again(self):
        self.trades.append(open_trade())
        self.quantities[PAIR] = '1'
        self.working(11, 'BUY', '3', '2')
        self.assertEqual(self.row()['in_flight_quantity'], '1')

    def test_working_order_side_must_match_the_native_order(self):
        self.trades.append(open_trade())
        self.working(11, 'BUY', '1', native_side='sell')
        with self.assertRaisesRegex(ContractError, 'live_net_working_order_side'):
            self.row()

    def test_working_order_must_have_something_left(self):
        self.trades.append(open_trade())
        self.working(11, 'BUY', '1', '1')
        with self.assertRaisesRegex(ContractError, 'live_net_working_order_quantity'):
            self.row()

    def test_working_order_against_or_beyond_the_delta_is_cancelled_first(self):
        for side, amount in (('SELL', '1'), ('BUY', '3')):
            with self.subTest(side=side, amount=amount):
                self.setUp()
                self.trades.append(open_trade())
                self.quantities[PAIR] = '1'
                self.working(11, side, amount)
                self.assertEqual(self.row()['state'], 'CANCEL_THEN_RECONCILE')

    def test_flat_account_with_a_zero_target_is_at_target(self):
        self.targets['targets'] = {PAIR: '0'}
        self.assertEqual(self.row()['state'], 'AT_TARGET')

    def test_protective_stop_order_reserves_nothing(self):
        self.trades.append(open_trade())
        self.quantities[PAIR] = '1'
        self.working(12, 'SELL', '1', native_side='stoploss')
        row = self.row()
        self.assertEqual((row['state'], row['residual_quantity']), ('ADD', '1'))

    def test_each_unexplained_shape_is_unknown(self):
        shapes = {
            'pair marked unknown': lambda: {'unknown': {PAIR}},
            'two open trades': lambda: self.trades.append(open_trade(8)),
            'two working orders': lambda: (self.working(11, 'BUY', '1'), self.working(12, 'BUY', '1')),
            'order of another trade': lambda: self.working(11, 'BUY', '1', trade_id=9),
            'holding without a trade': lambda: (self.trades.clear(), self.quantities.update({PAIR: '1'})),
        }
        for name, change in shapes.items():
            with self.subTest(shape=name):
                self.setUp()
                self.trades.append(open_trade())
                kwargs = change() or {}
                if not isinstance(kwargs, dict):
                    kwargs = {}
                self.assertEqual(self.row(**kwargs)['state'], 'UNKNOWN')

    # -- history unavailable for a short reduction -------------------------------------------
    def short(self, holding, target):
        self.trades.append(open_trade())
        self.quantities[PAIR] = holding
        self.targets['targets'] = {PAIR: target}
        return self.row(unavailable_short_reductions={PAIR})['state']

    def test_missing_history_spares_only_a_proven_short_reduction(self):
        self.assertEqual(self.short('-2', '-1'), 'REDUCE')

    def test_missing_history_spares_a_short_closed_to_zero(self):
        self.assertEqual(self.short('-2', '0'), 'CLOSE')

    def test_missing_history_holds_a_short_already_at_target(self):
        self.assertEqual(self.short('-2', '-2'), 'UNKNOWN')

    # -- protective closes ---------------------------------------------------------------------
    def test_protection_keeps_only_entries_after_the_latest_protective_close(self):
        self.targets['contributions'] = {A: {PAIR: '2'}, B: {PAIR: '1'}}
        self.targets['targets'] = {PAIR: '3'}
        self.trades += [closed_trade(3, -90), closed_trade(4, -100)]
        for entered, expected in ((-30, ('1', 'OPEN')), (-95, ('0', 'WAIT_FRESH_RULE_AFTER_PROTECTION'))):
            with self.subTest(entered=entered):
                self.targets['entry_boundaries'] = {A: {PAIR: at(-120)}, B: {PAIR: at(entered)}}
                row = self.row()
                self.assertEqual((row['target_quantity'], row['state']), expected)

    def test_holding_kept_at_a_protection_limited_target_is_at_target(self):
        # Only B entered after the protective close; the held 1 already matches it.
        self.targets['contributions'] = {A: {PAIR: '1'}, B: {PAIR: '1'}}
        self.targets['entry_boundaries'] = {A: {PAIR: at(-120)}, B: {PAIR: at(-30)}}
        self.trades += [closed_trade(3, -90), open_trade()]
        self.quantities[PAIR] = '1'
        row = self.row()
        self.assertEqual((row['target_quantity'], row['state']), ('1', 'AT_TARGET'))

    def test_entry_at_the_protective_close_itself_is_before_it(self):
        self.targets['entry_boundaries'] = {A: {PAIR: at(-90)}}
        self.trades.append(closed_trade(3, -90))
        row = self.row()
        self.assertEqual((row['target_quantity'], row['state']), ('0', 'WAIT_FRESH_RULE_AFTER_PROTECTION'))

    def test_rule_closes_are_not_protection(self):
        self.trades.append(closed_trade(3, -90, 'exit_signal'))
        self.assertEqual(self.row()['target_quantity'], '2')

    # -- expiry projections and timed limits ---------------------------------------------------
    def projected(self, stock, *, timed=None, wanted='2', projections=None):
        self.targets['targets'] = {PAIR: wanted}
        projections = {PAIR: {'p': 1}} if projections is None else projections
        with patch.object(N, '_advance_expiry_stock', return_value=(Decimal(stock), {}, Decimal(0))) as advance, \
                patch.object(N, '_trade_fills', return_value=(Decimal(0), Decimal('0.5'))):
            row = self.row(expiry_projections=projections, timed_limits=timed)
        self.advanced = advance.call_args
        return row

    def test_projection_advances_from_the_one_open_trade_and_the_newest_trade(self):
        self.trades += [closed_trade(9, -200, 'exit_signal'), open_trade(), closed_trade(3, -300, 'exit_signal')]
        self.quantities[PAIR] = '1'
        self.assertEqual(self.projected('3')['target_quantity'], '3')
        snapshot = dict(trades=self.trades, orders=self.orders)
        self.assertEqual(self.advanced.args, ({'p': 1}, snapshot, Decimal('1'), TRADE, 9, Decimal('0.5')))

    def test_symbol_in_expiry_scope_waits_for_its_projection(self):
        self.targets['expiry_inputs'] = {PAIR: {}}
        self.assertEqual(self.projected('3', projections={})['state'], 'WAIT_ORIGINAL_EXPIRY_STOCK')
        del self.targets['expiry_inputs']
        self.assertEqual(self.projected('3', projections={})['state'], 'OPEN')

    def test_projected_stock_replaces_the_published_target(self):
        self.assertEqual(self.projected('3')['target_quantity'], '3')

    def test_timed_limit_caps_projected_stock_at_the_published_target(self):
        self.assertEqual(self.projected('3', timed={PAIR})['target_quantity'], '2')
        self.assertEqual(self.projected('-1', timed={PAIR})['target_quantity'], '-1')

    def test_timed_limit_keeps_real_short_stock_when_the_published_short_is_larger(self):
        # Only the venue reconciliation is stood in: the expiry stock advances
        # from a real projection and the trade's own filled entry.
        self.targets.update(targets={PAIR: '-2'}, contributions={A: {PAIR: '-2'}})
        self.trades.append(dict(open_trade(), is_short=True))
        self.orders.append(dict(ft_pair=PAIR, order_id='70', ft_is_open=False, ft_trade_id=TRADE,
                                ft_order_side='sell', filled=1))
        self.quantities[PAIR] = '-1'
        projection = dict(pair=PAIR, target_quantity='-1', holding='-1', trade_id=TRADE, latest_trade_id=TRADE,
                          entry_filled='1', exit_filled='0', carried={})
        row = self.row(expiry_projections={PAIR: projection}, timed_limits={PAIR})
        self.assertEqual((row['state'], row['target_quantity'], row['effective_target_quantity']),
                         ('AT_TARGET', '-1', '-1'))
        untimed = self.row(expiry_projections={PAIR: projection})
        self.assertEqual((untimed['state'], untimed['target_quantity']), ('AT_TARGET', '-1'))

    def test_projected_stock_without_fresh_authority_does_not_return_after_protection(self):
        self.targets['entry_boundaries'] = {A: {PAIR: at(-30)}}
        self.trades.append(closed_trade(3, -90))
        self.assertEqual(self.projected('0')['target_quantity'], '0')
        self.assertEqual(self.projected('3')['target_quantity'], '2')
        self.assertEqual(self.projected('1')['target_quantity'], '1')


if __name__ == '__main__':
    unittest.main()
