"""Public data feasibility only. No account access, orders or performance claim."""
import json
from decimal import Decimal
from pathlib import Path
root = Path(__file__).resolve().parent
raw = json.loads((root / "carry_public_raw.json").read_text())
p = raw["protocol"]
output = {"scope": "settled funding / fee-only feasibility, not a complete strategy result",
          "input_window_ms": [p["history_start_ms"], p["history_end_ms"]],
          "actual_account_fees": "UNKNOWN", "future_funding": "UNKNOWN",
          "execution_basis": "UNKNOWN: asynchronous BBO", "symbols": []}
for symbol in p["symbols"]:
    rows = raw["funding"][symbol]
    assert rows and all(row["symbol"] == symbol and
        p["history_start_ms"] <= row["fundingTime"] <= p["history_end_ms"] for row in rows)
    assert len({row["fundingTime"] for row in rows}) == len(rows)
    rate_bp = sum(Decimal(row["fundingRate"]) * 10000 for row in rows)
    cash = sum(Decimal(row["fundingRate"]) * Decimal(row["markPrice"]) for row in rows)
    scenarios = []
    for spot, future in [(Decimal("10"), Decimal("5")), (Decimal("2"), Decimal("2"))]:
        roundtrip = 2 * (spot + future)
        scenarios.append({"illustrative_spot_fee_bp_per_fill": str(spot),
            "illustrative_future_fee_bp_per_fill": str(future),
            "two_leg_roundtrip_fee_bp": str(roundtrip),
            "double_fee_bp": str(2 * roundtrip),
            "sum_historical_funding_covers_fee_only": bool(rate_bp > roundtrip)})
    output["symbols"].append({"symbol": symbol, "settlements": len(rows),
        "sum_historical_rates_bp": str(rate_bp),
        "funding_cash_for_one_base_unit_held_at_all_settlements": str(cash),
        "fee_scenarios": scenarios})
output["interpretation"] = (
    "The observed rate sum does not cover either illustrative two-leg round-trip fee hurdle. "
    "Rate sums are a normalized feasibility screen, not realized return on capital. "
    "A real fixed-unit hedge uses each settlement mark, basis PnL, both entry/exit prices, "
    "actual account fees, slippage, collateral/financing and execution constraints. "
    "No extrapolation of this history to future funding, no rejection of all carry mechanisms.")
(root / "carry_result.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
print(json.dumps(output, ensure_ascii=False))
