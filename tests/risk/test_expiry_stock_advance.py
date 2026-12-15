"""How an expiry projection's original stock moves between two polls.

project_rule_expiry carries each pair's original stock forward from the stored
projection with _advance_expiry_stock. Main's end-to-end expiry tests pass
through it, but most of its branches and edges were never pinned: exits that
first use up released stock, then carried sleeves in package order, then
original stock beyond the planned reduction; a regressed exit count; and, when
the trade changed, a closed opposite original, a fresh replacement, and a
same-direction grant whose original closed. Each is checked here on its own
numbers, with _trade_fills alone. Pure data; no database, key or order.
"""
from decimal import Decimal as D
import unittest

from executor.live_net_targets import _advance_expiry_stock, _trade_fills
from producer.contract_v1 import ContractError


PAIR = 'ETH/USDT:USDT'


def projection(**kw):
    value = dict(target_quantity='6', holding='10', trade_id=5, latest_trade_id=5, pair=PAIR,
                 entry_filled='10', exit_filled='1', carried={})
    value.update(kw)
    return value


def snapshot(trades=(), orders=()):
    return {'trades': list(trades), 'orders': list(orders)}


def trade(id, pair=PAIR, short=False):
    return {'id': id, 'pair': pair, 'is_short': short}


def order(trade_id, side, filled):
    return {'ft_trade_id': trade_id, 'ft_order_side': side, 'filled': filled}


class SameTrade(unittest.TestCase):
    def advance(self, exits, **kw):
        return _advance_expiry_stock(projection(**kw), snapshot(), D(kw.get('holding', '10')), 5, 5, D(exits))

    def test_exits_beyond_the_planned_reduction_lower_the_target(self):
        # Old 10 toward 6 plans 4 out; 6 more exits since the last poll take 2 extra.
        self.assertEqual(self.advance('7'), (D('4'), {}, D(0)))
        self.assertEqual(self.advance('5'), (D('6'), {}, D(0)))   # exactly the plan
        self.assertEqual(self.advance('6'), (D('5'), {}, D(0)))
        self.assertEqual(self.advance('1'), (D('6'), {}, D(0)))   # no new exit
        self.assertEqual(self.advance('20'), (D('0'), {}, D(0)))  # never past flat

    def test_carried_sleeves_are_used_up_in_package_order(self):
        carried = {'p2': '5', 'p1': '4'}
        self.assertEqual(self.advance('7', carried=carried), (D('4'), {'p2': '3'}, D(0)))
        self.assertEqual(self.advance('5', carried=carried), (D('6'), {'p2': '5'}, D(0)))
        self.assertEqual(self.advance('10', carried=carried), (D('1'), {}, D(0)))
        self.assertEqual(self.advance('1', carried=carried), (D('6'), {'p1': '4', 'p2': '5'}, D(0)))

    def test_released_stock_absorbs_exits_first_and_the_rest_stays_pending(self):
        carried = {'p1': '4', 'p2': '5'}
        self.assertEqual(self.advance('7', carried=carried, released_stock_pending='2'),
                         (D('4'), {'p2': '5'}, D(0)))
        self.assertEqual(self.advance('7', carried=carried, released_stock_pending='8'),
                         (D('4'), {'p1': '4', 'p2': '5'}, D('2')))
        self.assertEqual(self.advance('7', carried=carried, released_stock_pending='6'),
                         (D('4'), {'p1': '4', 'p2': '5'}, D(0)))

    def test_short_stock_keeps_its_sign(self):
        got = self.advance('7', holding='-10', target_quantity='-6', carried={'p1': '-4', 'p2': '-5'})
        self.assertEqual(got, (D('-4'), {'p2': '-3'}, D(0)))

    def test_target_on_the_other_side_or_flat_is_not_reduced(self):
        self.assertEqual(self.advance('7', target_quantity='-2'), (D('-2'), {}, D(0)))
        self.assertEqual(self.advance('7', target_quantity='0'), (D('0'), {}, D(0)))
        # Target above the holding plans no exit, so every new exit counts.
        self.assertEqual(self.advance('3', target_quantity='12'), (D('10'), {}, D(0)))

    def test_flat_original_counts_as_long_for_new_exits(self):
        self.assertEqual(self.advance('3', holding='0'), (D('4'), {}, D(0)))

    def test_exit_count_that_went_back_is_refused(self):
        with self.assertRaises(ContractError) as caught:
            self.advance('0.5')
        self.assertEqual(str(caught.exception), 'live_net_expiry_original_fills_regressed')

    def test_only_the_latest_trade_changing_also_counts_as_a_new_trade(self):
        got = _advance_expiry_stock(projection(), snapshot(), D('10'), 5, 6, D('7'))
        self.assertEqual(got, (D('10'), {}, D(0)))


class ChangedTrade(unittest.TestCase):
    def test_closed_opposite_original_hands_over_the_whole_target(self):
        got = _advance_expiry_stock(projection(target_quantity='-5', holding='4'), snapshot(), D(0), None, 5, D('3'))
        self.assertEqual(got, (D('-5'), {}, D(0)))
        # Not closed: the holding is still there, or a newer trade exists.
        self.assertEqual(_advance_expiry_stock(projection(target_quantity='-5', holding='4'), snapshot(),
                                               D('4'), None, 5, D('3')), (D('4'), {}, D(0)))
        self.assertEqual(_advance_expiry_stock(projection(target_quantity='-5', holding='4'), snapshot(),
                                               D(0), None, 6, D('3')), (D(0), {}, D(0)))

    def test_fresh_replacement_enters_what_its_exits_left(self):
        start = projection(target_quantity='5', holding='0', trade_id=None, latest_trade_id=7)
        seen = snapshot([trade(7), trade(9), trade(8, pair='BTC/USDT:USDT')])
        self.assertEqual(_advance_expiry_stock(start, seen, D('3'), 9, 9, D('1')), (D('4'), {}, D(0)))
        self.assertEqual(_advance_expiry_stock(start, seen, D('3'), 9, 9, D('9')), (D('0'), {}, D(0)))
        # Opposite original is replaced the same way.
        flipped = projection(target_quantity='5', holding='-4', trade_id=3, latest_trade_id=7)
        self.assertEqual(_advance_expiry_stock(flipped, seen, D('3'), 9, 9, D('1')), (D('4'), {}, D(0)))
        short = projection(target_quantity='-5', holding='0', trade_id=None, latest_trade_id=7)
        self.assertEqual(_advance_expiry_stock(short, seen, D('-3'), 9, 9, D('1')), (D('-4'), {}, D(0)))

    def test_replacement_needs_the_latest_trade_and_no_trade_in_between(self):
        start = projection(target_quantity='5', holding='0', trade_id=None, latest_trade_id=7)
        between = snapshot([trade(7), trade(8), trade(9)])
        self.assertEqual(_advance_expiry_stock(start, between, D('3'), 9, 9, D('1')), (D('3'), {}, D(0)))
        self.assertEqual(_advance_expiry_stock(start, snapshot([trade(9)]), D('3'), 9, 10, D('1')),
                         (D('3'), {}, D(0)))
        # Holding on the other side of the target is not a replacement.
        self.assertEqual(_advance_expiry_stock(start, snapshot([trade(9)]), D('-3'), 9, 9, D('1')),
                         (D('-3'), {}, D(0)))
        # No stored latest trade: every earlier trade on the pair counts as in between.
        none = projection(target_quantity='5', holding='0', trade_id=None, latest_trade_id=None)
        self.assertEqual(_advance_expiry_stock(none, snapshot([trade(1), trade(9)]), D('3'), 9, 9, D('1')),
                         (D('3'), {}, D(0)))
        self.assertEqual(_advance_expiry_stock(none, snapshot([trade(9)]), D('3'), 9, 9, D('1')),
                         (D('4'), {}, D(0)))

    def test_same_direction_grant_enters_only_its_proven_unfilled_part(self):
        # Original trade 5 entered 6 against a baseline of 4 and fully exited.
        fills = [order(5, 'buy', 6), order(5, 'sell', '6'), order(9, 'buy', 99)]
        seen = snapshot([trade(5)], fills)
        grant = projection(target_quantity='10', holding='4', entry_filled='4')
        self.assertEqual(_advance_expiry_stock(grant, seen, D(0), None, 5, D('1')), (D('3'), {}, D(0)))
        self.assertEqual(_advance_expiry_stock(grant, seen, D(0), None, 5, D('5')), (D('0'), {}, D(0)))
        # A fresh same-direction replacement is followed the same way.
        self.assertEqual(_advance_expiry_stock(grant, snapshot([trade(5), trade(9)], fills), D('2'), 9, 9, D('1')),
                         (D('3'), {}, D(0)))
        # Baseline equal to the entered fills is still proven.
        even = projection(target_quantity='10', holding='4', entry_filled='6')
        self.assertEqual(_advance_expiry_stock(even, seen, D(0), None, 5, D('1')), (D('5'), {}, D(0)))

    def test_unproven_original_fills_keep_the_holding(self):
        cases = {
            'still open': ([trade(5)], [order(5, 'buy', 6), order(5, 'sell', 5)]),
            'below baseline': ([trade(5)], [order(5, 'buy', 3), order(5, 'sell', 3)]),
            'no trade': ([], [order(5, 'buy', 6), order(5, 'sell', 6)]),
        }
        grant = projection(target_quantity='10', holding='4', entry_filled='4')
        for name, (trades, rows) in cases.items():
            with self.subTest(name):
                self.assertEqual(_advance_expiry_stock(grant, snapshot(trades, rows), D(0), None, 5, D('1')),
                                 (D(0), {}, D(0)))
        zero = projection(target_quantity='20', holding='4', entry_filled='0')
        self.assertEqual(_advance_expiry_stock(zero, snapshot([trade(5)], [order(5, 'buy', 6), order(5, 'sell', 6)]),
                                               D(0), None, 5, D('1')), (D(0), {}, D(0)))

    def test_flat_original_with_no_holding_now_keeps_flat(self):
        # Neither a hand-over (the original was flat) nor a replacement (nothing is held).
        start = projection(target_quantity='5', holding='0', entry_filled='4')
        seen = snapshot([trade(5)], [order(5, 'buy', 6), order(5, 'sell', 6)])
        self.assertEqual(_advance_expiry_stock(start, seen, D(0), None, 5, D('1')), (D(0), {}, D(0)))
        fresh = projection(target_quantity='5', holding='0', trade_id=None, latest_trade_id=7)
        self.assertEqual(_advance_expiry_stock(fresh, snapshot([trade(7), trade(9)]), D(0), 9, 9, D('1')),
                         (D(0), {}, D(0)))

    def test_open_same_direction_original_without_replacement_keeps_the_holding(self):
        grant = projection(target_quantity='10', holding='4')
        self.assertEqual(_advance_expiry_stock(grant, snapshot([trade(5), trade(6)]), D('4'), 6, 9, D('1')),
                         (D('4'), {}, D(0)))


class TradeFills(unittest.TestCase):
    def test_entry_side_follows_the_trade_direction(self):
        rows = [order(5, 'buy', 2), order(5, 'sell', '3'), order(5, 'buy', None), order(6, 'buy', 7)]
        self.assertEqual(_trade_fills(snapshot([trade(5)], rows), PAIR, 5), (D(2), D(3)))
        self.assertEqual(_trade_fills(snapshot([trade(5, short=True)], rows), PAIR, 5), (D(3), D(2)))

    def test_unknown_trade_has_no_fills(self):
        rows = [order(5, 'buy', 2)]
        self.assertEqual(_trade_fills(snapshot([trade(5, pair='BTC/USDT:USDT')], rows), PAIR, 5), (D(0), D(0)))
        self.assertEqual(_trade_fills(snapshot([{'id': 5, 'pair': PAIR}], rows), PAIR, 5), (D(0), D(0)))
        self.assertEqual(_trade_fills(snapshot([trade(4)], rows), PAIR, 5), (D(0), D(0)))


if __name__ == '__main__':
    unittest.main()
