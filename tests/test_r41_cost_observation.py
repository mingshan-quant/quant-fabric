"""Synthetic native rows only: no engine, SQLite, network or account access."""
from copy import deepcopy
from decimal import Decimal, Inexact, ROUND_UP, localcontext
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor.cost_observation_v1 import build_cost_observation_v1, MAX_ORDERS, UNKNOWN
from producer.contract_v1 import ContractError, canonical, sha256


class CostObservation(unittest.TestCase):
    def setUp(self):
        self.trade = {"id": 7, "pair": "ETH/USDT:USDT", "is_short": 0,
                      "fee_open": "0.001", "fee_close": "0.002",
                      "fee_open_cost": "17", "fee_close_cost": "18",
                      "funding_fees": "-0.03", "stake_amount": "999", "leverage": "3"}
        self.orders = [self.order("entry", "buy", "1", "100"),
                       self.order("exit", "sell", "1", "110")]
        self.units = {"amount_unit": "BASE", "price_unit": "QUOTE_PER_BASE",
                      "quote_currency": "USDT", "funding_currency": "USDT"}
        self.args = {"round_event_id": "round-" + "a" * 64, "native_snapshot_sha256": "b" * 64,
                     "source_at": "2026-10-25T08:00:00Z", "collected_at": "2026-10-25T08:01:00Z"}

    def order(self, oid, side, filled, average):
        return {"order_id": "dry_run_SYNTHETIC_" + oid, "ft_trade_id": 7,
                "ft_pair": "ETH/USDT:USDT", "ft_order_side": side,
                "filled": filled, "average": average, "price": "999",
                "amount": "25", "cost": "777", "remaining": "24",
                "order_filled_date": "2026-10-25 07:59:00"}

    def quote(self, order, **changes):
        return {"order_id": order["order_id"], "pair": order["ft_pair"],
                "side": order["ft_order_side"], "source_at": "2026-10-25T07:59:00Z",
                "raw_sha256": "c" * 64, "bid": "99", "ask": "100",
                "source": "SYNTHETIC_BOOK_TICKER", "reference": "SAME_ORDER_FILL", **changes}

    def observe(self, **changes):
        return build_cost_observation_v1(**{**self.args, "trade": self.trade,
                                          "orders": self.orders, "units": self.units, **changes})

    def test_long_simulated_fills_and_fee_configuration_remain_separate(self):
        body = self.observe()["body"]
        self.assertEqual(body["direction"], "LONG")
        self.assertEqual(body["entry"]["price_notional_quote"], "100")
        self.assertEqual(body["entry"]["fee_from_config_quote"], "0.1")
        self.assertEqual(body["exit"]["fee_from_config_quote"], "0.22")
        self.assertEqual(body["native_recorded_fees"]["open_cost"], "17")
        self.assertEqual(body["native_recorded_fees"]["unit"], UNKNOWN)
        self.assertEqual(body["orders"][0]["native_recorded_cost"], "777")
        self.assertEqual(body["mode"], "DRYRUN")
        self.assertIn("NOT_LIVE", body["qualification"])

    def test_short_entry_sell_exit_buy_and_adverse_quote_sign(self):
        self.trade["is_short"] = 1
        self.orders = [self.order("entry", "sell", "1", "98"), self.order("exit", "buy", "1", "102")]
        quotes = [self.quote(o, bid="100", ask="100") for o in self.orders]
        body = self.observe(quotes=quotes)["body"]
        self.assertEqual(body["direction"], "SHORT")
        self.assertEqual(body["entry"]["adverse_deviation_quote"], "2")
        self.assertEqual(body["exit"]["adverse_deviation_quote"], "2")
        self.assertEqual(body["funding"]["amount"], "-0.03")

    def test_long_quote_buy_ask_sell_bid_and_favorable_sign(self):
        self.orders[0]["average"] = "102"
        self.orders[1]["average"] = "112"
        quotes = [self.quote(self.orders[0], bid="99", ask="100"),
                  self.quote(self.orders[1], bid="110", ask="111")]
        body = self.observe(quotes=quotes)["body"]
        self.assertEqual(body["entry"]["adverse_deviation_quote"], "2")
        self.assertEqual(body["exit"]["adverse_deviation_quote"], "-2")
        self.assertIn("NOT_LIVE_SLIPPAGE", body["orders"][0]["market_quote"]["qualification"])

    def test_partial_and_multiple_orders_weight_by_filled_not_requested(self):
        self.orders = [self.order("part", "buy", "1", "100"),
                       self.order("second", "buy", "3", "104"),
                       self.order("exit", "sell", "4", "110")]
        self.orders[0].update(status="open", amount="90", remaining="89")
        entry = self.observe()["body"]["entry"]
        self.assertEqual(entry["filled_quantity"], "4")
        self.assertEqual(entry["weighted_average_fill_price"], "103")
        self.assertEqual(entry["price_notional_quote"], "412")
        self.assertEqual(entry["fee_from_config_quote"], "0.412")
        self.assertEqual(len(entry["order_ids"]), 2)

    def test_missing_average_does_not_fall_back_to_price_cost_or_trade_rate(self):
        self.orders[0]["average"] = None
        self.trade.update(open_rate="100", close_rate="110")
        body = self.observe()["body"]
        self.assertEqual(body["entry"]["weighted_average_fill_price"], UNKNOWN)
        self.assertEqual(body["entry"]["fee_from_config_quote"], UNKNOWN)
        self.assertEqual(body["orders"][0]["placement_price"], "999")

    def test_missing_units_prevent_notional_fee_and_quote_cost_estimates(self):
        quotes = [self.quote(o) for o in self.orders]
        body = self.observe(units=None, quotes=quotes)["body"]
        self.assertEqual(body["entry"]["weighted_average_fill_price"], "100")
        for field in ("price_notional_quote", "fee_from_config_quote", "adverse_deviation_quote"):
            self.assertEqual(body["entry"][field], UNKNOWN)

    def test_nonfinite_null_bool_negative_fee_are_unknown_not_zero(self):
        for value in (None, "NaN", "Infinity", "-Infinity", float("nan"), float("inf"), True, "-0.01", "1e999999"):
            with self.subTest(value=value):
                self.trade["fee_open"] = value
                self.trade["fee_open_cost"] = value
                body = self.observe()["body"]
                self.assertEqual(body["fee_configuration"]["open_rate"], UNKNOWN)
                self.assertEqual(body["native_recorded_fees"]["open_cost"], UNKNOWN)
                self.assertEqual(body["entry"]["fee_from_config_quote"], UNKNOWN)

    def test_missing_or_invalid_filled_quantity_does_not_drop_order(self):
        for value in (None, "NaN", "-1", True):
            self.orders[0]["filled"] = value
            body = self.observe()["body"]
            self.assertEqual(body["entry"]["filled_quantity"], UNKNOWN)
            self.assertEqual(body["entry"]["weighted_average_fill_price"], UNKNOWN)
            self.assertEqual(body["entry"]["order_ids"], [self.orders[0]["order_id"]])

    def test_funding_sign_as_recorded_and_missing_is_not_zero(self):
        for value, expected in (("-0.03", "-0.03"), ("0.04", "0.04"), ("0", "0"), (None, UNKNOWN), ("NaN", UNKNOWN)):
            for short in (0, 1):
                self.trade.update(funding_fees=value, is_short=short)
                self.assertEqual(self.observe()["body"]["funding"]["amount"], expected)

    def test_missing_same_order_quote_never_uses_open_close_difference(self):
        body = self.observe()["body"]
        self.assertEqual(body["entry"]["adverse_deviation_quote"], UNKNOWN)
        self.assertEqual(body["exit"]["adverse_deviation_quote"], UNKNOWN)
        self.assertTrue(all(row["market_quote"]["state"] == UNKNOWN for row in body["orders"]))

    def test_stale_wrong_side_pair_hash_or_extra_quote_fields_are_unknown(self):
        for changes in ({"source_at": "2026-10-25T07:58:59Z"}, {"side": "sell"},
                        {"pair": "BTC/USDT:USDT"}, {"raw_sha256": "not-a-hash"},
                        {"reference": "LATEST_MARK"}, {"ask": "NaN"}, {"bid": "101"},
                        {"token": "SYNTHETIC_DO_NOT_COPY"}):
            with self.subTest(changes=changes):
                body = self.observe(quotes=[self.quote(self.orders[0], **changes)])["body"]
                self.assertEqual(body["entry"]["adverse_deviation_quote"], UNKNOWN)
                self.assertNotIn("SYNTHETIC_DO_NOT_COPY", canonical(body).decode())

    def test_missing_fill_time_cannot_be_replaced_by_order_creation_time(self):
        self.orders[0].pop("order_filled_date")
        self.orders[0]["order_date"] = "2026-10-25 07:59:00"
        body = self.observe(quotes=[self.quote(self.orders[0])])["body"]
        self.assertEqual(body["orders"][0]["filled_at"], UNKNOWN)
        self.assertEqual(body["entry"]["adverse_deviation_quote"], UNKNOWN)

    def test_future_quote_and_date_only_fill_time_are_not_contemporaneous(self):
        self.orders[0]["order_filled_date"] = "2026-10-25 09:00:00"
        body = self.observe(quotes=[self.quote(self.orders[0], source_at="2026-10-25T09:00:00Z")])["body"]
        self.assertEqual(body["entry"]["adverse_deviation_quote"], UNKNOWN)
        self.orders[0]["order_filled_date"] = "2026-10-25"
        self.assertEqual(self.observe()["body"]["orders"][0]["filled_at"], UNKNOWN)

    def test_wrong_currency_does_not_infer_price_notional(self):
        body = self.observe(units={**self.units, "quote_currency": "BTC"})["body"]
        self.assertEqual(body["units"]["quote_currency"], UNKNOWN)
        self.assertEqual(body["entry"]["price_notional_quote"], UNKNOWN)

    def test_live_order_identity_and_source_after_collection_rejected(self):
        self.orders[0]["order_id"] = "123456789"
        with self.assertRaisesRegex(ContractError, "order_binding"): self.observe()
        with self.assertRaisesRegex(ContractError, "source_after_collection"):
            self.observe(collected_at="2026-10-25T07:59:59Z")

    def test_missing_direction_does_not_guess_entry_or_exit(self):
        self.trade.pop("is_short")
        body = self.observe()["body"]
        self.assertEqual(body["direction"], UNKNOWN)
        self.assertEqual(body["entry"]["filled_quantity"], UNKNOWN)
        self.assertTrue(all(row["leg"] == UNKNOWN for row in body["orders"]))

    def test_zero_filled_orders_do_not_pollute_weighted_average(self):
        self.orders.append(self.order("unfilled", "buy", "0", None))
        body = self.observe()["body"]
        self.assertEqual(body["entry"]["filled_quantity"], "1")
        self.assertEqual(body["entry"]["weighted_average_fill_price"], "100")
        self.assertEqual(len(body["entry"]["order_ids"]), 2)

    def test_collection_time_not_in_stable_body_hash(self):
        a = self.observe(); b = self.observe(collected_at="2026-10-25T09:00:00Z")
        self.assertEqual(a["body"], b["body"])
        self.assertEqual(a["body_sha256"], b["body_sha256"])
        self.assertNotEqual(a["collected_at"], b["collected_at"])
        self.assertEqual(a["body_sha256"], sha256(canonical(a["body"])))

    def test_raw_snapshot_round_source_time_and_order_ids_are_bound(self):
        a = self.observe()
        for changes in ({"native_snapshot_sha256": "d" * 64}, {"round_event_id": "round-" + "e" * 64},
                        {"source_at": "2026-10-25T08:00:01Z"}):
            self.assertNotEqual(a["body_sha256"], self.observe(**changes)["body_sha256"])
        self.orders[0]["order_id"] += "_changed"
        self.assertNotEqual(a["body_sha256"], self.observe()["body_sha256"])

    def test_inputs_unchanged_order_and_quote_iteration_order_stable(self):
        quotes = [self.quote(o) for o in self.orders]
        before = deepcopy((self.trade, self.orders, quotes, self.units))
        a = self.observe(quotes=quotes)
        b = self.observe(orders=list(reversed(self.orders)), quotes=list(reversed(quotes)))
        self.assertEqual(a, b)
        self.assertEqual(before, (self.trade, self.orders, quotes, self.units))
        self.assertLess(len(canonical(a["body"])), 5000)

    def test_global_decimal_context_cannot_change_stable_observation(self):
        self.orders.append(self.order("third", "buy", "2", "101"))
        a = self.observe()
        with localcontext() as context:
            context.prec = 4; context.rounding = ROUND_UP; context.traps[Inexact] = True
            b = self.observe()
        self.assertEqual(a, b)

    def test_duplicate_or_foreign_order_identity_rejected_not_double_counted(self):
        for changes in ({"ft_trade_id": 8}, {"ft_trade_id": True}, {"ft_pair": "BTC/USDT:USDT"}):
            bad = deepcopy(self.orders); bad[0].update(changes)
            with self.assertRaises(ContractError): self.observe(orders=bad)
        with self.assertRaises(ContractError): self.observe(orders=self.orders + [self.orders[0]])

    def test_duplicate_or_unbound_quote_rejected(self):
        quote = self.quote(self.orders[0])
        with self.assertRaises(ContractError): self.observe(quotes=[quote, quote])
        with self.assertRaises(ContractError): self.observe(quotes=[{**quote, "order_id": "foreign"}])

    def test_native_pair_bearing_order_ids_and_quotes_are_supported(self):
        for i, order in enumerate(self.orders):
            order["order_id"] = "dry_run_" + order["ft_order_side"] + "_ETH/USDT:USDT_" + str(i)
        body = self.observe(quotes=[self.quote(o) for o in self.orders])["body"]
        self.assertEqual(len(body["orders"]), 2)
        self.assertTrue(all("ETH/USDT:USDT" in o["order_id"] for o in body["orders"]))

    def test_order_id_bounds_do_not_relax_source_identity(self):
        for bad in ("dry_run_" + "x" * 249, "dry_run_a\n", "dry_run_秘密", "real_order_a"):
            orders = deepcopy(self.orders); orders[0]["order_id"] = bad
            with self.assertRaises(ContractError): self.observe(orders=orders)
        with self.assertRaises(ContractError): self.observe(round_event_id="round-ETH/USDT")

    def test_order_type_is_native_metadata_not_inferred_from_fill(self):
        self.orders[0]["order_type"] = "limit"
        self.orders[1]["order_type"] = "market"
        rows = self.observe()["body"]["orders"]
        self.assertEqual({r["order_type"] for r in rows}, {"limit", "market"})
        del self.orders[0]["order_type"]
        self.orders[1]["order_type"] = "unknown_algorithm"
        self.assertTrue(all(r["order_type"] == UNKNOWN for r in self.observe()["body"]["orders"]))

    def test_bounds_reject_instead_of_truncating(self):
        many = [self.order(str(i), "buy", "1", "100") for i in range(MAX_ORDERS + 1)]
        with self.assertRaisesRegex(ContractError, "capacity_no_truncation"): self.observe(orders=many)
        with self.assertRaisesRegex(ContractError, "byte_limit_no_truncation"): self.observe(orders=many[:-1])


if __name__ == "__main__":
    unittest.main()
