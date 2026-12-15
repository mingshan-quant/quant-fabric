"""An entry fill is split among rules only on a bound basis and an exact receipt.

entry_attribution_basis freezes each rule's share of a reconciled OPEN or ADD
order from the previous and current targets (or from a held inventory with
timed limits); attributed_entry_fill then splits the venue's matched fill and
commissions by those shares. Each case breaks one input while every other
input stays valid, so a refusal can only come from the input under test.
"""
import unittest
from datetime import datetime, timezone
from fractions import Fraction

import executor.live_net_targets as N
from executor.account_gate_v1 import digest, stamp

PAIR = 'ETH/USDT:USDT'
A, B, C = 'a' * 64, 'b' * 64, 'c' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
SIGNAL = stamp(NOW)
TARGETS = 'd' * 64


def offer(**change):
    return dict(dict(action='OPEN', reduce_only=False, pair=PAIR, side='buy', amount='0.01',
                     position_quantity='0', target_quantity='0.01', client_order_id='qf-entry',
                     targets_sha256=TARGETS, signal_at=SIGNAL), **change)


def targets(contributions, *, boundaries=None):
    members = contributions if boundaries is None else boundaries
    return {'contributions': {m: {PAIR: q} for m, q in contributions.items()},
            'entry_boundaries': {m: {PAIR: SIGNAL} for m in members}, 'targets_sha256': TARGETS}


def previous(contributions=None):
    return {'contributions': {m: {PAIR: q} for m, q in (contributions or {}).items()}, 'targets_sha256': 'e' * 64}


class AttributionBasis(unittest.TestCase):
    def basis(self, entry, current, prior, **kwargs):
        return N.entry_attribution_basis(entry, current, prior, **kwargs)

    def test_open_splits_by_each_rule_addition(self):
        entry = offer()
        basis = self.basis(entry, targets({A: '0.006', B: '0.004'}), previous())
        self.assertEqual(basis, {'order_sha256': digest(entry), 'prior_targets_sha256': 'e' * 64,
                                 'targets_sha256': TARGETS, 'shares': {A: [3, 5], B: [2, 5]}})

    def test_a_rule_already_at_zero_may_add(self):
        basis = self.basis(offer(), targets({A: '0.006', B: '0.004'}), previous({B: '0'}))
        self.assertEqual(basis['shares'], {A: [3, 5], B: [2, 5]})

    def test_a_short_rule_may_stay_where_it_was_but_not_rise(self):
        entry = offer(action='ADD', position_quantity='0.004', amount='0.006')
        prior = previous({A: '0.005', C: '-0.001'})
        self.assertEqual(self.basis(entry, targets({A: '0.007', B: '0.004', C: '-0.001'}), prior)['shares'],
                         {A: [1, 3], B: [2, 3]})
        self.assertIsNone(self.basis(entry, targets({A: '0.006', B: '0.004', C: '0'}), prior))

    def test_positions_must_add_up_on_both_sides(self):
        self.assertIsNone(self.basis(offer(), targets({A: '0.006', B: '0.004'}), previous({A: '0.001'})))
        self.assertIsNone(self.basis(offer(), targets({A: '0.006', B: '0.005'}), previous()))

    def test_a_held_short_position_is_not_an_entry_base(self):
        # Every other check passes: the rules add up to the offer on both sides.
        entry = offer(position_quantity='-0.001', target_quantity='0.009')
        self.assertIsNone(self.basis(entry, targets({A: '0.006', B: '0.004', C: '-0.001'}), previous({C: '-0.001'})))

    def test_amount_must_be_positive_and_within_the_gap(self):
        current = targets({A: '0.006', B: '0.004'})
        for amount in ('0', '0.011'):
            with self.subTest(amount=amount):
                self.assertIsNone(self.basis(offer(amount=amount), current, previous()))

    def test_held_inventory_must_bind_a_buy_of_this_offer(self):
        entry = offer(action='ADD', position_quantity='0.004', amount='0.006')
        current = targets({A: '0.006', B: '0.004', C: '0.002'})

        def inventory(entry=entry, **limits):
            return {'offer_sha256': digest(entry), 'shares': {A: [1, 250]}, 'timed_limits': limits or {A: '0.006', C: '0'}}

        held = inventory()
        basis = self.basis(entry, current, previous(), inventory=held)
        self.assertEqual(basis['shares'], {A: [1, 3], B: [2, 3]})
        self.assertEqual(basis['inventory_sha256'], digest(held))
        other = dict(held, offer_sha256=digest(offer(client_order_id='qf-other')))
        self.assertIsNone(self.basis(entry, current, previous(), inventory=other))
        sell = offer(action='ADD', side='sell', position_quantity='0.004', amount='0.006')
        self.assertIsNone(self.basis(sell, current, previous(), inventory=inventory(sell)))
        for limits in (dict(A='0.0061'), dict(C='-0.001'), dict(D='0')):
            with self.subTest(limits=limits):
                named = {dict(A=A, C=C, D='f' * 64)[k]: v for k, v in limits.items()}
                self.assertIsNone(self.basis(entry, current, previous(), inventory=inventory(**named)))


class AttributedFill(unittest.TestCase):
    def setUp(self):
        self.offer = offer()
        self.basis = N.entry_attribution_basis(self.offer, targets({A: '0.006', B: '0.004'}), previous())
        self.order = dict(executedQty='0.01', status='FILLED', orderId=555, clientOrderId='qf-entry',
                          symbol='ETHUSDT', side='BUY', reduceOnly=False, origQty='0.01')
        self.fills = [self.fill(1, '0.004', '0.01'), self.fill(2, '0.006', '0.02')]
        self.receipt = dict(complete=True, order=self.order, fills=self.fills)
        self.native = dict(order_id=555, ft_pair=PAIR, ft_order_side='buy', filled=0.01, amount=0.01,
                           ft_trade_id=7, order_date='2026-12-15 06:00:01')

    @staticmethod
    def fill(ident, qty, fee, asset='USDT'):
        return dict(id=ident, orderId=555, symbol='ETHUSDT', side='BUY', qty=qty,
                    commissionAsset=asset, commission=fee)

    def attributed(self):
        return N.attributed_entry_fill(self.basis, self.offer, self.receipt, self.native)

    def test_full_fill_is_split_by_the_frozen_shares(self):
        result = self.attributed()
        self.assertEqual(result['order_id'], '555')
        self.assertEqual(result['fill_ids'], [1, 2])
        self.assertEqual(result['order_created_at'], '2026-12-15T06:00:01Z')
        self.assertEqual(result['rules'][A], {'quantity': [3, 500], 'commissions': {'USDT': [9, 500]}})
        self.assertEqual(result['rules'][B], {'quantity': [1, 250], 'commissions': {'USDT': [3, 250]}})

    def test_edge_values_that_are_still_valid(self):
        # Fill id zero, a zero commission, and an order created at the signal.
        self.receipt['fills'] = [self.fill(0, '0.004', '0'), self.fill(2, '0.006', '0.02')]
        self.native['order_date'] = '2026-12-15 06:00:00'
        result = self.attributed()
        self.assertEqual(result['fill_ids'], [0, 2])
        self.assertEqual(result['order_created_at'], SIGNAL)
        self.assertEqual(result['rules'][A]['commissions'], {'USDT': [3, 250]})

    def test_partial_terminal_fill_is_split_too(self):
        self.order.update(executedQty='0.004', status='CANCELED')
        self.native['filled'] = 0.004
        del self.fills[1]
        self.assertEqual(self.attributed()['rules'][A]['quantity'], [3, 1250])

    def test_each_offer_receipt_or_native_mismatch_is_refused(self):
        cases = [
            ('offer action', self.offer, 'action', 'REDUCE'),
            ('offer reduce only', self.offer, 'reduce_only', True),
            ('native pair', self.native, 'ft_pair', 'BTC/USDT:USDT'),
            ('native side', self.native, 'ft_order_side', 'sell'),
            ('incomplete receipt', self.receipt, 'complete', False),
            ('open order', self.order, 'status', 'NEW'),
            ('order id', self.order, 'orderId', 556),
            ('client order id', self.order, 'clientOrderId', 'qf-other'),
            ('order symbol', self.order, 'symbol', 'BTCUSDT'),
            ('order side', self.order, 'side', 'SELL'),
            ('reduce-only order', self.order, 'reduceOnly', True),
            ('order size', self.order, 'origQty', '0.02'),
            ('native filled', self.native, 'filled', 0.009),
            ('native amount', self.native, 'amount', 0.02),
            ('basis order', self.basis, 'order_sha256', 'f' * 64),
            ('basis targets', self.basis, 'targets_sha256', 'f' * 64),
            ('signal after creation', self.offer, 'signal_at', stamp(NOW.replace(second=2))),
        ]
        for name, holder, key, value in cases:
            with self.subTest(name):
                kept, pin = holder[key], self.basis['order_sha256']
                holder[key] = value
                if holder is self.offer:
                    # Re-pin the basis so only the changed field can refuse.
                    self.basis['order_sha256'] = digest(self.offer)
                try:
                    self.assertIsNone(self.attributed())
                finally:
                    holder[key] = kept
                    self.basis['order_sha256'] = pin
        self.assertIsNotNone(self.attributed())

    def test_executed_quantity_must_be_positive_and_within_the_offer(self):
        for executed, fills in (('0', []), ('0.011', [self.fill(1, '0.011', '0')])):
            with self.subTest(executed=executed):
                self.order['executedQty'] = executed
                self.native['filled'] = float(executed)
                self.receipt['fills'] = fills
                self.assertIsNone(self.attributed())

    def test_shares_must_be_positive_and_sum_to_one(self):
        for shares in ({A: [1, 2]}, {A: [1, 1], B: [0, 1]}, {A: [3, 2], B: [-1, 2]}):
            with self.subTest(shares=shares):
                self.basis['shares'] = shares
                self.assertIsNone(self.attributed())

    def test_each_fill_must_be_a_new_positive_fill_of_this_order(self):
        cases = [dict(orderId=556), dict(symbol='BTCUSDT'), dict(side='SELL'), dict(id='2'), dict(id=-1),
                 dict(id=1), dict(qty='0'), dict(commissionAsset='US-DT'), dict(commissionAsset=None),
                 dict(commission='-0.01')]
        for change in cases:
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                second = dict(self.fill(2, '0.006', '0.02'), **change)
                if change.get('qty') == '0':
                    # Keep the matched total equal to the executed quantity.
                    self.receipt['fills'] = [self.fill(1, '0.01', '0.01'), second]
                else:
                    self.receipt['fills'] = [self.fill(1, '0.004', '0.01'), second]
                self.assertIsNone(self.attributed())

    def test_fills_must_match_the_executed_quantity(self):
        self.receipt['fills'] = [self.fill(1, '0.004', '0.01'), self.fill(2, '0.005', '0.02')]
        self.assertIsNone(self.attributed())


if __name__ == '__main__':
    unittest.main()
