"""Explicit, versioned promotion criteria for a fine-screen result (pure function).

Replaces the scattered literals (minimum_trades=1 in four places). A candidate is
promoted only if every criterion holds; the decision records the criteria version
so a verdict can be re-checked later. Not wired into any runtime path yet.
"""
from decimal import Decimal, InvalidOperation

VERSION = "promotion-criteria-v1"
MIN_TRADES_FLOOR = 30          # continuing_plan requires 30..100000 minimum training trades
MIN_TRADES_CEILING = 100_000


def _dec(x, name):
    try:
        v = Decimal(str(x))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(name + " is not a number") from exc
    if not v.is_finite():
        raise ValueError(name + " must be finite")
    return v


def decide(*, trades, net_after_costs, max_drawdown, oos_sign_consistent,
           lookahead_free, minimum_trades, max_drawdown_limit):
    """Return (promote: bool, reasons: list[str], version: str)."""
    if type(trades) is not int or type(minimum_trades) is not int or not MIN_TRADES_FLOOR <= minimum_trades <= MIN_TRADES_CEILING:
        raise ValueError("minimum_trades outside explicit bounds")
    net = _dec(net_after_costs, "net_after_costs")
    dd = _dec(max_drawdown, "max_drawdown")
    limit = _dec(max_drawdown_limit, "max_drawdown_limit")
    if not (Decimal(0) <= dd <= Decimal(1)) or not (Decimal(0) < limit <= Decimal(1)):
        raise ValueError("drawdown outside [0, 1]")
    reasons = []
    if trades < minimum_trades:
        reasons.append("trades %d < minimum %d" % (trades, minimum_trades))
    if not net > 0:
        reasons.append("net after costs not positive")
    if dd > limit:
        reasons.append("max drawdown above limit")
    if oos_sign_consistent is not True:
        reasons.append("out-of-sample sign not consistent")
    if lookahead_free is not True:
        reasons.append("lookahead not cleared")
    return (not reasons), reasons, VERSION
