"""Cost-sampling registration windows and source-only as-of references for native DRYRUN fills.

No files, sockets, clocks, credentials, orders, database writes or schedules.
The caller supplies one existing bookTicker response and actual request times;
it must retain those original bytes separately. This is a new clock contract,
never an adapter that retimestamps a quote into the strict v1 SAME_ORDER_FILL.
Neither a signed source nor this pure validator grants economic qualification.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

PAIRS = ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT")
MAX_RAW = 50_000
MAX_SAMPLES = 256
MAX_WINDOW_SECONDS = 3600
CLOCK = "PRE_FILL_RECEIVED_ASOF_EXCHANGE_TIME_V2"
SOURCE = "BINANCE_FUTURES_PUBLIC_BOOK_TICKER"
HEX = re.compile(r"[0-9a-f]{64}\Z")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
ORDER = re.compile(r"dry_run_[A-Za-z0-9_./:-]{1,248}\Z")


class QuoteError(ValueError):
    """Fixed, public reason only. Never reflects raw provider content."""


def need(ok, reason):
    if not ok:
        raise QuoteError(reason)


def raw_hash(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    # Our own schemas contain ASCII keys, strings, booleans and safe integers.
    # Market prices/derived metrics remain decimal strings, never JSON floats.
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def stamp(value, *, native=False):
    need(type(value) is str and 19 <= len(value) <= 40, "cost_quote_time")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        raise QuoteError("cost_quote_time") from None
    if result.tzinfo is None:
        need(native, "cost_quote_explicit_timezone")
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def registered_probe_engine(trial):
    """Unversioned registrations belong to the original 2026.10 reader."""
    paper = trial.get("parent_paper", {})
    need(isinstance(paper, dict), "live_probe_paper_binding")
    engine = paper.get("engine", "2026.10")
    need(engine in ("2026.10", "2026.11"), "live_probe_engine_binding")
    return engine


def cost_probe_window(result, source):
    """Read the frozen trial's source, sizing and time bounds for an execution-cost sample."""
    scope = result.get("execution_cost_sampling")
    need(isinstance(scope, dict)
         and set(scope) == {"purpose", "authorization_source", "entry_sizing", "start", "end"}
         and scope["purpose"] == "OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC"
         and scope["authorization_source"] == source and scope["entry_sizing"] == "VENUE_MINIMUM",
         "live_probe_trial_scope")
    bounds = (scope["start"], scope["end"])
    for value in bounds:
        need(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value),
             "utc_z_required")
    try:
        start, end = (stamp(value) for value in bounds)
    except QuoteError as error:
        raise QuoteError("invalid_utc") from error
    need(start < end, "live_probe_trial_window")
    return start, end


def at(value, *, native=False):
    return stamp(value, native=native).isoformat().replace("+00:00", "Z")


def number(value, *, positive=False, native=False):
    # SQLite REAL values are native floats; Decimal(str(...)) preserves their
    # reported decimal representation, without claiming extra precision.
    need(type(value) in ((str, int, float) if native else (str, int))
         and 0 < len(str(value)) <= 96, "cost_quote_number")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise QuoteError("cost_quote_number") from None
    need(result.is_finite() and len(result.as_tuple().digits) <= 64
         and (not result or -24 <= result.adjusted() <= 24)
         and (result > 0 if positive else result >= 0), "cost_quote_number")
    return result


def text(value):
    if value == 0:
        return "0"
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def _pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, "cost_quote_duplicate_json_key")
        result[key] = value
    return result


def _reject_number(value):
    raise QuoteError("cost_quote_raw_number_type")


def freeze_window(*, window_id, run_id, package_sha256, strategy_class, pair,
                  frozen_at, starts_at, ends_at, max_pre_fill_age_ms=5000,
                  max_http_elapsed_ms=2000):
    """Freeze a finite sampling plan; this is NOT permission to trade/research.

    Age=fill UTC minus original exchange event UTC, never observer collection
    age. A quote must also have been RECEIVED before that fill. The initial
    limits are explicit experimental bounds, not proof of clock accuracy.
    """
    need(type(window_id) is str and ID.fullmatch(window_id)
         and type(run_id) is str and ID.fullmatch(run_id)
         and type(package_sha256) is str and HEX.fullmatch(package_sha256)
         and type(strategy_class) is str and ID.fullmatch(strategy_class)
         and pair in PAIRS, "cost_quote_window_identity")
    start, end = stamp(starts_at), stamp(ends_at)
    need(stamp(frozen_at) <= start and 0 < (end-start).total_seconds() <= MAX_WINDOW_SECONDS,
         "cost_quote_window_capacity")
    need(type(max_pre_fill_age_ms) is int and 1 <= max_pre_fill_age_ms <= 5000
         and type(max_http_elapsed_ms) is int and 1 <= max_http_elapsed_ms <= 2000,
         "cost_quote_clock_bounds")
    body = {"schema_version": 2, "contract_revision": 2, "kind": "COST_QUOTE_WINDOW_V2",
            "window_id": window_id, "run_id": run_id,
            "package_sha256": package_sha256, "strategy_class": strategy_class,
            "pair": pair, "mode": "DRYRUN", "frozen_at": at(frozen_at),
            "starts_at": at(starts_at), "ends_at": at(ends_at),
            "clock": CLOCK, "max_pre_fill_age_ms": max_pre_fill_age_ms,
            "max_http_elapsed_ms": max_http_elapsed_ms,
            "source": SOURCE, "fill_clock": "NATIVE_ORDER_FILLED_DATE_UTC",
            "qualification": "ASOF_SIMULATED_FILL_REFERENCE_NOT_LIVE_SLIPPAGE"}
    return {"body": body, "policy_sha256": raw_hash(canonical(body))}


def _window(window):
    need(type(window) is dict and set(window) == {"body", "policy_sha256"}
         and type(window["body"]) is dict, "cost_quote_window_shape")
    b = window["body"]
    try:
        rebuilt = freeze_window(window_id=b["window_id"], run_id=b["run_id"],
            package_sha256=b["package_sha256"], strategy_class=b["strategy_class"],
            pair=b["pair"], frozen_at=b["frozen_at"],
            starts_at=b["starts_at"], ends_at=b["ends_at"],
            max_pre_fill_age_ms=b["max_pre_fill_age_ms"],
            max_http_elapsed_ms=b["max_http_elapsed_ms"])
    except (KeyError, TypeError):
        raise QuoteError("cost_quote_window_shape") from None
    need(window == rebuilt, "cost_quote_window_hash_or_contract")
    return b


def capture_existing_response(*, raw, window, request_started_at, received_at):
    """Hash/validate ONE original existing HTTPS response, no extra request.

    Caller verifies protected code+TLS/fixed source, actual wall clocks and
    durable raw storage. Strings claiming the source are not authentication.
    Unknown/future/stale responses reject, rather than becoming a fill quote.
    """
    w = _window(window)
    need(type(raw) is bytes and 0 < len(raw) <= MAX_RAW, "cost_quote_raw_bound")
    try:
        value = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_pairs,
                           parse_float=_reject_number, parse_constant=_reject_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise QuoteError("cost_quote_raw_json") from None
    need(type(value) is dict, "cost_quote_raw_json")
    symbol = w["pair"].split("/")[0] + "USDT"
    need(value.get("symbol") == symbol and type(value.get("time")) is int
         and 0 < value["time"] <= 2**53-1, "cost_quote_market_identity")
    bid, ask = number(value.get("bidPrice"), positive=True), number(value.get("askPrice"), positive=True)
    need(bid <= ask, "cost_quote_crossed_book")
    try:
        exchange = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=value["time"])
    except OverflowError:
        raise QuoteError("cost_quote_time") from None
    start, received = stamp(request_started_at), stamp(received_at)
    need(stamp(w["starts_at"]) <= start <= received < stamp(w["ends_at"]),
         "cost_quote_capture_outside_window")
    need(timedelta(0) <= received-start <= timedelta(milliseconds=w["max_http_elapsed_ms"]),
         "cost_quote_http_elapsed")
    need(timedelta(0) <= received-exchange <= timedelta(milliseconds=w["max_pre_fill_age_ms"]),
         "cost_quote_exchange_age")
    # An old exchange event obtained after the window starts is not a new
    # sample for pre-window fills; binding below independently enforces both.
    body = {"schema_version": 2, "kind": "PUBLIC_QUOTE_SAMPLE_V2",
            "window_id": w["window_id"], "policy_sha256": window["policy_sha256"],
            "run_id": w["run_id"], "package_sha256": w["package_sha256"],
            "pair": w["pair"], "source": SOURCE,
            "url": "https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol="+symbol,
            "raw_sha256": raw_hash(raw), "raw_bytes": len(raw),
            "exchange_at": exchange.isoformat().replace("+00:00", "Z"),
            "request_started_at": at(request_started_at), "received_at": at(received_at),
            "bid": text(bid), "ask": text(ask), "clock": CLOCK}
    return {"body": body, "sample_sha256": raw_hash(canonical(body))}


def _sample(sample, raw, window):
    need(type(sample) is dict and set(sample) == {"body", "sample_sha256"}
         and type(sample["body"]) is dict, "cost_quote_sample_shape")
    body = sample["body"]
    try:
        rebuilt = capture_existing_response(raw=raw, window=window,
            request_started_at=body["request_started_at"], received_at=body["received_at"])
    except KeyError:
        raise QuoteError("cost_quote_sample_shape") from None
    need(sample == rebuilt, "cost_quote_sample_hash_or_raw")
    return body


def _optional_number(value):
    try:
        return text(number(value, native=True))
    except QuoteError:
        return "UNKNOWN"


def _native_flag(value):
    if type(value) is bool or type(value) is int and value in (0, 1):
        return bool(value)
    return "UNKNOWN"


def _optional_time(value):
    try:
        return at(value, native=True)
    except QuoteError:
        return "UNKNOWN"


def _context(window, order, trade, units):
    w = _window(window)
    need(type(order) is dict and type(trade) is dict
         and type(trade.get("id")) is int and 0 < trade["id"] <= 2**53-1
         and order.get("ft_trade_id") == trade["id"] and type(order.get("ft_trade_id")) is int
         and order.get("ft_pair") == trade.get("pair") == w["pair"]
         and trade.get("strategy") == w["strategy_class"]
         and type(order.get("order_id")) is str and ORDER.fullmatch(order["order_id"])
         and order.get("ft_order_side") in ("buy", "sell")
         and order.get("order_type") in ("market", "limit"), "cost_quote_native_binding")
    fill = stamp(order.get("order_filled_date"), native=True)
    need(stamp(w["starts_at"]) <= fill < stamp(w["ends_at"]), "cost_quote_fill_outside_window_no_backfill")
    filled = number(order.get("filled"), positive=True, native=True)
    average = number(order.get("average"), positive=True, native=True)
    status = order.get("status") if type(order.get("status")) is str and order["status"] in (
        "open", "closed", "canceled", "cancelled", "expired", "rejected") else "UNKNOWN"
    native = {"status": status, "ft_is_open": _native_flag(order.get("ft_is_open")),
        "amount": _optional_number(order.get("amount")), "filled": text(filled),
        "remaining": _optional_number(order.get("remaining")),
        "average": text(average), "order_date": _optional_time(order.get("order_date")),
        "order_filled_date": fill.isoformat().replace("+00:00", "Z"),
        "fill_basis": "NATIVE_AGGREGATE_AVERAGE_NOT_PER_FILL_EXECUTIONS",
        "native_fill_event_count": "UNKNOWN"}
    comparable = (type(units) is dict and not set(units)-{
        "amount_unit", "price_unit", "quote_currency"}
        and units.get("price_unit") == "QUOTE_PER_BASE" and units.get("quote_currency") == "USDT")
    normalized_units = {key: units.get(key) if type(units) is dict
        and units.get(key) in allowed else "UNKNOWN" for key, allowed in (
            ("amount_unit", ("BASE", "CONTRACT", "UNKNOWN")),
            ("price_unit", ("QUOTE_PER_BASE", "QUOTE_PER_CONTRACT", "UNKNOWN")),
            ("quote_currency", ("USDT", "UNKNOWN")))}
    amount_comparable = bool(comparable and normalized_units["amount_unit"] == "BASE")
    within = native["order_date"] != "UNKNOWN" and stamp(w["starts_at"]) <= stamp(native["order_date"]) <= fill
    complete = (status == "closed" and native["ft_is_open"] is False
        and native["amount"] != "UNKNOWN" and native["remaining"] == "0"
        and number(native["amount"], positive=True) == filled)
    reason = ("ORDER_NOT_PROVEN_COMPLETE" if not complete else
              "ORDER_CREATION_OUTSIDE_WINDOW_OR_UNKNOWN_NO_PARTIAL_CAUSALITY" if not within else
              "PRICE_UNITS_NOT_COMPARABLE" if not comparable else "CLOSED_AGGREGATE_REFERENCE")
    identity = {"window_id": w["window_id"], "policy_sha256": window["policy_sha256"],
        "run_id": w["run_id"], "package_sha256": w["package_sha256"],
        "strategy_class": w["strategy_class"], "trade_id": trade["id"],
        "pair": w["pair"], "order_id": order["order_id"]}
    economic = {**identity, "side": order["ft_order_side"], "order_type": order["order_type"],
        "native_order": native, "units": normalized_units}
    return {"window": w, "identity": identity,
        "cost_sample_key": "cost-order-"+raw_hash(canonical(identity)),
        "economic_sha256": raw_hash(canonical(economic)), "native_order": native,
        "units": normalized_units, "price_comparable": bool(comparable),
        "amount_comparable": amount_comparable, "closed_sample_ready": bool(complete and within and comparable),
        "readiness_reason": reason, "fill": fill, "filled": filled, "average": average}


def _selected_quote(q):
    return {key: q[key] for key in ("raw_sha256", "raw_bytes", "exchange_at", "bid", "ask")}


def freeze_asof_selection(*, window, samples, order, trade, units=None):
    """Pure deterministic proposal, persisted ONCE per stable cost key.

    Caller supplies the complete bounded protected inventory at selection;
    completeness and immutable persistence are not proven by this pure code.
    All witnesses remain evidence; HTTP retries never become extra trades.
    """
    c = _context(window, order, trade, units)
    need(type(samples) in (list, tuple) and 0 < len(samples) <= MAX_SAMPLES,
         "cost_quote_selection_capacity_no_truncation")
    candidates, witness_ids = [], set()
    for item in samples:
        need(type(item) is dict and set(item) == {"sample", "raw"}, "cost_quote_selection_shape")
        q = _sample(item["sample"], item["raw"], window)
        sid = item["sample"]["sample_sha256"]
        need(sid not in witness_ids, "cost_quote_duplicate_witness")
        witness_ids.add(sid)
        age = c["fill"]-stamp(q["exchange_at"])
        if stamp(q["received_at"]) <= c["fill"] and timedelta(0) <= age <= timedelta(
                milliseconds=c["window"]["max_pre_fill_age_ms"]):
            candidates.append(q)
    need(bool(candidates), "cost_quote_no_causal_asof_reference")
    chosen = max(candidates, key=lambda q: (stamp(q["exchange_at"]), q["raw_sha256"]))
    body = {"schema_version": 2, "contract_revision": 2, "kind": "FROZEN_ASOF_SELECTION_V2",
        "cost_sample_key": c["cost_sample_key"], "economic_sha256": c["economic_sha256"],
        "selection_rule": "LATEST_ELIGIBLE_EXCHANGE_TIME_THEN_RAW_SHA256",
        "selected_quote": _selected_quote(chosen)}
    inventory = sorted(witness_ids)
    return {"body": body, "selection_sha256": raw_hash(canonical(body)),
        "evidence": {"candidate_sample_sha256s": inventory,
                     "inventory_sha256": raw_hash(canonical(inventory))}}


def _selection(selection, context, q):
    need(type(selection) is dict and set(selection) == {"body", "selection_sha256", "evidence"},
         "cost_quote_frozen_selection_shape")
    expected = {"schema_version": 2, "contract_revision": 2, "kind": "FROZEN_ASOF_SELECTION_V2",
        "cost_sample_key": context["cost_sample_key"], "economic_sha256": context["economic_sha256"],
        "selection_rule": "LATEST_ELIGIBLE_EXCHANGE_TIME_THEN_RAW_SHA256",
        "selected_quote": _selected_quote(q)}
    need(selection["body"] == expected and selection["selection_sha256"] == raw_hash(canonical(expected)),
         "cost_quote_frozen_selection_conflict")
    e = selection["evidence"]
    need(type(e) is dict and set(e) == {"candidate_sample_sha256s", "inventory_sha256"},
         "cost_quote_selection_inventory")
    ids = e["candidate_sample_sha256s"]
    need(type(ids) is list and 0 < len(ids) <= MAX_SAMPLES
         and all(type(v) is str and HEX.fullmatch(v) for v in ids)
         and ids == sorted(set(ids)) and e["inventory_sha256"] == raw_hash(canonical(ids)),
         "cost_quote_selection_inventory")


def bind_fill(*, window, sample, raw, selection, order, trade, native_snapshot_sha256,
              snapshot_at, units=None):
    """Bind an actual native fill to its causal pre-fill public quote sample.

    This does not alter/build/validate any v1 observation or feedback event.
    Missing samples are reported by the caller as UNKNOWN; never retimestamp.
    Explicit amount/price units are required for quantity-scaled estimates.
    """
    c = _context(window, order, trade, units)
    w = c["window"]
    q = _sample(sample, raw, window)
    _selection(selection, c, q)
    need(type(native_snapshot_sha256) is str and HEX.fullmatch(native_snapshot_sha256),
         "cost_quote_native_binding")
    fill = c["fill"]
    need(fill <= stamp(snapshot_at), "cost_quote_fill_after_snapshot")
    need(stamp(q["received_at"]) <= fill, "cost_quote_received_after_fill")
    age = fill-stamp(q["exchange_at"])
    need(timedelta(0) <= age <= timedelta(milliseconds=w["max_pre_fill_age_ms"]),
         "cost_quote_pre_fill_age")
    filled, average = c["filled"], c["average"]
    reference = number(q["ask"] if order["ft_order_side"] == "buy" else q["bid"], positive=True)
    with localcontext(Context(prec=80)):
        signed_price_delta = (average-reference)*(1 if order["ft_order_side"] == "buy" else -1) if c["price_comparable"] else None
        adverse_bps = signed_price_delta/reference*10000 if signed_price_delta is not None else None
        profile_price = c["closed_sample_ready"]
        profile_amount = profile_price and c["amount_comparable"]
        core = {"schema_version": 2, "contract_revision": 2, "kind": "NATIVE_DRYRUN_ASOF_REFERENCE_V2",
            **c["identity"], "cost_sample_key": c["cost_sample_key"],
            "economic_sha256": c["economic_sha256"],
            "side": order["ft_order_side"], "order_type": order["order_type"],
            "filled_at": fill.isoformat().replace("+00:00", "Z"),
            "filled_quantity": text(filled), "average_fill_price": text(average),
            "fill_basis": "NATIVE_AGGREGATE_AVERAGE_AT_ORDER_FILLED_DATE_NOT_PER_FILL_EXECUTIONS",
            "native_fill_event_count": "UNKNOWN",
            "native_order": c["native_order"],
            "reference_price": text(reference), "reference_basis": "ASOF_ASK_BUY_BID_SELL_NOT_EXACT_FILL_QUOTE",
            "raw_sha256": q["raw_sha256"], "exchange_at": q["exchange_at"],
            "selection_sha256": selection["selection_sha256"],
            "age_microseconds": age//timedelta(microseconds=1),
            "signed_adverse_deviation_bps": text(adverse_bps) if profile_price else "UNKNOWN",
            "price_notional_quote": text(filled*average) if profile_amount else "UNKNOWN",
            "signed_adverse_deviation_quote": text(signed_price_delta*filled) if profile_amount else "UNKNOWN",
            "units": c["units"],
            "readiness": {"closed_sample": c["closed_sample_ready"], "reason": c["readiness_reason"],
                "price_comparable": c["price_comparable"], "amount_comparable": c["amount_comparable"],
                "per_fill_causality_proven": False,
                "profile_use": "FROZEN_COMPLETION_BENCHMARK_RULES_ONLY" if profile_price else "NOT_ELIGIBLE",
                "level": "FULL_BASE_QUOTE" if profile_amount else "PRICE_ONLY" if profile_price else "DIAGNOSTIC_ONLY"},
            "diagnostic": {"signed_benchmark_deviation_bps": text(adverse_bps) if adverse_bps is not None else "UNKNOWN",
                           "usable_for_profile": False},
            "sources": {"fill": "SIMULATED_NATIVE_SQLITE_AVERAGE",
                        "reference": "INDEPENDENT_PUBLIC_MARKET_OBSERVATION",
                        "fees": "NOT_INCLUDED_CONFIGURATION_RATE_IS_SEPARATE",
                        "live_execution": "NOT_OBSERVED"},
            "qualification": "DRYRUN_ASOF_BENCHMARK_NOT_LIVE_SLIPPAGE"}
    digest = raw_hash(canonical(core))
    return {**core, "reference_id": "cost-ref-"+digest,
            "evidence": {"native_snapshot_sha256": native_snapshot_sha256,
                         "snapshot_at": at(snapshot_at), "sample_sha256": sample["sample_sha256"],
                         "trade_is_open": _native_flag(trade.get("is_open")),
                         "request_started_at": q["request_started_at"], "received_at": q["received_at"],
                         "selection_inventory": selection["evidence"]}}


def classify_reference(first, incoming):
    """No storage/mutation. Consumer keys by cost_sample_key, not HTTP witness.

    A conflict retains both originals pending review, never overwrites the
    first frozen choice or counts another sample. This is not a new ledger.
    """
    def checked(record):
        need(type(record) is dict and "evidence" in record and "reference_id" in record,
             "cost_quote_reference_shape")
        core = {k:v for k,v in record.items() if k not in ("evidence", "reference_id")}
        fields = ("window_id", "policy_sha256", "run_id", "package_sha256",
                  "strategy_class", "trade_id", "pair", "order_id")
        need(core.get("contract_revision") == 2 and core.get("kind") == "NATIVE_DRYRUN_ASOF_REFERENCE_V2"
             and all(k in core for k in fields)
             and core.get("cost_sample_key") == "cost-order-"+raw_hash(canonical({k:core[k] for k in fields}))
             and record["reference_id"] == "cost-ref-"+raw_hash(canonical(core)),
             "cost_quote_reference_identity")
        return core
    b = checked(incoming)
    if first is None:
        return {"state": "FIRST_REFERENCE", "cost_sample_key": b["cost_sample_key"],
                "new_closed_sample_count": int(b["readiness"]["closed_sample"]),
                "incoming_witness_sha256": raw_hash(canonical(incoming["evidence"]))}
    a = checked(first)
    need(a["cost_sample_key"] == b["cost_sample_key"], "cost_quote_different_cost_sample_key")
    return {"state": "SAME_ECONOMIC_SAMPLE" if first["reference_id"] == incoming["reference_id"]
            else "CONFLICT_REQUIRES_REVIEW_KEEP_BOTH",
            "cost_sample_key": a["cost_sample_key"], "new_closed_sample_count": 0,
            "first_reference_id": first["reference_id"], "incoming_reference_id": incoming["reference_id"],
            "first_witness_sha256": raw_hash(canonical(first["evidence"])),
            "incoming_witness_sha256": raw_hash(canonical(incoming["evidence"]))}
