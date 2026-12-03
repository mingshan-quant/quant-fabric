#!/usr/bin/env python3
"""Offline closed-portfolio repricing; no network, account, or trading operations.

Schema cost_reprice_input/v1. Each candidate supplies BUY/SELL legs, an explicit
MID or EXECUTED price basis, complete signed funding and symbol-scoped observed
fee ratios. MID needs a bid/ask quote per leg; EXECUTED already embeds execution
cost in its prices. Missing required evidence remains UNKNOWN.
This computes an execution-cost estimate, never actual fill PnL or eligibility.
"""
import argparse
from collections import defaultdict
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path


class Missing(ValueError):
    pass


def num(value):
    try:
        x = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise Missing("non_decimal_or_missing_value")
    if not x.is_finite():
        raise Missing("non_finite_value")
    return x


def textnum(x):
    return format(x, "f")


def require_source(obj):
    if not isinstance(obj.get("source"), str) or not obj["source"].strip():
        raise Missing("missing_source")
    prefix = obj["source"].strip().upper().split(":", 1)[0].split()
    marker = prefix[0] if prefix else ""
    if marker in {"", "UNKNOWN", "MISSING", "N/A", "NA", "NONE", "NULL", "TBD", "TODO", "UNAVAILABLE", "NOT_PROVIDED"}:
        raise Missing("placeholder_source")


def index_unique(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        if ident in result:
            raise Missing("duplicate_" + key + ":" + str(ident))
        result[ident] = row
    return result


def reprice_candidate(candidate, fees, quotes, max_quote_age_ms):
    out = {"candidate_id": candidate.get("candidate_id"), "status": "UNKNOWN",
           "gross_price_pnl_usdt": None, "funding_net_usdt": None,
           "fee_2x_usdt": None, "half_spread_usdt": None, "net_usdt": None,
           "issues": [], "legs": [], "capital_budget_usdt": candidate.get("capital_budget_usdt")}
    try:
        require_source(candidate)
        price_basis = candidate.get("price_basis")
        if price_basis not in ("MID", "EXECUTED"):
            raise Missing("price_basis_must_be_explicit_MID_or_EXECUTED")
        out["price_basis"] = price_basis
        if candidate.get("funding_coverage_complete") is not True:
            raise Missing("funding_coverage_incomplete")
        if num(candidate["capital_budget_usdt"]) <= 0:
            raise Missing("nonpositive_capital_budget")
        legs = candidate["legs"]
        if not legs:
            raise Missing("no_legs")
        index_unique(legs, "leg_id")
        position = defaultdict(Decimal)
        gross = Decimal(0)
        fee_total = Decimal(0)
        spread_total = Decimal(0)
        for leg in legs:
            require_source(leg)
            symbol = leg["symbol"]
            qty, price = num(leg["quantity"]), num(leg["price"])
            if qty <= 0 or price <= 0 or leg["side"] not in ("BUY", "SELL"):
                raise Missing("invalid_execution_leg:" + leg["leg_id"])
            sign = Decimal(1) if leg["side"] == "BUY" else Decimal(-1)
            notional = qty * price
            position[symbol] += sign * qty
            gross -= sign * notional
            detail = {"leg_id": leg["leg_id"], "symbol": symbol,
                      "notional_usdt": textnum(notional), "fee_2x_usdt": None,
                      "full_spread_bps": None, "half_spread_usdt": None, "issues": []}
            execution_price = price if price_basis == "EXECUTED" else None
            try:
                if price_basis == "EXECUTED":
                    detail.update(half_spread_usdt="0", spread_already_embedded=True,
                                  spread_diagnostic="optional_quote_not_added_to_fill_PnL")
                else:
                    if leg.get("liquidity") != "TAKER":
                        raise Missing("MID_crossing_model_requires_TAKER")
                    quote = quotes[leg["quote_id"]]
                    require_source(quote)
                    if quote.get("symbol") != symbol:
                        raise Missing("quote_symbol_mismatch")
                    if quote.get("kind") != "HISTORICAL_MATCHED":
                        raise Missing("snapshot_is_not_historical_matched_quote")
                    age = int(leg["timestamp_ms"]) - int(quote["timestamp_ms"])
                    if age < 0 or age > max_quote_age_ms:
                        raise Missing("quote_future_or_stale")
                    bid, ask = num(quote["bid"]), num(quote["ask"])
                    if bid <= 0 or ask < bid:
                        raise Missing("invalid_bid_ask")
                    mid = (ask + bid) / 2
                    if price != mid:
                        raise Missing("MID_leg_price_must_equal_quote_mid")
                    execution_price = ask if leg["side"] == "BUY" else bid
                    cost = qty * abs(execution_price - mid)
                    detail.update(full_spread_bps=textnum((ask - bid) / mid * 10000),
                                  half_spread_usdt=textnum(cost), quote_age_ms=age,
                                  quote_source=quote["source"])
                    spread_total += cost
            except (KeyError, ValueError) as e:
                detail["issues"].append("spread:" + str(e))
            try:
                observed = fees[leg["fee_observation_id"]]
                require_source(observed)
                if observed.get("symbol") != symbol:
                    raise Missing("fee_symbol_scope_mismatch")
                if observed.get("liquidity") != leg.get("liquidity") or observed.get("liquidity") not in ("TAKER", "MAKER"):
                    raise Missing("fee_liquidity_scope_mismatch")
                paid, observed_notional = num(observed["fee_usdt"]), num(observed["notional_usdt"])
                if paid < 0 or observed_notional <= 0:
                    raise Missing("invalid_observed_fee_ratio")
                if execution_price is None:
                    raise Missing("fee_execution_notional_unknown_without_valid_quote")
                rate = paid / observed_notional
                fee_notional = qty * execution_price
                cost = fee_notional * rate * 2
                detail.update(observed_fee_bps=textnum(rate * 10000),
                              stressed_fee_bps=textnum(rate * 20000), fee_2x_usdt=textnum(cost),
                              fee_notional_usdt=textnum(fee_notional),
                              fee_price_basis="EXECUTED" if price_basis == "EXECUTED" else "BUY_ASK_OR_SELL_BID", 
                              fee_source=observed["source"])
                fee_total += cost
            except (KeyError, Missing) as e:
                detail["issues"].append("fee:" + str(e))
            out["legs"].append(detail)
            out["issues"].extend(leg["leg_id"] + ":" + e for e in detail["issues"])
        unclosed = {s: textnum(q) for s, q in position.items() if q != 0}
        if unclosed:
            raise Missing("unclosed_inventory:" + json.dumps(unclosed, sort_keys=True))
        out["gross_price_pnl_usdt"] = textnum(gross)
        funding = Decimal(0)
        funding_events = candidate["funding_events"]
        index_unique(funding_events, "event_id")
        for event in funding_events:
            require_source(event)
            if event.get("symbol") not in position:
                raise Missing("funding_symbol_outside_candidate")
            # Signed original cash flow is kept once. Its position/time allocation
            # must already have been verified by the frozen source evaluator.
            funding += num(event["signed_cashflow_usdt"])
        out["funding_net_usdt"] = textnum(funding)
        if not any(x.startswith("fee:") for leg in out["legs"] for x in leg["issues"]):
            out["fee_2x_usdt"] = textnum(fee_total)
        if not any(x.startswith("spread:") for leg in out["legs"] for x in leg["issues"]):
            out["half_spread_usdt"] = textnum(spread_total)
        if not out["issues"]:
            out.update(status="COMPLETE_COST_ESTIMATE", net_usdt=textnum(gross + funding - fee_total - spread_total))
    except (KeyError, ValueError, TypeError) as e:
        out["issues"].append(str(e))
    return out


def run(doc):
    if doc.get("schema") != "cost_reprice_input/v1":
        raise ValueError("schema_mismatch")
    candidates = doc["candidates"]
    index_unique(candidates, "candidate_id")
    if len(candidates) != doc["expected_candidate_count"]:
        raise ValueError("missing_or_extra_candidate_denominator")
    fees = index_unique(doc["fee_observations"], "observation_id")
    quotes = index_unique(doc["quotes"], "quote_id")
    if type(doc["max_quote_age_ms"]) is not int or doc["max_quote_age_ms"] < 0:
        raise ValueError("invalid_explicit_quote_age_contract")
    with localcontext() as ctx:
        ctx.prec = 40
        results = [reprice_candidate(c, fees, quotes, doc["max_quote_age_ms"]) for c in candidates]
        complete = [r for r in results if r["status"] == "COMPLETE_COST_ESTIMATE"]
        positive = sum(num(r["net_usdt"]) > 0 for r in complete)
        unknown = len(results) - len(complete)
        best = max(complete, key=lambda x: num(x["net_usdt"])) if complete else None
        budgets = {str(c.get("capital_budget_usdt")) for c in candidates}
        return {"schema": "cost_reprice_output/v1", "experiment_id": doc.get("experiment_id"),
                "fee_multiplier": 2, "spread_convention": "MID:one_half_spread_per_leg;EXECUTED:already_embedded_no_extra_deduction",
                "funding_convention": "original_signed_cashflows_kept_once",
                "fee_notional_convention": "quantity_times_EXECUTED_price_or_modeled_BUY_ask_SELL_bid",
                "impact_and_unfilled_orders": "NOT_ESTIMATED; top_of_book_crossing_is_only_a_cost_component_model",
                "denominator": len(results), "complete_candidates": len(complete), "unknown_candidates": unknown,
                "positive_known_lower_bound": positive, "positive_possible_upper_bound": positive + unknown,
                "positive_count": positive if unknown == 0 else None,
                "best_definition": "maximum_net_USDT_across_all_provided_candidates; unknown_if_any_provided_candidate_unknown",
                "provenance_validation": {
                    "source_authenticity": "UPSTREAM_CALLER_ATTESTED; local_check_only_nonempty_nonplaceholder_locator",
                    "frozen_candidate_ID_coverage": "UPSTREAM_CALLER_ATTESTED; expected_count_checks_length_only_not_set_membership",
                    "funding_coverage": "UPSTREAM_CALLER_ATTESTED; complete_flag_and_signed_cashflows_not_independently_verified"
                },
                "best_candidate_id": best["candidate_id"] if best and unknown == 0 else None,
                "best_net_usdt": best["net_usdt"] if best and unknown == 0 else None,
                "best_known_candidate_id": best["candidate_id"] if best else None,
                "best_known_net_usdt": best["net_usdt"] if best else None,
                "same_stated_capital_budget": len(budgets) == 1,
                "risk_adjusted_comparability": "UNKNOWN; same_budget_does_not_prove_same_exposure_or_risk",
                "qualification": "NOT_EVALUATED", "candidates": results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.input.read_bytes()
    output = run(json.loads(raw))
    output["input_sha256"] = hashlib.sha256(raw).hexdigest()
    output["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: output[k] for k in ("denominator", "complete_candidates", "unknown_candidates", "positive_count", "best_net_usdt")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
