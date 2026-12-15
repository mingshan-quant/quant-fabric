"""A net target lot becomes an order offer only when every field agrees.

target_order_offer freezes one sized lot of a reconciled net plan into the
offer an account permit is checked against; entry_fill_custody keeps a filled
entry's identity once the SDK rewrites its mutable order fields. Each case
breaks one input of a valid OPEN, ADD, REDUCE or CLOSE (long or short) while
every other input stays valid, so a refusal can only come from that input.
"""
from datetime import datetime, timedelta, timezone
import unittest

import executor.live_net_targets as N
from executor.account_gate_v1 import digest, stamp
from producer.contract_v1 import ContractError

SYMBOL = 'ETH/USDT:USDT'
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
BOUNDARY = NOW - timedelta(seconds=10)
QUOTE_UNTIL = stamp(NOW + timedelta(seconds=30))
STATES = {'OPEN': ('0', '0.01'), 'ADD': ('0.004', '0.01'), 'REDUCE': ('0.01', '0.004'), 'CLOSE': ('0.01', '0')}


def sealed(plan):
    plan = {key: value for key, value in plan.items() if key != 'net_plan_sha256'}
    return dict(plan, net_plan_sha256=digest(plan))


class TargetOrderOffer(unittest.TestCase):
    def case(self, action, *, short=False, amount=None, **lot_change):
        position, target = (('-' + v if short and v != '0' else v) for v in STATES[action])
        residual = N.number(target) - N.number(position)
        size = abs(residual)
        quantity = N.number(amount) if amount else size
        delta = dict(state=action, order_ids=[], in_flight_quantity='0', position_quantity=position,
                     effective_target_quantity=target, residual_quantity=N._quantity(residual),
                     trade_id=None if action == 'OPEN' else 7)
        plan = sealed(dict(run_id='live-' + '0' * 32, writer_package_sha256='a' * 64, revision_sha256='b' * 64,
                           decision_sha256='c' * 64, targets_sha256='d' * 64, pairs={SYMBOL: delta},
                           valid_until=stamp(NOW + timedelta(seconds=60)), boundary=stamp(BOUNDARY)))
        lot = dict(dict(state='READY', amount=N._quantity(quantity), requested_amount=N._quantity(size),
                        pair=SYMBOL, side='buy' if residual > 0 else 'sell', reduce_only=action in ('REDUCE', 'CLOSE'),
                        order_type='market', limit_price=None, notional=N._quantity(quantity * 2000)), **lot_change)
        trade = None if action == 'OPEN' else dict(id=7, pair=SYMBOL, is_short=short, leverage='2')
        return plan, lot, trade

    def offer(self, plan, lot, trade, *, rate='2000', leverage='2', quote_until=QUOTE_UNTIL, now=NOW):
        return N.target_order_offer(plan, SYMBOL, lot, trade=trade, rate=rate, leverage=leverage,
                                    quote_until=quote_until, now=now)

    def refused(self, code, plan, lot, trade, **kwargs):
        with self.assertRaises(ContractError) as caught:
            self.offer(plan, lot, trade, **kwargs)
        self.assertEqual(str(caught.exception), code)

    def test_each_action_and_direction_freezes_its_offer(self):
        for action in STATES:
            for short in (False, True):
                with self.subTest(action=action, short=short):
                    plan, lot, trade = self.case(action, short=short)
                    offer = self.offer(plan, lot, trade)
                    delta = plan['pairs'][SYMBOL]
                    reduce_only = action in ('REDUCE', 'CLOSE')
                    self.assertEqual(offer['side'], 'sell' if short != reduce_only else 'buy')
                    self.assertEqual((offer['action'], offer['reduce_only'], offer['amount'], offer['rate']),
                                     (action, reduce_only, lot['amount'], '2000'))
                    self.assertEqual((offer['position_quantity'], offer['target_quantity']),
                                     (delta['position_quantity'], delta['effective_target_quantity']))
                    self.assertEqual(offer['client_order_id'], N.target_client_id(plan, SYMBOL))
                    self.assertEqual((offer['signal_at'], offer['valid_until']), (plan['boundary'], QUOTE_UNTIL))
                    self.assertEqual((offer['trade_id'], offer['target_trade']), (delta['trade_id'], trade))

    def test_a_partial_lot_and_a_limit_price_are_kept(self):
        plan, lot, trade = self.case('ADD', amount='0.002', order_type='limit', limit_price='2000')
        offer = self.offer(plan, lot, trade)
        self.assertEqual((offer['amount'], offer['order_type'], offer['limit_price']), ('0.002', 'limit', '2000'))
        plan, lot, trade = self.case('REDUCE', amount='0.005')
        self.assertEqual(self.offer(plan, lot, trade)['amount'], '0.005')

    def test_action_must_be_idle_and_ready(self):
        for change in (dict(order_ids=['1']), dict(in_flight_quantity='0.001'), dict(state='HOLD')):
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                plan, lot, trade = self.case('ADD')
                plan['pairs'][SYMBOL].update(change)
                self.refused('live_net_offer_action_unavailable', sealed(plan), lot, trade)
        plan, lot, trade = self.case('ADD', state='PENDING')
        self.refused('live_net_offer_action_unavailable', plan, lot, trade)

    def test_plan_must_be_sealed_with_full_digests(self):
        plan, lot, trade = self.case('ADD')
        self.refused('live_net_offer_plan_changed', dict(plan, net_plan_sha256='e' * 64), lot, trade)
        for key in ('revision_sha256', 'decision_sha256', 'targets_sha256'):
            with self.subTest(key=key):
                self.refused('live_net_offer_plan_changed', sealed(dict(plan, **{key: 'short'})), lot, trade)

    def test_each_quantity_mismatch_is_refused(self):
        def bent(action, *, delta=None, short=False, amount=None, **lot_change):
            plan, lot, trade = self.case(action, short=short, amount=amount, **lot_change)
            plan['pairs'][SYMBOL].update(delta or {})
            return sealed(plan), lot, trade

        cases = {
            'zero residual': bent('ADD', delta=dict(residual_quantity='0')),
            'residual off the gap': bent('ADD', delta=dict(residual_quantity='0.005')),
            'flip through zero': bent('ADD', delta=dict(position_quantity='-0.004', residual_quantity='0.014')),
            'open with a position': bent('OPEN', delta=dict(position_quantity='0.001', residual_quantity='0.009')),
            'add from flat': bent('ADD', delta=dict(position_quantity='0', residual_quantity='0.01')),
            'close to a target': bent('CLOSE', delta=dict(effective_target_quantity='0.001', residual_quantity='-0.009')),
            'reduce to zero': bent('REDUCE', delta=dict(effective_target_quantity='0', residual_quantity='-0.01')),
            'reduce that adds': bent('REDUCE', delta=dict(effective_target_quantity='0.02', residual_quantity='0.01')),
            'requested amount': bent('ADD', requested_amount='0.005'),
            'zero lot': bent('ADD', amount='0.0'),
            'lot over the residual': bent('ADD', amount='0.007', requested_amount='0.006'),
            'partial close': bent('CLOSE', amount='0.005'),
            'lot pair': bent('ADD', pair='BTC/USDT:USDT'),
            'lot side': bent('ADD', side='sell'),
            'lot reduce only': bent('ADD', reduce_only=True),
            'lot reduce only as a number': bent('REDUCE', reduce_only=1),
        }
        for name, (plan, lot, trade) in cases.items():
            with self.subTest(name):
                self.refused('live_net_offer_quantity_changed', plan, lot, trade)

    def test_original_trade_must_match_the_delta(self):
        plan, lot, _ = self.case('OPEN')
        self.refused('live_net_offer_original_trade_changed', plan, lot, dict(id=7, pair=SYMBOL, is_short=False, leverage='2'))
        open_plan = dict(plan, pairs={SYMBOL: dict(plan['pairs'][SYMBOL], trade_id=7)})
        self.refused('live_net_offer_original_trade_changed', sealed(open_plan), lot, None)
        plan, lot, trade = self.case('ADD', short=True)
        for change in (dict(id=8), dict(pair='BTC/USDT:USDT'), dict(is_short=False), dict(is_short=1), dict(leverage='3')):
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                self.refused('live_net_offer_original_trade_changed', plan, lot, dict(trade, **change))
        self.refused('live_net_offer_original_trade_changed', plan, lot, None)
        typed = dict(plan, pairs={SYMBOL: dict(plan['pairs'][SYMBOL], trade_id='7')})
        self.refused('live_net_offer_original_trade_changed', sealed(typed), lot, dict(trade, id='7'))

    def test_lot_price_must_be_the_quoted_rate(self):
        plan, lot, trade = self.case('ADD', order_type='limit', limit_price='2001')
        self.refused('live_net_offer_price_changed', plan, lot, trade)
        for change in (dict(order_type='stop', limit_price=None), dict(limit_price='2000')):
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                plan, lot, trade = self.case('ADD', **change)
                self.refused('live_net_offer_price_changed', plan, lot, trade)

    def test_price_leverage_notional_and_window(self):
        plan, lot, trade = self.case('OPEN')
        self.assertEqual(self.offer(plan, lot, trade, leverage='1')['leverage'], '1')
        self.assertEqual(self.offer(plan, lot, trade, now=BOUNDARY)['signal_at'], plan['boundary'])
        early = stamp(NOW + timedelta(seconds=20))
        self.assertEqual(self.offer(plan, lot, trade, quote_until=early)['valid_until'], early)
        cases = [
            ('zero rate', dict(rate='0'), {}),
            ('leverage below one', dict(leverage='0.5'), {}),
            ('notional', {}, dict(notional='21')),
            ('before the boundary', dict(now=BOUNDARY - timedelta(milliseconds=1)), {}),
            ('at the quote deadline', dict(now=NOW + timedelta(seconds=30)), {}),
            ('at the plan deadline', dict(now=NOW + timedelta(seconds=60),
                                          quote_until=stamp(NOW + timedelta(seconds=90))), {}),
        ]
        for name, kwargs, lot_change in cases:
            with self.subTest(name):
                plan, lot, trade = self.case('OPEN', **lot_change)
                if 'rate' in kwargs:
                    lot['notional'] = '0'
                self.refused('live_net_offer_price_or_expiry', plan, lot, trade, **kwargs)

    def test_timed_exit_only_rides_a_reducing_offer(self):
        plan, lot, trade = self.case('REDUCE')
        timed = sealed(dict(plan, timed_exit={'reason': 'fixture'}))
        self.assertEqual(self.offer(timed, lot, trade)['timed_exit'], {'reason': 'fixture'})
        plan, lot, trade = self.case('ADD')
        self.refused('live_timed_reduce_only', sealed(dict(plan, timed_exit={'reason': 'fixture'})), lot, trade)


class EntryFillCustody(unittest.TestCase):
    def setUp(self):
        self.offer = dict(pair=SYMBOL, side='buy', amount='0.01')
        self.proof = dict(order_id='555', trade_id=7, order_created_at='2026-12-15T06:00:01Z',
                          rules={'a': {'quantity': [3, 500]}, 'b': {'quantity': [1, 250]}})
        self.native = dict(order_id=555, ft_trade_id=7, ft_pair=SYMBOL, ft_order_side='buy', ft_is_open=False,
                           order_date='2026-12-15 06:00:01', amount=0.01, filled=0.01)

    def held(self):
        return N.entry_fill_custody(self.proof, self.offer, self.native)

    def test_unchanged_fill_identity_is_retained(self):
        self.assertIs(self.held(), True)
        self.native['ft_is_open'] = 0
        self.assertIs(self.held(), True)

    def test_each_identity_change_drops_custody(self):
        cases = [
            (self.native, 'order_id', 556), (self.native, 'ft_trade_id', 8), (self.native, 'ft_pair', 'BTC/USDT:USDT'),
            (self.native, 'ft_order_side', 'sell'), (self.native, 'ft_is_open', True),
            (self.native, 'order_date', '2026-12-15 06:00:02'), (self.native, 'amount', 0.02),
            (self.native, 'filled', 0.009), (self.proof, 'rules', {'a': {'quantity': [1, 100]}, 'b': {'quantity': [0, 1]}}),
            (self.proof, 'rules', {}), (self.native, 'filled', 0.0),
        ]
        for holder, key, value in cases:
            with self.subTest(key=key, value=str(value)):
                kept = holder[key]
                holder[key] = value
                try:
                    self.assertIs(self.held(), False)
                finally:
                    holder[key] = kept

    def test_an_empty_fill_is_never_in_custody(self):
        self.proof['rules'] = {}
        self.native['filled'] = 0.0
        self.assertIs(self.held(), False)

    def test_malformed_proof_drops_custody(self):
        self.proof['rules'] = {'a': {'quantity': [1, 0]}}
        self.assertIs(self.held(), False)
        del self.native['order_date']
        self.proof['rules'] = {'a': {'quantity': [1, 100]}}
        self.assertIs(self.held(), False)


if __name__ == '__main__':
    unittest.main()
