#!/usr/bin/env python3
"""Synthetic proof that ledger conservation alone does not identify rule merit.

No network, keys, venue or production state. These exact Decimal arithmetic
examples do not impose any new initial minimum-live admission condition.
"""
from decimal import Decimal as D
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
cases = []


def check(name, expected, actual, **evidence):
    cases.append(dict(case=name, passed=expected == actual, expected=expected,
                      actual=actual, **evidence))


gross = {"A": D("6"), "B": D("4")}
actual_fee = D("6")
actual_net = sum(gross.values()) - actual_fee
fee_allocations = {
    "frozen_capital_budget_pro_rata": {"A": D("3"), "B": D("3")},
    "frozen_assigned_external_turnover_pro_rata": {"A": D("5"), "B": D("1")},
}
accounting = {}
for name, split in fee_allocations.items():
    net = {rule: gross[rule] - split[rule] for rule in gross}
    ranking = sorted(net, key=lambda rule: net[rule], reverse=True)
    accounting[name] = dict(fee_split=split, rule_net=net, ranking=ranking,
                            classification="DECLARED_ACCOUNTING_NOT_CAUSAL_MARGINAL")
    check(name + "_fee_conservation", actual_fee, sum(split.values()))
    check(name + "_net_conservation", actual_net, sum(net.values()))
    check(name + "_nonnegative_single_count_costs", True, all(v >= 0 for v in split.values()))
check("two_conserving_cost_allocations_reverse_rule_ranking",
      (["A", "B"], ["B", "A"]),
      (accounting["frozen_capital_budget_pro_rata"]["ranking"],
       accounting["frozen_assigned_external_turnover_pro_rata"]["ranking"]),
      same_actual_net=actual_net, policies=accounting,
      implication="RECONCILIATION_IS_NECESSARY_BUT_NOT_SUFFICIENT_FOR_RANKING_IDENTIFICATION")


def portfolio_path(start, pnl):
    value = peak = D(start)
    max_dd = D(0)
    path = [value]
    for change in pnl:
        value += change
        path.append(value)
        peak = max(peak, value)
        max_dd = max(max_dd, peak - value)
    return dict(path=path, final=value, net=value - D(start), maximum_drawdown=max_dd)


# Each standalone vector uses the SAME 100 capital and already includes its
# declared full simulation costs. Blended portfolio shares the original 100.
# No copied capital, no leverage, no inflows. Units are synthetic USDT.
a_pnl = list(map(D, ["15", "15", "-30", "15", "15"]))
b_pnl = list(map(D, ["-5", "-5", "18", "-5", "-5"]))
a = portfolio_path("100", a_pnl)
b = portfolio_path("100", b_pnl)
expanded_pnl = [D(".8") * av + D(".2") * bv for av, bv in zip(a_pnl, b_pnl)]
expanded = portfolio_path("100", expanded_pnl)
check("negative_standalone_shadow_is_not_automatically_useless", D("-2"), b["net"],
      standalone_B=b)
check("same_capital_portfolio_with_negative_rule_has_less_drawdown", D("20.4"),
      expanded["maximum_drawdown"], baseline_A=a, expanded_A80_B20=expanded,
      same_capital=D("100"), capital_weights={"A": ".8", "B": ".2"})
check("negative_rule_can_improve_return_per_max_drawdown", True,
      expanded["net"] / expanded["maximum_drawdown"] > a["net"] / a["maximum_drawdown"],
      baseline_ratio=a["net"] / a["maximum_drawdown"],
      expanded_ratio=expanded["net"] / expanded["maximum_drawdown"],
      classification="SYNTHETIC_RISK_TRADEOFF_NOT_LIVE_IMPROVEMENT_OR_ENTRY_GATE")

# A second counterexample uses no fee-allocation uncertainty at all.
# Positive standalone B can still lower the common-budget portfolio total.
capital = D("100")
return_a = D(".10")
return_b = D(".06")
baseline = capital * return_a
b_standalone = capital * return_b
shared = capital * D(".5") * return_a + capital * D(".5") * return_b
marginal_b = shared - baseline
check("positive_shadow_can_reduce_common_capital_profit", D("-2"), marginal_b,
      same_capital=capital, baseline_A=baseline, standalone_B=b_standalone,
      expanded_A50_B50=shared, implication="CAPITAL_DISPLACEMENT_MUST_BE_INCLUDED")
check("standalone_shadow_is_not_observed_live_marginal", False, b_standalone == marginal_b)

result = dict(schema="r57_attribution_counterexamples/v1",
              source="DECLARED_SYNTHETIC_EXACT_DECIMAL_FIXTURES",
              first_minimum_live_gate_changed=False,
              passed=sum(c["passed"] for c in cases), total=len(cases), cases=cases)
out = ROOT / "attribution_counterexamples_results.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n")
print(json.dumps(dict(passed=result["passed"], total=result["total"],
                      conserved_actual_net=actual_net, rankings=[v["ranking"] for v in accounting.values()],
                      negative_B_standalone=b["net"], baseline_dd=a["maximum_drawdown"],
                      diversified_dd=expanded["maximum_drawdown"],
                      positive_B_standalone=b_standalone, B_common_capital_marginal=marginal_b,
                      output=str(out)), ensure_ascii=False, indent=2, default=str))
if result["passed"] != result["total"]:
    raise SystemExit(1)
