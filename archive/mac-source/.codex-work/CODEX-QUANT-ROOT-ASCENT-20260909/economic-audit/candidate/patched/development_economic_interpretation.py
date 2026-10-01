"""Development-only interpretation; no I/O, task dispatch, or acceptance authority."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

VERSION = "development_economic_interpretation_v1"
PERCENT_VERSION = "native_pct_or_ratio_times_100_v1"
NATIVE_TOLERANCE = Decimal("0.0000001")  # Existing cashflow_evidence_v1 contract.
SAMPLE_CLASS = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def number(value, *, decimal_string=False):
    if isinstance(value, bool) or value is None or (decimal_string and not isinstance(value, str)):
        raise ValueError("finite_decimal_required")
    text = str(value)
    if len(text) > 128:
        raise ValueError("decimal_too_long")
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("finite_decimal_required") from exc
    if not result.is_finite() or (result and (result.adjusted() > 96 or result.adjusted() < -96)):
        raise ValueError("finite_bounded_decimal_required")
    return result


def decimal_text(value):
    text = format(value, "f")
    return "0" if value == 0 else text.rstrip("0").rstrip(".") if "." in text else text


def development_scope(params):
    return bool(
        isinstance(params, dict) and params.get("research_only") is True
        and params.get("candidate_stage") in {"discovery", "development", "developmental"}
        and not params.get("oos_timerange") and not params.get("forward_timerange")
        and params.get("evidence_authority_class", SAMPLE_CLASS) == SAMPLE_CLASS
    )


def interpreted_percentage(structured):
    # An old derived percent without its native source cannot be safely repaired.
    native = structured.get("native_profit_fields")
    if not isinstance(native, dict):
        return {"status": "UNKNOWN_NATIVE_SOURCE", "value": None}
    try:
        with localcontext() as ctx:
            ctx.prec = 128
            if native.get("profit_total_pct") is not None:
                value, source = number(native["profit_total_pct"]), "native_profit_total_pct"
            elif native.get("profit_total") is not None:
                value, source = number(native["profit_total"]) * 100, "native_profit_total_ratio_times_100"
            else:
                return {"status": "UNKNOWN_NATIVE_SOURCE", "value": None}
        return {"status": "RESOLVED", "value": decimal_text(value), "source": source,
                "semantics_version": PERCENT_VERSION}
    except ValueError:
        return {"status": "INVALID_NATIVE_SOURCE", "value": None}


def validated_cashflow(structured, params=None):
    """Consume the exact producer contract, not a status-string-only assertion.

    This checks custody/aggregate consistency. It is not a second implementation
    of per-trade native arithmetic and does not prove funding history completeness.
    """
    cash = structured.get("trade_cashflow_evidence")
    if not isinstance(cash, dict) or cash.get("schema") != "cashflow_evidence_v1":
        raise ValueError("cashflow_missing_or_schema")
    if cash.get("status") != "VALID" or cash.get("valid") is not True or cash.get("complete") is not True:
        raise ValueError("cashflow_not_valid_complete")
    if cash.get("evidence_class") != "development" or cash.get("independent_acceptance") is not False:
        raise ValueError("cashflow_authority_scope")
    if cash.get("oos_promotion_eligible") is not False or cash.get("live_trading_authorized") is not False:
        raise ValueError("cashflow_authority_scope")
    sha = cash.get("canonical_sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("cashflow_hash_missing")
    if digest({k: v for k, v in cash.items() if k != "canonical_sha256"}) != sha:
        raise ValueError("cashflow_hash_mismatch")
    contract = cash.get("contract")
    if not isinstance(contract, dict) or digest(contract) != cash.get("contract_sha256"):
        raise ValueError("cashflow_contract_hash_mismatch")
    if params is not None:
        if params.get("require_trade_cashflows") is not True:
            raise ValueError("cashflow_not_requested")
        if digest(params.get("cashflow_evidence_contract")) != cash.get("contract_sha256"):
            raise ValueError("cashflow_task_contract_mismatch")
        if number(params.get("fee")) != number(contract.get("fee_rate_per_leg")):
            raise ValueError("cashflow_task_fee_mismatch")
        if any(number(params.get("slippage_assumption")) != number(contract["slippage"][leg])
               for leg in ("open_rate", "close_rate")):
            raise ValueError("cashflow_task_slippage_mismatch")
    count = cash.get("count") or {}
    declared = structured.get("total_trades")
    if type(declared) is not int or not 0 <= declared <= 10000:
        raise ValueError("cashflow_trade_count_invalid")
    if any(type(count.get(k)) is not int or count[k] != declared for k in ("observed", "declared", "emitted")):
        raise ValueError("cashflow_trade_count_mismatch")
    if not isinstance(cash.get("trades"), list) or len(cash["trades"]) != declared:
        raise ValueError("cashflow_trade_table_incomplete")
    if not isinstance(cash.get("transactions"), list) or len(cash["transactions"]) != declared * 5:
        raise ValueError("cashflow_transactions_incomplete")
    if count.get("transactions") != declared * 5:
        raise ValueError("cashflow_transactions_count")
    if cash.get("errors") != [] or (cash.get("reconciliation") or {}).get("all_trades_agree") is not True:
        raise ValueError("cashflow_reconciliation_invalid")
    if (cash.get("reconciliation") or {}).get("aggregate_agrees") is not True:
        raise ValueError("cashflow_reconciliation_invalid")
    totals = cash.get("totals")
    if not isinstance(totals, dict):
        raise ValueError("cashflow_totals_missing")
    keys = ("price_pnl", "funding_pnl", "fees", "slippage_cost", "native_profit_abs",
            "net_after_slippage", "stress_net", "open_notional", "close_notional",
            "stress_slippage_open", "stress_slippage_close", "stress_additional_fee", "stress_adverse_funding")
    with localcontext() as ctx:
        ctx.prec = 128
        values = {k: number(totals.get(k), decimal_string=True) for k in keys}
        for k in keys[2:4] + keys[7:]:
            if values[k] < 0:
                raise ValueError("cashflow_negative_cost_or_notional")
        native = number(structured.get("profit_total_abs"))
        if number(cash.get("native_profit_abs_tolerance")) != NATIVE_TOLERANCE:
            raise ValueError("cashflow_tolerance_contract")
        for other in (number(cash.get("native_profit_total_abs")), values["native_profit_abs"],
                      values["price_pnl"] + values["funding_pnl"] - values["fees"]):
            if abs(native - other) > NATIVE_TOLERANCE:
                raise ValueError("cashflow_native_profit_mismatch")
        if not declared and (native != 0 or any(values.values())):
            raise ValueError("cashflow_zero_trade_nonzero_totals")
        if values["net_after_slippage"] != values["native_profit_abs"] - values["slippage_cost"]:
            raise ValueError("cashflow_baseline_net_mismatch")
        stress_cost = sum(values[k] for k in keys[9:])
        if values["stress_net"] != values["native_profit_abs"] - stress_cost:
            raise ValueError("cashflow_stress_net_mismatch")
        expected_fee = (values["open_notional"] + values["close_notional"]) * number(contract["fee_rate_per_leg"])
        expected_slip = sum(values[k] * number(contract["slippage"][leg]) for k, leg in
                            (("open_notional", "open_rate"), ("close_notional", "close_rate")))
        if values["fees"] != expected_fee or values["slippage_cost"] != expected_slip:
            raise ValueError("cashflow_baseline_cost_contract_mismatch")
        stress = contract["preregistered_stress"]
        expected_stress = {
            "stress_slippage_open": values["open_notional"] * number(stress["open_slippage_rate"]),
            "stress_slippage_close": values["close_notional"] * number(stress["close_slippage_rate"]),
            "stress_additional_fee": (values["open_notional"] + values["close_notional"]) * number(stress["additional_fee_rate"]),
            "stress_adverse_funding": values["open_notional"] * number(stress["adverse_funding_rate_once"]),
        }
        if any(values[k] != expected for k, expected in expected_stress.items()):
            raise ValueError("cashflow_stress_contract_mismatch")
    return {"status": "VALID", "canonical_sha256": sha, "contract_sha256": cash["contract_sha256"],
            "count": declared, "totals": deepcopy(totals), "native_profit_total_abs": cash["native_profit_total_abs"],
            "validity_scope": cash.get("validity_scope"), "independent_acceptance": False}


def cashflow_branch(cash):
    summary = validated_cashflow({"trade_cashflow_evidence": cash,
        "total_trades": (cash.get("count") or {}).get("declared"),
        "profit_total_abs": cash.get("native_profit_total_abs")})
    with localcontext() as ctx:
        ctx.prec = 128
        t = summary["totals"]
        price, carry = abs(number(t["price_pnl"])), abs(number(t["funding_pnl"]))
        costs = number(t["fees"]) + number(t["slippage_cost"])
        # Exactly Main's existing branch rule, including its equality case.
        return "PRICE_RISK_DOMINATES" if price > carry + costs else "COST_OR_CARRY_DOMINATES"


def interpretation(structured, params, status, gate, continuity, index_row, document):
    if not development_scope(params):
        return {}
    count = structured.get("total_trades")
    minimum = (gate or {}).get("gates", {}).get("minimum_trades")
    if minimum is None:
        minimum = (params.get("success_gates") or {}).get("minimum_trades", 30)
    sample = "MISSING" if count is None else "NO_SAMPLE" if count == 0 else "THIN_SAMPLE" if count < int(minimum) else "SAMPLE_PRESENT"
    cash = {"status": "NOT_REQUESTED"}
    if params.get("require_trade_cashflows") is True:
        try:
            cash = validated_cashflow(structured, params)
        except (ValueError, TypeError, KeyError) as exc:
            cash = {"status": "INVALID", "reason": str(exc)}
    classification = "DEVELOPMENT_OBSERVATION"
    if continuity.get("passed") is False:
        classification = "DEVELOPMENT_DATA_INCONCLUSIVE"
    elif cash["status"] == "INVALID":
        classification = "DEVELOPMENT_CASHFLOW_INCONCLUSIVE"
    elif sample != "SAMPLE_PRESENT":
        classification = "DEVELOPMENT_" + sample
    elif cash["status"] == "VALID":
        classification = "DEVELOPMENT_VALID_CASHFLOW"
    evidence_id = index_row.get("evidence_id") or document.get("evidence_id")
    result = {
        "version": VERSION, "classification": classification, "sample_status": sample,
        "verdict": status, "percentage": interpreted_percentage(structured), "cashflow": cash,
        "criteria_checks_unchanged": deepcopy(gate), "source_evidence_id": evidence_id,
        "source_document_evidence_id": document.get("evidence_id"),
        "source_content_sha256": index_row.get("content_sha256"),
        "source_task_id": index_row.get("task_id") or document.get("task_id"),
        "source_evidence_ref": index_row.get("stored_as"),
        "independent_economic_evidence": False, "formal_acceptance": False,
        "oos_promotion_eligible": False, "live_trading_authorized": False,
    }
    result["interpretation_id"] = digest(result)
    return result


def needs_successor(previous, proposed, index_row):
    """Same source evidence, changed interpretation, never a new execution."""
    current = proposed.get("development_economic_interpretation")
    if not previous or not current or previous.get("development_interpretation_version") == VERSION:
        return False
    if previous.get("source_task_id") != index_row.get("task_id") or previous.get("content_sha256") != index_row.get("content_sha256"):
        return False
    changed_verdict = previous.get("verdict") != proposed.get("verdict")
    pct = current["percentage"]
    changed_pct = pct["status"] == "RESOLVED" and (
        previous.get("profit_total_pct") is None or number(previous["profit_total_pct"]) != number(pct["value"]))
    return bool(changed_verdict or changed_pct or current["cashflow"]["status"] != "NOT_REQUESTED")
