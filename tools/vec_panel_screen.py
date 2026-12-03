"""Vectorized cross-sectional (panel) coarse screen. Research only, unwired.

Families: cross-sectional momentum / reversal on closed bars ("mom", "rev")
and funding carry ("carry": long the lowest cumulative funding rate over the
trailing window, short the highest). One shared book; at each rebalance bar r every position is closed
at open[r] and the new book opened at open[r] (full round trips, the
conservative cost case; not the incumbent QFHistoricalPanel one-leg book).

Point-in-time rules:
* momentum uses closes up to r-1; carry uses settlements strictly before
  ms[r] (events carry their own millisecond clock, never rounded to a bar);
* eligibility at r: finite signal, finite open[r], positive quote volume in
  each of the previous 24 bars (trade activity, not archive presence);
* a leg whose exit bar has no open is UNKNOWN: no earlier price is used as a
  fill; the account path stops there and the coordinate is INCOMPLETE (net is
  None, known_net_usdt is diagnostic only). A family with any INCOMPLETE
  coordinate, observed or in a null draw, has an UNKNOWN verdict.

Account: one equity path. Keep 2% cash for funding and reserve the opening
fee before splitting the remaining notional equally. Realized net updates
equity. A funding cash deficit makes the coordinate incomplete. This is
sampled 1x accounting, with no model of maintenance margin, liquidation fills,
or unsampled intrabar prices.

Liquidation (EXECUTION_MODEL "liquidation"; full rotation only): the
coarse 1x bankruptcy model requires a verified settlement mark at or above
2 * p0 to price an isolated short as liquidated. Trade opens and hourly
mark proxies at that level leave the leg's outcome unknown. The first
verified settlement mark at that level bounds the latest modeled exit.
Isolation in this model caps the loss at qty * p0 plus the entry fee. No
exit fee or subsequent price move applies. A later settlement is outside
the modeled position's possible holding interval. When before that
it was liquidated is not sampled, so the funding it received lies between the
lowest and the highest running sum of its settlements up to liq_until, zero
included, and the cash check charges it the largest debit it could have
paid by each instant. That interval covers both
ways an exchange may book isolated funding (out of the lost margin, or in the
wallet). Every period's book return is linear in each leg and the next size is
proportional to equity, so a path's final equity is monotone in every leg:
pricing each liquidated leg at its two ends gives a lower and an upper bound
of the net (net_usdt is the lower bound, net_usdt_high the upper; equal when no
leg was liquidated). A path that liquidates a leg and ends ruined is INCOMPLETE
(monotonicity is not claimed through ruin). Under "turnover" a carried short's
average entry is not tracked, so a doubled short stays UNKNOWN there. Missing
prices, invalid marks and unproven funding hours stay UNKNOWN in both models.
Costs: fee_bps per side on every open and close notional. Funding: for a leg
held over (ms[e], ms[x]] each settlement charges side * qty * rate * mark.

Fee models (`fees`): "full_rotation" (default) is the text above, every leg
pays fee * qty * (p0 + p1) in every period. "turnover" pays the fee only on
traded quantity. Books are formed first for every period i (rows r_i,
x_i = r_i + R = r_{i+1}). At the boundary the account pays for every
quantity change. Each leg targets equal entry notional, reduced if necessary
so that total 1x margin plus the actual trading fees fit the equity remaining
after the 2% cash reserve. If no positive size fits, carried positions close
at that open; no next-period price move is earned on unfinanced positions.
* entry at r_i: a leg that period i-1 booked on the same side pays
  fee * p0 * |qty_{i,j} - qty_{i-1,j}| (the resize); any other leg fee * p0 * qty;
* exit at x_i: nothing when the leg is carried into period i+1, otherwise
  fee * p1 * qty. A long is carried when period i+1 is in range, booked, and
  holds the coin long (the signal at x_i, which the next book reads anyway).
  An unbooked period or a change of side closes the position;
* a short is carried across a boundary only if, besides that, the boundary
  open is <= the lowest boundary open of its unbroken same-side spell so far.
  Otherwise it is re-margined: closed and reopened at that boundary, paying
  the exit fee on the old quantity and the entry fee on the new one as full
  rotation does, and its spell restarts there. Quantity added at lower prices
  lowers a short's average entry, and the isolated-1x liquidation level is
  twice the average entry, never below twice the spell's lowest open.
  Carrying only at spell lows makes that reference the current period's own
  open (so the spell low is always the previous boundary open), and the
  per-period check (peak >= 2 * period open -> UNKNOWN) stays exactly as
  conservative as under full rotation. A re-margined short pays fees the
  engine may not pay: that error is on the safe side.
Price and funding coverage checks apply to periods the account actually enters.
Closing costs that exhaust the account stop it at the boundary. With no carried
leg the two models size and charge the same round trip. Fee savings and feasible
position sizes affect subsequent returns; compare realized paths directly.

Cost coverage: an optional (T, N) bool `cost_known` marks hours whose funding
is proven. A leg held across an unproven hour is UNKNOWN exactly like a
missing exit price, and a carry signal whose lookback touches one is NaN, so
an unproven settlement is never charged as zero.

A coordinate that never rebalanced (status NO_REBALANCE) is reported but never
ranked; a family with no rebalancing coordinate has an UNKNOWN verdict.

Null: one random key per (bar, coin) per draw, shared by every coordinate, so
identical or overlapping hypotheses see the same placebo relabelling; the
family maximum per draw forms the null.
"""

import argparse
import json
import sys
import time
from itertools import product

import numpy as np

HOUR = 3_600_000
EXECUTION_MODEL = {"version": "isolated_1x_cash_reserve_v3", "cash_reserve_fraction": 0.02,
                   "risk_prices": "TRADE_OPEN_PROXY_AND_SETTLEMENT_MARK_SOURCES",
                   "funding_cash": "NET_AT_RAW_SETTLEMENT_MILLISECOND",
                   "liquidation": "VERIFIED_SETTLEMENT_MARK_2X_SIMULATED_BANKRUPTCY_BOUNDS"}
FEE_MODELS = ("full_rotation", "turnover")     # kept out of EXECUTION_MODEL: ids fold in a non-default model only
FULL_ROTATION, TURNOVER = FEE_MODELS


def fee_model(value):
    """The one check of the `fees` option."""
    if value not in FEE_MODELS:
        raise ValueError("panel_fee_model_unknown:" + str(value))
    return value


def _cum(funding, value):
    """Per coin: sorted event ms and cumulative sums of the chosen value."""
    out = []
    for ev_ms, rate, mark in funding:
        ev_ms = np.asarray(ev_ms, dtype=np.int64)
        v = np.asarray(rate, float) if value == "rate" else np.asarray(rate, float) * np.asarray(mark, float)
        o = np.argsort(ev_ms, kind="stable")
        out.append((ev_ms[o], np.r_[0.0, np.cumsum(v[o])]))
    return out


def signal(kind, L, skip, ms, close, funding, cost_known=None):
    T, N = close.shape
    out = np.full((T, N), np.nan)
    if kind in ("mom", "rev"):
        a, b = 1 + skip, 1 + skip + L
        if T > b:
            with np.errstate(invalid="ignore", divide="ignore"):
                v = close[b - a:T - a] / close[:T - b] - 1
            out[b:] = v if kind == "mom" else -v
        return out
    for j, (ev, cs) in enumerate(_cum(funding, "rate")):
        hi = np.searchsorted(ev, ms, "left")                    # settlements with time < ms[r]
        lo = np.searchsorted(ev, ms - L * HOUR, "left")         # and time >= ms[r] - L hours
        # cumulative rate over the same clock window, not the mean per event: coins on 4h and
        # 8h settlement clocks must be compared per unit time (Main review 6098002533 on #840)
        out[:, j] = np.where(hi - lo > 0, -(cs[hi] - cs[lo]), np.nan)
    if cost_known is not None:                                  # lookback [r-L, r) must be proven
        bad = np.vstack([np.zeros((1, N)), np.cumsum(~cost_known, 0)])
        r = np.arange(T)
        out[(bad[r] - bad[np.maximum(r - L, 0)]) > 0] = np.nan
    return out


TIE_REL = 1e-9   # cross-sectional spread at or below this share of max |score| is a tie, not a signal


def eligible(opn, qvol):
    T, N = opn.shape
    act = np.isfinite(qvol) & (qvol > 0)
    cs = np.vstack([np.zeros((1, N)), np.cumsum(act, 0)])
    ok = np.zeros((T, N), dtype=bool)
    ok[24:] = (cs[24:T] - cs[0:T - 24]) == 24
    return ok & np.isfinite(opn) & (opn > 0)


def book(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    v = sig_r[idx]
    hi, lo = v.max(), v.min()
    if hi - lo <= TIE_REL * max(abs(hi), abs(lo)):   # every score ties, incl. float noise of an exact tie
        return None
    k = max(1, int(np.floor(idx.size * q)))
    if 2 * k > idx.size:                       # the two sides could not be disjoint
        return None
    # ties resolve to the lowest column index on both sides, as numpy argmax/argmin do; the short
    # side is drawn from the coins not already long, so a tie group straddling both quantile
    # edges cannot put one coin on both sides (GPT review 6099364652 on #840). k=1 is unchanged.
    order = np.lexsort((idx, -v))
    longs = idx[order[:k]]
    rest = order[k:]
    shorts = idx[rest[np.lexsort((idx[rest], v[rest]))][:k]]
    return longs, shorts


class ExecutionRisk:
    """Shared price and funding evidence for each pair of rebalance boundaries."""

    def __init__(self, ms, opn, funding, rows, period, fee_bps, *, verified_settlement_marks=False):
        if type(verified_settlement_marks) is not bool:
            raise ValueError("settlement_mark_provenance")
        if not np.isfinite(fee_bps) or fee_bps < 0:
            raise ValueError("panel_fee_bps")
        self.allocation = (1 - EXECUTION_MODEL["cash_reserve_fraction"]) / (1 + fee_bps / 1e4)
        self.cash_limit = EXECUTION_MODEL["cash_reserve_fraction"] / self.allocation
        self.long_bad = np.zeros((len(rows), opn.shape[1]), dtype=bool)
        self.short_bad = np.zeros_like(self.long_bad)
        self.high_funding = np.zeros_like(self.long_bad)
        self.funding_per_unit = np.zeros_like(self.long_bad, dtype=float)
        self.short_liq = np.zeros_like(self.long_bad)         # short_bad only because it reached 2x: liquidated
        self.liq_funding = np.zeros(self.long_bad.shape + (2,))   # per unit qty: [min, max] received before it
        never = np.iinfo(np.int64).max
        self.liq_until = np.full(self.long_bad.shape, never)  # ms: the first sample at 2x, latest possible exit
        self.prefixes, self.liq_prefixes = [], []
        events = []
        for ts, rate, mark in funding:
            order = np.argsort(ts, kind="stable")
            events.append(tuple(np.asarray(column)[order] for column in (ts, rate, mark)))
        for i, r in enumerate(rows):
            x = r + period
            opening = opn[r]
            held_open = opn[r + 1:x + 1]
            low = np.fmin.reduce(held_open, axis=0)
            high = np.fmax.reduce(held_open, axis=0)
            self.long_bad[i] = ~np.isfinite(opn[x]) | (low <= 0)
            self.short_bad[i] = self.long_bad[i] | (high >= 2 * opening)
            confirmed = np.zeros_like(self.short_bad[i])
            intervals = []
            for j, (ts, rate, mark) in enumerate(events):
                a, b = np.searchsorted(ts, [ms[r], ms[x]], side="right")
                if a == b:
                    continue
                marks = mark[a:b]
                debits = rate[a:b] * marks
                if not np.isfinite(debits).all() or not np.isfinite(marks).all() or (marks <= 0).any():
                    self.long_bad[i, j] = self.short_bad[i, j] = True
                    continue
                crossed = np.flatnonzero(marks >= 2 * opening[j])
                if crossed.size:
                    self.short_bad[i, j] = True
                    if verified_settlement_marks:
                        confirmed[j] = True
                        self.liq_until[i, j] = ts[a + crossed[0]]
                self.funding_per_unit[i, j] = debits.sum()
                # what a short has received by each settlement up to its latest possible liquidation; a
                # settlement after that is never its own (Main 6118761280 on #959)
                if confirmed[j]:
                    running = np.cumsum(debits[ts[a:b] <= self.liq_until[i, j]])
                    self.liq_funding[i, j] = min(0.0, running.min()), max(0.0, running.max())
                if np.isfinite(opening[j]) and opening[j] > 0:
                    intervals.append((j, ts[a:b], debits / opening[j]))
            self.short_liq[i] = confirmed & ~self.long_bad[i]  # invalid funding set long_bad too
            if not intervals:
                self.prefixes.append(None)
                self.liq_prefixes.append(None)
                continue
            clock = np.unique(np.concatenate([ts for _, ts, _ in intervals]))
            debits = np.zeros((len(clock), opn.shape[1]))
            for j, ts, values in intervals:
                np.add.at(debits[:, j], np.searchsorted(clock, ts), values)
            prefix = np.cumsum(debits, axis=0)
            self.high_funding[i] = np.max(np.abs(prefix), axis=0) > self.cash_limit
            if not self.high_funding[i].any():
                self.prefixes.append(None)
                self.liq_prefixes.append(None)
                continue
            self.prefixes.append(prefix)
            # A liquidated short's cash debit at t is -prefix(min(t, exit)) for an exit no later than liq_until:
            # its worst case is the running maximum of -prefix (0 included) up to t, frozen after liq_until.
            # Never larger than |prefix|, so high_funding still gates every check that can fail.
            within = clock[:, None] <= self.liq_until[i][None, :]
            worst = np.maximum.accumulate(np.where(within, -prefix, -np.inf), axis=0)
            self.liq_prefixes.append(np.maximum(worst, 0.0))

    def cash_exceeded(self, i, longs, shorts):
        selected = longs | shorts
        maybe = (selected & self.high_funding[i]).any(axis=-1)
        if not maybe.any():
            return maybe
        liq = shorts & self.short_liq[i]
        signs = longs.astype(float) - (shorts & ~liq)
        debit = signs @ self.prefixes[i].T + liq.astype(float) @ self.liq_prefixes[i].T
        return maybe & (debit.max(axis=-1) > self.cash_limit * selected.sum(axis=-1))


def _execution_risk(cache, ms, opn, funding, R, start, end, fee_bps, verified_settlement_marks=False):
    key = (R, True) if verified_settlement_marks else R
    if key not in cache:
        cache[key] = ExecutionRisk(ms, opn, funding, range(start, end - R + 1, R), R, fee_bps,
                                   verified_settlement_marks=verified_settlement_marks)
    return cache[key]


def turnover_notional(equity, marked, legs, allocation, fee):
    """Equal entry notional after reserving cash, 1x margin, and fees on actual trades.

    One row per account. marked contains boundary notionals of positions carried
    on the same side; everything else is already closed. All legs share one budget.
    """
    target = np.maximum(equity, 0.0) * allocation / legs
    if not fee:
        return target
    # The normal target already reserves fees for a complete new book. A resize
    # needs a smaller target only if the actual traded notional exceeds that book.
    extra = np.where(marked > 0, np.abs(marked - target[:, None]) - target[:, None], 0.0).sum(axis=1)
    for i in np.flatnonzero((target > 0) & (extra > 0)):
        old = marked[i, marked[i] > 0]
        budget = equity[i] * (1 - EXECUTION_MODEL["cash_reserve_fraction"])
        # Margin + fee * sum(abs(w - old)) is piecewise linear. Find its
        # rightmost affordable size up to the target, including partial reductions.
        knots = np.unique(np.r_[0.0, old[old < target[i]], target[i]])
        # Between consecutive knots each held leg above this size is reduced;
        # every other leg is increased. Walk the fee slopes without an N-by-N array.
        reducing = old.size - np.searchsorted(np.sort(old), knots[:-1], side="right")
        slope = legs + fee * (legs - 2 * reducing)
        used = fee * old.sum() + np.r_[0.0, np.cumsum(slope * np.diff(knots))]
        feasible = np.flatnonzero(used <= budget)
        if not feasible.size:
            target[i] = 0.0
        elif feasible[-1] < len(knots) - 1:
            lo = feasible[-1]
            fraction = (budget - used[lo]) / (used[lo + 1] - used[lo])
            target[i] = knots[lo] + fraction * (knots[lo + 1] - knots[lo])
    return target


def _run_turnover(ms, opn, sig, ok, risk, *, R, q, start, end, capital, fee_bps, min_n, keys, cost_known,
                  trace, stats, order_trace=None):
    """run() with fees on traded quantity only (module docstring, "Fee models")."""
    rows = range(start, end - R + 1, R)
    books = []
    for r in rows:                                             # a book never depends on equity
        s = sig[r]
        if keys is not None:                                   # shared placebo relabelling
            idx = np.flatnonzero(ok[r] & np.isfinite(s))
            s = s.copy()
            s[idx] = s[idx[np.argsort(keys[r, idx])]]
        books.append(book(s, ok[r], q, min_n))
    sides = [{} if b is None else {**dict.fromkeys(b[0].tolist(), 1.0), **dict.fromkeys(b[1].tolist(), -1.0)}
             for b in books]
    fee = fee_bps / 1e4
    equity, legs, periods, unknown, ruined = float(capital), 0, 0, 0, False
    known, held = 0.0, {}                                      # held: coin -> (side, qty, lowest open of its spell)
    for i, r in enumerate(rows):
        x = r + R
        b = books[i]
        if b is None:
            if equity <= 0:
                ruined = True
                break
            held = {}                                          # the period before paid every exit
            continue
        retained = {j: qty * opn[r, j] for j, (side, qty, low) in held.items()
                    if sides[i].get(j) == side and (side > 0 or opn[r, j] <= low)}
        notional = max(equity, 0.0) * risk.allocation / (2 * len(b[0]))
        if retained:
            marked = np.array([list(retained.values())])
            notional = turnover_notional(np.array([equity]), marked, 2 * len(b[0]), risk.allocation, fee)[0]
        if notional == 0:
            closing_fee = fee * sum(retained.values())
            if order_trace is not None:
                for j in retained:
                    side, qty, _ = held[j]
                    order_trace.append(dict(time_ms=int(ms[r]), column=j, quantity=-side * qty,
                                            price=float(opn[r, j]), kind="CLOSE_UNFUNDED"))
            equity -= closing_fee
            known -= closing_fee
            if stats is not None:
                stats["fees_usdt"] = stats.get("fees_usdt", 0.0) + closing_fee
            if closing_fee and trace is not None:
                timestamp, previous = trace[-1]               # the previous period ended at this open
                trace[-1] = (timestamp, previous - closing_fee)
            held = {}
            if equity <= 0:
                ruined = True
                break
            continue
        if risk.high_funding[i, np.r_[b[0], b[1]]].any():
            longs, shorts = np.zeros((2, opn.shape[1]), dtype=bool)
            longs[b[0]], shorts[b[1]] = True, True
            if risk.cash_exceeded(i, longs, shorts):
                return None, known, legs, periods + 1, b[0].size + b[1].size, ruined
        after = sides[i + 1] if i + 1 < len(sides) else {}
        net, now = 0.0, {}
        for group, side, bad in ((b[0], 1.0, risk.long_bad[i]), (b[1], -1.0, risk.short_bad[i])):
            for j in group.tolist():
                p0, p1 = opn[r, j], opn[x, j]
                if bad[j] or (cost_known is not None and not cost_known[r:x + 1, j].all()):
                    unknown += 1
                    continue                                   # rest of the book still counted as known
                before = held.get(j)                           # a short is carried only at a new low of its spell
                stays = j in retained
                low = min(before[2], p0) if stays else p0
                qty = notional / p0
                bought = abs(qty - before[1]) if stays else qty          # traded at r: the resize, or the entry
                sold = 0.0 if after.get(j) == side and (side > 0 or p1 <= low) else qty   # at x: nothing if carried
                cost = fee * (p0 * bought + p1 * sold)
                f = risk.funding_per_unit[i, j]
                net += side * qty * (p1 - p0) - cost - side * qty * f
                if order_trace is not None:
                    delta = side * (qty - before[1]) if stays else side * qty
                    if delta:
                        order_trace.append(dict(time_ms=int(ms[r]), column=j, quantity=float(delta),
                                                price=float(p0), kind="RESIZE" if stays else "ENTRY"))
                    if sold:
                        order_trace.append(dict(time_ms=int(ms[x]), column=j, quantity=float(-side * sold),
                                                price=float(p1), kind="EXIT"))
                legs += 1
                now[j] = (side, qty, low)
                if stats is not None:
                    stats["fees_usdt"] = stats.get("fees_usdt", 0.0) + cost
                    stats["continued_legs"] = stats.get("continued_legs", 0) + stays
                    if order_trace is not None:
                        stats["gross_usdt"] = stats.get("gross_usdt", 0.0) + side * qty * (p1 - p0)
                        stats["funding_paid_usdt"] = stats.get("funding_paid_usdt", 0.0) + side * qty * f
        known += net
        periods += 1
        if trace is not None:                                  # per-period net, for redundancy clustering only
            trace.append((int(ms[x]), float(net)))
        if unknown:                                            # capital of the unpriced leg is unknown
            return None, known, legs, periods, unknown, ruined
        equity += net
        held = now
    return equity - capital, known, legs, periods, unknown, bool(ruined or equity <= 0)


def run(ms, opn, close, qvol, funding, *, kind, L, skip, R, q, start, end, capital, fee_bps,
        min_n=6, keys=None, sig=None, ok=None, cost_known=None, trace=None, risk=None, fees=FULL_ROTATION,
        stats=None, bounds=None, verified_settlement_marks=False, order_trace=None):
    """One coordinate. `stats`, when a dict, receives fees_usdt (and continued_legs under turnover) summed
    over the known legs: a diagnostic, never part of the result. The returned net is the lower bound when a
    leg was liquidated (module docstring, "Liquidation"); `bounds`, when a dict, receives liquidated_legs and
    net_high, the upper bound (equal to net when nothing was liquidated, None when net is None).
    Optional order_trace observes the same TURNOVER calculation's modeled trade amounts;
    it does not change sizing or represent actual fills. Its short re-margin entries retain
    this model's conservative close/reopen semantics; callers must not net those fees away."""
    if order_trace is not None and fee_model(fees) != TURNOVER:
        raise ValueError("panel_order_trace_requires_turnover")
    sig = signal(kind, L, skip, ms, close, funding, cost_known) if sig is None else sig
    ok = eligible(opn, qvol) if ok is None else ok
    if risk is None:
        risk = _execution_risk({}, ms, opn, funding, R, start, end, fee_bps, verified_settlement_marks)
    if bounds is not None:
        bounds.update(liquidated_legs=0, net_high=None)      # an early return is incomplete: no bound
    if fee_model(fees) == TURNOVER:
        out = _run_turnover(ms, opn, sig, ok, risk, R=R, q=q, start=start, end=end, capital=capital,
                            fee_bps=fee_bps, min_n=min_n, keys=keys, cost_known=cost_known, trace=trace,
                            stats=stats, order_trace=order_trace)
        if bounds is not None:
            bounds.update(liquidated_legs=0, net_high=out[0])
        return out
    fee = fee_bps / 1e4
    equity, legs, periods, unknown, ruined = float(capital), 0, 0, 0, False
    known, growth, liquidated, wide = 0.0, 1.0, 0, False       # growth: equity factor of the upper-bound path
    for i, r in enumerate(range(start, end - R + 1, R)):
        if equity <= 0:
            ruined = True
            break
        x = r + R
        s = sig[r]
        if keys is not None:                                   # shared placebo relabelling
            idx = np.flatnonzero(ok[r] & np.isfinite(s))
            s = s.copy()
            s[idx] = s[idx[np.argsort(keys[r, idx])]]
        b = book(s, ok[r], q, min_n)
        if b is None:
            continue
        if risk.high_funding[i, np.r_[b[0], b[1]]].any():
            longs, shorts = np.zeros((2, opn.shape[1]), dtype=bool)
            longs[b[0]], shorts[b[1]] = True, True
            if risk.cash_exceeded(i, longs, shorts):
                return None, known, legs, periods + 1, b[0].size + b[1].size, ruined
        net, spread = 0.0, 0.0                                  # spread: upper minus lower bound of net
        for group, side, bad in ((b[0], 1.0, risk.long_bad[i]), (b[1], -1.0, risk.short_bad[i])):
            for j in group:
                p0, p1 = opn[r, j], opn[x, j]
                liq = side < 0 and risk.short_liq[i, j]
                if (bad[j] and not liq) or (cost_known is not None and not cost_known[r:x + 1, j].all()):
                    unknown += 1
                    continue                                   # rest of the book still counted as known
                qty = equity * risk.allocation / 2 / group.size / p0
                if liq:                                        # loses its isolated margin and the entry fee
                    low, high = risk.liq_funding[i, j]
                    net += -qty * p0 - fee * qty * p0 + qty * low
                    spread += qty * (high - low)
                    legs += 1
                    liquidated += 1
                    if stats is not None:
                        stats["fees_usdt"] = stats.get("fees_usdt", 0.0) + fee * qty * p0
                    continue
                f = risk.funding_per_unit[i, j]
                net += side * qty * (p1 - p0) - fee * qty * (p0 + p1) - side * qty * f
                legs += 1
                if stats is not None:
                    stats["fees_usdt"] = stats.get("fees_usdt", 0.0) + fee * qty * (p0 + p1)
        known += net
        periods += 1
        if trace is not None:                                  # per-period net, for redundancy clustering only
            trace.append((int(ms[x]), float(net)))           # booked at exit: realized period PnL
        if unknown:                                            # capital of the unpriced leg is unknown
            if bounds is not None:
                bounds.update(liquidated_legs=liquidated, net_high=None)
            return None, known, legs, periods, unknown, ruined
        growth *= 1 + (net + spread) / equity                  # sizes are proportional to equity
        wide = wide or spread > 0
        equity += net
    if liquidated and (ruined or equity <= 0):                  # no bound is claimed through ruin
        if bounds is not None:
            bounds.update(liquidated_legs=liquidated, net_high=None)
        return None, known, legs, periods, liquidated, ruined
    if bounds is not None:
        high = equity - capital                                # equal ends stay bit-equal
        bounds.update(liquidated_legs=liquidated,
                      net_high=max(high, capital * growth - capital) if wide else high)
    return equity - capital, known, legs, periods, unknown, ruined


def screen(ms, opn, close, qvol, funding, grid, keys=None, trace=False, _risk_cache=None, **kw):
    ok, cache, out = eligible(opn, qvol), {}, []
    known_cost = kw.get("cost_known")
    risks = {} if _risk_cache is None else _risk_cache
    for kind, L, skip, R, q in grid:
        if (kind, L, skip) not in cache:
            cache[(kind, L, skip)] = signal(kind, L, skip, ms, close, funding, known_cost)
        path = [] if trace else None
        risk = _execution_risk(risks, ms, opn, funding, R, kw["start"], kw["end"], kw["fee_bps"],
                               kw.get("verified_settlement_marks", False))
        bound = {}
        net, known, legs, periods, unknown, ruined = run(ms, opn, close, qvol, funding, kind=kind, L=L, skip=skip,
                                                  R=R, q=q, sig=cache[(kind, L, skip)], ok=ok,
                                                  keys=keys, trace=path, risk=risk, bounds=bound, **kw)
        row = dict(kind=kind, lookback=L, skip=skip, rebalance=R, quantile=q, net_usdt=net,
                   known_net_usdt=known,
                   status="INCOMPLETE" if net is None else "NO_REBALANCE" if periods == 0 else "COMPLETE",
                   legs=legs, periods=periods, unknown_legs=unknown, ruined=ruined)
        if bound["liquidated_legs"] and net is not None:       # keys exist only when a leg was liquidated
            row.update(liquidated_legs=bound["liquidated_legs"], net_usdt_high=bound["net_high"])
        if trace:
            row["trace"] = path
        out.append(row)
    return out


def family_max_null(ms, opn, close, qvol, funding, grid, *, draws, seed, **kw):
    rng = np.random.default_rng(seed)
    maxima = []
    kw.setdefault("_risk_cache", {})
    for _ in range(draws):
        keys = rng.random(opn.shape)
        rows = screen(ms, opn, close, qvol, funding, grid, keys=keys, **kw)
        if any(r["net_usdt"] is None for r in rows) or not _bounds(rows):
            maxima.append(None)
            continue
        low, high = _bounds(rows)
        maxima.append(low if low == high else (low, high))
    return maxima                                              # None marks an UNKNOWN draw, a pair a bounded one


def _bounds(rows):
    """(lowest, highest) possible family maximum over the COMPLETE rows, or None when none traded."""
    done = [r for r in rows if r["status"] == "COMPLETE"]
    if not done:
        return None
    return max(r["net_usdt"] for r in done), max(r.get("net_usdt_high", r["net_usdt"]) for r in done)


def bounded_p(draws, best, maxima):
    """Exceedance counts of the observed (low, high) best against per-draw (low, high) maxima (None: unknown).

    The true count lies in [h_low, h_high + unknown]: h_low counts draws whose lowest maximum reaches the highest
    observed best, h_high draws whose highest maximum reaches the lowest observed best. Without bounds or
    unknown draws both equal the exact count."""
    h_low = sum(m is not None and m[0] >= best[1] for m in maxima)
    h_high = sum(m is not None and m[1] >= best[0] for m in maxima)
    unknown = sum(m is None for m in maxima)
    return h_low, h_high, unknown, (1 + h_low) / (draws + 1), (1 + h_high + unknown) / (draws + 1)


def family_verdict(rows, null, alpha=0.05):
    """BEATS / NOT / UNKNOWN for the best complete coordinate against the null.

    Randomisation p-value with the observed statistic counted as one of the
    B+1 exchangeable draws (Phipson & Smyth 2010): p = (1 + #{null >= best}) / (B + 1),
    ties counted against the observation.  BEATS only when p <= alpha, so fewer
    than 1/alpha - 1 draws can never be significant.  Exchangeability of the
    random hourly coin keys is an assumption of this diagnostic, not a proof that
    it holds on serially dependent, heterogeneous real markets.
    """
    result = family_verdict_details(rows, null, alpha)
    return result["verdict"], result["p"]


def family_verdict_details(rows, null, alpha=0.05):
    best = _bounds(rows)
    if any(r["net_usdt"] is None for r in rows) or not null or best is None:
        return dict(verdict="UNKNOWN", p=None, p_low=None, p_high=None, early=False, draws_used=len(null))
    maxima = [m if m is None or isinstance(m, tuple) else (m, m) for m in null]
    return bounded_verdict(len(null), best, maxima, alpha)


def incomplete_null_evidence(draws, unknown_draws, known_exceedances, alpha, bounded_exceedances=None):
    """Bounds over every completion of the missing maxima; never an exact p-value. `bounded_exceedances`, the
    exceedances possible within liquidation bounds (bounded_p h_high), is recorded only when it differs."""
    known_exceedances = int(known_exceedances)
    high = known_exceedances if bounded_exceedances is None else int(bounded_exceedances)
    lower = (1 + known_exceedances) / (draws + 1)
    upper = (1 + high + unknown_draws) / (draws + 1)
    out = dict(draws=draws, unknown_draws=unknown_draws, known_exceedances=known_exceedances,
               p_lower=lower, p_upper=upper, alpha=alpha, excludes_promotion=lower > alpha)
    if high != known_exceedances:
        out["bounded_exceedances"] = high
    return out


def bounded_verdict(draws, best, maxima, alpha):
    """The full-draw verdict over (low, high) maxima (None: unknown draw); the same dict shape as before.

    Exact when the counts agree; else BEATS when even the upper p is <= alpha (p is that upper bound,
    p_upper_bound True), UNKNOWN with incomplete_null when unknown draws remain (the runner's lower-bound
    exclusion applies as before), NOT when bounds alone separate it from alpha, UNKNOWN when they straddle."""
    h_low, h_high, unknown, p_low, p_high = bounded_p(draws, best, maxima)
    full = dict(early=False, p_low=None, p_high=None, draws_used=draws)
    if not unknown and h_low == h_high:
        return dict(full, verdict="BEATS" if p_low <= alpha else "NOT", p=p_low, p_low=p_low, p_high=p_low)
    if p_high <= alpha:
        return dict(full, verdict="BEATS", p=p_high, p_low=p_low, p_high=p_high, p_upper_bound=True)
    if not unknown and p_low > alpha:
        return dict(full, verdict="NOT", p=None, p_low=p_low, p_high=p_high)
    return dict(full, verdict="UNKNOWN", p=None,
                incomplete_null=incomplete_null_evidence(draws, unknown, h_low, alpha, h_high))


def null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, *, start, end, min_n=6,
                                 cost_known=None, fee_bps=0.0, _risk_cache=None,
                                 verified_settlement_marks=False, **_):
    """True only if no relabelled draw of this family can return UNKNOWN.

    A relabelling permutes scores among the coins in idx = eligible & finite signal at each
    rebalance bar r; idx, its size and whether every score ties are permutation invariant, so
    whether a book exists at r is the same in every draw. Every eligible coin
    must have valid sampled prices and covered costs on either side. If one
    coin's cumulative debit alone could exceed the reserve, use the full null.
    The fee model (`fees`) does not enter: it never adds an unknown leg.
    """
    ok, cache = eligible(opn, qvol), {}
    risks = {} if _risk_cache is None else _risk_cache
    for kind, L, skip, R, q in grid:
        if (kind, L, skip) not in cache:
            cache[(kind, L, skip)] = signal(kind, L, skip, ms, close, funding, cost_known)
        sig = cache[(kind, L, skip)]
        risk = _execution_risk(risks, ms, opn, funding, R, start, end, fee_bps, verified_settlement_marks)
        for i, r in enumerate(range(start, end - R + 1, R)):
            if book(sig[r], ok[r], q, min_n) is None:
                continue
            idx = np.flatnonzero(ok[r] & np.isfinite(sig[r]))
            x = r + R
            if (risk.long_bad[i, idx] | risk.short_bad[i, idx] | risk.high_funding[i, idx]).any():
                return False
            if cost_known is not None and not cost_known[r:x + 1][:, idx].all():
                return False
    return True


def family_verdict_early_not(ms, opn, close, qvol, funding, grid, rows, *, draws, seed, alpha=0.05, **kw):
    """Same decision as family_verdict(rows, family_max_null(..., draws=draws, seed=seed)), cheaper on noise.

    B = draws is fixed and the draws are the same rng sequence as family_max_null. The p-value
    (1 + h) / (B + 1) only grows with h, so once (1 + h) / (B + 1) > alpha the full-draw verdict
    is NOT whatever the remaining draws give, except that any UNKNOWN draw turns the full verdict
    UNKNOWN. Stopping is therefore allowed only when null_draws_cannot_be_unknown proves no
    remaining draw can be UNKNOWN; otherwise every draw is run exactly as the full path. BEATS is
    never decided early. Replaces the Besag-Clifford h-stop of ba150934, whose p = h / n changes
    the decision against the full null (Main 7251455675 on #881).

    Returns dict(verdict, p, p_low, p_high, draws_used, early). p is exact when not early;
    when early, p is None and [p_low, p_high] bounds the full-draw p.
    """
    full = dict(early=False, p_low=None, p_high=None)
    best = _bounds(rows)
    if any(r["net_usdt"] is None for r in rows) or best is None or draws < 1:
        return dict(full, verdict="UNKNOWN", p=None, draws_used=0)
    kw.setdefault("_risk_cache", {})
    can_stop = null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, **kw)   # also no liquidation
    rng, h, maxima = np.random.default_rng(seed), 0, []
    for n in range(1, draws + 1):
        keys = rng.random(opn.shape)
        drawn = screen(ms, opn, close, qvol, funding, grid, keys=keys, **kw)
        if any(r["net_usdt"] is None for r in drawn) or not _bounds(drawn):
            maxima.append(None)                      # retain all unknown draws in the denominator
            continue
        maxima.append(_bounds(drawn))
        h += maxima[-1][0] >= best[1]
        if can_stop and None not in maxima and (1 + h) / (draws + 1) > alpha and n < draws:
            return dict(verdict="NOT", p=None, p_low=(1 + h) / (draws + 1),
                        p_high=(1 + h + draws - n) / (draws + 1), draws_used=n, early=True)
    return bounded_verdict(draws, best, maxima, alpha)


def synthetic(T=6000, N=40, seed=0, drift_signal=0.0, gaps=True):
    rng = np.random.default_rng(seed)
    mkt = rng.normal(0, 0.006, T)
    beta = rng.uniform(0.6, 1.6, N)
    ret = mkt[:, None] * beta + rng.normal(0, 0.01, (T, N))
    if drift_signal:
        mom = np.zeros((T, N))
        for t in range(1, T):
            mom[t] = 0.995 * mom[t - 1] + ret[t - 1]
        ret = ret + drift_signal * np.tanh(mom)
    close = 50 * np.exp(np.cumsum(ret, 0))
    opn = np.vstack([close[:1], close[:-1]]) * (1 + rng.normal(0, 2e-4, (T, N)))
    qvol = np.abs(rng.normal(1e6, 2e5, (T, N)))
    qvol[rng.random((T, N)) < 0.004] = 0.0
    ms = 1_700_000_000_000 // HOUR * HOUR + np.arange(T, dtype=np.int64) * HOUR
    for j in (range(0, N, 7) if gaps else ()):                 # delist
        cut = rng.integers(T // 3, T - 200)
        opn[cut:, j] = close[cut:, j] = qvol[cut:, j] = np.nan
    for j in range(3, N, 9):                                   # late listing
        lst = rng.integers(100, T // 3)
        opn[:lst, j] = close[:lst, j] = qvol[:lst, j] = np.nan
    for j in (range(5, N, 11) if gaps else ()):                # trading halt, coin returns
        h = rng.integers(T // 2, T - 100)
        opn[h:h + 3, j] = np.nan
    funding = []
    for j in range(N):
        bars = np.arange(0, T, 8)
        bars = bars[np.isfinite(close[bars, j])]
        ev = ms[bars] + rng.integers(0, 9, bars.size)          # settle 0-8 ms after the bar open
        mark = close[bars, j] * (1 + rng.normal(0, 1e-4, bars.size))
        funding.append((ev, rng.normal(1e-4, 2e-4, bars.size), mark))
    return ms, opn, close, qvol, funding


def default_grid():
    g = [(k, L, s, R, q) for k in ("mom", "rev") for L, s, R, q in
         product((24, 72, 168, 336, 720), (0, 24), (24, 168), (0.2, 1 / 3))]
    g += [("carry", L, 0, R, q) for L, R, q in product((24, 72, 168, 336), (24, 168), (0.2, 1 / 3))]
    return g


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--bench", action="store_true")
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--fee-bps", type=float, default=15.0)
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--fees", choices=FEE_MODELS, default=FULL_ROTATION,
                   help="full_rotation: every leg pays both sides every period; turnover: only traded quantity")
    a = p.parse_args(argv)
    if a.bench:
        for drift in (0.0, 0.002):
            data = synthetic(drift_signal=drift, gaps=False)
            grid = default_grid()
            kw = dict(start=800, end=data[1].shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps, fees=a.fees)
            t0 = time.perf_counter()
            res = screen(*data, grid, **kw)
            dt = time.perf_counter() - t0
            best = max((r for r in res if r["status"] == "COMPLETE"), key=lambda r: r["net_usdt"], default=None)
            line = dict(planted_drift=drift, coords=len(res), seconds=round(dt, 2), best=best,
                        execution_model=EXECUTION_MODEL, fee_model=a.fees)
            if a.draws:
                null = family_max_null(*data, grid, draws=a.draws, seed=1, **kw)
                line["verdict"], line["null_rank_p"] = family_verdict(res, null)
            print(json.dumps(line, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())

