"""Exact under the frozen null model; scores are a decision fixture, not simulations."""
import csv
import hashlib
import json
from decimal import Decimal, getcontext
from pathlib import Path

root = Path(__file__).resolve().parent
protocol_bytes = (root / "frozen_protocol.json").read_bytes()
fixture_bytes = (root / "raw_executions.csv").read_bytes()
protocol = json.loads(protocol_bytes)
getcontext().prec = 160
one = Decimal(1)
alpha = Decimal(protocol["per_test_alpha"])
family_alpha = Decimal(protocol["family_alpha"])

def at_least_one(p, k):
    return one - (one - p) ** k

def display(value):
    return str(value.quantize(Decimal("0.000000000001")))

def assess(k, minimum):
    adjusted = at_least_one(minimum, k)
    return {
        "assumed_independent_units": k,
        "implied_FWER_at_unadjusted_0_05": display(at_least_one(alpha, k)),
        "minimum_p_adjusted_for_assumed_units": display(adjusted),
        "reject_global_null_at_demonstration_family_alpha": adjusted <= family_alpha,
    }

def run_case(rows):
    mature = [r for r in rows if r["matures_utc"] <= protocol["as_of_utc"]]
    pending = [r for r in rows if r["matures_utc"] > protocol["as_of_utc"]]
    assert all(r["p_value"] for r in mature)
    assert all(r["p_value"] == "" for r in pending)
    evidence = {}
    unit_scores = {}
    for r in mature:
        key = (r["version"], r["input"], r["evidence"])
        p = Decimal(r["p_value"])
        assert evidence.setdefault(key, p) == p
        assert unit_scores.setdefault(r["null_unit"], p) == p
    minimum = min(unit_scores.values())
    proposed = {"leaderboard_only": 1, "execution_count": len(mature),
                "known_null_dependence": len(unit_scores)}
    return {
        "ledger_rows": len(rows), "completed_scored": len(mature),
        "future_due_pending": len(pending), "pending_counted_as_failures": 0,
        "operational_retries": len(mature) - len(evidence),
        "prespecified_null_units_observed": len(unit_scores),
        "minimum_p_fixture": str(minimum),
        "actual_FWER_unadjusted_under_frozen_model": display(at_least_one(alpha, len(unit_scores))),
        "methods": {method: assess(k, minimum) for method, k in proposed.items()},
    }

with (root / "raw_executions.csv").open(encoding="utf-8", newline="") as stream:
    rows = list(csv.DictReader(stream))
cases = {case: run_case([r for r in rows if r["case"] == case])
         for case in ("repeated_100", "independent_100")}
for case, expected_units, expected_retries in [("repeated_100", 1, 99), ("independent_100", 100, 0)]:
    result = cases[case]
    assert (result["ledger_rows"], result["completed_scored"], result["future_due_pending"]) == (101, 100, 1)
    assert result["minimum_p_fixture"] == "0.012"
    assert result["prespecified_null_units_observed"] == expected_units
    assert result["operational_retries"] == expected_retries
    assert result["methods"]["known_null_dependence"]["reject_global_null_at_demonstration_family_alpha"] == (expected_units == 1)
    assert result["methods"]["leaderboard_only"]["reject_global_null_at_demonstration_family_alpha"] is True
    assert result["methods"]["execution_count"]["reject_global_null_at_demonstration_family_alpha"] is False
assert cases["repeated_100"]["actual_FWER_unadjusted_under_frozen_model"] == display(alpha)
assert Decimal(cases["independent_100"]["actual_FWER_unadjusted_under_frozen_model"]) > Decimal("0.99")
print(json.dumps({
    "design": protocol["design"], "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
    "raw_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
    "exact_formula": "1-(1-p)^k", "numeric_display": "rounded to 12 decimal places",
    "cases": cases, "frozen_checks": "pass",
}, indent=2))
