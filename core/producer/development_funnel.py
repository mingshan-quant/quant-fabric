"""Development fine-work allocation and a fast, non-qualifying cost diagnostic.

Selection consumes the original bound block receipts, not BY's winner-only
handoff. It never rewrites trials, creates an economic qualification, or sends
an order. K is a per-dispatch allocation: mark consumed question IDs in the
existing consumer ledger and call again to drain the next distinct questions.

The optional middle screen uses the existing panel accounting implementation.
It reports that implementation's 1x sampled-model scope, not real fills or the
production executor. Missing evidence is UNKNOWN and does not become a new
development fine-screening gate.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
import time


SCHEMA = "QF_DEVELOPMENT_FINE_ALLOCATION_V1"
HEX = re.compile(r"[a-f0-9]{64}\Z")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _strict_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate_json_key")
        out[key] = value
    return out


def _bound_receipt(record):
    """record=(original blocks.jsonl row, original receipt bytes)."""
    line, raw = record
    if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != line.get("receipt_sha256"):
        raise ValueError("receipt_sha256")
    receipt = json.loads(raw, object_pairs_hook=_strict_object,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite_json")))
    for field in ("block_id", "spec", "input_fingerprint", "status"):
        if receipt.get(field) != line.get(field):
            raise ValueError("receipt_binding:" + field)
    status = line.get("status")
    statistical_wait = (status == "WAIT" and line.get("wait_reason") == "VERDICT_UNKNOWN"
                        and receipt.get("wait_reason") == "VERDICT_UNKNOWN"
                        and receipt.get("output", {}).get("schema") == "QF_ALPHA_FACTORY_V1"
                        and any(f.get("status") == "SCREENED" for f in receipt["output"].get("families", [])))
    if status != "DONE" and not statistical_wait:
        raise ValueError("receipt_not_completed_or_statistical_wait")
    if not HEX.fullmatch(str(line.get("block_id", ""))):
        raise ValueError("block_id")
    return line, receipt


def family_tail_score(row, family, planned_draws):
    """Conservative coordinate-vs-family-maximum randomisation tail bounds.

    Missing/unfinished draws count as possible exceedances in the upper bound.
    This is selection evidence within a frozen family, not global FDR or DSR.
    Without retained nulls, the original family's best-coordinate p bound is
    usable only for that exact best coordinate. Other coordinates stay UNKNOWN.
    """
    net, high = row.get("net_usdt"), row.get("net_usdt_high", row.get("net_usdt"))
    if not _number(net) or not _number(high) or high < net:
        return dict(status="UNKNOWN", reason="coordinate_net_bounds")
    null = family.get("null")
    if isinstance(null, list) and type(planned_draws) is int and planned_draws >= len(null) > 0:
        low_count, high_count = 0, planned_draws - len(null)
        for sample in null:
            if sample is None:
                high_count += 1
                continue
            lower, upper = sample if isinstance(sample, list) and len(sample) == 2 else (sample, sample)
            if not _number(lower) or not _number(upper) or upper < lower:
                return dict(status="UNKNOWN", reason="family_null_bounds")
            low_count += lower >= high
            high_count += upper >= net
        low, upper = (1 + low_count) / (planned_draws + 1), (1 + high_count) / (planned_draws + 1)
        return dict(status="BOUNDED", method="coordinate_against_family_maximum",
                    p_lower=low, p_upper=upper, score=1 - upper,
                    planned_draws=planned_draws, observed_draws=len(null), qualification="NOT_GRANTED")
    best = family.get("best") or {}
    if best.get("id") == row.get("id"):
        lower = family.get("p_low")
        upper = family.get("p_high")
        if _number(family.get("p")):
            if family.get("p_upper_bound") is True:
                lower = lower if _number(lower) else 0.0
                upper = upper if _number(upper) else family["p"]
            else:
                lower = upper = family["p"]
        if _number(lower) and _number(upper) and 0 <= lower <= upper <= 1:
            return dict(status="BOUNDED", method="original_best_family_tail",
                        p_lower=lower, p_upper=upper, score=1 - upper, qualification="NOT_GRANTED")
    return dict(status="UNKNOWN", reason="family_null_not_retained_for_coordinate",
                fallback="net_over_original_capital_order_only", qualification="NOT_GRANTED")


def select_for_fine(records, *, per_family_k, delivered=(), running=()):
    """Return legacy-compatible candidate fields plus explicit DEV provenance.

    Callers pass the currently selected family receipts (the existing
    family_results/bound_receipt_bytes functions remain the journal authority).
    Selection may include COMPLETE, nonredundant coordinates outside the old
    effective_ids/BY set. That fact is explicit; statistical counts are untouched.
    """
    if type(per_family_k) is not int or per_family_k < 1:
        raise ValueError("per_dispatch_k")
    consumed = set(delivered) | set(running)
    if any(not isinstance(q, str) or not HEX.fullmatch(q) for q in consumed):
        raise ValueError("consumer_question_identity")
    loaded, errors = [], []
    for record in records:
        try:
            loaded.append(_bound_receipt(record))
        except (ValueError, TypeError, KeyError) as error:
            errors.append(dict(reason=str(error)))
    loaded.sort(key=lambda item: (item[0].get("finished_utc", ""), item[0]["block_id"], item[0]["receipt_sha256"]))
    counts, groups, seen = Counter(), defaultdict(list), set()
    for line, receipt in loaded:
        spec, output = line["spec"], receipt.get("output", {})
        capital = spec.get("capital")
        if not _number(capital) or capital <= 0:
            errors.append(dict(block_id=line["block_id"], reason="original_capital"))
            continue
        families = {f["family"]: f for f in output.get("families", []) if isinstance(f, dict) and "family" in f}
        for row in output.get("rows", []):
            counts["observed_coordinates"] += 1
            qid = row.get("id")
            if not isinstance(qid, str) or not HEX.fullmatch(qid):
                counts["malformed_identity"] += 1
                continue
            if row.get("status") != "COMPLETE" or row.get("redundancy") != "NEW" or not _number(row.get("net_usdt")):
                counts["incomplete_or_redundant"] += 1
                continue
            if qid in consumed:
                counts["already_consumed_or_running"] += 1
                continue
            if qid in seen:
                counts["duplicate_scientific_question"] += 1
                continue
            family_name = row.get("family")
            if not isinstance(family_name, str) or not family_name or family_name not in families:
                counts["missing_family"] += 1
                continue
            if not isinstance(row.get("expr"), str) or type(row.get("rebalance")) is not int or row["rebalance"] < 1:
                counts["unsupported_export_shape"] += 1
                continue
            seen.add(qid)
            family = families[family_name]
            score = family_tail_score(row, family, output.get("draws"))
            candidate = dict(question_id=qid, expr=row["expr"], rebalance=row["rebalance"],
                quantile=row.get("quantile"), block_id=line["block_id"], family=family_name,
                p=line.get("p"), window=spec.get("window"), pool=spec.get("pool"),
                receipt_sha256=line["receipt_sha256"], net_usdt=row["net_usdt"],
                net_over_capital=row["net_usdt"] / capital, allocation_score=score,
                source="ORIGINAL_COMPLETE_COORDINATE", scope="DEVELOPMENT_FINE_ONLY",
                original_statistically_effective=qid in receipt.get("effective_ids", []),
                coarse_status=line["status"], coarse_wait_reason=line.get("wait_reason"),
                input_fingerprint=line["input_fingerprint"],
                original_family_survives_fdr=family.get("survives_fdr"), qualification="NOT_GRANTED")
            groups[family_name].append(candidate)
    for candidates in groups.values():
        candidates.sort(key=lambda row: (
            row["allocation_score"]["status"] == "UNKNOWN",
            row["allocation_score"].get("p_upper", 1), -row["net_over_capital"], row["question_id"]))
    current = []
    for rank in range(per_family_k):
        for family_name in sorted(groups):
            if rank < len(groups[family_name]):
                row = dict(groups[family_name][rank], family_rank=rank + 1, fine_priority=len(current) + 1)
                current.append(row)
    return dict(schema=SCHEMA, per_dispatch_k=per_family_k, qualification="NOT_GRANTED",
                current=current, remaining=sum(map(len, groups.values())) - len(current),
                candidates_per_family={name: len(values) for name, values in sorted(groups.items())},
                counts=dict(counts), receipt_errors=errors)


def _decimal(value):
    try:
        out = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("filter_number") from error
    if not out.is_finite() or out < 0:
        raise ValueError("filter_number")
    return out


def audit_order_filters(order_trace, symbols, filters_at):
    """Check the same engine's modeled trade amounts against caller-pinned filters.

    filters_at(symbol, time_ms) supplies the actual market-order LOT_SIZE/
    MIN_NOTIONAL filter selected from the exchange metadata valid at that point,
    with source_sha256 and valid_from_ms/valid_until_ms. No latest-to-past reuse.
    This does not round up orders, simulate rejected fills, or confer eligibility.
    """
    problems, checked = [], 0
    zero_orders = sum(order["quantity"] == 0 for order in order_trace)
    for order in order_trace:
        if order["quantity"] == 0:
            continue
        # A carried resize is already a net delta in the source engine. Its
        # conservative short close/reopen are two actual modeled legs, even at
        # the same clock; do not erase them after charging their two fees.
        symbol, at = symbols[order["column"]], order["time_ms"]
        try:
            f = filters_at(symbol, at)
            if not isinstance(f, dict) or not HEX.fullmatch(str(f.get("source_sha256", ""))):
                raise ValueError("filter_source")
            if not (type(f.get("valid_from_ms")) is int and type(f.get("valid_until_ms")) is int
                    and f["valid_from_ms"] <= at < f["valid_until_ms"]):
                raise ValueError("filter_point_in_time")
            quantity, price = _decimal(abs(order["quantity"])), _decimal(order["price"])
            step, minimum, notional = (_decimal(f[key]) for key in ("step_size", "min_qty", "min_notional"))
            if step <= 0 or price <= 0:
                raise ValueError("filter_positive_step_price")
            # Floats are research engine outputs. A tiny step-fraction tolerance
            # prevents binary representation noise being treated as a whole lot.
            units = quantity / step
            if abs(units - units.to_integral_value()) > Decimal("1e-9"):
                raise ValueError("quantity_precision_requires_native_replay")
            if quantity < minimum or quantity * price < notional:
                raise ValueError("below_minimum_order_requires_native_replay")
            if f.get("max_qty") is not None and quantity > _decimal(f["max_qty"]):
                raise ValueError("maximum_order_requires_native_replay")
            checked += 1
        except (ValueError, TypeError, KeyError, IndexError) as error:
            problems.append(dict(symbol=symbol, time_ms=at, reason=str(error)))
    return dict(status="PASS_MODEL_AMOUNTS" if not problems else "UNKNOWN", checked_orders=checked,
                zero_quantity_orders=zero_orders, modeled_trade_legs=len(order_trace),
                problems=problems, source="POINT_IN_TIME_EXCHANGE_FILTERS", qualification="NOT_GRANTED")


def middle_screen(ms, opn, close, qvol, funding, *, symbols, signal, available,
                  start, end, rebalance, quantile, capital, fee_bps, min_n,
                  cost_known, verified_settlement_marks, filters_at, fee_source):
    """Seconds-scale diagnostic using vec_panel_screen's real turnover branch.

    The caller freezes already-closed-bar signals and original market arrays.
    The fee is a frozen quoted/account schedule estimate, not a paid commission.
    Fee multiplier 2 is applied once to that quote inside the original engine.
    Filter mismatches leave model-only values visible, never executable PnL.
    No automatic reject/qualification decision is returned.
    """
    import numpy as np
    from tools import vec_panel_screen as V

    started = time.perf_counter()
    if (not _number(fee_bps) or fee_bps < 0 or not isinstance(fee_source, dict)
            or not HEX.fullmatch(str(fee_source.get("sha256", "")))):
        return dict(status="UNKNOWN", reason="fee_source", qualification="NOT_GRANTED")
    if cost_known is None or verified_settlement_marks is not True:
        return dict(status="UNKNOWN", reason="funding_coverage_or_settlement_marks", qualification="NOT_GRANTED")
    if len(symbols) != np.asarray(opn).shape[1] or len(set(symbols)) != len(symbols):
        raise ValueError("symbol_axis")
    stats, orders, pnl_trace = {}, [], []
    net, known, legs, periods, unknown, ruined = V.run(
        ms, opn, close, qvol, funding, kind="mom", L=1, skip=0, R=rebalance, q=quantile,
        start=start, end=end, capital=capital, fee_bps=2 * fee_bps, min_n=min_n,
        sig=signal, ok=available, cost_known=cost_known, verified_settlement_marks=True,
        fees=V.TURNOVER, stats=stats, trace=pnl_trace, order_trace=orders)
    filters = audit_order_filters(orders, symbols, filters_at)
    valid = net is not None and not unknown and filters["status"] == "PASS_MODEL_AMOUNTS"
    return dict(status="MODEL_COMPLETE" if valid else "UNKNOWN", qualification="NOT_GRANTED",
                executable_net_usdt=None, model_net_usdt=net, known_model_net_usdt=known,
                model_gross_usdt=stats.get("gross_usdt", 0.0),
                model_fees_usdt=stats.get("fees_usdt", 0.0),
                model_funding_paid_usdt=stats.get("funding_paid_usdt", 0.0),
                fee_multiplier=2, fee_source=fee_source, fee_kind="QUOTED_SCHEDULE_ESTIMATE_NOT_FILL",
                model=V.EXECUTION_MODEL, fee_model=V.TURNOVER, legs=legs, periods=periods,
                unknown_legs=unknown, ruined=ruined, filter_audit=filters,
                modeled_orders=len(orders), wall_seconds=time.perf_counter() - started)
