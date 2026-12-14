"""Offline per-trade slippage re-estimate of a backtest trade list (#1265 D3).

Freqtrade backtests charge fees and funding but no slippage. This re-prices each
closed trade with a frozen slippage model, using only hourly candles closed before
each leg, and reports the net after slippage next to the original net. It is a
MODEL estimate for research comparison: it never changes an existing verdict,
receipt or engine fee, and a leg without enough causal data is UNKNOWN, not 0.

Model spread_sqrt_impact_v1, per side, as a fraction of the leg's notional:
    max(tick / 2, spread / 2 + Y * sigma_1h * sqrt(notional / quote_volume_1h))
spread: Abdi-Ranaldo (2017) two-day corrected estimate over the prior candles;
sigma_1h and quote_volume_1h: standard deviation of hourly log returns and mean
hourly quote volume over the same candles. Y is a frozen parameter, not fitted here.
"""
from decimal import Decimal, ROUND_HALF_EVEN
import math

MODEL = 'spread_sqrt_impact_v1'
HOUR_MS = 3_600_000
LOOKBACK = 24
_USDT = Decimal('0.00000001')


def abdi_ranaldo_spread(candles):
    """Relative spread from consecutive (high, low, close) candles; None if undefined."""
    if len(candles) < 2:
        return None
    terms = []
    for (h0, l0, c0), (h1, l1, _c1) in zip(candles, candles[1:]):
        if min(h0, l0, c0, h1, l1) <= 0 or l0 > h0 or l1 > h1:
            return None
        c = math.log(c0)
        eta0 = (math.log(h0) + math.log(l0)) / 2
        eta1 = (math.log(h1) + math.log(l1)) / 2
        # The two-day correction clamps each pair before averaging.
        terms.append(max(0.0, 4 * (c - eta0) * (c - eta1)))
    return math.sqrt(sum(terms) / len(terms))


def _prior(candles, at_ms):
    """The LOOKBACK hourly candles fully closed at at_ms, contiguous, else None."""
    closed = [row for row in candles if row[0] + HOUR_MS <= at_ms]
    window = closed[-LOOKBACK:]
    if len(window) < LOOKBACK:
        return None
    if any(b[0] - a[0] != HOUR_MS for a, b in zip(window, window[1:])):
        return None
    if window[-1][0] + HOUR_MS < at_ms - HOUR_MS:
        return None  # stale: the last closed candle must be the one just before at_ms
    return window


def per_side_slippage(candles, at_ms, notional, *, impact=1.0, tick=0.0):
    """Slippage fraction for one leg, or None when the causal inputs are missing."""
    window = _prior(candles, at_ms)
    if window is None or not notional > 0 or tick < 0 or impact < 0:
        return None
    spread = abdi_ranaldo_spread([(h, l, c) for _t, _o, h, l, c, _v in window])
    closes = [row[4] for row in window]
    if spread is None or min(closes) <= 0:
        return None
    returns = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    mean = sum(returns) / len(returns)
    sigma = math.sqrt(sum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
    volume = sum(row[5] * row[4] for row in window) / len(window)
    if not volume > 0:
        return None
    cost = max(tick / 2, spread / 2 + impact * sigma * math.sqrt(notional / volume))
    return cost if math.isfinite(cost) else None


def reestimate(trades, candles_by_pair, *, impact=1.0, tick_by_pair=None):
    """Return per-trade rows and totals; totals stay UNKNOWN if any leg is unknown.

    trades: Freqtrade backtest trade dicts (pair, open/close_timestamp in ms,
    amount, open_rate, close_rate, profit_abs). candles_by_pair: pair ->
    [(open_ms, open, high, low, close, base_volume), ...] hourly, ascending.
    """
    if type(impact) not in (int, float) or not math.isfinite(impact) or impact < 0:
        raise ValueError('slippage_impact')
    rows, seen = [], set()
    known_net = known_slip = Decimal(0)
    unknown = 0
    for trade in trades:
        key = (trade['pair'], trade['open_timestamp'])
        if key in seen:
            raise ValueError('slippage_duplicate_trade')
        seen.add(key)
        candles = candles_by_pair.get(trade['pair'], [])
        if any(b[0] <= a[0] for a, b in zip(candles, candles[1:])):
            raise ValueError('slippage_candles_order')
        tick = (tick_by_pair or {}).get(trade['pair'], 0.0)
        amount = float(trade['amount'])
        legs = []
        for at, rate in ((trade['open_timestamp'], trade['open_rate']),
                         (trade['close_timestamp'], trade['close_rate'])):
            notional = amount * float(rate)
            fraction = per_side_slippage(candles, at, notional, impact=impact, tick=tick)
            legs.append(None if fraction is None else Decimal(repr(fraction * notional)))
        profit = Decimal(str(trade['profit_abs']))
        if None in legs:
            unknown += 1
            rows.append(dict(pair=trade['pair'], open_timestamp=trade['open_timestamp'],
                             status='UNKNOWN', net_usdt=format(profit, 'f')))
            continue
        slip = (legs[0] + legs[1]).quantize(_USDT, ROUND_HALF_EVEN)
        known_slip += slip
        known_net += profit - slip
        rows.append(dict(pair=trade['pair'], open_timestamp=trade['open_timestamp'],
                         status='MODEL', net_usdt=format(profit, 'f'),
                         slippage_usdt=format(slip, 'f'),
                         net_after_slippage_usdt=format(profit - slip, 'f')))
    gross = sum((Decimal(str(t['profit_abs'])) for t in trades), Decimal(0))
    totals = dict(model=MODEL, impact=impact, trades=len(rows), unknown_trades=unknown,
                  net_usdt=format(gross, 'f'))
    if unknown:
        totals.update(status='UNKNOWN', known_slippage_usdt=format(known_slip, 'f'))
    else:
        totals.update(status='MODEL', slippage_usdt=format(known_slip, 'f'),
                      net_after_slippage_usdt=format(known_net, 'f'))
    return rows, totals
