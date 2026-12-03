#!/usr/bin/env python3
"""R55 deterministic economic/quantity counterexamples; no exchange/network calls.

All prices, alpha, fees, funding and queue flows below are invented fixtures.
Results refute universal rules; they do not estimate any strategy's profitability.
Run: python3 r55/external_counterexamples.py
"""
from decimal import Decimal as D
import json


def expected_net_bps(alpha, fees=6, funding=2, spread_impact=0):
    return D(str(alpha)) - D(str(fees)) - D(str(funding)) - D(str(spread_impact))


def residual(target, holdings, applicable_working_remainders):
    return D(str(target)) - D(str(holdings)) - sum(
        (D(str(q)) for q in applicable_working_remainders), D(0)
    )


def queue_fill(replace_every_step):
    """Toy FIFO book: 2 units ahead, 1-unit order, 1 unit consumed per step.

    A replacement loses priority and finds two units ahead again. New arrivals
    can replenish behind a retained order; replacement joins behind them.
    """
    ahead, fills, replacements = 2, 0, 0
    for step in range(1, 7):
        if replace_every_step:
            ahead = 2
            replacements += 1
        if ahead:
            ahead -= 1
        else:
            fills = 1
            return {"filled_units": fills, "fill_step": step, "replacements": replacements}
    return {"filled_units": fills, "fill_step": None, "replacements": replacements}


def run():
    cases = []
    initial_net = expected_net_bps(20)
    assert initial_net == D(12)

    # Identical price cannot determine whether the predictive horizon survived.
    expired_net = expected_net_bps(2)
    assert expired_net == D(-6)
    cases.append({
        "case": "unchanged_price_signal_expired", "price_before": 100, "price_now": 100,
        "alpha_bps_before": 20, "alpha_bps_now": 2, "signal_valid_now": False,
        "net_bps_before": str(initial_net), "net_bps_if_stale_order_fills": str(expired_net),
        "price_only_rule": "enter", "revalidated_rule": "cancel_or_do_not_submit; await_new_signal",
    })

    funding_net = expected_net_bps(20, funding=20)
    assert funding_net == D(-6)
    cases.append({
        "case": "unchanged_price_funding_changed", "price_before": 100, "price_now": 100,
        "alpha_bps": 20, "funding_bps_before": 2, "funding_bps_now": 20,
        "net_bps_before": str(initial_net), "net_bps_now": str(funding_net),
        "price_only_rule": "enter", "revalidated_rule": "defer; reevaluate_when_cost_or_signal_changes",
    })

    # A timed-out response can hide a completed fill. Different ID can create a new order.
    true_filled, retry_filled, target = D(1), D(1), D(1)
    wrong_holdings = true_filled + retry_filled
    reconciled_residual = residual(target, true_filled, [])
    assert wrong_holdings == D(2) and reconciled_residual == 0
    cases.append({
        "case": "unchanged_price_unknown_response_already_filled", "price_now": 100,
        "target_units": "1", "actual_filled_before_response": "1",
        "blind_retry_new_id_final_units": str(wrong_holdings),
        "blind_retry_extra_notional": str((wrong_holdings - target) * 100),
        "revalidated_rule": "reconcile_original_order_first", "residual_after_reconcile": str(reconciled_residual),
    })

    original_qty, filled, target = D(10), D(4), D(10)
    pending = original_qty - filled
    correct = residual(target, filled, [pending])
    ignore_pending = residual(target, filled, [])
    double_count_fills = residual(target, filled, [original_qty])
    assert (correct, ignore_pending, double_count_fills) == (D(0), D(6), D(-4))
    cases.append({
        "case": "partial_fill_remaining_quantity", "target_units": "10", "held_units": "4",
        "order_original_units": "10", "order_remaining_units": "6",
        "correct_new_units": str(correct), "ignoring_open_order_new_units": str(ignore_pending),
        "wrong_final_units_if_both_fill": "16", "subtracting_original_quantity_wrong_delta": str(double_count_fills),
    })

    # Order TTL has expired and cancellation is confirmed; a NEW evaluation remains eligible.
    revalidated_new_qty = residual(1, 0, [])
    assert revalidated_new_qty == 1 and initial_net > 0
    cases.append({
        "case": "confirmed_cancel_does_not_permanently_kill_opportunity", "price_before": 100,
        "price_now": 100, "old_order_terminal": "CANCELED_UNFILLED", "new_evaluation_revision": 2,
        "model_package_signal_all_valid": True, "new_expected_net_bps": str(initial_net),
        "new_intent_units": str(revalidated_new_qty),
        "illustrative_expected_net_at_100_notional": str(D(100) * initial_net / 10000),
        "permanent_expiry_veto_rule": "misses_current_valid_opportunity",
    })

    # Protective sell has not triggered; it must not create a fresh opening deficit.
    naive = residual(1, 1, [-1])
    correct = residual(1, 1, [])
    assert naive == 1 and correct == 0
    cases.append({
        "case": "untriggered_protective_stop_is_not_free_entry_capacity", "price_now": 100,
        "held_units": "1", "target_units": "1", "protective_sell_trigger_price": 95,
        "protective_sell_units": "1", "triggered": False,
        "naive_net_all_orders_new_buy_units": str(naive), "correct_new_buy_units": str(correct),
        "scope": "unchanged_entry_target; protective_exit_tracked_separately; no_no_stacking_assumption",
    })

    spread_net = expected_net_bps(20, spread_impact=40)
    assert spread_net == D(-28)
    cases.append({
        "case": "unchanged_reference_price_changed_executable_cost", "reference_price_before": 100,
        "reference_price_now": 100, "spread_and_impact_bps_before": 0, "spread_and_impact_bps_now": 40,
        "net_bps_before": str(initial_net), "net_bps_now": str(spread_net),
        "revalidated_rule": "do_not_increase_risk_when_remaining_net_edge_is_nonpositive",
    })

    keep, churn = queue_fill(False), queue_fill(True)
    assert keep["filled_units"] == 1 and keep["fill_step"] == 3 and churn["filled_units"] == 0
    cases.append({
        "case": "needless_replacement_loses_queue_priority", "price_unchanged": True,
        "retain_valid_order": keep, "replace_every_step": churn,
        "scope": "toy_FIFO_counterexample_only; not_an_exchange_fill_forecast",
    })

    return {
        "status": "PASS", "case_count": len(cases), "environment": "OFFLINE_SYNTHETIC",
        "does_not_establish": ["production_safety", "realized_profit", "actual_fill_probability", "venue_latency"],
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
