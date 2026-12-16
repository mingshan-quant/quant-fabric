"""Edge refusals of live_target_add_risk, the pre-trade check for a same-position LIMIT add.

The existing suite covers the main stop-headroom arithmetic. These cases pin
the comparisons that a mutation sweep showed it leaves open: each input that
must be strictly positive, leverage of exactly one or a fraction, fee and
liquidation buffer of exactly one, a limit price on the stop, a projected
notional exactly on a tier boundary, the short fee bound at equality and the
stop held against the top tier's cap, and the scaled-surplus check that alone
refuses an add whose full position fails at the buffered stop, or whose fee the
isolated wallet cannot pay, while the liquidation price still clears the stop
(removing that check left both suites green). Synthetic inputs only; no account or order.
"""
from decimal import Decimal
import unittest

from executor.position_policy import live_target_add_risk


class AddRiskBounds(unittest.TestCase):
    def setUp(self):
        self.order = dict(action='ADD', pair='ETH/USDT:USDT', side='buy', order_type='limit',
                          reduce_only=False, position_quantity='1', amount='.5', limit_price='101',
                          leverage='4', in_flight_quantity='0')
        self.position = dict(symbol='ETHUSDT', positionSide='BOTH', marginAsset='USDT',
                             positionAmt='1', entryPrice='100', isolatedWallet='25', markPrice='100')
        self.bracket = dict(symbol='ETHUSDT', brackets=[
            dict(bracket=1, notionalFloor=0, notionalCap=1000, maintMarginRatio=.005, cum=0, initialLeverage=10),
            dict(bracket=2, notionalFloor=1000, notionalCap=5000, maintMarginRatio=.01, cum=5, initialLeverage=3)])

    def risk(self, **overrides):
        arguments = dict(position=self.position, bracket=self.bracket, leverage='4', stop_price='95',
                         fee_rate='.001', liquidation_buffer='.05', maximum_notional='1000')
        return live_target_add_risk(self.order, **(arguments | overrides))

    def refused(self, reason, order=None, position=None, **kw):
        with self.assertRaisesRegex(ValueError, 'live_target_add_risk_' + reason):
            live_target_add_risk({**self.order, **(order or {})},
                                 **(dict(position={**self.position, **(position or {})}, bracket=self.bracket,
                                         leverage='4', stop_price='95', fee_rate='.001',
                                         liquidation_buffer='.05', maximum_notional='1000') | kw))

    def short(self, held='-1', price='99', amount='.5'):
        self.order.update(side='sell', position_quantity=held, limit_price=price, amount=amount)
        self.position['positionAmt'] = held

    def test_order_scope_each_field_alone(self):
        self.assertEqual(self.risk()['state'], 'READY')
        for change in (dict(reduce_only=True), dict(reduce_only=None), dict(side='hold'),
                       dict(pair='eth/USDT:USDT'), dict(pair=None), dict(pair='ETH/USDT'), dict(action='OPEN')):
            with self.subTest(**{k: str(v) for k, v in change.items()}):
                self.refused('order', order=change)

    def test_position_values_must_be_positive(self):
        self.refused('position', order=dict(position_quantity='0'), position=dict(positionAmt='0'))
        for key in ('entryPrice', 'isolatedWallet', 'markPrice'):
            for value in ('0', '-1'):
                with self.subTest(key=key, value=value):
                    self.refused('position', position={key: value})

    def test_amount_price_stop_and_cap_must_be_positive(self):
        self.refused('policy', order=dict(amount='0'))
        self.refused('policy', order=dict(limit_price='0'))
        self.refused('policy', stop_price='0')
        self.refused('policy', maximum_notional='0')
        self.refused('policy', order=dict(amount='-1'))

    def test_leverage_one_is_allowed_but_not_less_or_fractional(self):
        self.order['leverage'] = '1'
        self.assertEqual(self.risk(leverage='1')['leverage'], '1')
        for value in ('.5', '4.5', '0'):
            with self.subTest(value=value):
                self.refused('policy', order=dict(leverage=value), leverage=value)
        self.refused('policy', order=dict(leverage='3'))
        del self.order['leverage']
        self.assertEqual(self.risk()['state'], 'READY')

    def test_fee_and_buffer_are_fractions_below_one(self):
        self.assertEqual(self.risk(fee_rate='0', liquidation_buffer='0')['state'], 'READY')
        for kw in (dict(fee_rate='1'), dict(fee_rate='-.001'), dict(liquidation_buffer='1'),
                   dict(liquidation_buffer='-.01')):
            with self.subTest(**kw):
                self.refused('policy', **kw)

    def test_limit_price_on_the_stop_has_crossed_it(self):
        self.refused('stop_already_crossed', order=dict(limit_price='95'))
        self.assertEqual(self.risk(stop_price='94.99')['state'], 'READY')
        self.short()
        self.refused('stop_already_crossed', order=dict(limit_price='105'), stop_price='105')
        self.refused('stop_already_crossed', position=dict(markPrice='105'), stop_price='105')

    def test_projected_notional_on_a_tier_floor_uses_the_upper_tier(self):
        self.order.update(position_quantity='9', amount='1', limit_price='100', leverage='4')
        self.position.update(positionAmt='9', isolatedWallet='400')
        self.refused('notional_cap')
        self.order['leverage'] = '3'
        proof = self.risk(leverage='3')
        self.assertEqual((proof['state'], proof['projected_notional']), ('READY', '1000'))

    def test_short_fee_bound_at_equality(self):
        self.short()
        self.bracket['brackets'][1]['maintMarginRatio'] = .2
        # (1 + .5) * .6 == 1 - .5 * .2
        with self.assertRaisesRegex(ValueError, 'fee_bound'):
            self.risk(stop_price='105', liquidation_buffer='.5', fee_rate='.6')
        with self.assertRaises(ValueError) as caught:
            self.risk(stop_price='105', liquidation_buffer='.5', fee_rate='.59')
        self.assertNotIn('fee_bound', str(caught.exception))

    def test_stop_against_the_top_tier_cap(self):
        self.short(held='-9', price='100', amount='1')
        self.order['leverage'] = '1'
        self.position['isolatedWallet'] = '1000000'
        kw = dict(leverage='1', fee_rate='0', liquidation_buffer='.5', maximum_notional='5000')
        # Scaled by 1 - .5: 10 * 300 - .5 * 1000 == .5 * 5000.
        with self.assertRaisesRegex(ValueError, 'stop_headroom'):
            self.risk(stop_price='300', **kw)
        proof = self.risk(stop_price='299.9', **kw)
        self.assertEqual(proof['state'], 'READY')
        self.assertEqual(Decimal(proof['projected_notional']), Decimal('2999'))

    def test_full_position_surplus_alone_refuses(self):
        self.order.update(position_quantity='7.652', amount='6.796', limit_price='146', leverage='10')
        self.position.update(positionAmt='7.652', entryPrice='106.19', isolatedWallet='138.76', markPrice='138.28')
        self.bracket['brackets'][0]['maintMarginRatio'] = .005
        self.bracket['brackets'][1].update(notionalCap=50000, maintMarginRatio=.025, initialLeverage=10)
        kw = dict(leverage='10', stop_price='119.14', fee_rate='.001', liquidation_buffer='.3',
                  maximum_notional='50000')
        with self.assertRaisesRegex(ValueError, 'stop_headroom'):
            self.risk(**kw)
        self.order['amount'] = '3'
        proof = self.risk(**kw)
        self.assertGreater(Decimal(proof['full_scaled_stop_surplus']), 0)

    def test_fee_above_the_isolated_wallet_alone_refuses(self):
        # Profitable position: both surpluses are positive and liquidation is
        # below the stop, but the 2.4 entry fee exceeds the 2.0 wallet.
        self.order.update(position_quantity='10', amount='2', limit_price='120', leverage='1')
        self.position.update(positionAmt='10', entryPrice='80', isolatedWallet='2', markPrice='120')
        kw = dict(leverage='1', stop_price='100', fee_rate='.01', liquidation_buffer='0', maximum_notional='5000')
        for wallet in ('2', '2.4'):
            with self.subTest(wallet=wallet), self.assertRaisesRegex(ValueError, 'stop_headroom'):
                self.risk(position={**self.position, 'isolatedWallet': wallet}, **kw)
        self.position['isolatedWallet'] = '2.41'
        proof = self.risk(**kw)
        self.assertEqual((proof['state'], proof['entry_fee_at_limit']), ('READY', '2.4'))


if __name__ == '__main__':
    unittest.main()
