from decimal import Decimal
from types import SimpleNamespace
import unittest

from executor.live_net_targets import reconcile_rule_targets
from executor.position_policy import (live_net_order_quantity, live_validation_envelope,
                                      replay_live_limit_lot, replay_live_validation_envelope)


PAIR = 'ETH/USDT:USDT'


def change(state, position, target):
    quantity = Decimal(target) - Decimal(position)
    return dict(state=state, position_quantity=position, effective_target_quantity=target,
                residual_quantity=str(quantity), order_ids=[], in_flight_quantity='0')


class LiveNetQuantity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from ccxt import TICK_SIZE
            from freqtrade.enums import TradingMode
            from freqtrade.exchange import Exchange
        except ModuleNotFoundError as error:
            if error.name in ('ccxt', 'freqtrade'):
                raise unittest.SkipTest('official Freqtrade SDK required') from error
            raise

        class CachedExchange(Exchange):
            def __init__(self, tick, lot_tick, market_tick, maximum_notional):
                self._api = SimpleNamespace(id='binance', precisionMode=TICK_SIZE)
                self._is_demo_trading = False
                self._config = {'amount_reserve_percent': 0}
                self.trading_mode = TradingMode.FUTURES
                notional_filter = {'filterType': 'MIN_NOTIONAL', 'notional': '5'}
                if maximum_notional is not None:
                    notional_filter = {'filterType': 'NOTIONAL', 'minNotional': '5',
                                       'maxNotional': maximum_notional}
                self._markets = {PAIR: {
                    'active': True, 'linear': True, 'swap': True, 'settle': 'USDT', 'contractSize': 1.0,
                    'precision': {'amount': tick, 'price': 0.1},
                    'limits': {'cost': {'min': 5}, 'amount': {'min': float(lot_tick)}},
                    'info': {'filters': [
                        {'filterType': 'LOT_SIZE', 'stepSize': lot_tick, 'minQty': lot_tick, 'maxQty': '99'},
                        {'filterType': 'MARKET_LOT_SIZE', 'stepSize': market_tick,
                         'minQty': market_tick, 'maxQty': '99'},
                        notional_filter]}}}

            def close(self):
                pass

            def reload_markets(self, *args, **kwargs):
                raise AssertionError('quantity planning must use existing market metadata')

        cls.CachedExchange = CachedExchange

    def plan(self, row, *, exchange=None, ordertype='market', rate='1000', leverage='1',
             stoploss='-.1', mark='1000'):
        exchange = exchange or self.CachedExchange(.001, '.001', '.001', None)
        return live_net_order_quantity(exchange, PAIR, row, ordertype=ordertype,
                                       rate=rate, leverage=leverage, stoploss=stoploss,
                                       market_mark=mark)

    def test_market_floor_uses_mark_and_never_raises_requested_amount(self):
        skipped = self.plan(change('OPEN', '0', '.0069'), mark='800')
        self.assertEqual(skipped['state'], 'BELOW_MINIMUM')
        self.assertEqual(skipped['rounded_amount'], '0.006')
        self.assertEqual(skipped['minimum_amount'], '0.007')
        self.assertEqual(skipped['notional_reference_price'], '800')
        self.assertNotIn('amount', skipped)

        ready = self.plan(change('OPEN', '0', '-.0071'), mark='800')
        self.assertEqual((ready['state'], ready['amount'], ready['notional'],
                          ready['side'], ready['limit_price'], ready['reduce_only']),
                         ('READY', '0.007', '7', 'sell', None, False))
        with self.assertRaisesRegex(ValueError, 'market_mark'):
            self.plan(change('OPEN', '0', '.02'), mark=None)

    def test_order_type_applies_its_lot_grids_and_sdk_tick(self):
        exchange = self.CachedExchange(.002, '.003', '.005', None)
        row = change('OPEN', '0', '.059')
        market = self.plan(row, exchange=exchange)
        limit = self.plan(row, exchange=exchange, ordertype='limit', mark=None)
        self.assertEqual((market['lot_step'], market['amount']), ('0.03', '0.03'))
        self.assertEqual((limit['lot_step'], limit['amount'], limit['limit_price']),
                         ('0.006', '0.054', '1000'))
        with self.assertRaisesRegex(ValueError, 'limit_price_precision'):
            self.plan(row, ordertype='limit', rate='1000.01')

    def test_exchange_floor_applies_to_the_reconciled_account_delta(self):
        native = dict(trades=[], orders=[])
        venue = dict(modes_ok=True, quantities={}, open_orders=[])

        def plan(total):
            rows = reconcile_rule_targets({'targets': {PAIR: total}}, native, venue,
                                          target_trade_ids=set(), unknown_pairs=set())
            return self.plan(rows[PAIR], mark='800')

        self.assertEqual(plan('0.004')['state'], 'BELOW_MINIMUM')
        combined = plan('0.008')
        self.assertEqual((combined['state'], combined['amount']), ('READY', '0.008'))

    def test_worker_rechecks_the_original_limit_lot_with_the_loaded_sdk(self):
        from executor.account_native_ordinary import verify_target_limit

        exchange = self.CachedExchange(.001, '.001', '.001', None)
        owner = SimpleNamespace(exchange=exchange, strategy=SimpleNamespace(stoploss=-.1))
        plan = dict(pair=PAIR, action='OPEN', position_quantity='0', target_quantity='0.008',
                    in_flight_quantity='0', rate='1000', leverage='1', amount='0.008')
        verify_target_limit(owner, plan)
        with self.assertRaisesRegex(ValueError, 'limit_native_lot_changed'):
            verify_target_limit(owner, dict(plan, amount='0.006'))
        verify_target_limit(owner, dict(plan, amount='0.006'), {'live_initial_minimum': True})
        with self.assertRaisesRegex(ValueError, 'limit_native_lot_changed'):
            verify_target_limit(owner, plan, {'live_initial_minimum': True})

    def test_worker_validation_basis_comes_from_the_loaded_official_grid(self):
        exchange = self.CachedExchange(.002, '.003', '.005', None)
        evidence = live_validation_envelope(exchange, PAIR, '1000', '-0.1')
        self.assertEqual((replay_live_validation_envelope(evidence), evidence['step']), ('0.006','0.006'))
        native = self.plan(change('OPEN', '0', evidence['amount']), exchange=exchange, ordertype='limit')
        self.assertEqual((native['state'],native['amount'],native['minimum_amount']), ('READY','0.006','0.006'))
        with self.assertRaisesRegex(ValueError, 'validation_row'):
            replay_live_validation_envelope(dict(evidence, amount='0.012'))
        exchange._markets = {}
        with self.assertRaisesRegex(ValueError,'cached_market'):
            live_validation_envelope(exchange, PAIR, '1000', '-0.1')

    def test_root_recomputes_the_sdk_quantity_before_recording_it(self):
        delta = change('OPEN','0','0.008')
        native = self.plan(delta,ordertype='limit')
        venue = dict(amount_step='0.001',minimum_quantity='0.001',minimum_notional='5',
                     maximum_quantity='99',maximum_notional=None)
        quote = dict(pair=PAIR,rate='1000',side='buy',market=venue)
        self.assertEqual(replay_live_limit_lot(native,delta,quote,'1'),'READY')
        minimum = live_net_order_quantity(self.CachedExchange(.001, '.001', '.001', None), PAIR, delta,
                                          ordertype='limit', rate='1000', leverage='1', stoploss='-.1',
                                          initial_minimum=True)
        self.assertEqual((minimum['requested_amount'],minimum['amount']), ('0.008','0.006'))
        self.assertEqual(replay_live_limit_lot(minimum,delta,quote,'1',initial_minimum=True),'READY')
        with self.assertRaisesRegex(ValueError,'pricing_quantity_changed'):
            replay_live_limit_lot(native,delta,quote,'1',initial_minimum=True)
        with self.assertRaisesRegex(ValueError,'pricing_quantity_changed'):
            replay_live_limit_lot(dict(native,amount='0.006',notional='6'),delta,quote,'1')
        small = change('OPEN','0','0.004')
        self.assertEqual(replay_live_limit_lot(self.plan(small,ordertype='limit'),small,quote,'1'),'BELOW_MINIMUM')

    def test_root_derives_the_open_minimum_from_the_same_executable_price(self):
        exchange = self.CachedExchange(.001, '.001', '.001', None)
        quote = dict(pair=PAIR, side='buy', order_type='limit', rate='800', market=dict(
            amount_step='.001', price_tick='.1', minimum_quantity='.001', minimum_notional='5',
            maximum_quantity='99', maximum_notional=None))
        for cost, quantity in ((5, .001), (0, .011)):
            with self.subTest(cost=cost, quantity=quantity):
                exchange._markets[PAIR]['limits'] = {'cost': {'min': cost}, 'amount': {'min': quantity}}
                witness = live_validation_envelope(exchange, PAIR, '1000', '-.2', quote_basis=True)
                actual = live_validation_envelope(exchange, PAIR, '800', '-.2')
                amount = replay_live_validation_envelope(witness, quote=quote)
                self.assertEqual(Decimal(amount), Decimal(actual['amount']))
                lot = self.plan(change('OPEN','0',amount), exchange=exchange, ordertype='limit',
                                rate='800', stoploss='-.2')
                self.assertEqual((lot['state'], Decimal(lot['amount'])), ('READY', Decimal(amount)))
        with self.assertRaisesRegex(ValueError, 'quote_market_changed'):
            replay_live_validation_envelope(witness, quote=dict(quote, rate='800.01'))
        with self.assertRaisesRegex(ValueError, 'sdk_minimum'):
            replay_live_validation_envelope(dict(witness, sdk_minimum=dict(witness['sdk_minimum'], reserve='.1')), quote=quote)

    def test_exact_reduce_only_full_close_ignores_entry_notional_floor(self):
        for position, side in (('.003', 'sell'), ('-.003', 'buy')):
            with self.subTest(position=position):
                close = self.plan(change('CLOSE', position, '0'), mark=None)
                self.assertEqual((close['state'], close['amount'], close['side'],
                                  close['reduce_only'], close['native_minimum_stake']),
                                 ('READY', '0.003', side, True, None))

        off_grid = self.plan(change('CLOSE', '.0032', '0'), mark=None)
        self.assertEqual(off_grid['state'], 'FULL_CLOSE_QUANTITY_NOT_REPRESENTABLE')
        self.assertNotIn('amount', off_grid)

    def test_partial_exit_respects_the_native_remaining_minimum_at_both_leverages(self):
        for position, target, side in (('.010', '.004', 'sell'), ('-.010', '-.004', 'buy')):
            with self.subTest(position=position):
                limited = self.plan(change('REDUCE', position, target), mark=None)
                self.assertEqual((limited['state'], limited['amount'], limited['side']), ('READY', '0.004', side))
                self.assertEqual(limited['requested_amount'], '0.006')

        dust = self.plan(change('REDUCE', '.006', '.004'), mark=None)
        self.assertEqual((dust['state'], dust['remaining_quantity']),
                         ('NATIVE_REMAINING_BELOW_MINIMUM', '0.004'))
        self.assertNotIn('amount', dust)

        reduced = self.plan(change('REDUCE', '-.010', '-.003'), mark=None, leverage='2')
        self.assertEqual((reduced['state'], reduced['amount'], reduced['side']), ('READY', '0.007', 'buy'))
        small_reduction = self.plan(change('REDUCE', '.012', '.011'), mark=None)
        self.assertEqual((small_reduction['state'], small_reduction['amount']), ('READY', '0.001'))

    def test_root_replays_the_largest_partial_exit_that_preserves_a_legal_remainder(self):
        delta = change('REDUCE', '.010', '.004')
        quote = dict(pair=PAIR, rate='1000', side='sell', market=dict(
            amount_step='.001', minimum_quantity='.001', minimum_notional='5',
            maximum_quantity='99', maximum_notional=None))
        lot = self.plan(delta, ordertype='limit')
        self.assertEqual(replay_live_limit_lot(lot, delta, quote, '1'), 'READY')
        with self.assertRaisesRegex(ValueError, 'pricing_quantity_changed'):
            replay_live_limit_lot(dict(lot, rounded_amount='.005', amount='.005', notional='5'), delta, quote, '1')
        with self.assertRaisesRegex(ValueError, 'pricing_quantity_changed'):
            replay_live_limit_lot(dict(lot, rounded_amount='.003', amount='.003', notional='3'), delta, quote, '1')

    def test_position_addition_uses_native_adjustment_floor_not_initial_stop(self):
        added = self.plan(change('ADD', '.02', '.025'), stoploss='-.2')
        opened = self.plan(change('OPEN', '0', '.005'), stoploss='-.2')
        self.assertEqual((added['state'], added['amount']), ('READY', '0.005'))
        self.assertEqual((opened['state'], opened['minimum_amount']), ('BELOW_MINIMUM', '0.007'))

    def test_native_minimum_stake_division_does_not_raise_exact_venue_floor(self):
        ready = self.plan(change('ADD', '.020', '.025'), leverage='3', mark='1000')
        self.assertEqual((ready['state'], ready['amount'], ready['minimum_amount']),
                         ('READY', '0.005', '0.005'))
        below = self.plan(change('ADD', '.020', '.024'), leverage='3', mark='1000')
        self.assertEqual((below['state'], below['minimum_amount']), ('BELOW_MINIMUM', '0.005'))

    def test_market_notional_maximum_is_respected_without_substituting_quantity(self):
        exchange = self.CachedExchange(.001, '.001', '.001', '10')
        reply = self.plan(change('OPEN', '0', '.011'), exchange=exchange)
        self.assertEqual(reply['state'], 'ABOVE_MAXIMUM')
        self.assertNotIn('amount', reply)

    def test_unknown_working_and_inconsistent_deltas_have_no_ready_quantity(self):
        self.assertEqual(self.plan({'state': 'WAIT_ORDER'}), {'state': 'WAIT_ORDER'})
        with self.assertRaisesRegex(ValueError, 'working_order'):
            self.plan(dict(change('OPEN', '0', '.02'), order_ids=['123']))
        with self.assertRaisesRegex(ValueError, 'quantity_direction'):
            self.plan(change('CLOSE', '.01', '-.01'))
