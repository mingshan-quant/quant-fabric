"""Fixed synthetic events exercise the same offline replay; no market answers."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer.research_evaluation import CAPITAL_BASIS, EvidenceError, evaluate_events


def event(kind, identity, minute, **values):
    return dict(source="SYNTHETIC_EXCHANGE", scope="ACCOUNT_A", kind=kind, event_id=identity,
                at=f"2026-01-01T00:{minute:02d}:00Z", **values)


def fill(identity, minute, side, quantity, price, fee="0", **extra):
    return event("FILL", identity, minute, symbol="ETHUSDT", side=side, quantity=quantity,
        price=price, price_basis="ACTUAL_FILL", fee_usdt=fee,
        fill_source_ref="SYNTHETIC/fill/"+identity, fee_source_ref="SYNTHETIC/fee/"+identity, **extra)


def funding(identity, minute, rate=".01"):
    return event("FUNDING", identity, minute, symbol="ETHUSDT", basis="ACTUAL_SETTLEMENT",
        rate=rate, mark_price="100", settlement_source_ref="SYNTHETIC/settlement/"+identity,
        rate_source_ref="SYNTHETIC/rate", mark_source_ref="SYNTHETIC/settlement-mark")


def mark(minute, price="100"):
    return event("MARK", "mark-"+str(minute), minute, symbol="ETHUSDT", price=price,
                 source_ref="SYNTHETIC/mark")


def document(events, **extra):
    return dict(schema_version=1, capital_basis=CAPITAL_BASIS, initial_state="FLAT",
                initial_capital_usdt="1000", as_of="2026-01-01T00:10:00Z", events=events, **extra)


class ResearchEvaluation(unittest.TestCase):
    def test_flat_round_trip_loses_explicit_fees_and_duplicate_receipts_do_not_reprice(self):
        buy, sell = fill("entry", 1, "BUY", "2", "100", ".2"), fill("exit", 2, "SELL", "2", "100", ".2")
        original = document([buy, sell]); frozen = deepcopy(original)
        result = evaluate_events(original)
        replay = evaluate_events(document([buy, sell, deepcopy(buy), deepcopy(sell)]))
        self.assertEqual((result["net_pnl_usdt"], result["recorded_cash_usdt"]), ("-0.4", "999.6"))
        self.assertEqual(result["return_on_committed_capital"], "-0.0004")
        self.assertEqual((result["executed_notional_usdt"], result["turnover_on_initial_committed_capital"]), ("400", "0.4"))
        self.assertEqual(result["fees_on_executed_notional"], "0.001")
        self.assertEqual(result["fees_on_positive_realized_gains"], "UNKNOWN")
        self.assertEqual(replay["executed_notional_usdt"], result["executed_notional_usdt"])
        self.assertEqual(replay["net_pnl_usdt"], result["net_pnl_usdt"])
        self.assertEqual((replay["duplicate_events"], len(replay["events"])), (2, 2))
        self.assertEqual(original, frozen)
        self.assertFalse(result["ranking_allowed"])
        self.assertEqual(len(result["missing"]), 4)

    def test_only_explicit_actual_settlements_move_funding_cash(self):
        buy = fill("entry", 1, "BUY", "1", "100")
        self.assertEqual(evaluate_events(document([buy, mark(10)]))["funding_cash_usdt"], "0")
        events = [buy, funding("held", 3), fill("exit", 5, "SELL", "1", "100"), funding("flat", 7)]
        result = evaluate_events(document(events))
        self.assertEqual((result["funding_cash_usdt"], result["net_pnl_usdt"]), ("-1.00", "-1.00"))
        self.assertEqual(result["events"][-1]["effect"]["settled_quantity"], "0")
        short = evaluate_events(document([fill("short", 1, "SELL", "1", "100"), funding("held", 6), mark(10)]))
        self.assertEqual(Decimal(short["funding_cash_usdt"]), Decimal("1"))
        invalid = funding("guess", 3); invalid["basis"] = "HOURLY_ACCRUAL"
        with self.assertRaisesRegex(EvidenceError, "actual_settlement_required"):
            evaluate_events(document([invalid]))
        settled = funding("one-settlement", 3)
        retry = deepcopy(settled)
        self.assertEqual(evaluate_events(document([buy, settled, retry, mark(10)]))["duplicate_events"], 1)
        retry["event_id"] = "different-transport-id"
        with self.assertRaisesRegex(EvidenceError, "settlement_identity_ambiguous"):
            evaluate_events(document([buy, settled, retry, mark(10)]))

    def test_future_decision_data_rejected_but_later_fill_and_receipt_allowed(self):
        trade = fill("entry", 2, "BUY", "1", "100", received_at="2026-01-01T00:03:00Z",
            decision=dict(at="2026-01-01T00:01:00Z", inputs=[dict(
                available_at="2026-01-01T00:01:00Z", source_ref="SYNTHETIC/closed-bar")]))
        self.assertEqual(evaluate_events(document([trade, mark(10)]))["net_pnl_usdt"], "0")
        trade["decision"]["inputs"][0]["available_at"] = "2026-01-01T00:01:01Z"
        with self.assertRaisesRegex(EvidenceError, "decision_input_from_future"):
            evaluate_events(document([trade, mark(10)]))

    def test_partial_close_reversal_and_actual_fill_slippage_are_accounted_once(self):
        buy = fill("entry", 1, "BUY", "2", "100", ".2", requested_quantity="10",
            slippage_reference=dict(price="99", at="2026-01-01T00:00:00Z",
                available_at="2026-01-01T00:00:01Z", source_ref="SYNTHETIC/pre-fill-ask"))
        result = evaluate_events(document([buy, fill("partial", 2, "SELL", ".5", "110", ".055"),
            fill("reverse", 3, "SELL", "2", "90", ".18"), mark(10, "80")]))
        self.assertEqual(Decimal(result["recorded_cash_usdt"]), Decimal("989.565"))
        self.assertEqual(Decimal(result["net_pnl_usdt"]), Decimal("-5.435"))
        self.assertEqual(result["positions"][0]["signed_quantity"], "-0.5")
        self.assertEqual(result["positions"][0]["entry_price"], "90")
        self.assertEqual(result["executed_notional_usdt"], "435.0")
        self.assertEqual(result["fees_on_positive_realized_gains"], "0.087")
        self.assertEqual(result["events"][0]["effect"]["slippage_diagnostic_usdt"], "2")

    def test_unfilled_and_unknown_outcomes_never_create_a_filled_profit(self):
        pending = event("ORDER", "remaining", 2, symbol="ETHUSDT", status="UNFILLED",
            requested_quantity="8", reason="LIMIT_NOT_TOUCHED", source_ref="SYNTHETIC/order")
        events = [fill("actual-part", 1, "BUY", "2", "100", requested_quantity="10"), pending, mark(10, "110")]
        result = evaluate_events(document(events))
        self.assertEqual((result["net_pnl_usdt"], result["positions"][0]["signed_quantity"]), ("20", "2"))
        self.assertEqual(result["events"][1]["original"]["reason"], "LIMIT_NOT_TOUCHED")
        pending["status"] = "UNKNOWN"
        unknown = evaluate_events(document(events))
        self.assertEqual((unknown["status"], unknown["net_pnl_usdt"]), ("UNKNOWN", "UNKNOWN"))
        self.assertEqual(unknown["positions"][0]["signed_quantity"], "UNKNOWN")
        with self.assertRaisesRegex(EvidenceError, "funding_position_unknown"):
            evaluate_events(document([pending, funding("after-unknown", 3)]))
        with self.assertRaisesRegex(EvidenceError, "fill_position_unknown"):
            evaluate_events(document([pending, fill("after-unknown", 3, "SELL", "1", "110")]))
        missing_mark = evaluate_events(document([fill("open", 1, "BUY", "1", "100")]))
        self.assertEqual(missing_mark["equity_usdt"], "UNKNOWN")

    def test_identity_scope_and_ambiguous_order_require_original_evidence(self):
        first = fill("same-id", 1, "BUY", "1", "100")
        other = fill("same-id", 2, "BUY", "1", "200"); other["source"] = "OTHER_SYNTHETIC_EXCHANGE"
        other_mark = mark(10, "190"); other_mark["source"] = other["source"]
        result = evaluate_events(document([first, other, mark(10, "110"), other_mark]))
        self.assertEqual((result["duplicate_events"], result["net_pnl_usdt"]), (0, "0"))
        self.assertEqual({p["source"]: p["unrealized_pnl_usdt"] for p in result["positions"]},
                         {first["source"]: "10", other["source"]: "-10"})
        changed = deepcopy(first); changed["quantity"] = "2"
        with self.assertRaisesRegex(EvidenceError, "event_identity_conflict"):
            evaluate_events(document([first, changed]))
        settlement = funding("same-instant", 1)
        with self.assertRaisesRegex(EvidenceError, "event_order_evidence_required"):
            evaluate_events(document([first, settlement]))
        first["order"], settlement["order"] = 1, 2
        ordered = evaluate_events(document([first, settlement, mark(10)], ordering_ref="SYNTHETIC/causal-order"))
        self.assertEqual(Decimal(ordered["funding_cash_usdt"]), Decimal("-1"))
        missing_fee = deepcopy(first); del missing_fee["fee_usdt"]
        with self.assertRaises(EvidenceError):
            evaluate_events(document([missing_fee]))

    def test_independent_coins_share_valuation_time_but_conflicting_marks_are_not_selected(self):
        sol = fill("sol-entry", 2, "BUY", "1", "200"); sol["symbol"] = "SOLUSDT"
        sol_mark = mark(10, "210"); sol_mark.update(symbol="SOLUSDT", event_id="sol-mark")
        events = [fill("eth-entry", 1, "BUY", "1", "100"), sol, mark(10, "110"), sol_mark]
        self.assertEqual(evaluate_events(document(events))["net_pnl_usdt"], "20")
        conflict = mark(10, "999"); conflict["event_id"] = "different-mark-original"
        with self.assertRaisesRegex(EvidenceError, "same_time_mark_conflict"):
            evaluate_events(document(events+[conflict]))

    def test_receipt_identity_includes_symbol_and_later_transport_does_not_reprice(self):
        first = fill("trade-7", 1, "BUY", "1", "100")
        second = fill("trade-7", 2, "BUY", "1", "200"); second["symbol"] = "SOLUSDT"
        sol_mark = mark(10, "210"); sol_mark.update(symbol="SOLUSDT", event_id="sol-mark")
        result = evaluate_events(document([first, second, mark(10, "110"), sol_mark]))
        self.assertEqual((result["duplicate_events"], result["net_pnl_usdt"]), (0, "20"))
        original = deepcopy(first); original["received_at"] = "2026-01-01T00:02:00Z"
        retry = deepcopy(first); retry["received_at"] = "2026-01-01T00:04:00Z"
        replay = evaluate_events(document([original, retry, mark(10)]))
        self.assertEqual((replay["duplicate_events"], replay["net_pnl_usdt"]), (1, "0"))
        retry["received_at"] = "2026-01-01T00:00:00Z"
        with self.assertRaisesRegex(EvidenceError, "receipt_before_event"):
            evaluate_events(document([original, retry, mark(10)]))

    def test_equity_grid_keeps_idle_capital_and_start_time_fees(self):
        grid = dict(start="2026-01-01T00:00:00Z", end="2026-01-01T00:10:00Z", step_seconds=60)
        result = evaluate_events(document([fill("entry", 0, "BUY", "1", "100", "1"),
            mark(1), fill("exit", 2, "SELL", "1", "100", "1")], valuation_grid=grid))
        path = result["equity_path"]
        self.assertEqual(len(path), 11)
        self.assertEqual(path[0]["basis"], "PRE_INITIAL_EVENTS_FLAT_CAPITAL")
        self.assertEqual(path[0]["equity_usdt"], "1000")
        self.assertEqual((path[1]["equity_usdt"], path[1]["return_on_previous_equity"]), ("999", "-0.001"))
        self.assertEqual(path[2]["equity_usdt"], "998")
        self.assertEqual(path[3]["return_on_previous_equity"], "0")
        self.assertEqual((result["net_pnl_usdt"], result["return_on_committed_capital"]), ("-2", "-0.002"))
        self.assertFalse(result["ranking_allowed"])

    def test_missing_grid_mark_blocks_neighbor_returns_without_using_future_price(self):
        grid = dict(start="2026-01-01T00:00:00Z", end="2026-01-01T00:10:00Z", step_seconds=60)
        result = evaluate_events(document([fill("entry", 1, "BUY", "1", "100"),
            mark(1), mark(3, "110"), mark(4, "120"), fill("exit", 5, "SELL", "1", "120")],
            valuation_grid=grid))
        path = result["equity_path"]
        self.assertEqual((path[1]["equity_usdt"], path[2]["equity_usdt"], path[3]["equity_usdt"]),
                         ("1000", "UNKNOWN", "1010"))
        self.assertEqual(path[2]["return_on_previous_equity"], "UNKNOWN")
        self.assertEqual(path[3]["return_on_previous_equity"], "UNKNOWN")
        self.assertEqual(path[2]["missing"], ["COMMON_AS_OF_MARK_REQUIRED:SYNTHETIC_EXCHANGE/ACCOUNT_A/ETHUSDT"])
        self.assertGreater(Decimal(path[4]["return_on_previous_equity"]), 0)
        self.assertEqual(path[6]["return_on_previous_equity"], "0")

    def test_grid_aggregates_all_legs_and_funding_after_same_time_events(self):
        sol = fill("entry", 0, "BUY", "2", "200", ".4"); sol["symbol"] = "SOLUSDT"
        sol1 = mark(1, "190"); sol1.update(symbol="SOLUSDT", event_id="sol1")
        sol2 = mark(2, "200"); sol2.update(symbol="SOLUSDT", event_id="sol2")
        sol_exit = fill("exit", 3, "SELL", "2", "200", ".4"); sol_exit["symbol"] = "SOLUSDT"
        events = [fill("entry", 0, "BUY", "1", "100", ".1"), sol, mark(1, "110"), sol1,
                  funding("settled", 2), mark(2, "120"), sol2,
                  fill("exit", 3, "SELL", "1", "120", ".12"), sol_exit]
        result = evaluate_events(document(events, valuation_grid=dict(start="2026-01-01T00:00:00Z",
            end="2026-01-01T00:10:00Z", step_seconds=60)))
        self.assertEqual([r["equity_usdt"] for r in result["equity_path"][:4]],
                         ["1000", "989.5", "1018.50", "1017.98"])
        self.assertEqual(result["net_pnl_usdt"], "17.98")
        self.assertEqual(result["funding_cash_usdt"], "-1.00")
        for grid in (dict(start="2026-01-01T00:01:00Z", end="2026-01-01T00:10:00Z", step_seconds=60),
                     dict(start="2026-01-01T00:00:00Z", end="2026-01-01T00:10:00Z", step_seconds=90)):
            with self.assertRaises(EvidenceError):
                evaluate_events(document(events, valuation_grid=grid))


if __name__ == "__main__":
    unittest.main()
