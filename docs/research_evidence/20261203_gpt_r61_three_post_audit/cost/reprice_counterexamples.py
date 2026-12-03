#!/usr/bin/env python3
"""Clearly synthetic accounting counterexamples; no market-profit claims."""
import copy
import json
from pathlib import Path
from decimal import Decimal
from cost_reprice import run

ROOT = Path(__file__).resolve().parent
SOURCE = "SYNTHETIC_ACCOUNTING_FIXTURE_NOT_MARKET_EVIDENCE"


def fixture():
    fees = [{"observation_id": "fee", "symbol": "BTCUSDT", "liquidity": "TAKER",
             "fee_usdt": "0.05", "notional_usdt": "100", "source": SOURCE}]
    quotes = [{"quote_id": "q1", "symbol": "BTCUSDT", "timestamp_ms": 1000,
               "bid": "99.9", "ask": "100.1", "kind": "HISTORICAL_MATCHED", "source": SOURCE},
              {"quote_id": "q2", "symbol": "BTCUSDT", "timestamp_ms": 2000,
               "bid": "99.9", "ask": "100.1", "kind": "HISTORICAL_MATCHED", "source": SOURCE}]
    leg = {"symbol": "BTCUSDT", "quantity": "1", "price": "100", "liquidity": "TAKER",
           "fee_observation_id": "fee", "source": SOURCE}
    candidates = []
    for name, funding in (("weekly", "0.5"), ("staggered", "0"), ("daily", "-0.1")):
        candidates.append({"candidate_id": name, "capital_budget_usdt": "100", "price_basis": "MID",
                           "funding_coverage_complete": True, "source": SOURCE,
                           "legs": [dict(leg, leg_id="entry", side="BUY", timestamp_ms=1000, quote_id="q1"),
                                    dict(leg, leg_id="exit", side="SELL", timestamp_ms=2000, quote_id="q2")],
                           "funding_events": [{"event_id": "f1", "symbol": "BTCUSDT", "timestamp_ms": 1500,
                                               "signed_cashflow_usdt": funding, "source": SOURCE}]})
    return {"schema": "cost_reprice_input/v1", "experiment_id": "SYNTHETIC_THREE_SCHEMES",
            "expected_candidate_count": 3, "max_quote_age_ms": 0,
            "fee_observations": fees, "quotes": quotes, "candidates": candidates}


def main():
    d = fixture()
    result = run(d)
    checks = []
    assert result["positive_count"] == 1 and result["denominator"] == 3
    assert Decimal(result["best_net_usdt"]) == Decimal("0.1")
    assert Decimal(result["candidates"][0]["fee_2x_usdt"]) == Decimal("0.2")
    assert Decimal(result["candidates"][0]["half_spread_usdt"]) == Decimal("0.2")
    checks.append("MID: half spread once per leg, fee2x once, signed funding preserved; 1/3 positive best +0.1")
    nofund = copy.deepcopy(d)
    nofund["candidates"][0]["funding_events"][0]["signed_cashflow_usdt"] = "0"
    assert Decimal(run(nofund)["candidates"][0]["net_usdt"]) == Decimal("-0.4")
    checks.append("funding matters: removing +0.5 would wrongly flip +0.1 to -0.4")
    executed = copy.deepcopy(d)
    for candidate in executed["candidates"]:
        candidate["price_basis"] = "EXECUTED"
        candidate["legs"][0]["price"] = "100.1"
        candidate["legs"][1]["price"] = "99.9"
    executed["quotes"] = []
    er = run(executed)
    assert Decimal(er["candidates"][0]["half_spread_usdt"]) == 0
    assert Decimal(er["candidates"][0]["net_usdt"]) == Decimal("0.1")
    checks.append("EXECUTED: bid/ask already embedded, missing quote does not double-charge or block accounting")
    missing = copy.deepcopy(d)
    del missing["candidates"][0]["legs"][0]["quote_id"]
    mr = run(missing)
    assert mr["unknown_candidates"] == 1 and mr["positive_count"] is None and mr["best_net_usdt"] is None
    checks.append("missing MID spread keeps full denominator 3 and total count/best UNKNOWN")
    mismatch = copy.deepcopy(d)
    mismatch["fee_observations"][0]["symbol"] = "ETHUSDT"
    assert run(mismatch)["unknown_candidates"] == 3
    checks.append("ETH observed fee cannot fill BTC fee scope")
    snapshot = copy.deepcopy(d)
    snapshot["quotes"][0]["kind"] = "CURRENT_SNAPSHOT"
    assert run(snapshot)["unknown_candidates"] == 3
    checks.append("current bookTicker cannot stand in for historical matched quote")
    future = copy.deepcopy(d)
    future["quotes"][0]["timestamp_ms"] = 1001
    assert run(future)["unknown_candidates"] == 3
    checks.append("future quote is rejected")
    wrong_mid = copy.deepcopy(d)
    wrong_mid["quotes"][0]["ask"] = "100.3"
    assert run(wrong_mid)["unknown_candidates"] == 3
    checks.append("leg MID cannot silently use a quote centered on a different price")
    uneven = copy.deepcopy(d)
    uneven["quotes"][0].update(bid="99", ask="101")
    ur = run(uneven)["candidates"][0]
    assert Decimal(ur["fee_2x_usdt"]) == Decimal("0.2009")
    assert Decimal(ur["half_spread_usdt"]) == Decimal("1.1")
    checks.append("MID modeled fee notional uses BUY ask 101 and SELL bid 99.9, not two 100 mids")
    unclosed = copy.deepcopy(d)
    unclosed["candidates"][0]["legs"][1]["quantity"] = "0.5"
    assert run(unclosed)["candidates"][0]["status"] == "UNKNOWN"
    checks.append("partially open inventory cannot be called closed PnL")
    incomplete = copy.deepcopy(d)
    incomplete["candidates"].pop()
    try:
        run(incomplete)
        raise AssertionError("lost denominator accepted")
    except ValueError as exc:
        assert str(exc) == "missing_or_extra_candidate_denominator"
    checks.append("missing candidate fails denominator instead of shrinking it")
    placeholder = copy.deepcopy(d)
    for value in ("UNKNOWN", " missing ", "UNKNOWN: not yet retrieved"):
        placeholder["fee_observations"][0]["source"] = value
        assert run(placeholder)["unknown_candidates"] == 3
    checks.append("obvious UNKNOWN/MISSING source placeholders are rejected")
    replaced = copy.deepcopy(d)
    replaced["candidates"][0]["candidate_id"] = "another_supplied_candidate"
    rr = run(replaced)
    assert rr["best_candidate_id"] == "another_supplied_candidate"
    assert "all_provided_candidates" in rr["best_definition"]
    assert "length_only_not_set_membership" in rr["provenance_validation"]["frozen_candidate_ID_coverage"]
    checks.append("same-count replaced ID is only a supplied-candidate calculation; frozen ID-set proof remains upstream")
    (ROOT / "synthetic_input.json").write_text(json.dumps(d, indent=2) + "\n")
    (ROOT / "synthetic_output.json").write_text(json.dumps(result, indent=2) + "\n")
    out = {"scope": "SYNTHETIC_ONLY", "passed": len(checks), "checks": checks}
    (ROOT / "reprice_counterexamples_results.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
