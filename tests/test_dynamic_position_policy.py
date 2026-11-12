"""Pure allocation and planner counterexamples; no SDK, account or order access."""
from copy import deepcopy
from decimal import Decimal, ROUND_FLOOR
import importlib.util
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dynamic_position_policy", ROOT / "executor/position_policy.py")
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)
PAIR = "AAA/USDT:USDT"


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


class NativePlanContract(unittest.TestCase):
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
            do_predict=1, **{'&-return_60m': .003, 'qf_frozen_model_version': 'frozen-test'}))
        frame.loc[frame.index[-1], 'enter_long'] = 1
        bot.strategy.stoploss = -.99
        bot.strategy.trade_horizon = 60
        bot.strategy.startup_candle_count = 300
        bot.strategy.timeframe = '1m'
        bot.dataprovider.get_analyzed_dataframe = Mock(return_value=(frame, None))
        return bot, binding, control, frame

    def test_zero_last_minute_does_not_erase_actual_horizon_prediction(self):
        bot, binding, control, frame = self.fixture()
        self.assertEqual(frame.close.iloc[-1], frame.close.iloc[-2])
        _, result = plan(bot, binding, control)
        self.assertEqual(result['algorithm'], 'FORECAST_HORIZON_VOL_STOP_V1')
        source = result['signal_inputs'][PAIR]
        self.assertEqual((source['column'], source['horizon_minutes']), ('&-return_60m', 60))
        self.assertEqual(Decimal(source['initial_stop_distance']), Decimal('.99'))
        self.assertEqual(Decimal(result['stop_price']), Decimal(100) *
            (1 - Decimal('.99') / Decimal(result['leverage'])))
        self.assertGreater(Decimal(result['margin']), 0)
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

    def test_other_pair_future_candle_is_not_used_in_this_plan(self):
        bot, binding, control, frame = self.fixture()
        other = 'BBB/USDT:USDT'
        binding['pairs'].append(other)
        extra = frame.copy()
        future = extra.iloc[[-1]].copy()
        future['date'] += pd.Timedelta(minutes=1)
        future['&-return_60m'] = 100.0
        future['enter_long'] = 1
        extra = pd.concat([extra, future], ignore_index=True)
        bot.dataprovider.get_analyzed_dataframe.side_effect = lambda pair, timeframe: (frame if pair == PAIR else extra, None)
        _, result = plan(bot, binding, control)
        self.assertEqual(result['signal_inputs'][other]['last_candle_at'], frame.date.iloc[-1].isoformat())
        self.assertEqual(result['signal_inputs'][other]['prediction'], '0.003')
        self.assertEqual(result['weights'][other], result['weights'][PAIR])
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
