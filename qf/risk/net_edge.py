"""Net edge after round-trip costs. Pure functions; the forecast sizing path in
executor/position_policy.py judges a signal's edge with net_edge().

Shadow step of the Hub position-manager plan (#1137 item 19): before any sizing change,
measure how much of the predicted edge survives fees, funding and slippage.
Round trip = entry fee + exit fee + funding over the holding periods + slippage.
"""
from decimal import Decimal, InvalidOperation
from typing import NamedTuple, Optional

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


class ForecastCost(NamedTuple):
    status: str
    periods: Optional[int]
    signed_funding: Optional[Decimal]
    sizing_funding: Optional[Decimal]
    net_strength: Optional[Decimal]


def forecast_cost(*, strength, fee_rate, slippage, side, entry_ms, holding_ms,
                  grace_ms, next_ms, interval_ms, events):
    """Estimate one forecast's costs per unit notional, without crediting rebates.

    The caller supplies a verified schedule and one (timestamp_ms, estimated
    long rate) per settlement in (entry, entry + holding + grace], in order.
    Quotes must be available at decision time. Never infer future rates from
    the last quote. UNKNOWN supplies no tradable net strength. The caller
    retains an unverified peer's gross weight for budget calculations only.
    """
    if side not in ('long', 'short'):
        raise ValueError('forecast side must be long or short')
    gross = _dec(strength, 'strength')
    if gross < 0:
        raise ValueError('forecast strength must be nonnegative')
    unknown = ForecastCost('UNKNOWN', None, None, None, None)
    if (any(type(x) is not int for x in (entry_ms, holding_ms, grace_ms, next_ms))
            or entry_ms < 0 or holding_ms <= 0 or grace_ms < 0 or next_ms < entry_ms):
        return unknown
    # Check the first settlement even when the reported time is outside the
    # window. A skipped interval could otherwise look like zero funding.
    if interval_ms is not None and (type(interval_ms) is not int or interval_ms <= 0
                                    or next_ms - entry_ms > interval_ms):
        return unknown
    end = entry_ms + holding_ms + grace_ms
    periods = 0
    if next_ms <= end:
        if interval_ms is None:
            return unknown
        if next_ms == entry_ms:
            next_ms += interval_ms
        periods = 1 + (end - next_ms) // interval_ms
    if not isinstance(events, (list, tuple)) or len(events) != periods:
        return unknown
    total = _ZERO
    for i, event in enumerate(events):
        if (not isinstance(event, (list, tuple)) or len(event) != 2
                or type(event[0]) is not int or event[0] != next_ms + i * interval_ms):
            return unknown
        try:
            total += _dec(event[1], 'funding rate')
        except (ArithmeticError, ValueError):
            return unknown
    signed = total if side == 'long' else -total
    payable = max(_ZERO, signed)
    # Already summed over the window. Apply once, never once per event.
    net = net_edge(gross, fee_rate, payable, 1, slippage)
    return ForecastCost('ESTIMATED' if periods else 'NO_SETTLEMENT_IN_HOLD',
                        periods, signed, payable, net)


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
