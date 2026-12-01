from datetime import datetime, timedelta
from decimal import Decimal
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from producer import cost_quote_window_v2 as quotes
from tools.holdout_entry_coverage import check_entry_coverage, estimate_unfilled_repricing


class HoldoutEntryCoverageTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "observations.jsonl.gz"
        self.expected_binding_pins = {}

    def write_observation(self, *rows, include_end=True, binding=None, engine="2026.10"):
        header = dict(kind="HEADER", schema_version=1, engine=engine,
                      start="2023-11-02T00:00:00+00:00", end="2023-11-03T00:00:00+00:00")
        if binding is not None:
            header["binding"] = binding
        raw = b"".join((json.dumps(row) + "\n").encode() for row in (header, *rows))
        if include_end:
            end = dict(kind="END", records=len(rows) + 1, sha256=sha256(raw).hexdigest())
            raw += (json.dumps(end) + "\n").encode()
        compressed = gzip.compress(raw, mtime=0)
        self.path.write_bytes(compressed)
        return sha256(compressed).hexdigest()

    def test_part_fill_and_missing_disposition_do_not_look_like_zero_cost(self):
        pair = "BTC/USDT:USDT"
        first = dict(order_id="1", pair=pair, amount="0.5", filled="0.2", ft_is_entry=True)
        second = dict(first, order_id="2", filled="0")
        outcome = dict(kind="OUTCOME", pair=pair, new_order_ids=[[1, 1], [2, 2]],
                       changed_orders=[dict(trade_id=1, native_order=first),
                                       dict(trade_id=2, native_order=second)],
                       entry_events=[dict(branch="ENTRY_CALL_RETURNED", trade_id=1),
                                     dict(branch="ENTRY_CALL_RETURNED", trade_id=2)])
        disposition = dict(kind="POINT", entry_order_terminations=[dict(
            reason="NATIVE_ENTRY_TIMEOUT", pair=pair, trade_id=1,
            native_order_id=1, native_order=first)])
        report = check_entry_coverage(self.path, self.write_observation(outcome, disposition))
        self.assertEqual(report["unvalued_base_by_pair"], {pair: "0.3"})
        self.assertEqual(report["counts"]["submitted_entry_orders"], 2)
        self.assertEqual(report["counts"]["unobserved_terminations"], 1)
        self.assertEqual(report["counts"]["orders_needing_unfilled_reference"], 1)
        self.assertEqual(report["complete_execution_costs"], "NOT_ESTABLISHED")

    def test_older_observer_without_entry_events_keeps_call_coverage_unknown(self):
        outcome = dict(kind="OUTCOME", pair="ETH/USDT:USDT", at="2023-11-02T00:01:00Z", direction="long",
                       can_enter=True, new_order_ids=[], changed_orders=[], removed_order_ids=[],
                       unobserved_rejection_reason="UNKNOWN")
        report = check_entry_coverage(self.path, self.write_observation(outcome))
        self.assertEqual(report["counts"]["outcomes_missing_entry_events"], 1)
        self.assertEqual(report["counts"]["signals_without_entry_call_or_new_order"], 0)
        self.assertEqual(report["complete_execution_costs"], "NOT_ESTABLISHED")

    def test_pinned_but_incomplete_observation_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "stream integrity failed"):
            check_entry_coverage(self.path, self.write_observation(include_end=False))

    def test_new_engine_requires_explicit_selection_and_matching_frozen_binding(self):
        binding = {"backtest_observation": {"engine": "2026.11", "sha256": "a"*64}}
        frozen_pin = sha256(quotes.canonical(binding)).hexdigest()
        source = self.write_observation(engine="2026.11", binding=binding)
        report = check_entry_coverage(self.path, source, engine="2026.11", expected_binding_sha256=frozen_pin)
        self.assertEqual((report["engine"], report["binding_sha256"]), ("2026.11", frozen_pin))
        with self.assertRaisesRegex(ValueError, "invalid native observation header"):
            check_entry_coverage(self.path, source)
        with self.assertRaisesRegex(ValueError, "expected frozen observation binding required"):
            check_entry_coverage(self.path, source, engine="2026.11")
        tampered = self.write_observation(engine="2026.11", binding={
            "backtest_observation": {"engine": "2026.11", "sha256": "b"*64},
        })
        with self.assertRaisesRegex(ValueError, "frozen observation binding mismatch"):
            check_entry_coverage(self.path, tampered, engine="2026.11", expected_binding_sha256=frozen_pin)
        for wrong in (None, {"backtest_observation": {"engine": "2026.10"}}):
            with self.subTest(binding=wrong), self.assertRaisesRegex(ValueError, "engine binding mismatch"):
                unbound = self.write_observation(engine="2026.11", binding=wrong)
                check_entry_coverage(self.path, unbound, engine="2026.11", expected_binding_sha256=frozen_pin)

    def test_older_header_cannot_claim_new_engine_in_its_binding(self):
        source = self.write_observation(binding={"backtest_observation": {"engine": "2026.11"}})
        with self.assertRaisesRegex(ValueError, "engine binding mismatch"):
            check_entry_coverage(self.path, source)

    def test_legacy_census_tolerates_unbound_stream_metadata(self):
        for binding in (["before structured binding"], {"backtest_observation": None}):
            with self.subTest(binding=binding):
                source = self.write_observation(binding=binding)
                self.assertEqual(check_entry_coverage(self.path, source)["engine"], "2026.10")

    pair = "ETH/USDT:USDT"
    created = "2023-11-02T00:01:00Z"
    cutoff = "2023-11-02T00:05:00Z"

    def sampling_window(self, window_id="TEST_ENTRY_REPRICE"):
        return quotes.freeze_window(window_id=window_id, run_id="test-replay", package_sha256="b" * 64,
            strategy_class="TestSimulated", pair=self.pair, frozen_at="2023-11-01T23:00:00Z",
            starts_at="2023-11-02T00:00:00Z", ends_at="2023-11-02T00:10:00Z")

    def selected_order(self, window, side="buy", *, order_id=11, creation=True, terminal=True,
                       termination="NATIVE_ENTRY_TIMEOUT", replacement_ids=(), amount_unit="BASE", binding_changes=None,
                       first_fill="0", created_offset_ms=0, interim_fill=None, final_only=False):
        trade_id = 7
        binding = {"run_id": "test-replay", "package_sha256": "b" * 64, "strategy_class": "TestSimulated",
                   "cost_quote_window_sha256": window["policy_sha256"],
                   "units": {"amount_unit": amount_unit, "price_unit": "QUOTE_PER_BASE", "quote_currency": "USDT"}}
        binding.update(binding_changes or {})
        independent_pin = sha256(quotes.canonical(binding)).hexdigest()
        order = dict(order_id="11", pair=self.pair, ft_is_entry=True, ft_order_side=side,
                     order_type="limit", price="100", safe_price="100", amount="0.5", filled=first_fill,
                     order_timestamp=int(datetime.fromisoformat(self.created.replace("Z", "+00:00")).timestamp()) * 1000 + created_offset_ms)
        rows = []
        if creation:
            rows.append(dict(kind="OUTCOME", pair=self.pair, at=self.created,
                direction="long" if side == "buy" else "short", can_enter=True,
                changed_orders=[dict(trade_id=trade_id, native_order=order)], new_order_ids=[[trade_id, 11]],
                entry_events=[dict(branch="ENTRY_CALL_RETURNED", trade_id=trade_id)]))
        if interim_fill is not None:
            rows.append(dict(kind="OUTCOME", pair=self.pair, at="2023-11-02T00:04:00Z",
                new_order_ids=[], changed_orders=[dict(trade_id=trade_id, native_order=dict(order, filled=interim_fill))],
                entry_events=[]))
        if final_only:
            rows.append(dict(kind="NATIVE_TRADE_FINAL", pair=self.pair, trade_id=trade_id,
                orders=[dict(order, filled="0.5", is_open=False,
                             order_filled_timestamp=order["order_timestamp"] + 240_000)]))
        if terminal:
            event = dict(pair=self.pair, trade_id=trade_id, native_order_id=11, reason=termination,
                         at=self.cutoff, native_order=dict(order, filled="0.2"))
            if replacement_ids:
                event["replacement_native_order_ids"] = list(replacement_ids)
            rows.append(dict(kind="POINT", at=self.cutoff, entry_order_terminations=[event]))
        source = self.write_observation(*rows, binding=binding)
        report = check_entry_coverage(self.path, source, entry=(self.pair, trade_id, order_id))
        self.assertEqual(report["binding_sha256"], independent_pin)
        self.expected_binding_pins[report["source_sha256"]] = independent_pin
        self.assertEqual(report["complete_execution_costs"], "NOT_ESTABLISHED")
        return report

    def estimate(self, report, window, *, offset_ms=-200, expected_binding=None, **book):
        # The event can be valid in the sampling window while stale or in the future for *this* termination.
        clock = datetime.fromisoformat(self.cutoff.replace("Z", "+00:00")) + timedelta(milliseconds=offset_ms)
        fields = dict(symbol="ETHUSDT", time=int(clock.timestamp() * 1000),
                      askPrice="101", bidPrice="100.5", askQty="0.3", bidQty="0.3")
        fields.update(book)
        raw = quotes.canonical({key: value for key, value in fields.items() if value is not None})
        request = clock.isoformat()
        received = (clock + timedelta(milliseconds=50)).isoformat()
        sample = quotes.capture_existing_response(raw=raw, window=window, request_started_at=request, received_at=received)
        return estimate_unfilled_repricing(report, expected_binding_sha256=expected_binding or self.expected_binding_pins[report["source_sha256"]],
                                           window=window, sample=sample, raw=raw)

    def test_remaining_entry_uses_correct_side_and_keeps_favorable_sign(self):
        window = self.sampling_window()
        for side, book, signed in (("buy", {"bidQty": "0.01"}, "0.30"),
                                   ("sell", {"bidPrice": "101", "askPrice": "102", "askQty": "0.01"}, "-0.30")):
            with self.subTest(side=side):
                report = self.selected_order(window, side)
                entry = report["entry"]
                self.assertEqual((entry["pair"], entry["trade_id"], entry["order_id"], entry["side"]),
                                 (self.pair, 7, 11, side))
                self.assertEqual(tuple(Decimal(entry[key]) for key in ("limit_price", "requested_quantity", "filled_quantity", "remaining_quantity")),
                                 tuple(map(Decimal, ("100", "0.5", "0.2", "0.3"))))
                self.assertEqual((entry["created_at"], entry["terminal_at"], entry["terminal_reason"]),
                                 (self.created, self.cutoff, "NATIVE_ENTRY_TIMEOUT"))
                estimate = self.estimate(report, window, **book)
                self.assertEqual(estimate["state"], "ESTIMATED", estimate)
                self.assertIsInstance(estimate["signed_usdt"], str)
                self.assertEqual(Decimal(estimate["signed_usdt"]), Decimal(signed))

    def test_contradictory_native_fill_or_clock_and_orphan_full_fill_stay_unknown(self):
        window = self.sampling_window()
        for case, options in (
                ("creation fill regresses", {"first_fill": "0.4"}),
                ("intermediate fill regresses", {"interim_fill": "0.4"}),
                ("native creation after observed termination", {"created_offset_ms": 360_000}),
                ("orphan final", {"final_only": True, "creation": False, "terminal": False})):
            with self.subTest(case=case):
                estimate = self.estimate(self.selected_order(window, **options), window)
                self.assertEqual(estimate["state"], "UNKNOWN", estimate)
                self.assertIsNone(estimate["signed_usdt"])
        complete = self.selected_order(window, terminal=False, final_only=True)
        self.assertEqual(self.estimate(complete, window)["state"], "NOT_APPLICABLE")

    def test_replacement_keeps_single_order_identity_and_does_not_price_the_successor(self):
        window = self.sampling_window()
        replaced = self.selected_order(window, termination="NATIVE_ENTRY_CANCEL_OR_REPLACE", replacement_ids=(12,))
        self.assertEqual(replaced["entry"]["replacement_order_ids"], [12])
        estimate = self.estimate(replaced, window)
        self.assertEqual(estimate["state"], "ESTIMATED")
        self.assertEqual(Decimal(estimate["signed_usdt"]), Decimal("0.30"))
        self.assertEqual(estimate["entry"]["order_id"], 11)
        self.assertEqual(replaced["complete_execution_costs"], "NOT_ESTABLISHED")

    def test_unfinished_or_unattributed_order_and_bad_benchmark_stay_unknown(self):
        window = self.sampling_window()
        complete = self.selected_order(window)
        for label, report, sampling, changes in (
                ("undisposed", self.selected_order(window, terminal=False), window, {}),
                ("orphan termination", self.selected_order(window, creation=False), window, {}),
                ("unknown order", self.selected_order(window, order_id=999), window, {}),
                ("price only", self.selected_order(window, amount_unit="UNKNOWN"), window, {}),
                ("contract count", self.selected_order(window, amount_unit="CONTRACT"), window, {}),
                ("absent depth", complete, window, {"askQty": None}),
                ("shallow ask", complete, window, {"askQty": "0.299"}),
                ("shallow bid", self.selected_order(window, "sell"), window, {"bidQty": "0.299"}),
                ("stale", complete, window, {"offset_ms": -5100}),
                ("quote after terminal", complete, window, {"offset_ms": 20}),
                ("quote received after terminal", complete, window, {"offset_ms": -20}),
                ("other window", complete, self.sampling_window("OTHER"), {}),
                ("wrong run", self.selected_order(window, binding_changes={"run_id": "other-run"}), window, {}),
                ("wrong package", self.selected_order(window, binding_changes={"package_sha256": "d" * 64}), window, {}),
                ("wrong strategy", self.selected_order(window, binding_changes={"strategy_class": "Other"}), window, {}),
                ("other input", complete, window, {"expected_binding": "0" * 64})):
            with self.subTest(case=label):
                estimate = self.estimate(report, sampling, **changes)
                self.assertEqual(estimate["state"], "UNKNOWN", estimate)
                self.assertIsNone(estimate["signed_usdt"])
