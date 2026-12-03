#!/usr/bin/env python3
"""Two exact counterexamples closing the ranking and cash-scaling objections.

Declared synthetic numbers only; no source modification, orders, keys or network.
"""
from decimal import Decimal as D
import json
from pathlib import Path

def drawdown(pnl):
    peak = value = D("100")
    maximum = D(0)
    for x in pnl:
        value += x
        peak = max(peak, value)
        maximum = max(maximum, peak - value)
    return {"net": value - D("100"), "max_drawdown": maximum}

# A and B share ONE actual net position of 2 units. Mark move .01 produces
# actual gross .02. One actual fee .06 leaves net -.04. No fee is duplicated.
q = {"A": D(3), "B": D(-1)}
gross = {k: v * D(".01") for k, v in q.items()}
fee = D(".06")
fee_policies = {
    "absolute_virtual_target_pro_rata": {"A": D(".045"), "B": D(".015")},
    "net_direction_contributor_pays": {"A": D(".06"), "B": D("0")},
}
rows = {}
actual_net = sum(gross.values()) - fee
for name, allocations in fee_policies.items():
    net = {k: gross[k] - allocations[k] for k in gross}
    assert all(v >= 0 for v in allocations.values())
    assert sum(allocations.values()) == fee
    assert sum(net.values()) == actual_net
    rows[name] = {"fee": allocations, "net": net, "rank": sorted(net, key=net.get, reverse=True)}
assert rows["absolute_virtual_target_pro_rata"]["rank"] == ["A", "B"]
assert rows["net_direction_contributor_pays"]["rank"] == ["B", "A"]

# A100 versus A80+B20 versus A80+cash20 use identical total starting capital.
# Negative standalone B's benefit persists beyond merely reducing A exposure.
a = list(map(D, ["15", "15", "-30", "15", "15"]))
b = list(map(D, ["-5", "-5", "18", "-5", "-5"]))
a100 = drawdown(a)
a80_cash20 = drawdown([D(".8") * x for x in a])
a80_b20 = drawdown([D(".8") * x + D(".2") * y for x, y in zip(a, b)])
assert sum(b) == D(-2)
assert a80_b20["max_drawdown"] == D("20.4")
assert a80_cash20["max_drawdown"] == D("24")
assert a80_b20["max_drawdown"] < a80_cash20["max_drawdown"]
assert a80_b20["net"] / a80_b20["max_drawdown"] > a80_cash20["net"] / a80_cash20["max_drawdown"]

out = {"schema": "r57_strong_attribution_counterexamples/v1", "status": "PASS",
       "scope": "SYNTHETIC_ONLY_NO_MARKET_VALIDATION_NO_INITIAL_LIVE_GATE_CHANGE",
       "one_pooled_position": {"virtual_quantities": q, "actual_net_quantity": sum(q.values()),
                              "gross": gross, "actual_fee": fee, "actual_net": actual_net,
                              "conserving_policies_with_opposite_rank": rows,
                              "interpretation": "BOTH_RECONCILE_NEITHER_IS_PROVEN_CAUSAL_MARGIN"},
       "fixed_common_capital": {"capital": D(100), "A100": a100, "A80_cash20": a80_cash20,
                                "A80_B20": a80_b20, "B_standalone_net": sum(b)}}
path = Path(__file__).resolve().parent / "attribution_strong_results.json"
path.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n")
print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
