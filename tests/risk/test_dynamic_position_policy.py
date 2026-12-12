"""Pure allocation and native-SDK planner counterexamples; no account/order access."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
import importlib.util
import json
import math
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import pandas as pd
from ccxt import TICK_SIZE, binance
from freqtrade.exchange import Exchange
from freqtrade.exchange.exchange_utils import price_to_precision
from freqtrade.persistence import Trade

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dynamic_position_policy", ROOT / "executor/position_policy.py")
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)
PAIR = "AAA/USDT:USDT"
# One minute candles end 07:00; the signal closes 07:01Z and the sizer checks quotes ten seconds later.
QUOTE_NOW = datetime(2026, 11, 11, 7, 1, 10, tzinfo=timezone.utc)


def allocate(**changes):
    args = dict(equity="1000", available="400", unreflected_reservations="0",
                weights={PAIR: "1"}, pair=PAIR, volatility="0.01",
                stop_distance="0.1", exchange_max_leverage="8", fee_rate="0")
    args.update(changes)
    return P.allocation(**args)


def native_fixture():
    # Constant, exactly representable 50% closed-row returns give weight five.
    frame = pd.DataFrame({"close": [100.0, 150.0, 225.0, 337.5, 506.25],
                          "enter_long": [0, 0, 0, 0, 1], "enter_short": [0] * 5})
    exchange = SimpleNamespace(
        markets={PAIR: {"active": True, "linear": True, "settle": "USDT",
                        "swap": True, "contractSize": 1}},
        get_fee=Mock(side_effect=lambda **kw: 0.002 if kw["taker_or_maker"] == "taker" else 0.001),
        get_max_leverage=Mock(return_value=8),
        get_max_pair_stake_amount=Mock(return_value=1000),
        get_min_pair_stake_amount=Mock(return_value=1),
        price_get_one_pip=Mock(return_value=.01),
        price_to_precision=Mock(side_effect=lambda pair, price, **kw: price_to_precision(price,.01,TICK_SIZE,**kw)),
        amount_to_precision=Mock(side_effect=lambda pair, amount: str(
            Decimal(str(amount)).quantize(Decimal("0.000001"), rounding=ROUND_FLOOR))),
        dry_run_liquidation_price=Mock(side_effect=lambda **kw: kw["open_rate"] * 10 if kw["is_short"] else 0),
        create_order=Mock(side_effect=AssertionError("planner must not place orders")))
    bot = SimpleNamespace(exchange=exchange,
        strategy=SimpleNamespace(stoploss=-0.1, timeframe="5m", startup_candle_count=4),
        dataprovider=SimpleNamespace(get_analyzed_dataframe=Mock(return_value=(frame, None))),
        wallets=SimpleNamespace(get_available_stake_amount=Mock(return_value=120)))
    binding = {"pairs": [PAIR], "account_gate_scope": {"account_policy": P.dynamic_policy()}}
    account = {"source_sha256": "a" * 64, "equity": "1000", "available_balance": "100",
               "unreflected_reservations": "10", "observed_at": "2026-11-11T00:00:00Z"}
    control = {"account_gate": account, "live_venue": {"source_sha256": "a" * 64}}
    return bot, binding, control


def plan(bot, binding, control, side="long"):
    return P.native_plan(bot, binding, control, PAIR, "100", side, "market")


class AllocationContract(unittest.TestCase):
    def test_protected_minimum_respects_market_mark_grid_and_available_cash(self):
        bot, binding, control = native_fixture()
        scope = binding['account_gate_scope']
        scope['entry_sizing'] = P.MINIMUM_ENTRY_SIZING
        filters = [
            {'filterType': 'LOT_SIZE', 'minQty': '0.002', 'maxQty': '10', 'stepSize': '0.002'},
            {'filterType': 'MARKET_LOT_SIZE', 'minQty': '0.005', 'maxQty': '10', 'stepSize': '0.005'},
            {'filterType': 'MIN_NOTIONAL', 'notional': '5'},
        ]
        bot.exchange.markets[PAIR]['info'] = {'filters': filters}
        stamp = int(time.time() * 1000)
        quote = {'symbol': PAIR, 'markPrice': 80.0, 'timestamp': stamp, 'info': {'time': stamp, 'markPrice': '80'}}
        bot.exchange.fetch_funding_rate = Mock(return_value=quote)
        order, position = plan(bot, binding, control)
        self.assertEqual(Decimal(order['amount']), Decimal('.07'))
        self.assertEqual(Decimal(order['notional']), Decimal('7'))
        self.assertEqual(position['entry_sizing'], P.MINIMUM_ENTRY_SIZING)
        self.assertEqual(position['minimum_filter_price'], '80')
        self.assertGreater(Decimal(position['original_allocation_notional']), Decimal('7'))
        bot.exchange.fetch_funding_rate.assert_called_once_with(PAIR)
        limit, _ = P.native_plan(bot, binding, control, PAIR, '100', 'long', 'limit')
        self.assertEqual(Decimal(limit['amount']), Decimal('.06'))
        bot.exchange.fetch_funding_rate.assert_called_once_with(PAIR)
        frame, _ = bot.dataprovider.get_analyzed_dataframe.return_value
        frame['close'] = [100.0, 101.0, 102.01, 103.0301, 104.060401]
        control['account_gate'].update(equity='10', available_balance='10', unreflected_reservations='0')
        order, position = plan(bot, binding, control)
        self.assertEqual(Decimal(order['amount']), Decimal('.07'))
        self.assertLess(Decimal(position['original_allocation_notional']), Decimal(order['notional']))
        self.assertEqual(position['leverage'], '1')
        dispatch = dict(pair=PAIR, ordertype='market', rate=100., leverage=1., amount=.07)
        for mark, permitted, current in [('83.33', .07, .07), ('83.34', .07, .06), ('83.33', .06, .07)]:
            with self.subTest(mark=mark, permitted=permitted):
                quote['info']['markPrice'] = mark
                dispatch['amount'] = permitted
                if permitted != current:
                    with self.assertRaisesRegex(ValueError, '^dynamic_minimum_entry_quantity_changed$'):
                        P.check_minimum_at_submit(bot, scope['account_policy'], dispatch)
                P.check_minimum_at_submit(bot, scope['account_policy'], dict(dispatch, amount=current))
        reads = bot.exchange.fetch_funding_rate.call_count
        P.check_minimum_at_submit(bot, scope['account_policy'], dict(dispatch, ordertype='limit', amount=.05))
        self.assertEqual(bot.exchange.fetch_funding_rate.call_count, reads)
        quote['info']['markPrice'] = '80'
        control['account_gate']['unreflected_reservations'] = '3'
        with self.assertRaisesRegex(ValueError, 'dynamic_native_minimum_or_available_balance'):
            plan(bot, binding, control)
        quote['timestamp'] -= 120000
        with self.assertRaisesRegex(ValueError, 'dynamic_minimum_entry_mark_stale_or_unknown'):
            plan(bot, binding, control)
        with self.assertRaisesRegex(ValueError, 'dynamic_minimum_entry_mark_stale_or_unknown'):
            P.check_minimum_at_submit(bot, scope['account_policy'], dispatch)
        bot.exchange.create_order.assert_not_called()

    def test_minimum_mark_uses_official_wrapper_and_ccxt_public_response_parser(self):
        client = binance({'options': {'defaultType': 'future'}})
        client.set_markets([{
            'id': 'AAAUSDT', 'symbol': PAIR, 'type': 'swap', 'base': 'AAA',
            'quote': 'USDT', 'settle': 'USDT', 'spot': False, 'swap': True,
            'linear': True, 'inverse': False, 'contract': True, 'active': True,
        }])
        public_reply = {'symbol': 'AAAUSDT', 'markPrice': '80.123456789',
                        'time': str(int(time.time() * 1000))}
        client.fapiPublicGetPremiumIndex = Mock(return_value=public_reply)
        exchange = object.__new__(Exchange)
        exchange._api = client
        exchange._markets = client.markets
        self.assertEqual(P._minimum_price(exchange, PAIR, 'market', Decimal('100'), 120),
                         Decimal('80.123456789'))
        client.fapiPublicGetPremiumIndex.assert_called_once_with({'symbol': 'AAAUSDT'})
        with self.assertRaisesRegex(ValueError, '^dynamic_minimum_entry_mark_stale_or_unknown$'):
            public_reply['time'] = '0'
            P._minimum_price(exchange, PAIR, 'market', Decimal('100'), 120)

    def test_full_forecast_budget_can_be_unfunded_while_a_smaller_probe_fits(self):
        inputs = dict(notional_first=True, available='4', unreflected_reservations='0')
        with self.assertRaisesRegex(ValueError, 'dynamic_target_exposure_not_funded'):
            allocate(**inputs)
        intended = allocate(**inputs, minimum_only=True)
        self.assertGreater(Decimal(intended['target_notional']), Decimal('100'))
        self.assertEqual(intended['available_before'], '4')

    def test_minimum_fails_when_venue_grids_do_not_fit_one_quantity(self):
        filters = [
            {'filterType': 'LOT_SIZE', 'minQty': '0.002', 'maxQty': '1', 'stepSize': '0.002'},
            {'filterType': 'MARKET_LOT_SIZE', 'minQty': '0.005', 'maxQty': '0.065', 'stepSize': '0.005'},
            {'filterType': 'MIN_NOTIONAL', 'notional': '5.3'},
        ]
        with self.assertRaisesRegex(ValueError, 'dynamic_minimum_entry_filter_ceiling'):
            P.minimum_entry_quantity(filters, 'market', '80', '.06')
        with self.assertRaisesRegex(ValueError, 'dynamic_minimum_entry_filter_duplicate'):
            P.minimum_entry_quantity(filters + [filters[-1]], 'market', '80', '.06')

    def test_late_original_order_requires_balance_after_its_lookup(self):
        from executor.live_venue_v1 import BinanceReads
        class Reads(BinanceReads):
            def __init__(self):self.sources=[];self.available='653'
            def read(self,path,params=None):
                self.sources.append({'endpoint':path,'received_at':'2026-11-11T00:00:00Z'})
                if path in ('/fapi/v3/positionRisk','/fapi/v1/openOrders'):return []
                if path=='/fapi/v1/positionSide/dual':return {'dualSidePosition':False}
                if path=='/fapi/v1/multiAssetsMargin':return {'multiAssetsMargin':False}
                if path=='/fapi/v1/order':
                    self.available='453';return {'clientOrderId':'late','status':'NEW'}
                if path=='/fapi/v3/account':return {'totalMarginBalance':'653',
                    'totalPositionInitialMargin':'0','availableBalance':self.available}
                raise AssertionError(path)
        reader=Reads();before=reader.snapshot()
        reader.read('/fapi/v1/order')  # It became visible after the account response.
        stale=allocate(equity='653',available=before['available_balance'],weights={PAIR:'9'},
                       exchange_max_leverage='1')
        self.assertGreater(Decimal(stale['margin']),Decimal(reader.available))
        after=reader.account_balance()
        fresh=allocate(equity='653',available=after['available_balance'],weights={PAIR:'9'},
                       exchange_max_leverage='1')
        self.assertLessEqual(Decimal(fresh['margin']),Decimal(reader.available))
        self.assertEqual([s['endpoint']for s in reader.sources[-3:]],
            ['/fapi/v3/account','/fapi/v1/order','/fapi/v3/account'])

    def test_available_already_excludes_exchange_held_margin(self):
        # Equity1000, live available400: the held600 must not be subtracted again.
        self.assertEqual(Decimal(allocate()["margin"]), Decimal("200"))
        self.assertEqual(Decimal(allocate(unreflected_reservations="50")["margin"]), Decimal("175"))

    def test_entry_fee_is_on_notional_and_funded_from_available(self):
        no_fee = allocate(available="100", equity="100", fee_rate="0")
        paid = allocate(available="100", equity="100", fee_rate="0.01")
        margin, leverage = Decimal(paid["margin"]), Decimal(paid["leverage"])
        self.assertLess(margin, Decimal(no_fee["margin"]))
        # One signal competes equally with cash; its total margin+entry fee is50.
        self.assertAlmostEqual(margin + margin * leverage * Decimal("0.01"), Decimal("50"), places=20)

    def test_signals_share_one_spendable_balance(self):
        weights = {PAIR: "1", "BBB/USDT:USDT": "4"}
        total = Decimal(0)
        for pair in weights:
            row = allocate(available="700", unreflected_reservations="100",
                           weights=weights, pair=pair, fee_rate="0.003")
            m, lev = Decimal(row["margin"]), Decimal(row["leverage"])
            total += m + m * lev * Decimal(row["fee_rate"])
        self.assertAlmostEqual(total, Decimal("500"), places=20)
        self.assertLessEqual(total, Decimal("600"))

    def test_same_inputs_are_deterministic_and_weights_are_not_mutated(self):
        weights = {PAIR: "1.5", "BBB/USDT:USDT": "0.25"}
        before = deepcopy(weights)
        self.assertEqual(allocate(weights=weights), allocate(weights=weights))
        self.assertEqual(weights, before)

    def test_exhausted_unreflected_balance_refuses(self):
        with self.assertRaisesRegex(ValueError, "dynamic_no_available_balance"):
            allocate(available="100", unreflected_reservations="100")

    def test_explicit_exposure_is_selected_before_financing(self):
        rows=[allocate(equity='1000',available='1000',weights={PAIR:'4'},fee_rate='.002',
                       exchange_max_leverage=maximum,notional_first=True)for maximum in (1,2,4)]
        self.assertEqual(len({r['target_notional']for r in rows}),1)
        for r in rows:
            self.assertAlmostEqual(Decimal(r['margin'])*Decimal(r['leverage']),Decimal(r['target_notional']),places=24)
            self.assertLessEqual(Decimal(r['margin'])+Decimal(r['target_notional'])*Decimal(r['fee_rate']),Decimal('1000'))
        # More available funding from leverage never increases the fixed target.
        small=allocate(equity='1000',available='500',weights={PAIR:'4'},fee_rate='.002',
                       exchange_max_leverage=4,notional_first=True)
        self.assertEqual(small['target_notional'],rows[-1]['target_notional'])


class NativePlanContract(unittest.TestCase):
    def test_liquidation_uses_net_collateral_without_double_deducting_the_cash_reservation(self):
        bot, binding, control = native_fixture()
        order, result = plan(bot, binding, control)
        request = bot.exchange.dry_run_liquidation_price.call_args.kwargs
        margin, entry_fee = Decimal(result['margin']), Decimal(order['notional']) * Decimal(order['fee_rate'])
        self.assertEqual(request['stake_amount'], float(margin))  # SDK accepts binary floats.
        self.assertAlmostEqual(Decimal(str(request['wallet_balance'])), margin-entry_fee, places=12)
        self.assertLess(Decimal(str(request['wallet_balance'])), margin)
        self.assertLessEqual(margin+entry_fee, Decimal(result['available_before'])-Decimal(result['unreflected_reservations']))
        bot.exchange.create_order.assert_not_called()

    def test_live_available_and_worst_fee_survive_quantity_precision(self):
        bot, binding, control = native_fixture()
        _, result = plan(bot, binding, control)
        self.assertEqual(Decimal(result["available_before"]), Decimal("100"))
        self.assertEqual(Decimal(result["fee_rate"]), Decimal("0.002"))
        spent = Decimal(result["margin"]) + Decimal(result["notional"]) * Decimal(result["fee_rate"])
        # Available100 minus only unreflected10, five signal units vs one cash unit.
        self.assertLessEqual(spent, Decimal("75"))
        self.assertGreater(spent, Decimal("74.9999"))
        bot.exchange.create_order.assert_not_called()

    def test_signed_fee_override_drives_net_collateral_without_sdk_fee_fallback(self):
        bot, binding, control = native_fixture()
        binding['execution_commission_read'] = {'policy_sha256': 'b' * 64}
        bot.exchange.get_fee.side_effect = AssertionError('signed fee must not fall back')
        order, result = P.native_plan(bot, binding, control, PAIR, '100', 'long', 'market', fee_rate='.003')
        request = bot.exchange.dry_run_liquidation_price.call_args.kwargs
        self.assertEqual(Decimal(order['fee_rate']), Decimal('.003'))
        self.assertAlmostEqual(request['wallet_balance'],
            float(Decimal(result['margin'])-Decimal(order['notional'])*Decimal('.003')), places=12)
        bot.exchange.get_fee.assert_not_called()
        bot.exchange.create_order.assert_not_called()

    def test_tightened_native_tier_is_applied_to_concrete_order(self):
        bot, binding, control = native_fixture()
        bot.exchange.get_max_leverage.side_effect = [8, 2]
        _, result = plan(bot, binding, control)
        self.assertEqual(Decimal(result["leverage"]), Decimal("2"))
        args = bot.exchange.dry_run_liquidation_price.call_args.kwargs
        self.assertEqual(args["leverage"], 2.0)
        self.assertAlmostEqual(args["stake_amount"], float(result["margin"]))
        self.assertAlmostEqual(args["amount"], float(result["amount"]))
        bot.exchange.create_order.assert_not_called()

    def test_precision_below_native_minimum_refuses(self):
        bot, binding, control = native_fixture()
        bot.exchange.get_max_pair_stake_amount.return_value = 0.00000001
        with self.assertRaisesRegex(ValueError, "dynamic_native_minimum_or_available_balance"):
            plan(bot, binding, control)
        bot.exchange.dry_run_liquidation_price.assert_not_called()
        bot.exchange.create_order.assert_not_called()

    def test_liquidation_inside_stop_refuses_both_directions(self):
        for side, liquidation in (("long", 99), ("short", 101)):
            with self.subTest(side=side):
                bot, binding, control = native_fixture()
                bot.exchange.dry_run_liquidation_price.side_effect = None
                bot.exchange.dry_run_liquidation_price.return_value = liquidation
                with self.assertRaisesRegex(ValueError, "dynamic_liquidation_not_outside_stop"):
                    plan(bot, binding, control, side)
                bot.exchange.create_order.assert_not_called()

    def test_same_native_inputs_produce_same_order_and_plan(self):
        bot, binding, control = native_fixture()
        before = deepcopy((binding, control))
        self.assertEqual(plan(bot, binding, control), plan(bot, binding, control))
        self.assertEqual((binding, control), before)


class StakeAndStopContract(unittest.TestCase):
    def test_liquidation_must_be_strictly_beyond_stop(self):
        for side, stop, outside, inside in (("long", "95", "94", "96"),
                                           ("short", "105", "106", "104")):
            with self.subTest(side=side):
                self.assertTrue(P.liquidation_outside_stop(price="100", stop=stop, liquidation=outside, side=side))
                for value in (stop, inside):
                    self.assertFalse(P.liquidation_outside_stop(price="100", stop=stop, liquidation=value, side=side))

    def test_stake_caps_proposal_and_preserves_reduced_stake(self):
        context = SimpleNamespace(get=lambda: {"position_plan": {"margin": "12.5"}})
        self.assertEqual(P.frozen_stake(context, 20), 12.5)
        self.assertEqual(P.frozen_stake(context, 10), 10)
        self.assertEqual(P.frozen_stake(context), 0)

    def test_missing_invalid_or_failed_stake_context_returns_zero(self):
        failed = Mock()
        failed.get.side_effect = RuntimeError("context unavailable")
        cases = [failed] + [SimpleNamespace(get=lambda v=v: v) for v in
            (None, {}, {"position_plan": {}}, *({"position_plan": {"margin": x}} for x in
             ("NaN", "Infinity", "-1", "0", True, "not-a-number")))]
        for context in cases:
            with self.subTest(context=context):
                self.assertEqual(P.frozen_stake(context, 20), 0.0)

    def test_decimal_finite_but_float_overflow_stake_returns_zero(self):
        # Decimal('1e309') is finite, but the SDK callback would receive float inf.
        context = SimpleNamespace(get=lambda: {"position_plan": {"margin": "1e309"}})
        result = P.frozen_stake(context, 20)
        self.assertTrue(math.isfinite(result), "custom stake must not expose float infinity")
        self.assertEqual(result, 0.0)


class ForecastPlanContract(unittest.TestCase):
    def fixture(self):
        bot, binding, control = native_fixture()
        dates = pd.date_range('2026-11-11', periods=421, freq='1min', tz='UTC')
        # Causal minute OHLCV with a positive 60m model signal, independently of
        # the latest one-minute return. No account, network or order access.
        close = [100 * (1 + .0002 * i + .003 * math.sin(i / 15)) for i in range(len(dates))]
        close[-1] = close[-2]
        frame = pd.DataFrame(dict(date=dates, close=close, enter_long=0, enter_short=0,
            do_predict=1, **{'&-return_60m': .01, 'qf_frozen_model_version': 'frozen-test'}))
        frame.loc[frame.index[-1], 'enter_long'] = 1
        control['account_gate']['equity'] = '100'
        bot.strategy.stoploss = -.99
        bot.strategy.trade_horizon = 60
        bot.strategy.startup_candle_count = 300
        bot.strategy.timeframe = '1m'
        binding['account_gate_scope']['account_policy'] = P.dynamic_policy(
            algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)
        bot.dataprovider.get_analyzed_dataframe = Mock(return_value=(frame, None))
        return bot, binding, control, frame

    def test_zero_last_minute_does_not_erase_actual_horizon_prediction(self):
        bot, binding, control, frame = self.fixture()
        self.assertEqual(frame.close.iloc[-1], frame.close.iloc[-2])
        _, result = plan(bot, binding, control)
        self.assertEqual(result['algorithm'], 'FORECAST_HORIZON_EXPOSURE_V1')
        source = result['signal_inputs'][PAIR]
        self.assertEqual((source['column'], source['horizon_minutes']), ('&-return_60m', 60))
        self.assertEqual(Decimal(source['capital_stop_ratio']), Decimal('.99'))
        self.assertGreater(Decimal(result['stop_price']), 0)
        self.assertGreater(Decimal(result['margin']), 0)
        bot.exchange.create_order.assert_not_called()

    def test_prediction_that_does_not_beat_round_trip_fee_does_not_open(self):
        # Fixture fee falls back to max(maker, taker) = 0.002, so a round trip costs 0.004.
        bot, binding, control, frame = self.fixture()
        frame['&-return_60m'] = .003
        with self.assertRaisesRegex(ValueError, 'dynamic_forecast_net_edge_not_positive'):
            plan(bot, binding, control)
        bot.exchange.create_order.assert_not_called()

    def test_weight_uses_prediction_net_of_round_trip_fee(self):
        bot, binding, control, frame = self.fixture()
        _, result = plan(bot, binding, control)
        source = result['signal_inputs'][PAIR]
        self.assertEqual(Decimal(source['round_trip_fee_rate']), Decimal('.004'))
        self.assertEqual(Decimal(source['net_strength']), Decimal('.01') - Decimal('.004'))
        vol = Decimal(source['volatility'])
        self.assertEqual(Decimal(result['weights'][PAIR]), Decimal(source['net_strength']) / (vol + vol))

    def test_peer_without_net_edge_leaves_the_budget(self):
        bot, binding, control, frame = self.fixture()
        other = 'BBB/USDT:USDT'; binding['pairs'].append(other)
        extra = frame.copy(); extra['&-return_60m'] = .003
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frame if pair == PAIR else extra, None)
        _, result = plan(bot, binding, control)
        self.assertNotIn(other, result['weights'])
        self.assertEqual(result['excluded_signals'][other]['reason'], 'NET_EDGE_NOT_POSITIVE')

    def bound_peer(self, peer_quote):
        """Two pairs under a signed ROOT_CURRENT_V1 read; the selected pair's own quote is 0.0005."""
        from executor.current_commission import digest
        bot, binding, control, frame = self.fixture()
        other = 'BBB/USDT:USDT'; binding['pairs'].append(other)
        stamp = lambda t: t.isoformat().replace('+00:00', 'Z')
        later = stamp(QUOTE_NOW + timedelta(hours=2))
        policy = dict(schema_version=1, mode='ROOT_CURRENT_V1', producer_id='producer', account_scope=['TEST', 'binance', 'SYNTH'],
                      reader_source_commit='a' * 40, model_valid_until={p: later for p in binding['pairs']})
        binding.update(execution_commission_read=policy, producer_id='producer', expires_at=later)
        binding['account_gate_scope'].update(environment='TEST', exchange='binance', account_id='SYNTH', signal_ttl_seconds=60)
        bot.exchange.get_fee.side_effect = AssertionError('signed fee must not fall back')
        def quote(pair, rate, valid_until=later):
            return dict(schema_version=1, policy_sha256=digest(policy), source_sha256='c' * 64, pair=pair,
                        observed_at='2026-11-11T07:00:30Z', decided_at='2026-11-11T07:01:05Z',
                        valid_until=valid_until, fee_rate=rate)
        frame['qf_commission_quote_json'] = json.dumps(quote(PAIR, '0.0005'))
        current = {p: {k: v for k, v in quote(p, '0.0005').items() if k != 'decided_at'} for p in binding['pairs']}
        control['commission_quotes'] = current
        extra = frame.copy(); extra['&-return_60m'] = .003
        extra['qf_commission_quote_json'] = json.dumps(peer_quote(quote, other))
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frame if pair == PAIR else extra, None)
        with patch.object(P, '_quote_clock', return_value=QUOTE_NOW):
            _, result = P.native_plan(bot, binding, control, PAIR, '100', 'long', 'market', fee_rate='.0005')
        return other, result

    def test_each_peer_nets_its_own_fee(self):
        # The peer's own valid 0.0005 quote: 0.003 prediction nets 0.002 and joins the budget.
        other, result = self.bound_peer(lambda quote, other: quote(other, '0.0005'))
        source = result['signal_inputs'][other]
        self.assertEqual(source['fee_source'], 'PAIR_COMMISSION_QUOTE')
        self.assertEqual(Decimal(source['net_strength']), Decimal('.003') - Decimal('.001'))
        self.assertIn(other, result['weights'])

    def test_unverified_peer_fee_never_enlarges_the_selected_position(self):
        # Main counterexamples on 681695f6 (7606911902, 7606978317) gave the peer a fee it does not have.
        # Audit on 44687160: excluding it instead shrinks sum(w) and enlarges the selected pair's share of
        # equity*w/(1+sum(w)). The peer stays in the budget at its gross strength, the largest weight any real
        # fee could give it, so the selected position is never larger than with the peer's verified fee.
        _, verified = self.bound_peer(lambda quote, other: quote(other, '0.0005'))
        cap = Decimal(verified['target_notional'])
        cases = {
            'selected_pairs_quote': lambda quote, other: quote(PAIR, '0.0005'),
            'expired_same_bar': lambda quote, other: quote(other, '0.0005', valid_until='2026-11-11T07:01:06Z'),
            'amount_without_identity': lambda quote, other: {'fee_rate': '0.0005'},
            'superseded_source': lambda quote, other: dict(quote(other, '0.0005'), source_sha256='d' * 64),
        }
        for name, peer_quote in cases.items():
            with self.subTest(name):
                other, result = self.bound_peer(peer_quote)
                source = result['signal_inputs'][other]
                self.assertEqual(source['fee_source'], 'UNVERIFIED_GROSS_FOR_BUDGET')
                self.assertEqual(source['round_trip_fee_rate'], 'UNKNOWN')
                self.assertEqual(Decimal(source['net_strength']), Decimal('.003'))
                self.assertNotIn(other, result['excluded_signals'])
                self.assertIn(PAIR, result['weights'])
                self.assertLess(Decimal(result['target_notional']), cap)
                self.assertEqual(result['net_edge_costs'], 'ROUND_TRIP_FEE_ONLY_FUNDING_SLIPPAGE_ZERO')

    def test_peer_without_its_own_quote_is_not_netted_at_the_selected_pair_fee(self):
        # Mac mini Codex counterexample on 818043c6: with a signed commission read, a
        # peer missing its quote was netted at the selected pair's 0.0005. It now keeps
        # its gross strength for the budget only, never a fee it may not have.
        bot, binding, control, frame = self.fixture()
        binding['execution_commission_read'] = {'policy_sha256': 'b' * 64}
        bot.exchange.get_fee.side_effect = AssertionError('signed fee must not fall back')
        other = 'BBB/USDT:USDT'; binding['pairs'].append(other)
        extra = frame.copy(); extra['&-return_60m'] = .003
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frame if pair == PAIR else extra, None)
        _, result = P.native_plan(bot, binding, control, PAIR, '100', 'long', 'market', fee_rate='.0005')
        source = result['signal_inputs'][other]
        self.assertEqual(source['fee_source'], 'UNVERIFIED_GROSS_FOR_BUDGET')
        self.assertEqual(Decimal(source['net_strength']), Decimal('.003'))
        self.assertIn(PAIR, result['weights'])
        bot.exchange.create_order.assert_not_called()

    def test_scheduled_entry_cannot_bypass_the_net_edge_check(self):
        # The daily diagnostic path skips the per-pair loop; it must be unreachable
        # for a forecast policy, whose entries are judged net of round-trip fee.
        bot, binding, control, frame = self.fixture()
        frame['&-return_60m'] = 0.0
        binding['mode'] = 'LIVE'; binding['daily_execution_role'] = 'OWNER_DAILY_DIAGNOSTIC'
        binding['daily_config_sha256'] = 'c' * 64
        diagnostic = dict(command_id='x', config_sha256='c' * 64, slot='2026-11-11T07:00:00Z')
        with self.assertRaisesRegex(ValueError, 'unbound_registered_daily_entry'):
            P.native_plan(bot, binding, control, PAIR, '100', 'long', 'market',
                          fee_rate='.0005', daily_diagnostic=diagnostic)
        bot.exchange.create_order.assert_not_called()

    def test_missing_prediction_and_zero_holding_variance_refuse(self):
        for change in ('missing_prediction', 'zero_variance'):
            with self.subTest(change=change):
                bot, binding, control, frame = self.fixture()
                if change == 'missing_prediction':
                    frame['&-return_60m'] = float('nan')
                else:
                    frame['close'] = 100.0
                with self.assertRaisesRegex(ValueError, 'dynamic_causal_signal_inputs_missing'):
                    plan(bot, binding, control)
                bot.exchange.create_order.assert_not_called()

    def test_only_same_current_last_row_signals_share_the_budget(self):
        for offset in (-1, 0, 1):
            with self.subTest(offset=offset):
                bot, binding, control, frame = self.fixture()
                other = 'BBB/USDT:USDT';binding['pairs'].append(other)
                extra = frame.copy()
                if offset == -1:
                    extra = extra.iloc[:-1].copy()
                elif offset == 1:
                    future = extra.iloc[[-1]].copy()
                    future['date'] += pd.Timedelta(minutes=1)
                    extra = pd.concat([extra, future], ignore_index=True)
                # Match the real strategy: only its CURRENT last row is signalled.
                extra['enter_long'] = 0
                extra.loc[extra.index[-1], 'enter_long'] = 1
                bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frame if pair == PAIR else extra, None)
                _, result = plan(bot, binding, control)
                if offset == 0:
                    self.assertEqual(result['weights'][PAIR], result['weights'][other])
                else:
                    self.assertNotIn(other, result['weights'])
                    self.assertEqual(result['excluded_signals'][other]['reason'], 'NOT_SAME_CURRENT_SIGNAL_CANDLE')
                bot.exchange.create_order.assert_not_called()

    def test_forecast_algorithm_requires_explicit_policy_and_matching_strategy(self):
        bot, binding, control, frame = self.fixture()
        binding['account_gate_scope']['account_policy'] = P.dynamic_policy()
        with self.assertRaisesRegex(ValueError, 'dynamic_allocation_inputs'):
            plan(bot, binding, control)  # No silent migration: last minute is zero.
        self.assertNotIn('horizon_minutes', binding['account_gate_scope']['account_policy'])
        binding['account_gate_scope']['account_policy'] = P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=15)
        with self.assertRaisesRegex(ValueError, 'dynamic_forecast_policy_strategy_mismatch'):
            plan(bot, binding, control)
        for bad in ({**P.dynamic_policy(), 'algorithm':'UNKNOWN'},
                    {**P.dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60), 'prediction_column':'&-return_15m'}):
            with self.assertRaises(ValueError):P.validate_policy(bad)
        bot.exchange.create_order.assert_not_called()

    def test_holding_window_and_current_horizon_bar_must_be_complete(self):
        for cause in ('short_frame', 'current_horizon_bar_missing'):
            with self.subTest(cause=cause):
                bot, binding, control, frame = self.fixture()
                if cause == 'short_frame':
                    frame = frame.tail(62).copy()
                else:
                    frame = frame.loc[frame.date != frame.date.iloc[-1]-pd.Timedelta(minutes=60)].copy()
                bot.dataprovider.get_analyzed_dataframe.return_value = (frame,None)
                with self.assertRaisesRegex(ValueError, 'dynamic_forecast_sample_window_incomplete'):
                    plan(bot,binding,control)
                bot.exchange.create_order.assert_not_called()

    def test_selected_side_and_current_signal_must_match_prediction(self):
        for change in ('opposite_prediction','no_current_signal','opposite_other_signal'):
            with self.subTest(change=change):
                bot,binding,control,frame = self.fixture()
                if change == 'opposite_prediction':
                    frame['&-return_60m'] = -.01
                    expected = 'dynamic_forecast_side_mismatch'
                elif change == 'no_current_signal':
                    frame['enter_long'] = 0
                    expected = 'dynamic_forecast_current_signal_missing'
                else:
                    other='BBB/USDT:USDT';binding['pairs'].append(other)
                    extra=frame.copy();extra['&-return_60m']=-.01
                    bot.dataprovider.get_analyzed_dataframe.side_effect=lambda pair,t:(frame if pair==PAIR else extra,None)
                    _,result=plan(bot,binding,control)
                    self.assertNotIn(other,result['weights'])
                    self.assertEqual(result['excluded_signals'][other]['reason'],'CURRENT_SIGNAL_DIRECTION_MISMATCH')
                    continue
                with self.assertRaisesRegex(ValueError,expected):plan(bot,binding,control)
                bot.exchange.create_order.assert_not_called()

    def test_stop_matches_real_native_trade_instead_of_adverse_rounding(self):
        for side in ('long','short'):
            with self.subTest(side=side):
                bot,binding,control,frame=self.fixture()
                frame['&-return_60m']=.01 if side=='long' else -.01
                frame['enter_long']=0;frame['enter_short']=0
                frame.loc[frame.index[-1],'enter_'+side]=1
                bot.exchange.dry_run_liquidation_price.side_effect=None
                bot.exchange.dry_run_liquidation_price.return_value=0 if side=='long' else 164.97512437810946
                _,result=P.native_plan(bot,binding,control,PAIR,'82.9',side,'market')
                trade=Trade(pair=PAIR,open_rate=82.9,amount=1.0,stake_amount=82.9,fee_open=.0005,fee_close=.0005,
                    leverage=float(result['leverage']),is_short=side=='short',
                    price_precision=.01,precision_mode_price=TICK_SIZE)
                trade.adjust_stop_loss(82.9,-.99,initial=True)
                self.assertEqual(Decimal(result['stop_price']),Decimal(str(trade.stop_loss)))
                if side=='short':self.assertEqual(trade.stop_loss,164.97)
                # Volatility remains an estimate, never this actual emergency stop.
                self.assertEqual(result['signal_inputs'][PAIR]['risk_distance_kind'],'HOLDING_RETURN_VOLATILITY_ESTIMATE')
                bot.exchange.create_order.assert_not_called()

    def test_same_forecast_opportunity_keeps_quantity_when_leverage_changes(self):
        rows=[]
        for maximum in (1,2,4):
            bot,binding,control,frame=self.fixture()
            frame['&-return_60m']=.05;bot.strategy.stoploss=-.1
            control['account_gate'].update(equity='100',available_balance='100',unreflected_reservations='0')
            bot.wallets.get_available_stake_amount.return_value=100
            bot.exchange.get_max_leverage.return_value=maximum
            order,result=plan(bot,binding,control)
            rows.append((order,result))
            bot.exchange.create_order.assert_not_called()
        self.assertEqual(len({r[0]['amount']for r in rows}),1)
        self.assertEqual(len({r[0]['notional']for r in rows}),1)
        self.assertEqual([Decimal(r[1]['leverage'])for r in rows],[1,2,4])
        for order,result in rows:
            self.assertEqual(Decimal(result['margin']),Decimal(order['notional'])/Decimal(result['leverage']))

    def test_forecast_target_is_not_resized_to_fit_cash_or_exchange_tier(self):
        bot,binding,control,frame=self.fixture()
        control['account_gate'].update(equity='10000',available_balance='10',unreflected_reservations='0')
        with self.assertRaisesRegex(ValueError,'dynamic_target_exposure_not_funded'):
            plan(bot,binding,control)
        bot.exchange.create_order.assert_not_called()
        bot,binding,control,frame=self.fixture()
        bot.exchange.get_max_pair_stake_amount.return_value=1
        with self.assertRaisesRegex(ValueError,'dynamic_native_target_exceeds_tier'):
            plan(bot,binding,control)
        bot.exchange.create_order.assert_not_called()

    def test_strong_short_uses_lower_feasible_leverage_with_real_binance_liquidation(self):
        from freqtrade.exchange.binance import Binance
        from freqtrade.enums import TradingMode,MarginMode
        from types import SimpleNamespace
        bot,binding,control,frame=self.fixture()
        frame['&-return_60m']=-.012
        frame['enter_long']=0;frame.loc[frame.index[-1],'enter_short']=1
        control['account_gate'].update(equity='653',available_balance='653',unreflected_reservations='0')
        bot.wallets.get_available_stake_amount.return_value=653
        bot.exchange.get_max_leverage.return_value=2
        native=SimpleNamespace(margin_mode=MarginMode.ISOLATED,trading_mode=TradingMode.FUTURES,
            get_maintenance_ratio_and_amt=lambda pair,stake:(.004,0))
        bot.exchange.dry_run_liquidation_price.side_effect=lambda **kw:Binance.dry_run_liquidation_price(native,**kw)
        order,result=P.native_plan(bot,binding,control,PAIR,'2042.5','short','market')
        self.assertEqual(result['leverage'],'1')
        self.assertEqual([r['leverage']for r in result['leverage_attempts']],['2','1'])
        self.assertEqual(result['leverage_attempts'][0]['reason'],'dynamic_liquidation_not_outside_stop')
        self.assertEqual(result['leverage_attempts'][-1]['state'],'ACCEPTED')
        self.assertLess(Decimal(result['stop_price']),Decimal(result['liquidation_price']))
        bot.exchange.get_max_leverage.return_value=1
        again,_=P.native_plan(bot,binding,control,PAIR,'2042.5','short','market')
        self.assertEqual(order['amount'],again['amount']);self.assertEqual(order['notional'],again['notional'])
        bot.exchange.create_order.assert_not_called()

    def test_sol_short_boundary_from_live_original_is_rejected_after_entry_fee(self):
        from freqtrade.exchange.binance import Binance
        from freqtrade.enums import TradingMode, MarginMode
        bot, binding, control, frame = self.fixture()
        frame['&-return_60m'] = -.008
        frame['enter_long'] = 0; frame.loc[frame.index[-1], 'enter_short'] = 1
        bot.exchange.get_max_leverage.return_value = 1
        bot.exchange.get_fee.side_effect = lambda **kw: .0005
        bot.exchange.amount_to_precision.side_effect = None
        bot.exchange.amount_to_precision.return_value = '.49'
        native = SimpleNamespace(margin_mode=MarginMode.ISOLATED, trading_mode=TradingMode.FUTURES,
            get_maintenance_ratio_and_amt=lambda pair, stake: (.005, 0))
        bot.exchange.dry_run_liquidation_price.side_effect = lambda **kw: Binance.dry_run_liquidation_price(native, **kw)
        # Frozen 8b2e request: 73.83 x .49, capital stop -.99, 1x, fee .0005.
        with self.assertRaisesRegex(P.LiquidationStopRefusal, 'dynamic_liquidation_not_outside_stop') as rejected:
            P.native_plan(bot, binding, control, PAIR, '73.83', 'short', 'limit')
        request = bot.exchange.dry_run_liquidation_price.call_args.kwargs
        self.assertEqual(Decimal(str(request['wallet_balance'])), Decimal('36.15861165'))
        gross = dict(request, wallet_balance=request['stake_amount'])
        self.assertGreater(Binance.dry_run_liquidation_price(native, **gross), 146.92)
        liquidation = Binance.dry_run_liquidation_price(native, **request)
        self.assertLess(liquidation, 146.92)
        evidence = rejected.exception.observation
        self.assertEqual(evidence['liquidation_price'], str(liquidation))
        self.assertEqual(evidence['entry_price'], '73.83')
        self.assertEqual(evidence['amount'], '0.49')
        self.assertEqual(evidence['leverage'], '1')
        self.assertEqual(evidence['stop_price'], '146.92')
        self.assertEqual(evidence['fee_rate'], '0.0005')
        self.assertEqual(evidence['account_source_sha256'], control['account_gate']['source_sha256'])
        self.assertEqual(evidence['account_observed_at'], control['account_gate']['observed_at'])
        self.assertLessEqual(Decimal(evidence['liquidation_price']), Decimal(evidence['stop_price']))
        bot.exchange.create_order.assert_not_called()

    def test_official_one_x_long_float_cancellation_keeps_exact_zero_and_strict_gate(self):
        from freqtrade.exchange.binance import Binance
        from freqtrade.enums import TradingMode, MarginMode
        bot, binding, control, frame = self.fixture()
        control['account_gate'].update(equity='653', available_balance='653', unreflected_reservations='0')
        bot.wallets.get_available_stake_amount.return_value = 653
        bot.exchange.get_max_leverage.return_value = 1
        # Exact zero collateral cancellation is the zero-fee SDK boundary.
        bot.exchange.get_fee.side_effect = lambda **kw: 0
        bot.exchange.amount_to_precision.side_effect = None
        bot.exchange.amount_to_precision.return_value = '.046'
        bot.exchange.margin_mode = MarginMode.ISOLATED
        bot.exchange.trading_mode = TradingMode.FUTURES
        native = SimpleNamespace(margin_mode=MarginMode.ISOLATED, trading_mode=TradingMode.FUTURES,
            get_maintenance_ratio_and_amt=lambda pair, stake: (.004, 0))
        bot.exchange.get_maintenance_ratio_and_amt = Mock(side_effect=native.get_maintenance_ratio_and_amt)
        bot.exchange.dry_run_liquidation_price.side_effect = lambda **kw: Binance.dry_run_liquidation_price(native, **kw)
        order, result = P.native_plan(bot, binding, control, PAIR, '2400', 'long', 'market')
        adjustment = result['leverage_attempts'][-1]['liquidation_zero_adjustment']
        self.assertLess(Decimal(adjustment['raw_sdk']), 0)
        self.assertEqual(result['liquidation_price'], '0.0')
        self.assertEqual((order['amount'], result['notional'], result['margin']), ('0.046', '110.400', '110.400'))
        self.assertFalse(P.liquidation_outside_stop(price='2400', stop=result['stop_price'],
            liquidation=adjustment['raw_sdk'], side='long'))  # AccountGate still refuses a negative plan.
        self.assertTrue(P.liquidation_outside_stop(price='2400', stop=result['stop_price'],
            liquidation=result['liquidation_price'], side='long'))
        for invalid in (-1., float('nan')):
            bot.exchange.dry_run_liquidation_price.side_effect = None
            bot.exchange.dry_run_liquidation_price.return_value = invalid
            with self.assertRaises(ValueError):
                P.native_plan(bot, binding, control, PAIR, '2400', 'long', 'market')
        bot.exchange.create_order.assert_not_called()

    def test_official_one_x_long_positive_fee_uses_positive_net_liquidation_without_zero_adjustment(self):
        from freqtrade.exchange.binance import Binance
        from freqtrade.enums import TradingMode, MarginMode
        bot, binding, control, frame = self.fixture()
        control['account_gate'].update(equity='653', available_balance='653', unreflected_reservations='0')
        bot.wallets.get_available_stake_amount.return_value = 653
        bot.exchange.get_max_leverage.return_value = 1
        bot.exchange.get_fee.side_effect = lambda **kw: .0005
        bot.exchange.amount_to_precision.side_effect = None
        bot.exchange.amount_to_precision.return_value = '.046'
        native = SimpleNamespace(margin_mode=MarginMode.ISOLATED, trading_mode=TradingMode.FUTURES,
            get_maintenance_ratio_and_amt=lambda pair, stake: (.004, 0))
        bot.exchange.dry_run_liquidation_price.side_effect = lambda **kw: Binance.dry_run_liquidation_price(native, **kw)
        order, result = P.native_plan(bot, binding, control, PAIR, '2400', 'long', 'market')
        self.assertGreater(Decimal(result['liquidation_price']), 0)
        self.assertLess(Decimal(result['liquidation_price']), Decimal(result['stop_price']))
        self.assertNotIn('liquidation_zero_adjustment', result['leverage_attempts'][-1])
        self.assertEqual(Decimal(result['leverage_attempts'][-1]['liquidation_wallet_balance']),
            Decimal(result['margin'])-Decimal(order['notional'])*Decimal(order['fee_rate']))
        bot.exchange.create_order.assert_not_called()

    def test_forecast_keeps_minimum_balance_and_actual_liquidation_rejections(self):
        for failure in ('minimum', 'balance', 'liquidation'):
            with self.subTest(failure=failure):
                bot, binding, control, frame = self.fixture()
                expected = 'dynamic_native_minimum_or_available_balance'
                if failure == 'minimum':
                    bot.exchange.get_min_pair_stake_amount.return_value = 10000
                elif failure == 'balance':
                    control['account_gate']['unreflected_reservations'] = '100'
                    expected = 'dynamic_no_available_balance'
                else:
                    bot.exchange.dry_run_liquidation_price.side_effect = None
                    bot.exchange.dry_run_liquidation_price.return_value = 99
                    expected = 'dynamic_liquidation_not_outside_stop'
                with self.assertRaisesRegex(ValueError, expected):
                    plan(bot, binding, control)
                bot.exchange.create_order.assert_not_called()


if __name__ == "__main__":
    unittest.main()
