"""Pure, conservative 1x USDT-linear minimum-order check; never sends orders.

Caller must refresh public rules and quote before every entry. A historical PASS
is not a current quote. Monetary inputs/outputs are decimal strings, not floats.
"""
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from datetime import datetime, timezone
from producer.contract_v1 import ContractError, utc


def decimal(value):
    if type(value) is not str or len(value) > 64:
        raise ContractError("market_decimal_string_required")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ContractError("market_decimal_invalid") from None
    if not result.is_finite() or result <= 0:
        raise ContractError("market_decimal_positive_required")
    return result


def evaluate(info, quote, *, rules_observed_at, quote_observed_at, now=None,
             cap="50", stoploss="-0.03", reserve="0.05", order_type="MARKET"):
    """Return a fresh compatible minimum quantity or a fixed rejection code.

    Mirrors installed FT2026.9's min-stake margin/stoploss reserve at 1x;
    selects the stricter LOT_SIZE and MARKET_LOT_SIZE constraints for MARKET.
    No relaxation of capital, max quantity or minimum notional is performed.
    """
    now = now or datetime.now(timezone.utc)
    if not 0 <= (now - utc(rules_observed_at)).total_seconds() <= 300:
        raise ContractError("market_rules_stale_or_future")
    if not 0 <= (now - utc(quote_observed_at)).total_seconds() <= 30:
        raise ContractError("market_quote_stale_or_future")
    if type(info) is not dict or type(quote) is not dict:
        raise ContractError("market_object_required")
    order_types = info.get("orderTypes")
    if type(order_types) is not list or any(type(x) is not str for x in order_types):
        raise ContractError("market_identity_or_type")
    symbol = info.get("symbol")
    if (symbol not in ("ETHUSDT", "BNBUSDT") or quote.get("symbol") != symbol
            or info.get("status") != "TRADING" or info.get("contractType") != "PERPETUAL"
            or info.get("quoteAsset") != "USDT" or info.get("marginAsset") != "USDT"
            or order_type not in ("LIMIT", "MARKET") or order_type not in order_types):
        raise ContractError("market_identity_or_type")
    filters = info.get("filters")
    if type(filters) is not list or any(type(x) is not dict or type(x.get("filterType")) is not str for x in filters):
        raise ContractError("market_filters_required")
    table = {x.get("filterType"): x for x in filters}
    if len(table) != len(filters):
        raise ContractError("market_filter_duplicate")
    try:
        lots = [table["LOT_SIZE"]]
        if order_type == "MARKET":
            lots.append(table["MARKET_LOT_SIZE"])
        minimum = decimal(table["MIN_NOTIONAL"]["notional"])
        steps = [decimal(x["stepSize"]) for x in lots]
        mins = [decimal(x["minQty"]) for x in lots]
        maximum = min(decimal(x["maxQty"]) for x in lots)
        ask, bid, cap = decimal(quote["askPrice"]), decimal(quote["bidPrice"]), decimal(cap)
        if ask < bid or cap > 50:
            raise ContractError("market_quote_or_cap")
        if type(stoploss) is not str or type(reserve) is not str:
            raise ContractError("market_reserve_format")
        loss, extra = abs(Decimal(stoploss)), Decimal(reserve)
        if not loss.is_finite() or not extra.is_finite() or not 0 <= loss < 1 or not 0 <= extra <= Decimal("0.5"):
            raise ContractError("market_reserve_range")
        margin = 1 + extra
        loss_reserve = max(min(margin / (1 - loss), Decimal("1.5")), Decimal(1))
        # Both buy and sell sides must fit the cap. Use bid for minimum stake,
        # ask for maximum exposure. Require all exchange quantity steps.
        stake = max(minimum * loss_reserve, max(mins) * ask * margin)
        quantity = stake / bid
        # Binance steps are decimal powers; reject unsupported mixed lattices.
        step = max(steps)
        if any(step % x != 0 for x in steps):
            raise ContractError("market_step_lattice_unsupported")
        quantity = (quantity / step).to_integral_value(rounding=ROUND_CEILING) * step
        if quantity > maximum or quantity * ask > cap:
            raise ContractError("market_minimum_exceeds_cap")
        if quantity * bid < minimum or any(quantity % x for x in steps):
            raise ContractError("market_quantity_invalid")
    except (KeyError, TypeError, InvalidOperation, ZeroDivisionError):
        raise ContractError("market_rule_or_decimal_invalid") from None
    return {"symbol": symbol, "pair": "ETH/USDT:USDT" if symbol == "ETHUSDT" else "BNB/USDT:USDT",
            "decision": "COMPATIBLE_FRESH", "leverage": 1, "contract_size": "1",
            "quantity": format(quantity, "f"), "notional_at_ask": str(quantity * ask),
            "min_engine_stake": str(stake), "cap": str(cap), "order_type": order_type,
            "rules_observed_at": rules_observed_at, "quote_observed_at": quote_observed_at,
            "rules_max_age_seconds": 300, "quote_max_age_seconds": 30,
            "no_order_sent": True}
