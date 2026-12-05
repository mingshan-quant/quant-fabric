"""Deterministic accounting counterexamples; no APIs, orders, or engine dependency.

All prices and fees are hypothetical. This is algebra, not an execution backtest.
Linear perpetual PnL, unit multiplier, one funding event; margin ignored explicitly.
"""

from fractions import Fraction as F
import json


def number(value):
    if isinstance(value, F):
        return float(value)
    if isinstance(value, dict):
        return {k: number(v) for k, v in value.items()}
    if isinstance(value, list):
        return [number(v) for v in value]
    return value


def main():
    equity, entry, mark = F(1000), F(100), F(110)
    a, b = F(1), -F(4, 5)
    fee_rate, funding_rate = F(1, 1000), F(1, 10000)
    net = a + b
    net_fee = abs(net) * entry * fee_rate
    standalone_fees = (abs(a) + abs(b)) * entry * fee_rate
    funding = net * mark * funding_rate
    actual_nav = equity + net * (mark - entry) - net_fee - funding

    # Predetermined convention: cross opposing intents internally at entry;
    # the unmatched A quantity pays the real external opening commission.
    # Signed funding allocation is attribution, not two exchange cash flows.
    a_nav = equity / 2 + a * (mark - entry) - net_fee - a * mark * funding_rate
    b_nav = equity / 2 + b * (mark - entry) - b * mark * funding_rate
    assert a_nav + b_nav == actual_nav
    assert net_fee == F(1, 50)
    assert actual_nav == F("1001.9778")

    # B closes its virtual SHORT while A still wants +1: account must BUY 0.8.
    # This is an exposure increase at the venue, not a reduce-only order.
    external_buy_when_b_exits = a - net
    exit_fee = external_buy_when_b_exits * mark * fee_rate
    real_average_entry = (net * entry + external_buy_when_b_exits * mark) / a
    b_final_nav = b_nav - exit_fee
    nav_after_b_exit = equity + a * (mark - real_average_entry) - net_fee - exit_fee - funding
    assert external_buy_when_b_exits == F("0.8")
    assert real_average_entry == F(108)
    assert a_nav + b_final_nav == nav_after_b_exit == F("1001.8898")

    # Account net position alone cannot distinguish these two ownership books.
    book_one, book_two = {"A": a, "B": b}, {"A": net, "B": F(0)}
    assert sum(book_one.values()) == sum(book_two.values()) and book_one != book_two

    # Working remainder must stay reserved while cancel is pending.
    target, actual, working = F(10), F(4), F(6)
    assert target - actual - working == 0
    actual, working = F(6), F(4)  # first partial fill: 2
    assert target - actual - working == 0
    stale_cancel_residual = working
    actual, working = F(7), F(0)  # another 1 fills, then cancel becomes terminal
    correct_replacement = target - actual - working
    assert correct_replacement == 3
    naive_final = actual + stale_cancel_residual
    assert naive_final == 11

    # Lower fees, worse all-in execution: post-only gets 20%, price rises,
    # and the confirmed residual is crossed before a fixed deadline.
    arrival, ask_now, ask_later, bid_now = F(100), F("100.01"), F("100.20"), F("99.99")
    maker_rate, taker_rate, maker_fill = F("0.0001"), F("0.0005"), F("0.2")
    immediate_fee = ask_now * taker_rate
    immediate_cost = ask_now + immediate_fee
    hybrid_gross = maker_fill * bid_now + (1 - maker_fill) * ask_later
    hybrid_fee = maker_fill * bid_now * maker_rate + (1 - maker_fill) * ask_later * taker_rate
    hybrid_cost = hybrid_gross + hybrid_fee
    assert hybrid_fee < immediate_fee and hybrid_cost > immediate_cost

    expectancy = F("0.8") * F(1) - F("0.2") * F(5) - F("0.1")
    assert expectancy == -F("0.3")
    per_strategy_order, shared_capacity = F("0.4"), F("0.5")
    assert per_strategy_order <= shared_capacity < 2 * per_strategy_order

    return number({
        "status": "PASS",
        "scope": "hypothetical deterministic algebra; no live or simulated venue execution",
        "netting_and_attribution": {
            "initial_allocated_nav_each": equity / 2,
            "virtual_A": a, "virtual_B": b, "venue_net": net,
            "actual_opening_fee": net_fee, "independent_shadow_opening_fees": standalone_fees,
            "actual_funding_payment": funding,
            "A_attributed_nav": a_nav, "B_attributed_nav": b_nav,
            "account_nav": actual_nav,
            "wrong_duplicate_account_profit_claim": 2 * (actual_nav - equity),
            "correct_account_profit": actual_nav - equity,
            "B_exit_requires_external_buy": external_buy_when_b_exits,
            "new_venue_net": a, "new_venue_average_entry": real_average_entry,
            "B_exit_fee": exit_fee, "account_nav_after_B_exit": nav_after_b_exit,
            "account_net_alone_cannot_restore_ownership": True,
        },
        "cancel_fill_race": {
            "target": target, "actual_after_final_fill": actual,
            "correct_replacement": correct_replacement,
            "naive_replacement": stale_cancel_residual,
            "naive_final_position": naive_final,
        },
        "maker_then_taker": {
            "arrival_mid": arrival, "quantity": 1,
            "immediate_fee": immediate_fee, "hybrid_fee": hybrid_fee,
            "immediate_total_cost": immediate_cost, "hybrid_total_cost": hybrid_cost,
            "immediate_shortfall_bps": (immediate_cost - arrival) / arrival * 10000,
            "hybrid_shortfall_bps": (hybrid_cost - arrival) / arrival * 10000,
            "hybrid_extra_cost": hybrid_cost - immediate_cost,
        },
        "winrate_is_not_profit": {"winrate": F("0.8"), "mean_win": 1, "mean_loss": 5,
                                  "mean_cost": F("0.1"), "expectancy": expectancy},
        "shared_capacity": {"each_strategy_order": per_strategy_order,
                            "symbol_order": 2 * per_strategy_order, "capacity": shared_capacity},
    })


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, ensure_ascii=False))
