"""Pure compact cost projection; caller verifies the original native snapshot.

No storage/network/clock or trading authority. Volatile whole-snapshot identity
is evidence, not a new cost event. Original ROUND_CLOSED identity is unchanged.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
import re

from producer.contract_v1 import ContractError, canonical, sha256, utc

PRODUCER = "local-01-qfthin"
MAX_EVENT_BYTES = 4096
MAX_EVENTS = 32
CORE_KEYS = frozenset({"schema_version", "kind", "producer_id", "round_event_id", "run_id",
    "package_sha256", "strategy_class", "trade_id", "pair", "mode", "order_ids_sha256", "costs"})
EVENT_KEYS = CORE_KEYS | {"event_id", "semantic_sha256", "evidence"}
SCOPE_KEYS = frozenset({"schema_version", "exchange", "market", "engine", "order_types",
    "fee_source", "evidence_sha256", "verification"})
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_LEG = ("filled_quantity", "weighted_average_fill_price", "price_notional_quote",
        "fee_from_config_quote", "adverse_deviation_quote")


def source_scope_ok(scope):
    """Typed caller-verified config claim, not proof supplied by this pure code."""
    need(type(scope) is dict and set(scope) == SCOPE_KEYS
         and type(scope.get("schema_version")) is int and scope["schema_version"] == 1
         and scope.get("exchange") == "binance" and scope.get("market") == "futures"
         and type(scope.get("engine")) is str and re.fullmatch(r"202[6-9]\.[1-9][0-9]?(?:\.[0-9]+)?", scope["engine"])
         and type(scope.get("order_types")) is list and 1 <= len(scope["order_types"]) <= 2
         and all(type(t) is str and t in ("limit", "market") for t in scope["order_types"])
         and scope["order_types"] == sorted(set(scope["order_types"]))
         and scope.get("fee_source") == "NATIVE_TRADE_CONFIG_RATE"
         and type(scope.get("evidence_sha256")) is str and _HEX.fullmatch(scope["evidence_sha256"])
         and scope.get("verification") == "CALLER_VERIFIED_SOURCE_CONFIGURATION", "cost_feedback_source_scope")


def need(ok, reason):
    if not ok:
        raise ContractError(reason)


def number(value, *, signed=False):
    if value == "UNKNOWN":
        return None
    need(type(value) is str and 0 < len(value) <= 96, "cost_feedback_number")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ContractError("cost_feedback_number") from None
    need(result.is_finite() and len(result.as_tuple().digits) <= 64
         and (not result or -24 <= result.adjusted() <= 24)
         and (signed or result >= 0), "cost_feedback_number")
    return result


def project_cost_observation(round_event, observation, source_scope=None):
    """Adapt an existing build_cost_observation_v1 output without altering it.

    Full observer-body hash stays in evidence. The stable ID binds only the
    round/run/package and compact economic semantics. A later sample of the
    same values is another witness, not another trade or research trigger.
    """
    r, obs = round_event, observation
    need(type(r) is dict and type(obs) is dict and set(obs) == {"body", "body_sha256", "collected_at"},
         "cost_feedback_source_shape")
    need(r.get("mode") == "DRYRUN" and r.get("reconcile") == "PASS"
         and r.get("result_type") == r.get("event_type") == "ROUND_CLOSED"
         and type(r.get("trade_id")) is int and 0 < r["trade_id"] <= 2**53-1
         and r.get("sequence") == r["trade_id"], "cost_feedback_round")
    for key in ("run_id", "strategy_class"):
        need(type(r.get(key)) is str and _ID.fullmatch(r[key]), "cost_feedback_round")
    for key in ("package_sha256", "snapshot_sha256"):
        need(type(r.get(key)) is str and _HEX.fullmatch(r[key]), "cost_feedback_round")
    expected = "round-" + sha256(canonical({"run_id": r["run_id"], "event_type": "ROUND_CLOSED", "sequence": r["trade_id"]}))
    need(r.get("event_id") == expected and r.get("pair") in ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"),
         "cost_feedback_round")
    ids = []
    for leg in ("entry", "exit"):
        values = r.get(leg + "_order_ids")
        need(type(values) is list and 1 <= len(values) <= 128
             and all(type(v) is str and v.startswith("dry_run_") and 1 <= len(v) <= 256 for v in values),
             "cost_feedback_order_binding")
        ids.extend(values)
    need(len(set(ids)) == len(ids), "cost_feedback_order_binding")
    body = obs["body"]
    need(type(body) is dict and obs["body_sha256"] == sha256(canonical(body))
         and type(body.get("schema_version")) is int and body["schema_version"] == 1
         and body.get("kind") == "cost_observation_v1"
         and body.get("mode") == "DRYRUN"
         and body.get("qualification") == "OBSERVATION_ONLY_NOT_LIVE_EXECUTION_COST"
         and body.get("round_event_id") == expected and body.get("trade_id") == str(r["trade_id"])
         and body.get("pair") == r["pair"] and body.get("native_snapshot_sha256") == r["snapshot_sha256"]
         and body.get("source_at") == r.get("observed_at"), "cost_feedback_source_binding")
    need(utc(body["source_at"]) <= utc(obs["collected_at"]), "cost_feedback_source_time")
    orders = body.get("orders")
    need(type(orders) is list and len(orders) <= 256, "cost_feedback_order_binding")
    seen, active, bound, fill_times, leg_orders = set(), 0, 0, [], {"ENTRY": [], "EXIT": []}
    for order in orders:
        need(type(order) is dict and order.get("order_id") not in seen
             and type(order.get("order_id")) is str, "cost_feedback_order_binding")
        seen.add(order["order_id"])
        need(order.get("pair") == r["pair"] and order.get("leg") in ("ENTRY", "EXIT", "UNKNOWN"),
             "cost_feedback_order_binding")
        if order["order_id"] in ids and order["leg"] != "UNKNOWN":
            need(order["leg"] == ("ENTRY" if order["order_id"] in r["entry_order_ids"] else "EXIT"),
                 "cost_feedback_order_binding")
            leg_orders[order["leg"]].append(order)
        quantity = number(order.get("filled_quantity"))
        need(type(order.get("market_quote")) is dict, "cost_feedback_source_shape")
        need(order["order_id"] in ids or quantity == 0, "cost_feedback_order_binding")
        if quantity is not None and quantity > 0:
            active += 1
            bound += int(order.get("market_quote", {}).get("state") == "BOUND_MARKET_OBSERVATION")
        if order["order_id"] in ids and order.get("filled_at") != "UNKNOWN":
            try:
                stamp = utc(order["filled_at"])
                if stamp <= utc(body["source_at"]):
                    fill_times.append(stamp)
            except (ValueError, KeyError, TypeError):
                pass
    need(set(ids) <= seen, "cost_feedback_order_binding")
    costs = {key: deepcopy(body[key]) for key in ("direction", "units", "fee_configuration", "funding")}
    need(costs["direction"] in ("LONG", "SHORT", "UNKNOWN"), "cost_feedback_source_shape")
    need(type(costs["units"]) is dict and set(costs["units"]) == {"amount_unit", "price_unit", "quote_currency"}
         and costs["units"]["amount_unit"] in ("BASE", "UNKNOWN")
         and costs["units"]["price_unit"] in ("QUOTE_PER_BASE", "UNKNOWN")
         and costs["units"]["quote_currency"] in ("USDT", "UNKNOWN"), "cost_feedback_units")
    fee = costs["fee_configuration"]
    need(type(fee) is dict and set(fee) == {"source", "open_rate", "close_rate"}
         and fee["source"] == "NATIVE_TRADE_CONFIG_RATE", "cost_feedback_source_shape")
    number(fee["open_rate"]); number(fee["close_rate"])
    funding = costs["funding"]
    need(type(funding) is dict and set(funding) == {"source", "amount", "currency", "sign"}
         and funding["source"] == "NATIVE_DRYRUN_TRADE_FUNDING_FEES"
         and funding["currency"] in ("USDT", "UNKNOWN")
         and funding["sign"] == "AS_RECORDED_NOT_DIRECTION_INVERTED", "cost_feedback_source_shape")
    number(funding["amount"], signed=True)
    for leg in ("entry", "exit"):
        need(type(body.get(leg)) is dict and all(k in body[leg] for k in _LEG), "cost_feedback_source_shape")
        costs[leg] = {k: body[leg][k] for k in _LEG}
        for key, value in costs[leg].items():
            number(value, signed=key == "adverse_deviation_quote")
        rows = leg_orders[leg.upper()]
        types = sorted({o.get("order_type") if o.get("order_type") in ("limit", "market") else "UNKNOWN" for o in rows})
        known_refs = sum(o.get("market_quote", {}).get("state") == "BOUND_MARKET_OBSERVATION" for o in rows)
        reference = rows[0]["market_quote"].get("reference_price", "UNKNOWN") if len(rows) == known_refs == 1 else "UNKNOWN"
        number(reference)
        costs[leg].update(order_types=types, notional_state="UNKNOWN" if costs[leg]["price_notional_quote"] == "UNKNOWN" else "EXPLICIT_UNITS_ESTIMATE",
            reference_state="BOUND_SIMULATED_FILL_REFERENCE" if rows and known_refs == len(rows) else "UNKNOWN",
            reference_price=reference,
            estimation={"notional": "SUM_FILLED_TIMES_AVERAGE_ONLY_WITH_EXPLICIT_BASE_QUOTE_UNITS",
                "fee": "NOTIONAL_TIMES_CONFIG_RATE_NOT_AUTHORITATIVE_CASH_FEE",
                "reference": "SINGLE_ORDER_SAME_FILL_QUOTE_OTHERWISE_UNKNOWN",
                "deviation": "SIMULATED_AVERAGE_VS_SAME_ORDER_FILL_QUOTE_NOT_LIVE_SLIPPAGE"},
            samples={"orders": len(rows), "known_order_types": sum(o.get("order_type") in ("limit", "market") for o in rows),
                "known_fill_average": sum(o.get("average_fill_price") != "UNKNOWN" for o in rows), "bound_fill_quotes": known_refs})
    costs["market_reference"] = {"filled_orders": active, "bound_fill_quotes": bound,
        "state": "BOUND_SIMULATED_FILL_REFERENCE" if active and active == bound else "UNKNOWN",
        "qualification": "DRYRUN_NOT_MEASURED_LIVE_SLIPPAGE"}
    costs["fill_time_range"] = {"first_filled_at": min(fill_times).isoformat().replace("+00:00", "Z") if fill_times else "UNKNOWN",
        "last_filled_at": max(fill_times).isoformat().replace("+00:00", "Z") if fill_times else "UNKNOWN", "known_times": len(fill_times),
        "expected_filled_orders": len(ids), "state": "COMPLETE" if len(fill_times) == len(ids) else "UNKNOWN",
        "basis": "NATIVE_ORDER_FILLED_DATE_UTC_NOT_OBSERVER_SAMPLE_TIME"}
    core = {"schema_version": 1, "kind": "NATIVE_COST_OBSERVATION", "producer_id": PRODUCER,
        "round_event_id": expected, "run_id": r["run_id"], "package_sha256": r["package_sha256"],
        "strategy_class": r["strategy_class"], "trade_id": r["trade_id"], "pair": r["pair"],
        "mode": "DRYRUN", "order_ids_sha256": sha256(canonical(sorted(ids))), "costs": costs}
    if source_scope is not None:
        source_scope_ok(source_scope)
        core["source_scope"] = deepcopy(source_scope)
    digest = sha256(canonical(core))
    event = {**core, "semantic_sha256": digest, "event_id": "cost-" + digest,
        "evidence": {"native_snapshot_sha256": body["native_snapshot_sha256"],
            "observer_body_sha256": obs["body_sha256"], "source_at": body["source_at"],
            "collected_at": obs["collected_at"], "source": "CALLER_VERIFIED_NATIVE_SNAPSHOT",
            "original_round_unchanged": True}}
    need(len(canonical(event)) <= MAX_EVENT_BYTES, "cost_feedback_event_bound")
    return event


def validate_event(event):
    need(type(event) is dict and set(event) in (EVENT_KEYS, EVENT_KEYS | {"source_scope"}) and len(canonical(event)) <= MAX_EVENT_BYTES,
         "cost_feedback_event_shape")
    core = {k: event[k] for k in CORE_KEYS}
    if "source_scope" in event:
        source_scope_ok(event["source_scope"])
        core["source_scope"] = event["source_scope"]
    digest = sha256(canonical(core))
    need(event.get("schema_version") == 1 and type(event["schema_version"]) is int
         and event.get("kind") == "NATIVE_COST_OBSERVATION" and event.get("producer_id") == PRODUCER
         and event.get("mode") == "DRYRUN" and event.get("semantic_sha256") == digest
         and event.get("event_id") == "cost-" + digest, "cost_feedback_event_identity")
    need(type(event.get("trade_id")) is int and 0 < event["trade_id"] <= 2**53-1
         and event.get("pair") in ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"),
         "cost_feedback_event_identity")
    for field in ("run_id", "strategy_class"):
        need(type(event[field]) is str and _ID.fullmatch(event[field]), "cost_feedback_event_identity")
    for field in ("package_sha256", "order_ids_sha256"):
        need(type(event[field]) is str and _HEX.fullmatch(event[field]), "cost_feedback_event_identity")
    need(event["round_event_id"] == "round-" + sha256(canonical({"run_id": event["run_id"],
        "event_type": "ROUND_CLOSED", "sequence": event["trade_id"]})), "cost_feedback_event_identity")
    need(type(event["costs"]) is dict and set(event["costs"]) == {"direction", "units", "fee_configuration",
         "funding", "entry", "exit", "market_reference", "fill_time_range"}, "cost_feedback_cost_shape")
    proof = event["evidence"]
    need(type(proof) is dict and set(proof) == {"native_snapshot_sha256", "observer_body_sha256", "source_at",
        "collected_at", "source", "original_round_unchanged"} and proof["source"] == "CALLER_VERIFIED_NATIVE_SNAPSHOT"
        and proof["original_round_unchanged"] is True, "cost_feedback_evidence")
    for field in ("native_snapshot_sha256", "observer_body_sha256"):
        need(type(proof[field]) is str and _HEX.fullmatch(proof[field]), "cost_feedback_evidence")
    need(utc(proof["source_at"]) <= utc(proof["collected_at"]), "cost_feedback_evidence")
    return digest


def project_batch(items):
    """Optional status projection; never truncate or block the original rounds."""
    need(type(items) in (list, tuple) and len(items) <= MAX_EVENTS, "cost_feedback_projection_bound")
    events, errors = {}, []
    for index, item in enumerate(items):
        try:
            round_event, observation = item
            event = project_cost_observation(round_event, observation)
            events.setdefault(event["event_id"], event)  # first original proof retained
        except (ValueError, TypeError, KeyError) as exc:
            reason = str(exc)
            errors.append({"index": index, "reason": reason if re.fullmatch(r"cost_feedback_[a-z_]+", reason)
                           else "cost_feedback_source_invalid"})
    return {"events": list(events.values()), "errors": errors, "state": "PARTIAL" if errors else "VISIBLE_COSTS_PROJECTED"}


def native_cost_projection(run, observation, tables, base_result, source_scope=None):
    """Optional pure bridge AFTER the original native reader has verified rows.

    No Consumer or file reads. Never modifies/returns a replacement for the
    original ROUND result. Caller supplies an actual ``collected_at`` alongside
    protected source_at, not a fabricated clock. Missing units/quotes remain
    UNKNOWN. Source configuration evidence must be verified by the caller.
    The optional observer is an explicit same-release dependency, no loader.
    """
    output = {"events": [], "errors": [], "state": "UNKNOWN",
        "coverage": "VISIBLE_ROUNDS_ONLY_NOT_COMPLETE_STREAM", "original_round_result_unchanged": True}
    try:
        need(type(run) is dict and type(observation) is dict and type(base_result) is dict
             and base_result.get("state") == "OBSERVED" and observation.get("reconciliation") == "PASS"
             and base_result.get("run_id") == run.get("run_id")
             and base_result.get("source_at") == observation.get("source_at"), "cost_feedback_native_binding")
        need(type(tables) is dict and set(tables) == {"trades", "orders"}
             and all(type(tables[k]) is list and len(tables[k]) <= 256 for k in tables), "cost_feedback_native_bound")
        raw = json.dumps(tables, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        need(len(raw) <= 2_000_000 and sha256(raw) == observation.get("snapshot_sha256"), "cost_feedback_native_snapshot")
        need(utc(observation["source_at"]) <= utc(observation["collected_at"]), "cost_feedback_native_collection_time")
        events = base_result.get("events")
        need(type(events) is list and len(events) <= MAX_EVENTS, "cost_feedback_projection_bound")
        from executor.cost_observation_v1 import build_cost_observation_v1
    except (ValueError, TypeError, KeyError, ImportError, ArithmeticError):
        return {**output, "errors": [{"reason": "cost_feedback_native_source_or_dependency_unready"}]}
    received = {}
    for index, event in enumerate(events):
        try:
            need(type(event) is dict and event.get("run_id") == run.get("run_id")
                 and event.get("package_sha256") == run.get("package_sha256")
                 and event.get("strategy_class") == run.get("strategy_class"), "cost_feedback_native_binding")
            trades = [t for t in tables["trades"] if type(t) is dict and t.get("id") == event.get("trade_id")]
            need(len(trades) == 1 and trades[0].get("strategy") == run.get("strategy_class"), "cost_feedback_native_trade")
            orders = [o for o in tables["orders"] if type(o) is dict and o.get("ft_trade_id") == event["trade_id"]]
            obs = build_cost_observation_v1(round_event_id=event["event_id"], native_snapshot_sha256=observation["snapshot_sha256"],
                trade=trades[0], orders=orders, source_at=observation["source_at"], collected_at=observation["collected_at"], execution_mode=run['mode'])
            cost = project_cost_observation(event, obs, source_scope)
            received.setdefault(cost["event_id"], cost)
        except (ValueError, TypeError, KeyError, ArithmeticError):
            output["errors"].append({"index": index, "reason": "cost_feedback_optional_event_invalid"})
    output.update(events=list(received.values()), state="PARTIAL" if output["errors"] else "VISIBLE_COSTS_PROJECTED")
    return output
