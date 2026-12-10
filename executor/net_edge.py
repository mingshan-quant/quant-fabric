"""Net edge after round-trip costs. Pure functions; the forecast sizing path in
executor/position_policy.py judges a signal's edge with net_edge().

Shadow step of the Hub position-manager plan (#1137 item 19): before any sizing change,
measure how much of the predicted edge survives fees, funding and slippage.
Round trip = entry fee + exit fee + funding over the holding periods + slippage.
"""
from decimal import Decimal, InvalidOperation

_ZERO = Decimal(0)


def _dec(x, name):
    try:
        v = Decimal(str(x))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} is not a number") from exc
    if not v.is_finite():
        raise ValueError(f"{name} must be finite")
    return v


def round_trip_cost(fee_rate, funding_rate, periods, slippage):
    """Cost of opening and closing one position, as a fraction of notional.

    fee_rate: per-side fee (taker/maker as applied); charged twice.
    funding_rate: funding per period (signed as paid by a long; a negative value is a rebate).
    periods: number of funding periods held (>= 0).
    slippage: total per-round-trip slippage fraction (>= 0).
    """
    fee = _dec(fee_rate, "fee_rate")
    fund = _dec(funding_rate, "funding_rate")
    n = _dec(periods, "periods")
    slip = _dec(slippage, "slippage")
    if not (_ZERO <= fee < 1):
        raise ValueError("fee_rate must be in [0, 1)")
    if n < _ZERO:
        raise ValueError("periods must be >= 0")
    if slip < _ZERO:
        raise ValueError("slippage must be >= 0")
    return 2 * fee + fund * n + slip


def net_edge(predicted_edge, fee_rate, funding_rate, periods, slippage):
    """Predicted edge minus round-trip cost. Negative means the trade loses after costs."""
    edge = _dec(predicted_edge, "predicted_edge")
    return edge - round_trip_cost(fee_rate, funding_rate, periods, slippage)
