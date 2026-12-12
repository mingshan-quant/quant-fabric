"""Pure, optional DRYRUN cost observations from an already verified snapshot.

No DB, files, clock, network or trading calls. The caller owns snapshot/round
verification; this function binds their identities, it does not verify them.
Native ``price`` is a placement price, never a substitute for ``average``.
Native ``cost``/fee_*_cost are recorded values with UNKNOWN units, not notional
or authoritative cash fees. Units must be supplied explicitly for estimates.
Quotes are optional per-order fill-time observations, not current mark prices.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
import re

from producer.contract_v1 import ContractError, HEX64, canonical, sha256

UNKNOWN = "UNKNOWN"
MAX_ORDERS = 256  # Same finite native snapshot row bound; never truncate.
MAX_BYTES = 50_000
QUOTE_KEYS = frozenset({"order_id", "pair", "side", "source_at", "raw_sha256",
                        "bid", "ask", "source", "reference"})
UNIT_KEYS = frozenset({"amount_unit", "price_unit", "quote_currency", "funding_currency"})
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_CURRENCY = re.compile(r"[A-Z0-9]{1,16}\Z")
_PAIR = re.compile(r"[A-Z0-9]{1,16}/([A-Z0-9]{1,16})(?::[A-Z0-9]{1,16})?\Z")


def _number(value, *, signed=False, positive=False):
    if type(value) not in (str, int, float, Decimal):
        return None
    text = str(value)
    if len(text) > 96:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if (not number.is_finite() or len(number.as_tuple().digits) > 64
            or (number and not -24 <= number.adjusted() <= 24)
            or (not signed and number < 0) or (positive and number <= 0)):
        return None
    return number


def _text(number):
    if number is None:
        return UNKNOWN
    if number == 0:
        return "0"
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _at(value, *, native=False):
    if (type(value) is not str or len(value) > 40
            or not re.match(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}", value)):
        return UNKNOWN
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            if not native:
                return UNKNOWN
            # Freqtrade's declared SQLite order_filled_date -> UTC mapping.
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        return UNKNOWN


def _identity(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _order_identity(value, execution='DRYRUN'):
    # Native dry-run IDs contain the futures pair, including '/'. This is a
    # bound ledger value, never a filename; run/source identities stay strict.
    from executor.execution_environment import order_id_valid
    return order_id_valid(value, execution)


def _quote(raw, row, *, unit_ready, source_at):
    unknown = {"state": UNKNOWN, "reason": "NO_BOUND_FILL_TIME_QUOTE"}
    if raw is None:
        return unknown, None
    if type(raw) is not dict or set(raw) - QUOTE_KEYS:
        return {**unknown, "reason": "QUOTE_FIELDS_NOT_ALLOWLISTED"}, None
    at = _at(raw.get("source_at"))
    bid, ask = _number(raw.get("bid"), positive=True), _number(raw.get("ask"), positive=True)
    if (row["side"] not in ("buy", "sell")
            or raw.get("order_id") != row["order_id"] or raw.get("pair") != row["pair"]
            or raw.get("side") != row["side"] or raw.get("reference") != "SAME_ORDER_FILL"
            or at == UNKNOWN or at != row["filled_at"]
            or datetime.fromisoformat(at) > datetime.fromisoformat(source_at)
            or type(raw.get("raw_sha256")) is not str or not HEX64.fullmatch(raw["raw_sha256"])
            or type(raw.get("source")) is not str or not _ID.fullmatch(raw["source"])
            or bid is None or ask is None or bid > ask):
        return {**unknown, "reason": "QUOTE_IDENTITY_TIME_OR_VALUES_UNKNOWN"}, None
    reference = ask if row["side"] == "buy" else bid
    average, filled = _number(row["average_fill_price"], positive=True), _number(row["filled_quantity"])
    delta = None
    bps = None
    if unit_ready and average is not None and filled is not None and filled > 0:
        difference = (average - reference) * (1 if row["side"] == "buy" else -1)
        delta = difference * filled
        bps = difference / reference * Decimal(10000)
    return {"state": "BOUND_MARKET_OBSERVATION", "source": raw["source"],
            "source_at": at, "raw_sha256": raw["raw_sha256"],
            "bid": _text(bid), "ask": _text(ask), "reference_price": _text(reference),
            "adverse_deviation_quote": _text(delta), "adverse_deviation_bps": _text(bps),
            "qualification": "SIMULATED_AVERAGE_VS_QUOTE_NOT_LIVE_SLIPPAGE"}, delta


def _leg(rows, rate, *, unit_ready, uncertain_side=False):
    ids = [row["order_id"] for row in rows]
    quantities = [_number(row["filled_quantity"]) for row in rows]
    complete = not uncertain_side and all(value is not None for value in quantities)
    quantity = sum(quantities, Decimal(0)) if complete else None
    active = [row for row in rows if _number(row["filled_quantity"]) not in (None, Decimal(0))]
    prices_known = complete and all(_number(row["average_fill_price"], positive=True) is not None for row in active)
    weighted = sum((_number(row["filled_quantity"]) * _number(row["average_fill_price"])
                    for row in active), Decimal(0)) if prices_known else None
    average = weighted / quantity if prices_known and quantity and quantity > 0 else None
    notional = weighted if unit_ready and average is not None else None
    fee = notional * rate if notional is not None and rate is not None else None
    deltas = [_number(row["market_quote"].get("adverse_deviation_quote"), signed=True) for row in active]
    deviation = sum(deltas, Decimal(0)) if unit_ready and complete and active and all(d is not None for d in deltas) else None
    return {"order_ids": ids, "filled_quantity": _text(quantity),
            "weighted_average_fill_price": _text(average), "price_notional_quote": _text(notional),
            "fee_from_config_quote": _text(fee), "adverse_deviation_quote": _text(deviation)}


def build_cost_observation_v1(*, round_event_id, native_snapshot_sha256, trade, orders,
                              source_at, collected_at, quotes=(), units=None, execution_mode='DRYRUN'):
    """Return stable cost body/hash plus collection metadata, without mutation.

    ``units`` is explicit caller-verified metadata: amount_unit=BASE,
    price_unit=QUOTE_PER_BASE, quote_currency and optional funding_currency.
    Each quote permits only QUOTE_KEYS and must bind order/pair/side/hash and
    exactly the native order_filled_date, with reference=SAME_ORDER_FILL.
    Missing/invalid optional numbers become UNKNOWN; wrong source identities
    and capacity fail closed. An optional observer must not block the round.
    """
    if execution_mode not in ('DRYRUN','LIVE'):
        raise ContractError('cost_observation_execution_mode')
    if (not _identity(round_event_id) or type(native_snapshot_sha256) is not str
            or not HEX64.fullmatch(native_snapshot_sha256) or type(trade) is not dict
            or type(trade.get("id")) is not int or not 0 < trade["id"] <= 2**53 - 1
            or type(trade.get("pair")) is not str or not _PAIR.fullmatch(trade["pair"])
            or _at(source_at) == UNKNOWN or _at(collected_at) == UNKNOWN):
        raise ContractError("cost_observation_source_binding")
    if datetime.fromisoformat(_at(source_at)) > datetime.fromisoformat(_at(collected_at)):
        raise ContractError("cost_observation_source_after_collection")
    if (type(orders) not in (list, tuple) or type(quotes) not in (list, tuple)
            or len(orders) > MAX_ORDERS or len(quotes) > MAX_ORDERS):
        raise ContractError("cost_observation_capacity_no_truncation")
    if units is not None and (type(units) is not dict or set(units) - UNIT_KEYS):
        raise ContractError("cost_observation_unit_fields")
    units = units or {}
    currency = units.get("quote_currency")
    currency = currency if type(currency) is str and _CURRENCY.fullmatch(currency) else UNKNOWN
    if currency != _PAIR.fullmatch(trade["pair"]).group(1):
        currency = UNKNOWN
    funding_currency = units.get("funding_currency")
    funding_currency = funding_currency if type(funding_currency) is str and _CURRENCY.fullmatch(funding_currency) else UNKNOWN
    unit_ready = units.get("amount_unit") == "BASE" and units.get("price_unit") == "QUOTE_PER_BASE" and currency != UNKNOWN
    seen = set()
    quote_map = {}
    for quote in quotes:
        if type(quote) is not dict or not _order_identity(quote.get("order_id"), execution_mode):
            raise ContractError("cost_observation_quote_binding")
        if quote["order_id"] in quote_map:
            raise ContractError("cost_observation_duplicate_quote")
        quote_map[quote["order_id"]] = quote
    short = trade.get("is_short")
    direction = "SHORT" if short is True or type(short) is int and short == 1 else "LONG" if short is False or type(short) is int and short == 0 else UNKNOWN
    entry_side = "sell" if direction == "SHORT" else "buy" if direction == "LONG" else UNKNOWN
    rows = []
    with localcontext(Context(prec=80)):
        open_rate, close_rate = _number(trade.get("fee_open")), _number(trade.get("fee_close"))
        for order in orders:
            if (type(order) is not dict or not _order_identity(order.get("order_id"), execution_mode)
                    or type(order.get("ft_trade_id")) is not int or order["ft_trade_id"] != trade["id"]
                    or order.get("ft_pair") != trade["pair"] or order["order_id"] in seen):
                raise ContractError("cost_observation_order_binding")
            seen.add(order["order_id"])
            side = order.get("ft_order_side")
            side = side if side in ("buy", "sell") else UNKNOWN
            row = {"order_id": order["order_id"], "pair": trade["pair"], "side": side,
                   "order_type": order.get("order_type") if type(order.get("order_type")) is str
                                 and order["order_type"] in ("limit", "market") else UNKNOWN,
                   "leg": "ENTRY" if side == entry_side and side != UNKNOWN else "EXIT" if side != UNKNOWN and entry_side != UNKNOWN else UNKNOWN,
                   "filled_quantity": _text(_number(order.get("filled"))),
                   "average_fill_price": _text(_number(order.get("average"), positive=True)),
                   "placement_price": _text(_number(order.get("price"), positive=True)),
                   "native_recorded_cost": _text(_number(order.get("cost"))),
                   "native_cost_unit": UNKNOWN,
                   "filled_at": _at(order.get("order_filled_date"), native=True)}
            row["market_quote"], _ = _quote(quote_map.get(row["order_id"]), row, unit_ready=unit_ready, source_at=_at(source_at))
            rows.append(row)
        if set(quote_map) - seen:
            raise ContractError("cost_observation_unbound_quote")
        rows.sort(key=lambda row: row["order_id"])
        uncertain_side = direction == UNKNOWN or any(row["leg"] == UNKNOWN for row in rows)
        body = {"schema_version": 1, "kind": "cost_observation_v1", "mode": execution_mode,
                "qualification": "OBSERVATION_ONLY_NOT_LIVE_EXECUTION_COST" if execution_mode=='DRYRUN' else 'LIVE_NATIVE_RECORD_REQUIRES_VENUE_FEE_RECEIPT',
                "round_event_id": round_event_id, "native_snapshot_sha256": native_snapshot_sha256,
                "native_source": "FREQTRADE_SQLITE_CALLER_VERIFIED", "source_at": _at(source_at),
                "trade_id": str(trade["id"]), "pair": trade["pair"], "direction": direction,
                "units": {"amount_unit": "BASE" if units.get("amount_unit") == "BASE" else UNKNOWN,
                          "price_unit": "QUOTE_PER_BASE" if units.get("price_unit") == "QUOTE_PER_BASE" else UNKNOWN,
                          "quote_currency": currency},
                "fee_configuration": {"source": "NATIVE_TRADE_CONFIG_RATE", "open_rate": _text(open_rate), "close_rate": _text(close_rate)},
                "native_recorded_fees": {"open_cost": _text(_number(trade.get("fee_open_cost"))),
                                         "close_cost": _text(_number(trade.get("fee_close_cost"))),
                                         "unit": UNKNOWN, "qualification": "NOT_AUTHORITATIVE_CASH_FEE"},
                "funding": {"source": "NATIVE_DRYRUN_TRADE_FUNDING_FEES" if execution_mode=='DRYRUN' else 'NATIVE_LIVE_TRADE_FUNDING_FEES', "amount": _text(_number(trade.get("funding_fees"), signed=True)),
                            "currency": funding_currency, "sign": "AS_RECORDED_NOT_DIRECTION_INVERTED"},
                "entry": _leg([row for row in rows if row["leg"] == "ENTRY"], open_rate, unit_ready=unit_ready, uncertain_side=uncertain_side),
                "exit": _leg([row for row in rows if row["leg"] == "EXIT"], close_rate, unit_ready=unit_ready, uncertain_side=uncertain_side),
                "orders": rows}
        raw = canonical(body)
        if len(raw) > MAX_BYTES:
            raise ContractError("cost_observation_byte_limit_no_truncation")
        return {"body": body, "body_sha256": sha256(raw), "collected_at": _at(collected_at)}
