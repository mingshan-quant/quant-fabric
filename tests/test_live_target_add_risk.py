from copy import deepcopy
from decimal import Decimal
import unittest

from executor.position_policy import live_target_add_risk, live_target_open_risk


class LiveTargetAddRisk(unittest.TestCase):
    def setUp(self):
        self.order = dict(action='ADD', pair='ETH/USDT:USDT', side='buy', order_type='limit',
                          reduce_only=False, position_quantity='1', amount='.5', limit_price='101',
                          leverage='4', in_flight_quantity='0')
        self.position = dict(symbol='ETHUSDT', positionSide='BOTH', marginAsset='USDT',
                             positionAmt='1', entryPrice='100', isolatedWallet='25', markPrice='100')
        self.bracket = dict(symbol='ETHUSDT', brackets=[
            dict(bracket=1, notionalFloor=0, notionalCap=1000, maintMarginRatio=.005, cum=0,
                 initialLeverage=10),
            dict(bracket=2, notionalFloor=1000, notionalCap=5000, maintMarginRatio=.01, cum=5,
                 initialLeverage=3),
        ])

    def risk(self, **overrides):
        arguments = dict(position=self.position, bracket=self.bracket, leverage='4', stop_price='95',
                         fee_rate='.001', liquidation_buffer='.05', maximum_notional='1000')
        return live_target_add_risk(self.order, **(arguments | overrides))

    def test_long_and_short_limit_bounds_cover_partial_and_better_fills(self):
        D = Decimal
        for side, price, better_price, stop in ((1, '101', '98', '95'), (-1, '99', '102', '105')):
            with self.subTest(side=side):
                self.order.update(side='buy' if side > 0 else 'sell', position_quantity=str(side),
                                  limit_price=price)
                self.position['positionAmt'] = str(side)
                proof = self.risk(stop_price=stop)
                self.assertEqual(proof['state'], 'READY')
                self.assertEqual(proof['maintenance_rate_upper_bound'], '0.01')
                self.assertEqual(proof['credited_collateral'], '0')
                self.assertEqual(proof['entry_fee_at_limit'], '0.0505' if side > 0 else '0.0495')

                def margin_at_buffered_stop(fill, rate):
                    size = 1 + fill
                    value = 100 + fill * rate
                    wallet = 25 - fill * rate * D('.001')
                    trigger = (D(stop) - D('.05') * value / size) / D('.95')
                    equity = wallet + side * (size * trigger - value)
                    return D('.95') * (equity - size * trigger * D('.01'))

                base = D(proof['current_scaled_stop_surplus'])
                full = D(proof['full_scaled_stop_surplus'])
                self.assertAlmostEqual(base, margin_at_buffered_stop(D('0'), D(price)))
                self.assertAlmostEqual(full, margin_at_buffered_stop(D('.5'), D(price)))
                for filled in (D('.1'), D('.3'), D('.5')):
                    self.assertGreaterEqual(margin_at_buffered_stop(filled, D(better_price)), min(base, full))

    def test_same_position_passes_but_large_add_exhausts_old_stop_surplus(self):
        self.assertEqual(self.risk()['state'], 'READY')
        self.order.update(amount='2', limit_price='125')
        with self.assertRaisesRegex(ValueError, 'stop_headroom'):
            self.risk()

    def test_zero_margin_at_the_stop_is_refused(self):
        self.position['isolatedWallet'] = '5.95'
        with self.assertRaisesRegex(ValueError, 'stop_headroom'):
            self.risk(liquidation_buffer='0')

    def test_buffer_still_protects_a_profitable_stop_if_raw_liquidation_crosses_entry(self):
        self.position.update(isolatedWallet='43.6', markPrice='120')
        self.order['limit_price'] = '110'
        self.bracket['brackets'][1]['maintMarginRatio'] = .3
        # The projected raw trigger is 106.095..., above the blended entry
        # 103.333.... Applying the SDK buffer moves it further up, past 106.
        with self.assertRaisesRegex(ValueError, 'stop_headroom'):
            self.risk(stop_price='106', fee_rate='0', liquidation_buffer='.5')

    def test_mark_crossing_stop_refuses_an_add(self):
        self.position['markPrice'] = '95'
        with self.assertRaisesRegex(ValueError, 'stop_already_crossed'):
            self.risk()

    def test_signed_position_must_be_exact_and_same_side(self):
        for field, value, reason in (('symbol', 'BTCUSDT', 'symbol'), ('marginAsset', 'USDC', 'symbol'),
                                     ('positionSide', 'LONG', 'symbol'), ('positionAmt', '-1', 'position'),
                                     ('positionAmt', '0.999', 'position'), ('entryPrice', 'NaN', 'decimal')):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, reason):
                self.risk(position=dict(self.position, **{field: value}))
        with self.assertRaisesRegex(ValueError, 'policy'):
            self.risk(leverage='5')

    def test_notional_and_leverage_must_fit_signed_caps(self):
        with self.assertRaisesRegex(ValueError, 'notional_cap'):
            self.risk(maximum_notional='151')
        self.bracket['brackets'][0]['notionalCap'] = 150
        self.bracket['brackets'][1]['notionalFloor'] = 150
        with self.assertRaisesRegex(ValueError, 'notional_cap'):
            self.risk()

    def test_short_cap_checks_price_improvement_up_to_the_current_stop(self):
        self.position.update(positionAmt='-1', isolatedWallet='40')
        self.order.update(side='sell', position_quantity='-1', amount='1', limit_price='100', leverage='2')
        self.bracket['brackets'][0]['notionalCap'] = 205
        self.bracket['brackets'][1].update(notionalFloor=205, initialLeverage=1)
        with self.assertRaisesRegex(ValueError, 'notional_cap'):
            self.risk(stop_price='110', maximum_notional='205', leverage='2', liquidation_buffer='0')
        self.bracket['brackets'][1]['initialLeverage'] = 2
        ready = self.risk(stop_price='110', maximum_notional='220', leverage='2', liquidation_buffer='0')
        self.assertEqual(ready['pre_stop_reference_price'], '110')
        self.assertEqual(ready['projected_notional'], '220')

    def test_adjusted_and_missing_tier_data_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'brackets'):
            self.risk(bracket=dict(self.bracket, notionalCoef=1.5))
        changed = deepcopy(self.bracket)
        changed['brackets'][1]['notionalFloor'] = 1500
        with self.assertRaisesRegex(ValueError, 'brackets'):
            self.risk(bracket=changed)
        changed['brackets'][1]['notionalFloor'] = 1000
        changed['brackets'][1]['cum'] = -1
        with self.assertRaisesRegex(ValueError, 'brackets'):
            self.risk(bracket=changed)

    def test_only_limit_add_with_no_working_quantity_is_supported(self):
        self.order['order_type'] = 'market'
        with self.assertRaisesRegex(ValueError, 'risk_order'):
            self.risk()
        self.order.update(order_type='limit', in_flight_quantity='.001')
        with self.assertRaisesRegex(ValueError, 'risk_position'):
            self.risk()

    def test_short_rejects_fee_that_can_outweigh_a_better_limit_fill(self):
        self.order.update(side='sell', position_quantity='-1', limit_price='99')
        self.position['positionAmt'] = '-1'
        with self.assertRaisesRegex(ValueError, 'fee_bound'):
            self.risk(stop_price='105', liquidation_buffer='.5', fee_rate='.8')

    def test_initial_open_uses_the_worst_signed_maintenance_for_both_sides(self):
        order = dict(self.order,action='OPEN',leverage='1',limit_price='100')
        for side,stop,relation in (('buy','80',self.assertLess),('sell','120',self.assertGreater)):
            with self.subTest(side=side):
                order['side'] = side
                proof = live_target_open_risk(order,bracket=self.bracket,stoploss='-.2',
                                              price_tick='.1',fee_rate='.001')
                self.assertEqual(Decimal(proof['stop_price']),Decimal(stop))
                self.assertEqual(proof['maintenance_upper'],'0.01')
                relation(Decimal(proof['liquidation_price']),Decimal(stop))
        bad = dict(self.bracket,brackets=[dict(self.bracket['brackets'][0],maintMarginRatio=.8)])
        with self.assertRaisesRegex(ValueError,'stop_headroom'):
            live_target_open_risk(order,bracket=bad,stoploss='-.2',price_tick='.1',fee_rate='.001')


if __name__ == '__main__':
    unittest.main()
