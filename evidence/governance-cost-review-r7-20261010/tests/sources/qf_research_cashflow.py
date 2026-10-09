"""Bounded, development-only reconciliation of native Freqtrade trade exports.

No third-party imports, network calls, strategy selection or execution. Monetary
outputs are exact Decimal strings; native profit is never rewritten.
"""

import hashlib
import io
import json
import re
import zipfile
from decimal import Context, Decimal, DecimalException, localcontext
from pathlib import Path


SCHEMA = "cashflow_evidence_v1"
IMPLEMENTATION_VERSION = "1.0.2"
FREQTRADE_VERSION = "2026.8"
SOURCE_COMMIT = "9f10e357a93c1dcf10c2a2b367659214d89c073e"
MAX_TRADES = 10000
MAX_EXPORT_BYTES = 32 * 1024 * 1024
MAX_REPORT_BYTES = 64 * 1024 * 1024
MAX_NODES = 1000000
NATIVE_TOLERANCE = Decimal("0.0000001")
STAKE_EXPORT_QUANTUM = Decimal("0.00000001")
STAKE_EXPORT_HALF_QUANTUM = Decimal("0.000000005")
ZERO = Decimal(0)
SOURCES = {
    "commit": SOURCE_COMMIT,
    "tag": FREQTRADE_VERSION,
    "repository": "https://github.com/freqtrade/freqtrade",
    "trade_model_sha256": "c884ff5ae0009c2f9ebc6c0fb9c8cbf297fdcb416f5b48ff6486a4727bc60f9d",
    "exchange_sha256": "7789f81eb7420bdfa8f3fe108f624351c04e34a53b007b0f2b6f0b4dc35a2d21",
    "optimize_reports_sha256": "6ae98213facc41065248aa1415328bba37237ba2627f391bde7d84eb699febf6",
    "bt_fileutils_sha256": "459c18b724b46789309973ab6cf0ff8aa8ddf571310967d8b7a0930c5626bf2a",
}


class CashflowError(ValueError):
    def __init__(self, code, field, status="INVALID"):
        super().__init__("%s:%s" % (code, field))
        self.code, self.field, self.status = code, field, status


def _require(ok, code, field, status="INVALID"):
    if not ok:
        raise CashflowError(code, field, status)


def _number(value, field):
    _require(type(value) in (int, float, str, Decimal), "number_required", field)
    if isinstance(value, str):
        _require(len(value) <= 80 and re.fullmatch(
            r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value
        ), "invalid_decimal", field)
    try:
        number = Decimal(str(value))
    except (DecimalException, ValueError):
        raise CashflowError("invalid_decimal", field)
    _require(number.is_finite(), "nonfinite_number", field)
    parts = number.as_tuple()
    _require(len(parts.digits) <= 32 and -32 <= parts.exponent <= 24
             and number.copy_abs() <= Decimal("1e24"), "numeric_bound_exceeded", field)
    return number


def _num(obj, key, field, minimum=None, maximum=None):
    _require(key in obj and obj[key] is not None, "missing_number", field + "." + key, "UNKNOWN")
    value = _number(obj[key], field + "." + key)
    _require((minimum is None or value >= minimum)
             and (maximum is None or value <= maximum), "number_out_of_range", field + "." + key)
    return value


def _integer(value, field, minimum=0, maximum=MAX_TRADES):
    _require(type(value) is int and minimum <= value <= maximum, "integer_out_of_range", field)
    return value


def _text(value, field, maximum=160):
    _require(isinstance(value, str) and 0 < len(value) <= maximum
             and all(ord(c) >= 32 for c in value), "invalid_text", field)
    return value


def _decimal_text(value):
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _json_default(value):
    if isinstance(value, Decimal):
        return _decimal_text(value)
    raise TypeError("non_json_value")


def canonical_bytes(value, max_bytes=MAX_REPORT_BYTES):
    """UTF-8, sorted keys, compact separators, ASCII escaping, no NaN."""
    parts, size = [], 0
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False, default=_json_default)
    for part in encoder.iterencode(value):
        encoded = part.encode("utf-8")
        size += len(encoded)
        _require(size <= max_bytes, "serialized_byte_limit", "document")
        parts.append(encoded)
    return b"".join(parts)


def _export_number(value):
    """Bound JSON analytics without imposing monetary decimal scale.

    Freqtrade emits binary64 statistics such as tiny p-values. Financial fields
    still pass through the unchanged _number validator at their actual use.
    """
    _require(type(value) in (int, float, Decimal), "invalid_number", "export.number")
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    _require(number.is_finite(), "nonfinite_number", "export.number")
    sign, digits, exponent = number.as_tuple()
    _require(len(digits) <= 32 and -350 <= exponent <= 24 and number.copy_abs() <= Decimal("1e24"),
             "numeric_bound_exceeded", "export.number")


def _validate_tree(value):
    pending, nodes = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        _require(nodes <= MAX_NODES and depth <= 24, "structure_limit", "export")
        if isinstance(item, dict):
            _require(len(item) <= 512, "object_limit", "export")
            for key, child in item.items():
                _text(key, "export.key", 256)
                pending.append((child, depth + 1))
        elif isinstance(item, list):
            _require(len(item) <= MAX_TRADES, "collection_limit", "export")
            pending.extend((child, depth + 1) for child in item)
        elif item is None or type(item) is bool:
            continue
        elif type(item) in (int, float, Decimal):
            _export_number(item)
        else:
            _require(isinstance(item, str) and len(item) <= 4096, "value_limit", "export")


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        _require(key not in obj, "duplicate_json_key", "export")
        obj[key] = value
    return obj


def _invalid_constant(_value):
    raise CashflowError("nonfinite_number", "export")


def native_profit_fields_for_json(strategy):
    """Project only selected native fields; preserve Decimal value and scale."""
    projected = {}
    for key in ("profit_total_abs", "profit_total", "profit_total_pct"):
        if key not in strategy:
            continue
        value = strategy[key]
        if isinstance(value, Decimal):
            _number(value, "strategy." + key)
            value = str(value)
        projected[key] = value
    return projected


def load_export_bytes(raw, zip_export=False):
    """Parse the exact bounded bytes already hashed by a recovery caller."""
    _require(isinstance(raw, bytes) and len(raw) <= MAX_EXPORT_BYTES, "export_byte_limit", "export")
    if zip_export:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            _require(len(infos) <= 128, "zip_member_limit", "export")
            candidates = [info for info in infos if info.filename.endswith(".json")
                          and not info.filename.endswith((".meta.json", "_config.json"))]
            _require(len(candidates) == 1, "ambiguous_export_json", "export", "UNKNOWN")
            info = candidates[0]
            _require(info.file_size <= MAX_EXPORT_BYTES, "export_byte_limit", "export")
            with archive.open(info) as stream:
                raw = stream.read(MAX_EXPORT_BYTES + 1)
    _require(len(raw) <= MAX_EXPORT_BYTES, "export_byte_limit", "export")
    try:
        result = json.loads(raw, parse_float=Decimal, parse_constant=_invalid_constant,
                            object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, CashflowError):
            raise
        raise CashflowError("invalid_json", "export") from None
    _validate_tree(result)
    return result


def load_export(result_path):
    """Bound uncompressed JSON too; never pick an arbitrary ZIP JSON member."""
    path = Path(result_path)
    _require(path.stat().st_size <= MAX_EXPORT_BYTES, "export_byte_limit", "export")
    with path.open("rb") as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    return load_export_bytes(raw, path.suffix.lower() == ".zip")


def _contract(params):
    _require(isinstance(params, dict) and params.get("require_trade_cashflows") is True,
             "explicit_activation_required", "require_trade_cashflows")
    contract = params.get("cashflow_evidence_contract")
    _require(isinstance(contract, dict), "contract_required", "cashflow_evidence_contract", "UNKNOWN")
    expected = {
        "schema": SCHEMA, "evidence_class": "development",
        "freqtrade_version": FREQTRADE_VERSION,
        "amount_semantics": "freqtrade_base_currency",
        "position_model": "single_entry_single_exit",
    }
    allowed = set(expected) | {"market_type", "stake_currency", "max_trades", "fee_rate_per_leg", "slippage",
                               "preregistered_stress"}
    _require(set(contract) == allowed, "contract_fields_mismatch", "cashflow_evidence_contract")
    for key, value in expected.items():
        _require(contract[key] == value, "unsupported_contract_semantics", key, "UNKNOWN")
    _require(contract["market_type"] in ("spot", "futures"), "unsupported_market", "market_type", "UNKNOWN")
    _text(contract["stake_currency"], "stake_currency", 24)
    _integer(contract["max_trades"], "max_trades", 1)
    _num(contract, "fee_rate_per_leg", "contract", ZERO, Decimal(1))
    slip = contract["slippage"]
    stress = contract["preregistered_stress"]
    _require(isinstance(slip, dict) and set(slip) == {"open_rate", "close_rate"},
             "slippage_contract_required", "slippage", "UNKNOWN")
    stress_keys = {"registration_id", "open_slippage_rate", "close_slippage_rate",
                   "additional_fee_rate", "adverse_funding_rate_once"}
    _require(isinstance(stress, dict) and set(stress) == stress_keys,
             "stress_contract_required", "preregistered_stress", "UNKNOWN")
    _text(stress["registration_id"], "preregistered_stress.registration_id")
    for key in slip:
        _num(slip, key, "slippage", ZERO, Decimal(1))
    for key in sorted(stress_keys - {"registration_id"}):
        _num(stress, key, "preregistered_stress", ZERO, Decimal(1))
    if contract["market_type"] == "spot":
        _require(_number(stress["adverse_funding_rate_once"], "stress.funding") == 0,
                 "spot_funding_stress", "preregistered_stress")
    return contract


def _close(actual, expected, field, tolerance=NATIVE_TOLERANCE):
    _require(abs(actual - expected) <= tolerance, "value_mismatch", field, "MISMATCH")


def _trade(trade, index, contract):
    field = "trades[%d]" % index
    _require(isinstance(trade, dict), "trade_object_required", field)
    _require(trade.get("is_open") is False
             and ("has_open_orders" not in trade or trade["has_open_orders"] is False),
             "closed_trade_required", field, "UNKNOWN")
    _require(type(trade.get("is_short")) is bool, "direction_required", field, "UNKNOWN")
    short = trade["is_short"]
    mode = contract["market_type"]
    _require("trading_mode" not in trade or trade["trading_mode"] == mode,
             "market_mismatch", field, "MISMATCH")
    pair = _text(trade.get("pair"), field + ".pair")
    currency = contract["stake_currency"]
    pattern = r"[^/: ]+/" + re.escape(currency) + (":" + re.escape(currency) if mode == "futures" else "")
    _require(re.fullmatch(pattern, pair), "nonlinear_or_currency_mismatch", field + ".pair", "UNKNOWN")
    for key in ("stake_currency", "quote_currency"):
        if key in trade:
            _require(trade[key] == currency, "currency_mismatch", field + "." + key, "MISMATCH")
    for key in ("nr_of_successful_entries", "nr_of_successful_exits"):
        if key in trade:
            _require(type(trade[key]) is int and trade[key] == 1,
                     "single_entry_exit_required", field + "." + key, "UNKNOWN")
    _require(trade.get("exit_reason") != "liquidation", "liquidation_cost_unknown", field, "UNKNOWN")
    amount = _num(trade, "amount", field)
    opening = _num(trade, "open_rate", field)
    closing = _num(trade, "close_rate", field)
    leverage = _num(trade, "leverage", field, Decimal(1), Decimal(1000))
    stake = _num(trade, "stake_amount", field)
    _require(min(amount, opening, closing, stake) > 0, "positive_amount_price_stake_required", field)
    if mode == "spot":
        _require(not short and leverage == 1, "spot_direction_leverage_invalid", field)
    contract_size = trade.get("contract_size")
    # Native BT_DATA_COLUMNS omits contract_size and per-trade trading_mode.
    # Amount is already base-normalized, so no absent multiplier is invented.
    if contract_size is not None:
        contract_size = _num(trade, "contract_size", field)
        _require(contract_size > 0, "positive_contract_size_required", field)
    open_time = _integer(trade.get("open_timestamp"), field + ".open_timestamp", 0, 10**15)
    close_time = _integer(trade.get("close_timestamp"), field + ".close_timestamp", open_time, 10**15)
    orders = trade.get("orders")
    _require(isinstance(orders, list) and len(orders) == 2,
             "complete_two_order_export_required", field + ".orders", "UNKNOWN")
    entry_side, exit_side = ("sell", "buy") if short else ("buy", "sell")
    for i, (side, price) in enumerate(((entry_side, opening), (exit_side, closing))):
        order = orders[i]
        opath = field + ".orders[%d]" % i
        _require(isinstance(order, dict) and order.get("ft_is_entry") is (i == 0)
                 and order.get("ft_order_side") == side, "order_side_mismatch", opath, "MISMATCH")
        # Minified backtest orders carry filled whole-order base amounts. Refuse
        # rounded trade quantities that cannot reproduce the complete two legs.
        _close(_num(order, "amount", opath), amount, opath + ".amount", ZERO)
        _close(_num(order, "safe_price", opath), price, opath + ".safe_price", ZERO)
        stamp = _integer(order.get("order_filled_timestamp"), opath + ".timestamp", open_time, close_time)
        if i:
            _require(stamp >= entry_time, "order_time_mismatch", opath, "MISMATCH")
        else:
            entry_time = stamp
        for key in ("ft_fee_base", "remaining"):
            if key in order:
                _close(_num(order, key, opath), ZERO, opath + "." + key, ZERO)
        if "filled" in order:
            _close(_num(order, "filled", opath), amount, opath + ".filled", ZERO)
        if "is_open" in order:
            _require(order["is_open"] is False, "open_order_unsupported", opath, "UNKNOWN")
    open_notional, close_notional = amount * opening, amount * closing
    # Native Trade.to_json rounds stake to 8dp. Only that lost half-quantum
    # scales with leverage; exact order amounts/prices and profit bounds do not.
    stake_tolerance = (
        STAKE_EXPORT_HALF_QUANTUM * leverage
        if stake == stake.quantize(STAKE_EXPORT_QUANTUM) else ZERO
    )
    stake_delta = stake * leverage - open_notional
    _close(stake * leverage, open_notional, field + ".stake_leverage_notional", stake_tolerance)
    if trade.get("max_stake_amount") is not None:
        _close(_num(trade, "max_stake_amount", field), stake, field + ".max_stake_amount")
    if trade.get("interest_rate") is not None:
        _close(_num(trade, "interest_rate", field), ZERO, field + ".interest_rate", ZERO)
    fee_open_rate = _num(trade, "fee_open", field, ZERO, Decimal(1))
    fee_close_rate = _num(trade, "fee_close", field, ZERO, Decimal(1))
    expected_fee = _number(contract["fee_rate_per_leg"], "contract.fee_rate_per_leg")
    _close(fee_open_rate, expected_fee, field + ".fee_open_contract", ZERO)
    _close(fee_close_rate, expected_fee, field + ".fee_close_contract", ZERO)
    fee_open, fee_close = open_notional * fee_open_rate, close_notional * fee_close_rate
    funding = _num(trade, "funding_fees", field)
    if mode == "spot":
        _close(funding, ZERO, field + ".spot_funding", ZERO)
    funding_fields = ["funding_fee" in order for order in orders]
    if any(funding_fields):
        _require(all(funding_fields), "incomplete_order_funding", field, "UNKNOWN")
        _close(sum((_num(o, "funding_fee", field + ".orders") for o in orders), ZERO),
               funding, field + ".order_funding_sum")
    gross = (open_notional - close_notional) if short else (close_notional - open_notional)
    reconstructed = gross - fee_open - fee_close + funding
    native = _num(trade, "profit_abs", field)
    delta = reconstructed - native
    # Freqtrade fee_*_cost is not authoritative: its recalc path uses margin
    # stake for fee_open_cost. Use the native price-notional/rate formula only.
    if trade.get("close_profit_abs") is not None:
        _close(_num(trade, "close_profit_abs", field), native, field + ".close_profit_abs")
    slip, stress = contract["slippage"], contract["preregistered_stress"]
    slip_open = open_notional * _number(slip["open_rate"], "slippage.open_rate")
    slip_close = close_notional * _number(slip["close_rate"], "slippage.close_rate")
    stress_open = open_notional * _number(stress["open_slippage_rate"], "stress.open_slippage_rate")
    stress_close = close_notional * _number(stress["close_slippage_rate"], "stress.close_slippage_rate")
    stress_fee = (open_notional + close_notional) * _number(stress["additional_fee_rate"], "stress.additional_fee_rate")
    stress_funding = open_notional * _number(stress["adverse_funding_rate_once"], "stress.adverse_funding_rate_once")
    values = {
        "amount_base": amount, "open_rate": opening, "close_rate": closing,
        "leverage": leverage, "stake_amount": stake,
        "stake_notional_delta": stake_delta, "stake_notional_tolerance": stake_tolerance,
        "open_notional": open_notional, "close_notional": close_notional,
        "fee_open_rate": fee_open_rate, "fee_close_rate": fee_close_rate,
        "gross_price_pnl": gross, "fee_open": fee_open, "fee_close": fee_close,
        "funding_cashflow": funding, "reconstructed_net_profit": reconstructed,
        "native_profit_abs": native, "native_reconciliation_delta": delta,
        "slippage_open": slip_open, "slippage_close": slip_close,
        "net_after_slippage": native - slip_open - slip_close,
        "stress_slippage_open": stress_open, "stress_slippage_close": stress_close,
        "stress_additional_fee": stress_fee, "stress_adverse_funding": stress_funding,
        "stress_net": native - stress_open - stress_close - stress_fee - stress_funding,
    }
    row = {key: _decimal_text(value) for key, value in values.items()}
    row.update({"trade_index": index, "pair": pair, "direction": "short" if short else "long",
                "open_timestamp": open_time, "close_timestamp": close_time,
                "contract_size": _decimal_text(contract_size) if contract_size is not None else None,
                "amount_semantics": "freqtrade_base_currency_no_contract_or_leverage_multiplier",
                "native_reconciliation_ok": abs(delta) <= NATIVE_TOLERANCE})
    sign = Decimal(1) if short else Decimal(-1)
    transactions = []
    legs = (("open_price", sign * open_notional, entry_time),
            ("open_fee", -fee_open, entry_time),
            ("close_price", -sign * close_notional, stamp),
            ("close_fee", -fee_close, stamp),
            ("funding_aggregate", funding, None))
    for kind, cashflow, timestamp in legs:
        transactions.append({"trade_index": index, "kind": kind, "timestamp": timestamp,
                             "currency": currency, "cashflow": _decimal_text(cashflow)})
    _close(sum((Decimal(t["cashflow"]) for t in transactions), ZERO),
           reconstructed, field + ".transaction_sum", ZERO)
    return row, transactions, values


SUM_FIELDS = (
    "open_notional", "close_notional", "gross_price_pnl", "fee_open", "fee_close",
    "funding_cashflow", "reconstructed_net_profit", "native_profit_abs",
    "native_reconciliation_delta", "slippage_open", "slippage_close", "net_after_slippage",
    "stress_slippage_open", "stress_slippage_close", "stress_additional_fee",
    "stress_adverse_funding", "stress_net",
)


def _base_report():
    return {
        "schema": SCHEMA, "implementation_version": IMPLEMENTATION_VERSION,
        "status": "INVALID", "valid": False, "complete": False,
        "evidence_class": "development", "builder_side": True,
        "independent_acceptance": False, "oos_promotion_eligible": False,
        "live_trading_authorized": False, "source": dict(SOURCES),
        "native_profit_abs_tolerance": _decimal_text(NATIVE_TOLERANCE),
        "stake_export_rounding_quantum": _decimal_text(STAKE_EXPORT_QUANTUM),
        "stake_notional_tolerance_basis": "native_8dp_half_quantum_times_leverage_only",
        "errors": [], "trades": [], "transactions": [], "totals": None,
        "count": {"observed": None, "declared": None, "emitted": 0},
        "input_sha256": None, "contract_sha256": None,
        "accounting_basis": "economic_price_legs_not_futures_wallet_debits",
        "funding_basis": "native_signed_trade_aggregate_positive_income_added_once",
        "slippage_basis": "task_assumed_adverse_rate_times_exported_leg_notional_not_measured_slippage",
        "validity_scope": "arithmetic_reconciliation_not_historical_funding_data_completeness",
        "stress_basis": "alternative_to_baseline_slippage_incremental_costs_from_native_net",
        "preregistration_verification": "task_assertion_only_not_independently_verified",
        "legacy_fields_preserved": True,
        "legacy_risk_estimates_authoritative_for_cashflows": False,
    }


def _summary_counts(strategy, trades, declared):
    counts = {
        "wins": sum(_number(t["profit_abs"], "profit_abs") > 0 for t in trades),
        "draws": sum(_number(t["profit_abs"], "profit_abs") == 0 for t in trades),
        "losses": sum(_number(t["profit_abs"], "profit_abs") < 0 for t in trades),
    }
    if any(key in strategy for key in counts):
        for key, expected in counts.items():
            _require(_integer(strategy.get(key), key) == expected,
                     "trade_count_mismatch", key, "MISMATCH")
    # Native summary TOTAL rows duplicate component rows; never count them twice.
    for key in ("results_per_pair", "results_per_enter_tag", "exit_reason_summary", "mix_tag_stats"):
        if key not in strategy:
            continue
        summary = strategy[key]
        _require(isinstance(summary, list), "summary_list_required", key)
        total_rows, components = [], 0
        for item in summary:
            _require(isinstance(item, dict), "summary_object_required", key)
            count = _integer(item.get("trades"), key + ".trades")
            if item.get("key") == "TOTAL":
                total_rows.append(count)
            else:
                components += count
        _require(len(total_rows) <= 1 and components == declared
                 and (not total_rows or total_rows[0] == declared),
                 "trade_count_mismatch", key, "MISMATCH")


def _build(export_data, strategy_name, params, report):
    contract = _contract(params)
    _validate_tree(contract)
    report["contract"] = json.loads(canonical_bytes(contract))
    report["contract_sha256"] = hashlib.sha256(canonical_bytes(contract)).hexdigest()
    _require(isinstance(export_data, dict) and isinstance(export_data.get("strategy"), dict),
             "strategy_collection_required", "strategy", "UNKNOWN")
    strategy = export_data["strategy"].get(strategy_name)
    _require(isinstance(strategy, dict), "exact_strategy_required", "strategy", "UNKNOWN")
    trades = strategy.get("trades")
    _require(isinstance(trades, list), "trade_collection_required", "trades", "UNKNOWN")
    report["count"]["observed"] = len(trades)
    _require(len(trades) <= contract["max_trades"], "trade_limit_exceeded", "trades")
    declared = _integer(strategy.get("total_trades"), "total_trades")
    report["count"]["declared"] = declared
    _require(declared == len(trades), "trade_count_mismatch", "total_trades", "MISMATCH")
    _validate_tree(strategy)
    report["input_sha256"] = hashlib.sha256(canonical_bytes(
        {"strategy_name": strategy_name, "strategy": strategy}, MAX_EXPORT_BYTES)).hexdigest()
    report["strategy"] = _text(strategy_name, "strategy_name")
    for key, expected in (("trading_mode", contract["market_type"]),
                          ("stake_currency", contract["stake_currency"])):
        _require(strategy.get(key) == expected, "strategy_context_mismatch", key, "MISMATCH")
    native_total = _num(strategy, "profit_total_abs", "strategy")
    report["native_profit_total_abs"] = _decimal_text(native_total)
    totals = {key: ZERO for key in SUM_FIELDS}
    rows, transactions, seen = [], [], set()
    for index, trade in enumerate(trades):
        row, events, values = _trade(trade, index, contract)
        identity = (row["pair"], row["direction"], row["open_timestamp"], row["close_timestamp"])
        _require(identity not in seen, "duplicate_trade", "trades[%d]" % index, "MISMATCH")
        seen.add(identity)
        rows.append(row)
        transactions.extend(events)
        for key in totals:
            totals[key] += values[key]
    longs = sum(row["direction"] == "long" for row in rows)
    for key, expected in (("trade_count_long", longs), ("trade_count_short", len(rows) - longs)):
        if key in strategy:
            _require(_integer(strategy[key], key) == expected, "trade_count_mismatch", key, "MISMATCH")
    _summary_counts(strategy, trades, declared)
    comparison = export_data.get("strategy_comparison")
    if comparison is not None:
        _require(isinstance(comparison, list) and len(comparison) <= 512,
                 "strategy_comparison_invalid", "strategy_comparison")
        matches = [item for item in comparison if isinstance(item, dict) and item.get("key") == strategy_name]
        _require(len(matches) == 1 and _integer(matches[0].get("trades"), "strategy_comparison.trades") == declared,
                 "trade_count_mismatch", "strategy_comparison", "MISMATCH")
    aggregate_delta = totals["native_profit_abs"] - native_total
    # A fixed aggregate bound cannot hide offsetting per-trade mismatches.
    mismatches = [row["trade_index"] for row in rows if not row["native_reconciliation_ok"]]
    if abs(aggregate_delta) > NATIVE_TOLERANCE or (not trades and native_total != 0):
        report["errors"].append({"code": "native_aggregate_mismatch", "field": "profit_total_abs"})
    if mismatches:
        report["errors"].append({"code": "native_trade_mismatch", "trade_indices": mismatches})
    report.update({
        "trades": rows, "transactions": transactions,
        "totals": {
            {"gross_price_pnl": "price_pnl", "funding_cashflow": "funding_pnl"}.get(key, key):
            _decimal_text(value) for key, value in totals.items()
        },
        "complete": True,
        "reconciliation": {"native_aggregate_delta": _decimal_text(aggregate_delta),
                           "all_trades_agree": not mismatches,
                           "aggregate_agrees": abs(aggregate_delta) <= NATIVE_TOLERANCE
                           and (bool(trades) or native_total == 0)},
    })
    report["count"].update({"emitted": len(rows), "transactions": len(transactions)})
    report["valid"] = not report["errors"]
    report["totals"].update({
        "fees": _decimal_text(totals["fee_open"] + totals["fee_close"]),
        "slippage_cost": _decimal_text(totals["slippage_open"] + totals["slippage_close"]),
    })
    report["status"] = "VALID" if report["valid"] else "MISMATCH"


def build_cashflow_evidence(export_data, strategy_name, params):
    """Return a full bounded report, or a bounded fail-closed diagnostic.

    Semantic/shape failures do not expose partial tables as complete evidence.
    Native profit mismatches retain the complete diagnostic table, valid=False.
    """
    report = _base_report()
    try:
        # Bounds above cap products at 96 significant digits. This independent
        # context prevents caller Decimal settings from changing replay results.
        with localcontext(Context(prec=256)):
            _build(export_data, strategy_name, params, report)
    except CashflowError as exc:
        report.update({"status": exc.status, "valid": False, "complete": False,
                       "errors": [{"code": exc.code, "field": exc.field}],
                       "trades": [], "transactions": [], "totals": None})
        report["count"]["emitted"] = 0
    except (DecimalException, ValueError, TypeError, RecursionError, OverflowError):
        report.update({"status": "INVALID", "valid": False, "complete": False,
                       "errors": [{"code": "malformed_input", "field": "export_or_contract"}],
                       "trades": [], "transactions": [], "totals": None})
        report["count"]["emitted"] = 0
    try:
        payload = canonical_bytes(report)
    except CashflowError:
        report = _base_report()
        report["errors"] = [{"code": "report_byte_limit", "field": "report"}]
        payload = canonical_bytes(report)
    report["canonical_sha256"] = hashlib.sha256(payload).hexdigest()
    return report


def failed_cashflow_evidence(code="export_load_or_parse_failed"):
    """Bounded transport/parser diagnostic without exception text or paths."""
    report = _base_report()
    report["errors"] = [{"code": code, "field": "export"}]
    report["canonical_sha256"] = hashlib.sha256(canonical_bytes(report)).hexdigest()
    return report


HISTORICAL_REPLAY_CONTRACT = 'cashflow_v1_1.0.1_identity_replay_under_1.0.2_v1'


def replay_historical_cashflow_report(current, reported):
    """Prove an old valid witness against complete current arithmetic.

    This does NOT execute/claim the old engine or upgrade an old sample. It
    reconstructs the exact historical identity only when every non-identity
    field of the current valid result agrees. No hash/version guard is omitted:
    both canonical hashes are verified and the exact old bytes are reproduced.
    The only admitted cross-version pair is 1.0.1 under this pinned 1.0.2 engine.
    """
    _require(type(current) is dict and type(reported) is dict,
             'historical_report_shape', 'report', 'MISMATCH')
    _require(IMPLEMENTATION_VERSION == '1.0.2' and
             current.get('implementation_version') == '1.0.2' and
             reported.get('implementation_version') == '1.0.1',
             'historical_version_unsupported', 'implementation_version', 'MISMATCH')
    for value in (current, reported):
        _require(value.get('schema') == SCHEMA and value.get('status') == 'VALID' and
                 value.get('valid') is True and value.get('complete') is True and
                 value.get('errors') == [], 'historical_valid_complete_required', 'report', 'MISMATCH')
        declared = value.get('canonical_sha256')
        _require(type(declared) is str and re.fullmatch('[0-9a-f]{64}', declared),
                 'historical_hash_shape', 'canonical_sha256', 'MISMATCH')
        body = {k:v for k,v in value.items() if k != 'canonical_sha256'}
        _require(hashlib.sha256(canonical_bytes(body)).hexdigest() == declared,
                 'historical_hash_not_self_consistent', 'canonical_sha256', 'MISMATCH')
    # canonical_bytes also preserves JSON distinctions that Python == would
    # conflate (for example bool/int); no tolerance or decimal coercion is added.
    projected = json.loads(canonical_bytes({k:v for k,v in current.items() if k != 'canonical_sha256'}))
    projected['implementation_version'] = '1.0.1'
    projected['canonical_sha256'] = hashlib.sha256(canonical_bytes(projected)).hexdigest()
    _require(canonical_bytes(projected) == canonical_bytes(reported),
             'historical_economic_or_source_fields_changed', 'report', 'MISMATCH')
    return projected
