"""Synthetic clock/source counterexamples; never connects/trades/reads secrets."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import unittest

P = Path(__file__).resolve().parents[1]/"producer/cost_quote_window_v2.py"
spec = importlib.util.spec_from_file_location("private_cost_quote_window_v2", P)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


class CostQuoteWindowV2(unittest.TestCase):
    def setUp(self):
        self.window = q.freeze_window(window_id="SYNTHETIC_ONLY_V2", run_id="dry-synthetic",
            package_sha256="a"*64, strategy_class="SyntheticStrategy", pair="ETH/USDT:USDT",
            frozen_at="2026-10-25T11:59:59Z",
            starts_at="2026-10-25T12:00:00Z", ends_at="2026-10-25T12:10:00Z")
        ms = int(datetime(2026, 10, 25, 12, 0, 1, tzinfo=timezone.utc).timestamp())*1000
        self.raw = json.dumps({"symbol":"ETHUSDT", "time":ms,
            "bidPrice":"100", "askPrice":"101", "bidQty":"2", "askQty":"3"}).encode()
        self.sample = q.capture_existing_response(raw=self.raw, window=self.window,
            request_started_at="2026-10-25T12:00:01Z", received_at="2026-10-25T12:00:01.1Z")
        self.trade = {"id":1, "pair":"ETH/USDT:USDT", "strategy":"SyntheticStrategy", "is_open":True}
        self.order = {"order_id":"dry_run_synthetic", "ft_trade_id":1,
            "ft_pair":"ETH/USDT:USDT", "ft_order_side":"buy", "order_type":"limit",
            "filled":0.1, "average":101.1, "order_filled_date":"2026-10-25 12:00:02",
            "status":"closed", "ft_is_open":False,"amount":0.1,"remaining":0,
            "order_date":"2026-10-25 12:00:00.5"}
        self.units = {"amount_unit":"BASE", "price_unit":"QUOTE_PER_BASE", "quote_currency":"USDT"}

    def capture(self, raw=None, **kw):
        args=dict(raw=self.raw if raw is None else raw, window=self.window,
            request_started_at="2026-10-25T12:00:01Z", received_at="2026-10-25T12:00:01.1Z")
        args.update(kw)
        return q.capture_existing_response(**args)

    def bind(self, **kw):
        args=dict(raw=self.raw, window=self.window, sample=self.sample, order=self.order,
            trade=self.trade, native_snapshot_sha256="b"*64,
            snapshot_at="2026-10-25T12:00:03Z", units=self.units)
        args.update(kw)
        if "selection" not in args:
            args["selection"]=q.freeze_asof_selection(window=args["window"],
                samples=[{"sample":args["sample"],"raw":args["raw"]}],
                order=args["order"],trade=args["trade"],units=args["units"])
        return q.bind_fill(**args)

    def reject(self, reason, call):
        with self.assertRaisesRegex(q.QuoteError, "^"+reason+"$"):
            call()

    def test_registered_sampling_requires_source_and_strict_utc_bounds(self):
        scope = dict(purpose="OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC", authorization_source="TEST",
                     entry_sizing="VENUE_MINIMUM", start="2026-12-01T00:00:00Z", end="2026-12-01T00:01:00.5Z")
        read = lambda **changes: q.cost_probe_window({"execution_cost_sampling": {**scope, **changes}}, "TEST")
        start, end = read()
        self.assertEqual((end - start).total_seconds(), 60.5)
        for changes, reason in (({"authorization_source": "OTHER"}, "live_probe_trial_scope"),
                                ({"start": "2026-12-01T00:00:00+00:00"}, "utc_z_required"),
                                ({"end": "2026-12-01T00:01:00.0000001Z"}, "utc_z_required"),
                                ({"end": "2026-11-31T00:00:00Z"}, "invalid_utc"),
                                ({"end": scope["start"]}, "live_probe_trial_window")):
            with self.subTest(changes=changes), self.assertRaisesRegex(q.QuoteError, "^" + reason + "$"):
                read(**changes)

    def test_01_real_shape_synthetic_fill_deviation(self):
        got=self.bind()
        self.assertEqual(got["reference_price"], "101")
        self.assertEqual(got["price_notional_quote"], "10.11")
        self.assertEqual(got["signed_adverse_deviation_quote"], "0.01")
        self.assertEqual(got["age_microseconds"], 1000000)
        self.assertEqual(got["sources"]["live_execution"], "NOT_OBSERVED")
        self.assertEqual(got["qualification"], "DRYRUN_ASOF_BENCHMARK_NOT_LIVE_SLIPPAGE")

    def test_02_same_economics_snapshot_witness_not_new_identity(self):
        a=self.bind();b=self.bind(native_snapshot_sha256="c"*64,snapshot_at="2026-10-25T12:00:04Z")
        self.assertEqual(a["reference_id"],b["reference_id"])
        self.assertNotEqual(a["evidence"],b["evidence"])

    def test_03_current_quote_cannot_backfill_old_fill(self):
        o={**self.order,"order_filled_date":"2026-10-24 12:00:02"}
        self.reject("cost_quote_fill_outside_window_no_backfill",lambda:self.bind(order=o))

    def test_04_received_after_fill_even_if_exchange_before_reject(self):
        s=self.capture(received_at="2026-10-25T12:00:02.1Z")
        self.reject("cost_quote_no_causal_asof_reference",lambda:self.bind(sample=s))

    def test_05_pre_fill_age_limit_exact(self):
        self.bind(order={**self.order,"order_filled_date":"2026-10-25T12:00:06Z"},snapshot_at="2026-10-25T12:00:07Z")
        self.reject("cost_quote_no_causal_asof_reference",lambda:self.bind(order={**self.order,
            "order_filled_date":"2026-10-25T12:00:06.000001Z"},snapshot_at="2026-10-25T12:00:07Z"))

    def test_06_fill_after_verified_snapshot_reject(self):
        self.reject("cost_quote_fill_after_snapshot",lambda:self.bind(snapshot_at="2026-10-25T12:00:01.9Z"))

    def test_07_unbound_pair_reject(self):
        self.reject("cost_quote_native_binding",lambda:self.bind(order={**self.order,"ft_pair":"BTC/USDT:USDT"}))

    def test_08_wrong_trade_or_non_native_order_reject(self):
        for o in ({**self.order,"ft_trade_id":2},{**self.order,"order_id":"live_123"}):
            self.reject("cost_quote_native_binding",lambda:self.bind(order=o))

    def test_09_quote_raw_tamper_reject(self):
        self.reject("cost_quote_sample_hash_or_raw",lambda:self.bind(raw=self.raw.replace(b'"100"',b'"99"')))

    def test_10_quote_record_tamper_reject(self):
        bad=copy.deepcopy(self.sample);bad["body"]["bid"]="1"
        self.reject("cost_quote_sample_hash_or_raw",lambda:self.bind(sample=bad))

    def test_11_policy_tamper_or_unknown_field_reject(self):
        for key,val in (("max_pre_fill_age_ms",6000),("clock","SAME_ORDER_FILL"),("extra",True)):
            w=copy.deepcopy(self.window);w["body"][key]=val
            with self.assertRaises(q.QuoteError):self.capture(window=w)

    def test_12_duplicate_json_keys_reject(self):
        self.reject("cost_quote_duplicate_json_key",lambda:self.capture(raw=b'{"symbol":"ETHUSDT","symbol":"BTCUSDT"}'))

    def test_13_nan_float_and_invalid_utf8_reject(self):
        for raw in (b'{"a":NaN}',b'{"a":1.1}',b'\xff'):
            with self.assertRaises(q.QuoteError):self.capture(raw=raw)

    def test_14_raw_capacity_no_truncation(self):
        self.reject("cost_quote_raw_bound",lambda:self.capture(raw=b" "*50001))

    def test_15_fixed_market_identity_not_free_url(self):
        self.reject("cost_quote_market_identity",lambda:self.capture(raw=self.raw.replace(b'ETHUSDT',b'BTCUSDT')))
        self.assertEqual(self.sample["body"]["url"],"https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol=ETHUSDT")

    def test_16_crossed_or_nonpositive_book_reject(self):
        for raw in (self.raw.replace(b'"100"',b'"102"'),self.raw.replace(b'"100"',b'"0"')):
            with self.assertRaises(q.QuoteError):self.capture(raw=raw)

    def test_17_http_elapsed_and_reverse_clock_reject(self):
        self.reject("cost_quote_http_elapsed",lambda:self.capture(received_at="2026-10-25T12:00:03.000001Z"))
        with self.assertRaises(q.QuoteError):self.capture(received_at="2026-10-25T12:00:00.9Z")

    def test_18_exchange_future_or_stale_reject(self):
        self.reject("cost_quote_exchange_age",lambda:self.capture(received_at="2026-10-25T12:00:00Z",
            request_started_at="2026-10-25T12:00:00Z"))
        self.reject("cost_quote_exchange_age",lambda:self.capture(received_at="2026-10-25T12:00:06.001Z",
            request_started_at="2026-10-25T12:00:06Z"))

    def test_19_window_ends_exclusive(self):
        with self.assertRaises(q.QuoteError):self.capture(received_at="2026-10-25T12:10:00Z",
            request_started_at="2026-10-25T12:10:00Z")

    def test_20_unknown_units_not_inferred(self):
        r=self.bind(units=None)
        self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")
        self.assertEqual(r["units"]["price_unit"],"UNKNOWN")
        self.assertEqual(r["signed_adverse_deviation_bps"],"UNKNOWN")

    def test_21_price_improvement_negative_not_clamped(self):
        r=self.bind(order={**self.order,"average":100.9})
        self.assertEqual(r["signed_adverse_deviation_quote"],"-0.01")

    def test_22_sell_uses_bid_signed_correctly(self):
        r=self.bind(order={**self.order,"ft_order_side":"sell","average":99.9})
        self.assertEqual(r["reference_price"],"100")
        self.assertEqual(r["signed_adverse_deviation_quote"],"0.01")

    def test_23_zero_filled_unknown_average_and_boolean_reject(self):
        for fields in ({"filled":0},{"average":None},{"filled":True},{"average":float("nan")}):
            with self.assertRaises(q.QuoteError):self.bind(order={**self.order,**fields})

    def test_24_window_safe_types_and_finite_duration(self):
        for kw in ({"max_pre_fill_age_ms":True},{"max_http_elapsed_ms":2001},
            {"ends_at":"2026-10-25T14:00:00Z"},{"starts_at":"2026-10-25T12:00:00"}):
            args=dict(window_id="SYNTHETIC",run_id="dry-synthetic",package_sha256="a"*64,
                strategy_class="SyntheticStrategy",frozen_at="2026-10-25T11:59:59Z",
                pair="ETH/USDT:USDT",starts_at="2026-10-25T12:00:00Z",ends_at="2026-10-25T12:10:00Z")
            args.update(kw)
            with self.assertRaises(q.QuoteError):q.freeze_window(**args)

    def test_25_no_v1_relabel_or_live_cost_claim(self):
        r=self.bind()
        self.assertNotIn("fee_configuration",r)
        self.assertNotIn("SAME_ORDER_FILL",json.dumps(r))
        self.assertEqual(r["kind"],"NATIVE_DRYRUN_ASOF_REFERENCE_V2")

    def test_26_canonical_output_has_no_floats_and_is_small(self):
        r=self.bind()
        def check(x):
            self.assertNotIsInstance(x,float)
            if isinstance(x,dict):
                for k,v in x.items():self.assertTrue(k.isascii());check(v)
            elif isinstance(x,list):
                for v in x:check(v)
        check(r)
        self.assertLess(len(q.canonical(r)),4096)

    def test_27_no_mutation_inputs(self):
        values=copy.deepcopy((self.window,self.sample,self.trade,self.order))
        self.bind()
        self.assertEqual(values,(self.window,self.sample,self.trade,self.order))

    def test_28_wrong_strategy_rejects_cross_run_row(self):
        self.reject("cost_quote_native_binding",lambda:self.bind(trade={**self.trade,"strategy":"OtherStrategy"}))

    def test_29_freeze_after_window_start_rejects(self):
        with self.assertRaises(q.QuoteError):
            q.freeze_window(window_id="SYNTHETIC",run_id="dry-synthetic",package_sha256="a"*64,
                strategy_class="SyntheticStrategy",pair="ETH/USDT:USDT",
                frozen_at="2026-10-25T12:00:01Z",starts_at="2026-10-25T12:00:00Z",ends_at="2026-10-25T12:10:00Z")

    def test_30_R1_conflicting_price_unit_currency_or_missing_is_not_bps(self):
        for fields in ({"price_unit":"QUOTE_PER_CONTRACT"},{"quote_currency":"BTC"},
                       {"price_unit":"UNKNOWN"},{"quote_currency":"UNKNOWN"}):
            r=self.bind(units={**self.units,**fields})
            self.assertEqual(r["signed_adverse_deviation_bps"],"UNKNOWN")
            self.assertEqual(r["diagnostic"]["signed_benchmark_deviation_bps"],"UNKNOWN")
            self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")
            self.assertFalse(r["readiness"]["closed_sample"])

    def test_31_R1_verified_price_with_unknown_amount_is_price_only(self):
        for amount in (None,"UNKNOWN","CONTRACT"):
            u={"price_unit":"QUOTE_PER_BASE","quote_currency":"USDT"}
            if amount is not None:u["amount_unit"]=amount
            r=self.bind(units=u)
            self.assertNotEqual(r["signed_adverse_deviation_bps"],"UNKNOWN")
            self.assertEqual(r["price_notional_quote"],"UNKNOWN")
            self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")
            self.assertEqual(r["readiness"]["level"],"PRICE_ONLY")

    def test_32_R2_same_raw_order_with_new_http_witness_is_not_new_reference(self):
        later=self.capture(request_started_at="2026-10-25T12:00:01.3Z",received_at="2026-10-25T12:00:01.4Z")
        a,b=self.bind(),self.bind(sample=later)
        self.assertEqual(a["reference_id"],b["reference_id"])
        self.assertEqual(a["cost_sample_key"],b["cost_sample_key"])
        self.assertNotEqual(a["evidence"]["sample_sha256"],b["evidence"]["sample_sha256"])
        self.assertNotEqual(a["evidence"]["received_at"],b["evidence"]["received_at"])
        result=q.classify_reference(a,b)
        self.assertEqual(result["state"],"SAME_ECONOMIC_SAMPLE")
        self.assertEqual(result["new_closed_sample_count"],0)
        self.assertNotEqual(result["first_witness_sha256"],result["incoming_witness_sha256"])

    def test_33_R3_open_partial_preserves_state_but_not_profile_cost(self):
        o={**self.order,"status":"open","ft_is_open":1,"amount":1,"remaining":.9,"filled":.1}
        r=self.bind(order=o)
        self.assertEqual(r["native_order"]["status"],"open")
        self.assertEqual(r["native_order"]["remaining"],"0.9")
        self.assertEqual(r["native_order"]["filled"],"0.1")
        self.assertEqual(r["native_order"]["amount"],"1")
        self.assertTrue(r["native_order"]["ft_is_open"])
        self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")
        self.assertEqual(r["signed_adverse_deviation_bps"],"UNKNOWN")
        self.assertFalse(r["readiness"]["closed_sample"])
        self.assertEqual(r["readiness"]["level"],"DIAGNOSTIC_ONLY")
        self.assertNotEqual(r["diagnostic"]["signed_benchmark_deviation_bps"],"UNKNOWN")
        self.assertFalse(r["diagnostic"]["usable_for_profile"])
        self.assertEqual(q.classify_reference(None,r)["new_closed_sample_count"],0)

    def test_34_closed_order_trade_still_open_is_legitimate_aggregate_benchmark(self):
        r=self.bind(trade={**self.trade,"is_open":True})
        self.assertTrue(r["readiness"]["closed_sample"])
        self.assertTrue(r["evidence"]["trade_is_open"])
        self.assertEqual(r["native_fill_event_count"],"UNKNOWN")
        self.assertIn("AGGREGATE",r["fill_basis"])
        self.assertEqual(q.classify_reference(None,r)["new_closed_sample_count"],1)

    def test_35_trade_later_closes_witness_does_not_change_order_economics(self):
        a,b=self.bind(),self.bind(trade={**self.trade,"is_open":False})
        self.assertEqual(a["reference_id"],b["reference_id"])
        self.assertNotEqual(a["evidence"]["trade_is_open"],b["evidence"]["trade_is_open"])
        self.assertEqual(q.classify_reference(a,b)["new_closed_sample_count"],0)

    def test_36_missing_or_conflicting_terminal_fields_do_not_qualify(self):
        for fields in ({"status":None},{"status":"closed","remaining":.01},
                       {"status":"closed","amount":1},{"status":"closed","ft_is_open":True},
                       {"status":"canceled"},{"remaining":None}):
            r=self.bind(order={**self.order,**fields})
            self.assertFalse(r["readiness"]["closed_sample"])
            self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")

    def test_37_window_preexisting_order_cannot_hide_pre_window_partial_fills(self):
        for created in (None,"2026-10-24T12:00:00Z"):
            r=self.bind(order={**self.order,"order_date":created})
            self.assertFalse(r["readiness"]["closed_sample"])
            self.assertEqual(r["signed_adverse_deviation_quote"],"UNKNOWN")
            self.assertIn("NO_PARTIAL_CAUSALITY",r["readiness"]["reason"])

    def test_38_selection_is_deterministic_and_retains_witness_inventory(self):
        later=self.capture(request_started_at="2026-10-25T12:00:01.3Z",received_at="2026-10-25T12:00:01.4Z")
        rows=[{"sample":self.sample,"raw":self.raw},{"sample":later,"raw":self.raw}]
        a=q.freeze_asof_selection(window=self.window,samples=rows,order=self.order,trade=self.trade,units=self.units)
        b=q.freeze_asof_selection(window=self.window,samples=list(reversed(rows)),order=self.order,trade=self.trade,units=self.units)
        self.assertEqual(a,b)
        self.assertEqual(len(a["evidence"]["candidate_sample_sha256s"]),2)
        self.assertEqual(a["body"]["selected_quote"]["raw_sha256"],q.raw_hash(self.raw))

    def test_39_frozen_choice_can_add_witness_but_not_reselect_price(self):
        frozen=q.freeze_asof_selection(window=self.window,
            samples=[{"sample":self.sample,"raw":self.raw}],order=self.order,trade=self.trade,units=self.units)
        later=self.capture(request_started_at="2026-10-25T12:00:01.3Z",received_at="2026-10-25T12:00:01.4Z")
        a,b=self.bind(selection=frozen),self.bind(selection=frozen,sample=later)
        self.assertEqual(a["reference_id"],b["reference_id"])
        raw=self.raw.replace(b'"100"',b'"99"')
        changed=self.capture(raw=raw)
        self.reject("cost_quote_frozen_selection_conflict",lambda:self.bind(selection=frozen,sample=changed,raw=raw))

    def test_40_changed_selection_same_cost_key_keeps_both_as_conflict(self):
        a=self.bind()
        raw=self.raw.replace(b'"101"',b'"102"');sample=self.capture(raw=raw)
        b=self.bind(sample=sample,raw=raw)
        self.assertEqual(a["cost_sample_key"],b["cost_sample_key"])
        self.assertNotEqual(a["reference_id"],b["reference_id"])
        result=q.classify_reference(a,b)
        self.assertEqual(result["state"],"CONFLICT_REQUIRES_REVIEW_KEEP_BOTH")
        self.assertEqual(result["new_closed_sample_count"],0)
        self.assertEqual((result["first_reference_id"],result["incoming_reference_id"]),(a["reference_id"],b["reference_id"]))

    def test_41_latest_pre_fill_exchange_sample_is_selected_not_collection_order(self):
        value=json.loads(self.raw);value["time"]+=500
        raw=json.dumps(value).encode()
        newer=self.capture(raw=raw,request_started_at="2026-10-25T12:00:01.5Z",received_at="2026-10-25T12:00:01.6Z")
        rows=[{"sample":newer,"raw":raw},{"sample":self.sample,"raw":self.raw}]
        selected=q.freeze_asof_selection(window=self.window,samples=rows,order=self.order,trade=self.trade,units=self.units)
        self.assertEqual(selected["body"]["selected_quote"]["raw_sha256"],q.raw_hash(raw))
        self.assertEqual(len(selected["evidence"]["candidate_sample_sha256s"]),2)

    def test_42_selection_capacity_duplicate_and_corrupt_inventory_reject(self):
        row={"sample":self.sample,"raw":self.raw}
        for rows,reason in (([],"cost_quote_selection_capacity_no_truncation"),([row]*257,"cost_quote_selection_capacity_no_truncation"),([row,row],"cost_quote_duplicate_witness")):
            self.reject(reason,lambda:q.freeze_asof_selection(window=self.window,samples=rows,order=self.order,trade=self.trade,units=self.units))
        selection=q.freeze_asof_selection(window=self.window,samples=[row],order=self.order,trade=self.trade,units=self.units)
        selection["evidence"]["inventory_sha256"]="0"*64
        self.reject("cost_quote_selection_inventory",lambda:self.bind(selection=selection))

    def test_43_economic_revision_is_not_silently_promoted_as_new_sample(self):
        a=self.bind(order={**self.order,"status":"open","ft_is_open":1})
        b=self.bind()
        self.assertEqual(a["cost_sample_key"],b["cost_sample_key"])
        self.assertNotEqual(a["economic_sha256"],b["economic_sha256"])
        self.assertEqual(q.classify_reference(a,b)["state"],"CONFLICT_REQUIRES_REVIEW_KEEP_BOTH")
        self.assertEqual(q.classify_reference(a,b)["new_closed_sample_count"],0)

    def test_44_reference_tamper_or_wrong_order_key_cannot_be_deduped(self):
        a=self.bind();b=copy.deepcopy(a);b["signed_adverse_deviation_bps"]="999"
        self.reject("cost_quote_reference_identity",lambda:q.classify_reference(a,b))
        b=self.bind(order={**self.order,"order_id":"dry_run_other"})
        self.reject("cost_quote_different_cost_sample_key",lambda:q.classify_reference(a,b))

    def test_45_exchange_before_request_is_valid_rest_book_event(self):
        sample=self.capture(request_started_at="2026-10-25T12:00:01.3Z",received_at="2026-10-25T12:00:01.4Z")
        r=self.bind(sample=sample)
        self.assertLess(q.stamp(r["exchange_at"]),q.stamp(r["evidence"]["request_started_at"]))
        self.assertTrue(r["readiness"]["closed_sample"])

    def test_46_peer_unknown_missing_openflag_is_not_closed_sample(self):
        for flag in (None,"UNKNOWN","closed",2,1,True):
            r=self.bind(order={**self.order,"ft_is_open":flag})
            self.assertFalse(r["readiness"]["closed_sample"])
            self.assertEqual(r["readiness"]["level"],"DIAGNOSTIC_ONLY")
            self.assertEqual(r["signed_adverse_deviation_bps"],"UNKNOWN")
        o={k:v for k,v in self.order.items() if k!="ft_is_open"}
        self.assertEqual(self.bind(order=o)["native_order"]["ft_is_open"],"UNKNOWN")
        self.assertFalse(self.bind(order=o)["readiness"]["closed_sample"])
        for flag in (0,False):
            self.assertTrue(self.bind(order={**self.order,"ft_is_open":flag})["readiness"]["closed_sample"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
