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

Account: one equity path. Each side gets equity/2 at the rebalance; realized
period net updates equity; equity <= 0 stops the run (ruined=True).
Costs: fee_bps per side on every open and close notional. Funding: for a leg
held over (ms[e], ms[x]] each settlement charges side * qty * rate * mark.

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


def eligible(opn, qvol):
    T, N = opn.shape
    act = np.isfinite(qvol) & (qvol > 0)
    cs = np.vstack([np.zeros((1, N)), np.cumsum(act, 0)])
    ok = np.zeros((T, N), dtype=bool)
    ok[24:] = (cs[24:T] - cs[0:T - 24]) == 24
    return ok & np.isfinite(opn)


def book(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    v = sig_r[idx]
    if v.max() == v.min():                     # native: no target when every score ties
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


def run(ms, opn, close, qvol, funding, *, kind, L, skip, R, q, start, end, capital, fee_bps,
        min_n=6, keys=None, sig=None, ok=None, fpu=None, cost_known=None, trace=None):
    sig = signal(kind, L, skip, ms, close, funding, cost_known) if sig is None else sig
    ok = eligible(opn, qvol) if ok is None else ok
    fpu = _cum(funding, "fpu") if fpu is None else fpu
    fee = fee_bps / 1e4
    equity, legs, periods, unknown, ruined = float(capital), 0, 0, 0, False
    known = 0.0
    for r in range(start, end - R + 1, R):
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
        net = 0.0
        for group, side in ((b[0], 1.0), (b[1], -1.0)):
            for j in group:
                p0, p1 = opn[r, j], opn[x, j]
                if not np.isfinite(p1) or (cost_known is not None and not cost_known[r:x + 1, j].all()):
                    unknown += 1
                    continue                                   # rest of the book still counted as known
                qty = equity / 2 / group.size / p0
                ev, cs = fpu[j]
                f = cs[np.searchsorted(ev, ms[x], "right")] - cs[np.searchsorted(ev, ms[r], "right")]
                net += side * qty * (p1 - p0) - fee * qty * (p0 + p1) - side * qty * f
                legs += 1
        known += net
        periods += 1
        if trace is not None:                                  # per-period net, for redundancy clustering only
            trace.append((int(ms[x]), float(net)))           # booked at exit: realized period PnL
        if unknown:                                            # capital of the unpriced leg is unknown
            return None, known, legs, periods, unknown, ruined
        equity += net
    return equity - capital, known, legs, periods, unknown, ruined


def screen(ms, opn, close, qvol, funding, grid, keys=None, trace=False, **kw):
    ok, fpu, cache, out = eligible(opn, qvol), _cum(funding, "fpu"), {}, []
    known_cost = kw.get("cost_known")
    for kind, L, skip, R, q in grid:
        if (kind, L, skip) not in cache:
            cache[(kind, L, skip)] = signal(kind, L, skip, ms, close, funding, known_cost)
        path = [] if trace else None
        net, known, legs, periods, unknown, ruined = run(ms, opn, close, qvol, funding, kind=kind, L=L, skip=skip,
                                                  R=R, q=q, sig=cache[(kind, L, skip)], ok=ok, fpu=fpu,
                                                  keys=keys, trace=path, **kw)
        row = dict(kind=kind, lookback=L, skip=skip, rebalance=R, quantile=q, net_usdt=net,
                   known_net_usdt=known,
                   status="INCOMPLETE" if net is None else "NO_REBALANCE" if periods == 0 else "COMPLETE",
                   legs=legs, periods=periods, unknown_legs=unknown, ruined=ruined)
        if trace:
            row["trace"] = path
        out.append(row)
    return out


def family_max_null(ms, opn, close, qvol, funding, grid, *, draws, seed, **kw):
    rng = np.random.default_rng(seed)
    maxima = []
    for _ in range(draws):
        keys = rng.random(opn.shape)
        rows = screen(ms, opn, close, qvol, funding, grid, keys=keys, **kw)
        traded = [r["net_usdt"] for r in rows if r["status"] == "COMPLETE"]
        maxima.append(None if any(r["net_usdt"] is None for r in rows) or not traded else max(traded))
    return maxima                                              # None marks an UNKNOWN draw


def family_verdict(rows, null, alpha=0.05):
    """BEATS / NOT / UNKNOWN for the best complete coordinate against the null.

    Randomisation p-value with the observed statistic counted as one of the
    B+1 exchangeable draws (Phipson & Smyth 2010): p = (1 + #{null >= best}) / (B + 1),
    ties counted against the observation.  BEATS only when p <= alpha, so fewer
    than 1/alpha - 1 draws can never be significant.  Exchangeability of the
    random hourly coin keys is an assumption of this diagnostic, not a proof that
    it holds on serially dependent, heterogeneous real markets.
    """
    traded = [r["net_usdt"] for r in rows if r["status"] == "COMPLETE"]
    if any(r["net_usdt"] is None for r in rows) or any(m is None for m in null) or not null or not traded:
        return "UNKNOWN", None
    best = max(traded)
    p = (1 + sum(m >= best for m in null)) / (len(null) + 1)
    return ("BEATS" if p <= alpha else "NOT"), p


def null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, *, start, end, min_n=6,
                                 cost_known=None, **_):
    """True only if no relabelled draw of this family can return UNKNOWN.

    A relabelling permutes scores among the coins in idx = eligible & finite signal at each
    rebalance bar r; idx, its size and whether every score ties are permutation invariant, so
    whether a book exists at r is the same in every draw. A draw can be UNKNOWN only through a
    booked leg whose exit open or held cost hour is unproven, and any coin of idx can be booked by
    some relabelling. So: every coin of idx at every booked bar of every coordinate must have a
    finite exit open and, when cost coverage is given, proven costs over [r, r+R]. Conservative:
    an equity path ruined early is ignored (it can only book fewer bars).
    """
    ok, cache = eligible(opn, qvol), {}
    for kind, L, skip, R, q in grid:
        if (kind, L, skip) not in cache:
            cache[(kind, L, skip)] = signal(kind, L, skip, ms, close, funding, cost_known)
        sig = cache[(kind, L, skip)]
        for r in range(start, end - R + 1, R):
            if book(sig[r], ok[r], q, min_n) is None:
                continue
            idx = np.flatnonzero(ok[r] & np.isfinite(sig[r]))
            x = r + R
            if not np.isfinite(opn[x, idx]).all():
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
    traded = [r["net_usdt"] for r in rows if r["status"] == "COMPLETE"]
    if any(r["net_usdt"] is None for r in rows) or not traded or draws < 1:
        return dict(full, verdict="UNKNOWN", p=None, draws_used=0)
    can_stop = null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, **kw)
    best, rng, h, unknown = max(traded), np.random.default_rng(seed), 0, False
    for n in range(1, draws + 1):
        keys = rng.random(opn.shape)
        drawn = screen(ms, opn, close, qvol, funding, grid, keys=keys, **kw)
        done = [r["net_usdt"] for r in drawn if r["status"] == "COMPLETE"]
        if any(r["net_usdt"] is None for r in drawn) or not done:
            unknown = True                          # full path: UNKNOWN; keep the draw count honest
            continue
        h += max(done) >= best
        if can_stop and not unknown and (1 + h) / (draws + 1) > alpha and n < draws:
            return dict(verdict="NOT", p=None, p_low=(1 + h) / (draws + 1),
                        p_high=(1 + h + draws - n) / (draws + 1), draws_used=n, early=True)
    if unknown:
        return dict(full, verdict="UNKNOWN", p=None, draws_used=draws)
    p = (1 + h) / (draws + 1)
    return dict(full, verdict="BEATS" if p <= alpha else "NOT", p=p, p_low=p, p_high=p, draws_used=draws)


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
    a = p.parse_args(argv)
    if a.bench:
        for drift in (0.0, 0.002):
            data = synthetic(drift_signal=drift, gaps=False)
            grid = default_grid()
            kw = dict(start=800, end=data[1].shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps)
            t0 = time.perf_counter()
            res = screen(*data, grid, **kw)
            dt = time.perf_counter() - t0
            best = max((r for r in res if r["net_usdt"] is not None), key=lambda r: r["net_usdt"])
            line = dict(planted_drift=drift, coords=len(res), seconds=round(dt, 2), best=best)
            if a.draws:
                null = family_max_null(*data, grid, draws=a.draws, seed=1, **kw)
                line["verdict"], line["null_rank_p"] = family_verdict(res, null)
            print(json.dumps(line, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
