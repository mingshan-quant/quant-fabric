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
    cost = 2 * fee + fund * n + slip
    if not cost.is_finite():
        raise ValueError("round-trip cost is not finite")
    return cost


def net_edge(predicted_edge, fee_rate, funding_rate, periods, slippage):
    """Predicted edge minus round-trip cost. Negative means the trade loses after costs."""
    edge = _dec(predicted_edge, "predicted_edge")
    net = edge - round_trip_cost(fee_rate, funding_rate, periods, slippage)
    if not net.is_finite():
        raise ValueError("net edge is not finite")
    return net


MIN_CALIBRATION_SAMPLES = 30


def calibrate_linear(pred, realized):
    """Out-of-sample linear map realized ≈ a + b * pred, by least squares.

    Use before comparing a raw model prediction with round-trip cost: a raw |pred| is not an
    expected return (models shrink toward zero), so its slope b is measured first.
    Returns (a, b, n). Refuses too few or non-finite samples.
    """
    if len(pred) != len(realized):
        raise ValueError("pred and realized differ in length")
    n = len(pred)
    if n < MIN_CALIBRATION_SAMPLES:
        raise ValueError("calibration needs at least %d samples" % MIN_CALIBRATION_SAMPLES)
    x = [_dec(v, "pred") for v in pred]
    y = [_dec(v, "realized") for v in realized]
    mx = sum(x) / n
    my = sum(y) / n
    sxx = sum((xi - mx) ** 2 for xi in x)
    if sxx == _ZERO:
        raise ValueError("pred has no variance")
    sxy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    b = sxy / sxx
    a = my - b * mx
    if not (b.is_finite() and a.is_finite()):
        raise ValueError("calibration is not finite")
    return a, b, n


def calibrated_edge(pred, a, b, fee_rate, funding_rate, periods, slippage):
    """Expected edge after calibration, minus round-trip cost."""
    slope = _dec(b, "b")
    if slope <= _ZERO:
        raise ValueError("slope must be positive: a non-positive slope cannot support a trade")
    expected = _dec(a, "a") + slope * _dec(pred, "pred")
    if not expected.is_finite():
        raise ValueError("expected edge is not finite")
    net = expected - round_trip_cost(fee_rate, funding_rate, periods, slippage)
    if not net.is_finite():
        raise ValueError("net edge is not finite")
    return net
