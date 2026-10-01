"""Pure, bounded paired development cashflows; optional local subprocess CLI.

Decimal input validation and canonical encoding reuse qf_research_cashflow.
Nonterminating decimal quotients remain exact fractions, never rounded amounts.
This is NEW_EXECUTION_SEMANTICS, not a native Freqtrade export or admission gate.
"""

import hashlib
import json
import math
import time
from decimal import Decimal
from fractions import Fraction

from qf_research_cashflow import (
    CashflowError, _decimal_text, _integer, _number, _require, _text,
    _unique_object, _validate_tree, _invalid_constant, canonical_bytes,
)

SCHEMA = "qf_paired_calibration_bundle_v1"
RESULT_SCHEMA = "qf_paired_calibration_result_v1"
SEMANTICS = "fixed_reference_quantity_adverse_fills_entry_exclusive_exit_inclusive_v1"
MAX_BYTES = 8 * 1024 * 1024
MAX_COMPONENT_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 32 * 1024 * 1024
MAX_EVENTS = 256
MAX_BARS = 10000
MAX_BITS = 8192
MAX_DURATION_SECONDS = 1800
MAX_MS = 4102444800000
AMOUNTS = ("gross_reference", "gross_filled", "slippage_cost", "entry_fee",
           "exit_fee", "fees", "funding", "net")


def _check_deadline(deadline):
    _require(type(deadline) in (int, float) and math.isfinite(deadline),
             "deadline_required", "deadline")
    _require(time.monotonic() < deadline, "deadline_exceeded", "deadline")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hash(value, field):
    _require(isinstance(value, str) and len(value) == 64
             and all(c in "0123456789abcdef" for c in value), "invalid_sha256", field)
    return value


def _keys(value, required, field):
    _require(type(value) is dict and set(value) == set(required.split()),
             "schema_fields_mismatch", field)


def _timestamp(value, field):
    return _integer(value, field, 0, MAX_MS)


def _decimal(value, field, minimum=None, maximum=None):
    _require(type(value) in (str, int), "exact_decimal_string_required", field)
    number = _number(value, field)
    _require((minimum is None or number >= minimum)
             and (maximum is None or number <= maximum), "number_out_of_range", field)
    return number


def _fraction(value, field):
    return Fraction(_decimal(value, field))


def _bounded(value):
    _require(max(abs(value.numerator).bit_length(), value.denominator.bit_length()) <= MAX_BITS,
             "exact_arithmetic_limit", "amount")
    return value


def exact(value):
    """Lossless JSON amount; exact_decimal is null for recurring decimals."""
    value = _bounded(Fraction(value))
    denominator, twos, fives = value.denominator, 0, 0
    while denominator % 2 == 0:
        twos += 1
        denominator //= 2
    while denominator % 5 == 0:
        fives += 1
        denominator //= 5
    decimal = None
    if denominator == 1:
        scale = max(twos, fives)
        _require(scale <= 4096, "exact_decimal_scale_limit", "amount")
        numerator = value.numerator * 2 ** (scale - twos) * 5 ** (scale - fives)
        digits = tuple(int(c) for c in str(abs(numerator)))
        decimal = _decimal_text(Decimal((int(numerator < 0), digits, -scale)))
    return {"numerator": str(value.numerator), "denominator": str(value.denominator),
            "exact_decimal": decimal}


def _parse(raw, limit, deadline, embedded=False):
    _check_deadline(deadline)
    _require(type(raw) is bytes and 0 < len(raw) <= limit, "artifact_byte_limit", "artifact")
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_float=Decimal, parse_constant=_invalid_constant)
    except (ValueError, RecursionError, UnicodeError) as exc:
        if isinstance(exc, CashflowError):
            raise
        raise CashflowError("invalid_json", "artifact") from None
    tree = value
    if embedded and type(value) is dict:
        # The reused native-export validator bounds strings to 4 KiB. Only
        # explicitly identified, separately hashed raw artifacts may be larger.
        def mask(record):
            if type(record) is not dict:
                return record
            clone = dict(record)
            if type(clone.get("content")) is str:
                _require(len(clone["content"].encode("utf-8")) <= MAX_COMPONENT_BYTES,
                         "artifact_byte_limit", "embedded_content")
                clone["content"] = "<bounded raw artifact>"
            return clone
        tree = dict(value)
        for key in ("spec", "schedule", "cost_spec"):
            if key in tree:
                tree[key] = mask(tree[key])
        if type(tree.get("inputs")) is list:
            tree["inputs"] = [dict(c, artifact=mask(c["artifact"]))
                              if type(c) is dict and "artifact" in c else c for c in tree["inputs"]]
    _validate_tree(tree)
    _check_deadline(deadline)
    return value


def _artifact(value, deadline):
    _keys(value, "sha256 content", "artifact")
    _hash(value["sha256"], "artifact.sha256")
    _require(type(value["content"]) is str, "content_required", "artifact.content")
    raw = value["content"].encode("utf-8")
    _require(_sha(raw) == value["sha256"], "hash_mismatch", "artifact")
    return _parse(raw, MAX_COMPONENT_BYTES, deadline)


def _prepare(raw, pins, deadline):
    _check_deadline(deadline)
    _require(deadline - time.monotonic() <= MAX_DURATION_SECONDS,
             "deadline_bound", "deadline")
    _keys(pins, "bundle_sha256 spec_sha256 schedule_sha256 cost_spec_sha256 "
          "research_id semantic_sha256 lineage_sha256 consumer_node", "pins")
    for key in pins:
        if key.endswith("sha256"):
            _hash(pins[key], "pins." + key)
        else:
            _text(pins[key], "pins." + key)
    _require(type(raw) is bytes and len(raw) <= MAX_BYTES, "artifact_byte_limit", "bundle")
    _require(_sha(raw) == pins["bundle_sha256"], "hash_mismatch", "bundle")
    b = _parse(raw, MAX_BYTES, deadline, embedded=True)
    _keys(b, "schema research producer_node consumer_node window execution market spec schedule cost_spec inputs", "bundle")
    _require(b["schema"] == SCHEMA, "unsupported_schema", "bundle.schema")
    _keys(b["research"], "research_id semantic_sha256 lineage_sha256", "research")
    for key in b["research"]:
        _require(b["research"][key] == pins[key], "research_identity_mismatch", key)
    _text(b["producer_node"], "producer_node")
    _require(b["consumer_node"] == pins["consumer_node"], "consumer_mismatch", "consumer_node")
    for key in ("spec", "schedule", "cost_spec"):
        _require(type(b[key]) is dict and b[key].get("sha256") == pins[key + "_sha256"],
                 "pin_mismatch", key)
    spec, schedule, cost = (_artifact(b[k], deadline) for k in ("spec", "schedule", "cost_spec"))
    _require(type(spec) is dict and spec.get("schema_version") == "qf_research_readiness_spec_v1",
             "unsupported_spec_schema", "spec")
    _require(type(spec.get("data")) is dict and type(spec.get("costs")) is dict,
             "spec_contract_required", "spec")
    _require(spec.get("spec_id") == pins["research_id"]
             and spec.get("semantic_sha256") == pins["semantic_sha256"], "spec_identity_mismatch", "spec")
    _require(type(spec.get("semantic_identity")) is dict
             and _sha(canonical_bytes(spec["semantic_identity"])) == pins["semantic_sha256"],
             "semantic_hash_mismatch", "spec")
    _keys(schedule, "scope events", "schedule")
    _require(schedule["scope"] == "feature_only_no_returns", "schedule_scope", "schedule")
    _keys(b["window"], "start_ms end_ms cadence_ms", "window")
    start, end, cadence = (b["window"][k] for k in ("start_ms", "end_ms", "cadence_ms"))
    _timestamp(start, "window.start_ms")
    _timestamp(end, "window.end_ms")
    _integer(cadence, "window.cadence_ms", 1, 86400000)
    _require(start < end and start % cadence == 0 and end % cadence == 0
             and (end - start) // cadence <= MAX_BARS, "invalid_window", "window")
    x = b["execution"]
    _keys(x, "semantics funding_boundary quantity_model numeric_model classification "
          "arms arm_sign_fields arm_spec_ids leg_weights feature_lag_bars entry_lag_bars "
          "exit_lag_bars fee_rate base_slippage stress_slippage", "execution")
    for key, expected in {
        "semantics": SEMANTICS, "funding_boundary": "(entry_ms,exit_ms]",
        "quantity_model": "fractional_theoretical_fixed_reference_quantity",
        "numeric_model": "exact_decimal_inputs_rational_results_no_rounding_v1",
        "classification": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
    }.items():
        _require(x[key] == expected, "unsupported_execution_semantics", key)
    fields, weights = x["arm_sign_fields"], x["leg_weights"]
    _require(type(fields) is dict and len(fields) == 2, "two_arms_required", "arms")
    arms = x["arms"]
    _require(type(arms) is list and len(arms) == 2 and all(type(a) is str for a in arms)
             and len(set(arms)) == 2 and set(arms) == set(fields), "arm_order_required", "arms")
    _require(type(weights) is dict and 1 <= len(weights) <= 8, "leg_weights_required", "legs")
    for arm, field in fields.items():
        _text(arm, "arm")
        _require(type(field) is str and field in ("legacy_sign", "corrected_sign"),
                 "sign_binding", "arm_sign_fields")
    _require(len(set(fields.values())) == 2, "sign_binding", "arm_sign_fields")
    _require(type(x["arm_spec_ids"]) is dict and set(x["arm_spec_ids"]) == set(fields),
             "arm_spec_binding", "arm_spec_ids")
    _require(type(spec.get("arms")) is list and len(spec["arms"]) == 2
             and all(type(a) is dict for a in spec["arms"])
             and [a.get("arm") for a in spec["arms"]] == [x["arm_spec_ids"][a] for a in arms],
             "arm_spec_binding", "spec.arms")
    for key in ("feature_lag_bars", "entry_lag_bars", "exit_lag_bars"):
        _integer(x[key], key, 1, MAX_BARS)
    _require(x["feature_lag_bars"] < x["entry_lag_bars"] < x["exit_lag_bars"],
             "causality_violation", "lags")
    for key in ("fee_rate", "base_slippage", "stress_slippage"):
        _decimal(x[key], key, Decimal(0), Decimal("0.1"))
    _require(_decimal(x["base_slippage"], "base") <= _decimal(x["stress_slippage"], "stress"),
             "stress_below_base", "cost")
    # Bind the new execution representation to old cost assumptions, not native exports.
    try:
        native = cost["native_cashflow_evidence_contract"]
        checks = [(x["fee_rate"], native["fee_rate_per_leg"], spec["costs"]["fee_per_side_assumption"]),
                  (x["base_slippage"], native["slippage"]["open_rate"], native["slippage"]["close_rate"],
                   spec["costs"]["base_slippage_per_side_assumption"]),
                  (x["stress_slippage"], native["preregistered_stress"]["open_slippage_rate"],
                   native["preregistered_stress"]["close_slippage_rate"], spec["costs"]["stress_slippage_per_side_assumption"])]
        _require(native["schema"] == "cashflow_evidence_v1"
                 and native["preregistered_stress"]["registration_id"] == pins["research_id"],
                 "cost_identity_mismatch", "cost_spec")
        _require(all(len({_decimal(v, "cost") for v in row}) == 1 for row in checks),
                 "cost_mismatch", "cost_spec")
        _require(_decimal(native["preregistered_stress"]["additional_fee_rate"], "cost") == 0
                 and _decimal(native["preregistered_stress"]["adverse_funding_rate_once"], "cost") == 0,
                 "unsupported_extra_cost", "cost_spec")
    except (KeyError, TypeError):
        raise CashflowError("cost_contract_required", "cost_spec") from None
    market = b["market"]
    _keys(market, "exchange product settlement_asset contracts metadata_source_sha256", "market")
    _require(market["exchange"] == "binanceusdm"
             and market["product"] == "linear_perpetual"
             and market["settlement_asset"] == "USDT", "unsupported_market", "market")
    _hash(market["metadata_source_sha256"], "market.metadata_source_sha256")
    _require(type(market["contracts"]) is list and len(market["contracts"]) == len(weights),
             "contract_count_mismatch", "market")
    contracts = {}
    for contract in market["contracts"]:
        _keys(contract, "pair symbol base quote settlement contract_type multiplier quantity_step min_quantity min_notional", "contract")
        for key in ("base", "quote", "settlement", "symbol", "pair"):
            _text(contract[key], "contract." + key, 48)
        pair = contract["pair"]
        _require(pair not in contracts and pair in weights
                 and contract["symbol"] == contract["base"] + "USDT"
                 and pair == contract["base"] + "/USDT:USDT"
                 and contract["quote"] == contract["settlement"] == "USDT"
                 and contract["contract_type"] == "PERPETUAL"
                 and _decimal(contract["multiplier"], "multiplier") == 1,
                 "contract_identity_mismatch", "contract")
        for key in ("quantity_step", "min_quantity", "min_notional"):
            if contract[key] is not None:
                _require(_decimal(contract[key], key) > 0, "invalid_market_precision", key)
        contracts[pair] = contract
        _require(_decimal(weights[pair], "leg_weight") != 0, "zero_notional", pair)
    events = schedule["events"]
    _require(type(events) is list and 1 <= len(events) <= MAX_EVENTS, "event_count_bound", "events")
    _require(spec.get("data", {}).get("precommitted_events") == len(events), "event_count_mismatch", "spec")
    ids, prior_exit, prior_event = set(), -1, -1
    for event in events:
        _check_deadline(deadline)
        _keys(event, "event_timestamp_ms feature_available_ms entry_ms exit_ms legacy_sign corrected_sign signed_notionals_usdt", "event")
        t = _timestamp(event["event_timestamp_ms"], "event.timestamp")
        for key in ("feature_available_ms", "entry_ms", "exit_ms"):
            _timestamp(event[key], "event." + key)
        _require(t % cadence == 0 and t > prior_event and event["entry_ms"] >= prior_exit,
                 "duplicate_unordered_or_overlapping_event", "events")
        for key, lag in (("feature_available_ms", "feature_lag_bars"), ("entry_ms", "entry_lag_bars"), ("exit_ms", "exit_lag_bars")):
            _require(event[key] == t + cadence * x[lag], "schedule_timing_mismatch", key)
        _require(start <= t < event["exit_ms"] < end, "event_window_mismatch", "events")
        _require(type(event["signed_notionals_usdt"]) is dict
                 and set(event["signed_notionals_usdt"]) == set(arms), "arm_mismatch", "event")
        for arm in arms:
            sign = event[fields[arm]]
            _require(type(sign) is int and sign in (-1, 1), "invalid_sign", arm)
            notionals = event["signed_notionals_usdt"][arm]
            _require(type(notionals) is dict and set(notionals) == set(contracts), "incomplete_basket", arm)
            for pair in contracts:
                _require(_fraction(notionals[pair], pair) == sign * _fraction(weights[pair], pair),
                         "notional_binding_mismatch", pair)
        identity = _sha(canonical_bytes(event))
        _require(identity not in ids, "duplicate_event_id", "events")
        ids.add(identity)
        prior_event, prior_exit = t, event["exit_ms"]
    _require(start == events[0]["event_timestamp_ms"]
             and end == events[-1]["exit_ms"] + cadence, "exact_required_window", "window")
    data, provenance = {}, []
    _require(type(b["inputs"]) is list and len(b["inputs"]) == 3 * len(contracts),
             "component_count_mismatch", "inputs")
    for component in b["inputs"]:
        _check_deadline(deadline)
        _keys(component, "kind pair symbol schema source coverage artifact", "component")
        kind, pair = component["kind"], component["pair"]
        _text(kind, "component.kind")
        _text(pair, "component.pair")
        _require(pair in contracts and kind in ("ohlcv", "mark", "funding")
                 and component["symbol"] == contracts[pair]["symbol"]
                 and (pair, kind) not in data, "component_identity_mismatch", "component")
        schema = "funding_events_utc_ms_v1" if kind == "funding" else "kline_utc_ms_v1"
        _require(component["schema"] == schema, "source_schema_mismatch", "component")
        source, coverage = component["source"], component["coverage"]
        _keys(source, "identity provenance_sha256 acquired_at_ms producing_node transform", "source")
        _text(source["identity"], "source.identity", 512)
        _hash(source["provenance_sha256"], "source.provenance_sha256")
        _require(source["producing_node"] == b["producer_node"]
                 and source["transform"] == "raw_json_identity_v1", "source_provenance_mismatch", "source")
        _require(_timestamp(source["acquired_at_ms"], "acquired_at_ms") >= end,
                 "source_acquisition_before_coverage", "source")
        _keys(coverage, "start_ms end_ms time_zone missing duplicate complete receipt_sha256 funding_times_ms", "coverage")
        _require(coverage["start_ms"] == start and coverage["end_ms"] == end
                 and coverage["time_zone"] == "UTC" and coverage["missing"] == "FAIL_CLOSED"
                 and coverage["duplicate"] == "FAIL_CLOSED" and coverage["complete"] is True,
                 "coverage_contract_mismatch", "coverage")
        _hash(coverage["receipt_sha256"], "coverage.receipt_sha256")
        rows = _artifact(component["artifact"], deadline)
        _require(type(rows) is list and len(rows) <= MAX_BARS, "row_count_bound", "rows")
        keyed, last = {}, -1
        if kind == "funding":
            expected_times = coverage["funding_times_ms"]
            _require(type(expected_times) is list and len(expected_times) <= MAX_BARS,
                     "funding_coverage_required", "coverage")
            for timestamp in expected_times:
                _timestamp(timestamp, "funding_coverage_time")
            _require(expected_times == sorted(set(expected_times)), "funding_coverage_duplicates", "coverage")
        else:
            _require(coverage["funding_times_ms"] is None, "unexpected_funding_coverage", kind)
            expected_times = list(range(start, end, cadence))
        for row in rows:
            _check_deadline(deadline)
            if kind == "funding":
                rate_type_present = type(row) is dict and "rateType" in row
                _keys(row, "symbol fundingTime fundingRate markPrice" +
                      (" rateType" if rate_type_present else ""), "funding")
                _require(not rate_type_present or row["rateType"] == "Regular",
                         "unsupported_funding_rate_type", "funding.rateType")
                t = _timestamp(row["fundingTime"], "fundingTime")
                _require(row["symbol"] == contracts[pair]["symbol"], "funding_symbol_mismatch", "funding")
                _decimal(row["fundingRate"], "fundingRate", Decimal(-1), Decimal(1))
                _require(_decimal(row["markPrice"], "markPrice") > 0, "invalid_price", "funding")
            else:
                _require(type(row) is list and len(row) == 12, "kline_schema_mismatch", kind)
                t = _timestamp(row[0], "bar.open_ms")
                _require(type(row[6]) is int and t % cadence == 0 and row[6] == t + cadence - 1,
                         "bar_time_mismatch", kind)
                o, h, low, close = [_decimal(v, "bar.price") for v in row[1:5]]
                _require(0 < low <= min(o, close) <= max(o, close) <= h, "invalid_ohlc", kind)
                for index in (5, 7, 9, 10, 11):
                    _decimal(row[index], "bar.volume", Decimal(0))
                _integer(row[8], "bar.trades", 0, 10 ** 12)
            _require(start <= t < end and t > last, "row_duplicate_order_or_window", kind)
            keyed[t], last = row, t
        _require(list(keyed) == expected_times, "incomplete_source_coverage", kind)
        data[pair, kind] = keyed
        provenance.append({"pair": pair, "kind": kind, "source": source, "coverage": coverage,
                           "content_sha256": component["artifact"]["sha256"], "rows": len(rows)})
    _check_deadline(deadline)
    quality = {"schema": "qf_paired_quality_v1", "pins": dict(pins), "events": len(events),
               "arms": arms, "legs_per_arm": len(events) * len(contracts),
               "event_ids": [_sha(canonical_bytes(e)) for e in events],
               "file_integrity": "HASH_MATCH", "data_completeness": "BAR_GRID_CHECKED_FUNDING_RECEIPT_ATTESTED",
               "funding_completeness_limit": "Receipt trust must be verified by the receiving control path; absence cannot be proven from rows alone.",
               "time_semantics": SEMANTICS, "semantics_status": "NEW_EXECUTION_SEMANTICS_GOVERNANCE_REVIEW_REQUIRED",
               "no_economic_results_computed": True, "native_freqtrade_export": False,
               "provenance": provenance, "market": market}
    return b, events, data, contracts, quality


def validate_bundle(raw, pins, *, deadline_monotonic):
    """Quality-only preflight. No quantities, returns, costs or outcomes computed."""
    return _prepare(raw, pins, deadline_monotonic)[-1]


def _precision(q, entry_notional, exit_notional, contract):
    def minimum(key, amount):
        return None if contract[key] is None else amount >= _fraction(contract[key], key)
    step = contract["quantity_step"]
    return {"quantity_step_conformant": None if step is None else (q / _fraction(step, "step")).denominator == 1,
            "minimum_quantity_conformant": minimum("min_quantity", q),
            "entry_minimum_notional_conformant": minimum("min_notional", entry_notional),
            "exit_minimum_notional_conformant": minimum("min_notional", exit_notional),
            "price_tick_conformance": "NOT_EVALUATED",
            "quantity_was_rounded": False, "exchange_execution_guarantee": False}


def _leg(event, arm, pair, slip, fee, data, contract, deadline):
    _check_deadline(deadline)
    notional = _fraction(event["signed_notionals_usdt"][arm][pair], "notional")
    side = 1 if notional > 0 else -1
    entry, exit_ = event["entry_ms"], event["exit_ms"]
    reference_in = _fraction(data[pair, "ohlcv"][entry][1], "entry_open")
    reference_out = _fraction(data[pair, "ohlcv"][exit_][1], "exit_open")
    quantity = abs(notional) / reference_in
    signed_quantity = side * quantity
    fill_in, fill_out = reference_in * (1 + side * slip), reference_out * (1 - side * slip)
    entry_notional, exit_notional = quantity * fill_in, quantity * fill_out
    amounts = {"gross_reference": signed_quantity * (reference_out - reference_in),
               "gross_filled": signed_quantity * (fill_out - fill_in),
               "entry_fee": entry_notional * fee, "exit_fee": exit_notional * fee}
    payments = []
    for timestamp, row in data[pair, "funding"].items():
        _check_deadline(deadline)
        if entry < timestamp <= exit_:
            payment = -signed_quantity * _fraction(row["markPrice"], "settlement_mark") * _fraction(row["fundingRate"], "rate")
            payments.append({"timestamp_ms": timestamp, "rate": row["fundingRate"],
                             "mark_price": row["markPrice"], "payment": exact(payment)})
    amounts["funding"] = sum((Fraction(int(p["payment"]["numerator"]), int(p["payment"]["denominator"])) for p in payments), Fraction(0))
    amounts["fees"] = amounts["entry_fee"] + amounts["exit_fee"]
    amounts["slippage_cost"] = amounts["gross_reference"] - amounts["gross_filled"]
    amounts["net"] = amounts["gross_filled"] - amounts["fees"] + amounts["funding"]
    _reconcile(amounts)
    result = {"pair": pair, "symbol": contract["symbol"], "entry_ms": entry, "exit_ms": exit_,
              "signed_notional": exact(notional), "quantity": exact(quantity), "signed_quantity": exact(signed_quantity),
              "entry_reference": exact(reference_in), "exit_reference": exact(reference_out),
              "entry_fill": exact(fill_in), "exit_fill": exact(fill_out),
              "entry_filled_notional": exact(entry_notional), "exit_filled_notional": exact(exit_notional),
              "fee_rate_per_side": exact(fee), "slippage_rate_per_side": exact(slip),
              "funding_payments": payments, "precision_conformance": _precision(quantity, entry_notional, exit_notional, contract),
              "amounts": {key: exact(amounts[key]) for key in AMOUNTS}, "reconciled_exactly": True}
    return result, amounts


def _reconcile(amounts):
    for value in amounts.values():
        _bounded(value)
    _require(amounts["net"] == amounts["gross_reference"] - amounts["slippage_cost"] - amounts["fees"] + amounts["funding"]
             and amounts["fees"] == amounts["entry_fee"] + amounts["exit_fee"], "reconciliation_failed", "cashflow")


def calculate(raw, pins, *, deadline_monotonic):
    """Compute only after external claim/authority checks; this function grants none."""
    b, events, data, contracts, quality = _prepare(raw, pins, deadline_monotonic)
    arms = quality["arms"]
    result = {"schema": RESULT_SCHEMA, "quality": quality,
              "execution_semantics": b["execution"], "classification": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
              "formal_acceptance": False, "independent_mechanism_increment": False,
              "native_freqtrade_export": False, "live_execution": False,
              "nontrading_metering": "CALLER_REQUIRED_NOT_MEASURED_BY_PURE_CORE",
              "cases": {}}
    result["quality"]["no_economic_results_computed"] = False
    for label, key in (("base", "base_slippage"), ("stress", "stress_slippage")):
        _check_deadline(deadline_monotonic)
        slip, fee = _fraction(b["execution"][key], key), _fraction(b["execution"]["fee_rate"], "fee")
        totals = {arm: {key: Fraction(0) for key in AMOUNTS} for arm in arms}
        paired_events, paired_net_delta = [], Fraction(0)
        for event, identity in zip(events, quality["event_ids"]):
            event_result = {"event_id": identity, "event_timestamp_ms": event["event_timestamp_ms"], "arms": {}}
            nets = {}
            for arm in arms:
                legs, subtotal = [], {key: Fraction(0) for key in AMOUNTS}
                for pair, contract in contracts.items():
                    leg, values = _leg(event, arm, pair, slip, fee, data, contract, deadline_monotonic)
                    legs.append(leg)
                    for key in AMOUNTS:
                        subtotal[key] = _bounded(subtotal[key] + values[key])
                _reconcile(subtotal)
                for key in AMOUNTS:
                    totals[arm][key] = _bounded(totals[arm][key] + subtotal[key])
                nets[arm] = subtotal["net"]
                event_result["arms"][arm] = {"legs": legs, "totals": {key: exact(subtotal[key]) for key in AMOUNTS}, "reconciled_exactly": True}
            delta = nets[arms[1]] - nets[arms[0]]
            paired_net_delta = _bounded(paired_net_delta + delta)
            event_result["second_minus_first_net"] = exact(delta)
            paired_events.append(event_result)
        for arm in arms:
            _reconcile(totals[arm])
        _require(paired_net_delta == totals[arms[1]]["net"] - totals[arms[0]]["net"], "paired_reconciliation_failed", label)
        result["cases"][label] = {"events": paired_events,
                                "arm_totals": {arm: {key: exact(totals[arm][key]) for key in AMOUNTS} for arm in arms},
                                "second_minus_first_net": exact(paired_net_delta), "reconciled_exactly": True}
    _check_deadline(deadline_monotonic)
    encoded = canonical_bytes(result, max_bytes=MAX_OUTPUT_BYTES)
    _check_deadline(deadline_monotonic)
    return {"result": result, "result_sha256": _sha(encoded), "result_bytes": len(encoded)}


def verify_report(raw, pins, report, *, deadline_monotonic):
    """Explicit full recomputation, subject to caller's compute authority/budget."""
    expected = calculate(raw, pins, deadline_monotonic=deadline_monotonic)
    _require(canonical_bytes(report, max_bytes=MAX_OUTPUT_BYTES) ==
             canonical_bytes(expected, max_bytes=MAX_OUTPUT_BYTES), "report_mismatch", "report")
    _check_deadline(deadline_monotonic)
    return {"recomputed": True, "result_sha256": expected["result_sha256"],
            "formal_acceptance": False}


def _cli():
    """Local one-shot wrapper. It does not replace the Worker's charged fence."""
    import argparse
    import os
    import stat
    import sys
    from datetime import datetime, timezone
    from pathlib import Path

    parser = argparse.ArgumentParser(description="One-shot paired calibration; no dispatch or network")
    parser.add_argument("--input", required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--execution-binding-sha256", required=True)
    parser.add_argument("--pins", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout-seconds", required=True, type=int)
    args = parser.parse_args()
    wall_start, cpu_start = time.monotonic(), time.process_time()
    utc_start = datetime.now(timezone.utc).isoformat()
    output_published = completion_published = False

    def read_bounded(path, maximum):
        _require(not path.is_symlink(), "symlink_rejected", "input_path")
        before = path.stat()
        _require(stat.S_ISREG(before.st_mode) and before.st_size <= maximum,
                 "input_file_bound", "input_path")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as handle:
            opened = os.fstat(handle.fileno())
            _require((before.st_dev, before.st_ino) == (opened.st_dev, opened.st_ino)
                     and stat.S_ISREG(opened.st_mode), "input_file_changed", "input_path")
            raw = handle.read(maximum + 1)
        _require(len(raw) <= maximum, "input_file_bound", "input_path")
        return raw

    def write_exclusive(path, raw):
        with path.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())

    def sync_directory(path):
        if os.name != "nt":
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    try:
        _integer(args.timeout_seconds, "timeout_seconds", 1, MAX_DURATION_SECONDS)
        deadline = wall_start + args.timeout_seconds
        _hash(args.input_sha256, "input_sha256")
        _hash(args.execution_binding_sha256, "execution_binding_sha256")
        output = Path(args.output).absolute()
        _require(output.parent.is_dir() and output.parent.resolve() == output.parent
                 and not output.exists() and not output.is_symlink(),
                 "output_custody_conflict", "output_path")
        marker = output.with_name(output.name + ".computing")
        partial = output.with_name(output.name + ".partial")
        completed = output.with_name(output.name + ".completed")
        completed_partial = output.with_name(output.name + ".completed.partial")
        _require(all(not p.exists() and not p.is_symlink()
                     for p in (marker, partial, completed, completed_partial)),
                 "prior_attempt_recover_only", "output_path")
        raw = read_bounded(Path(args.input), MAX_BYTES)
        pin_raw = read_bounded(Path(args.pins), 8192)
        pins = _parse(pin_raw, 8192, deadline)
        _require(type(pins) is dict and pins.get("bundle_sha256") == args.input_sha256,
                 "input_pin_mismatch", "pins")
        validate_bundle(raw, pins, deadline_monotonic=deadline)
        write_exclusive(marker, canonical_bytes({"input_sha256": args.input_sha256,
                         "execution_binding_sha256": args.execution_binding_sha256,
                         "pins_sha256": _sha(pin_raw), "started_at": utc_start,
                         "policy": "recover_original_only_never_auto_rerun"}))
        sync_directory(output.parent)
        report = calculate(raw, pins, deadline_monotonic=deadline)
        report["execution_binding_sha256"] = args.execution_binding_sha256
        report["metering"] = {"scope": "paired_cli_process_only",
                              "started_at": utc_start, "ended_at": datetime.now(timezone.utc).isoformat(),
                              "wall_seconds": format(time.monotonic() - wall_start, ".9f"),
                              "cpu_seconds": format(time.process_time() - cpu_start, ".9f"),
                              "peak_memory_bytes": None, "model_calls": 0,
                              "market_source_requests": 0, "input_bytes": len(raw)}
        output_raw = canonical_bytes(report, max_bytes=MAX_OUTPUT_BYTES - 128 * 1024)
        _check_deadline(deadline)
        write_exclusive(partial, output_raw)
        _check_deadline(deadline)
        # Completion binds the final CLI bytes, not the self-digest inside JSON.
        # Output without completion is a custody gap, never permission to rerun.
        os.link(partial, output)
        output_published = True
        fd = os.open(output, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "r+b") as handle:
            observed = os.fstat(handle.fileno())
            _require(stat.S_ISREG(observed.st_mode) and observed.st_size == len(output_raw),
                     "output_custody_conflict", "output_path")
            os.fsync(handle.fileno())
            _require(handle.read(len(output_raw) + 1) == output_raw,
                     "output_custody_conflict", "output_path")
        sync_directory(output.parent)
        _check_deadline(deadline)
        completion_raw = canonical_bytes({"schema": "qf_paired_cli_completion_v1",
            "output_sha256": _sha(output_raw), "output_bytes": len(output_raw),
            "execution_binding_sha256": args.execution_binding_sha256,
            "input_sha256": args.input_sha256, "pins_sha256": _sha(pin_raw)})
        write_exclusive(completed_partial, completion_raw)
        _check_deadline(deadline)
        os.link(completed_partial, completed)
        completion_published = True
        sync_directory(output.parent)
        try:
            partial.unlink()
            completed_partial.unlink()
            sync_directory(output.parent)
        except OSError:
            # Fsynced final files already exist; leftover partials cannot authorize
            # recomputation. Main verifies completion and final bytes on recovery.
            pass
        print(json.dumps({"status": "RESULT_WRITTEN", "result_sha256": report["result_sha256"],
                          "output_sha256": _sha(output_raw), "output_bytes": len(output_raw)}, sort_keys=True))
        return 0
    except (CashflowError, OSError, ValueError, TypeError, RuntimeError) as exc:
        code = exc.code if isinstance(exc, CashflowError) else type(exc).__name__
        if output_published and not completion_published:
            code = "completion_custody_gap"
        print(json.dumps({"status": "FAILED_RECOVER_ORIGINAL_ONLY", "code": code}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(_cli())
