#!/usr/bin/env python3
"""Synthetic signed-cashflow identities, not a strategy or leverage advice."""
from decimal import Decimal as D
import json

rate = D(".0001")
same_contract = {"long": -D("10000") * rate, "short": D("10000") * rate}
unequal_net = -D("10000") * rate + D("6000") * rate
compounded = {str(leverage): (1 + leverage * D(".10")) * (1 - leverage * D(".09")) - 1
              for leverage in (D(1), D(2))}
price0, price1, price2 = D("100"), D("100.015"), D("100.03")
fee = D(".0001")  # Synthetic all-in rate per side, not an account fee quote.
rule_a = price1 - price0 - fee * (price0 + price1)
rule_b = price2 - price1 - fee * (price1 + price2)
netted = price2 - price0 - fee * (price0 + price2)
if sum(same_contract.values()) != 0 or unequal_net != -D("4000") * rate:
    raise ValueError("Signed funding conservation failed")
if compounded != {"1": D(".001"), "2": D("-.016")}:
    raise ValueError("Compound-return example failed")
if not (rule_a < 0 and rule_b < 0 and netted > 0):
    raise ValueError("Cost-aware ensemble counterexample failed")
if netted - rule_a - rule_b != 2 * fee * price1:
    raise ValueError("Avoided internal crossing cost does not reconcile")
print(json.dumps({"scope": "SYNTHETIC_NOT_A_TRADE", "same_contract_funding": {
    **{key: str(value) for key, value in same_contract.items()},
    "net": str(sum(same_contract.values()))}, "unequal_net_funding": str(unequal_net),
    "compound_return": {key: str(value) for key, value in compounded.items()},
    "sequential_rule_handoff": {"standalone_a_net": str(rule_a),
        "standalone_b_net": str(rule_b), "netted_frozen_ensemble_net": str(netted),
        "avoided_middle_sell_and_buy_cost": str(2 * fee * price1)},
    "assumptions": ["same contract, mark price and settlement instant for funding",
                    "predefined net returns, current-equity resizing, no liquidation in compound example",
                    "rule A holds one unit t0-t1; B holds one unit t1-t2; ensemble keeps one unit t0-t2",
                    "ensemble, prices and per-side cost pre-specified; no other costs in this algebraic example"]}, indent=2))
