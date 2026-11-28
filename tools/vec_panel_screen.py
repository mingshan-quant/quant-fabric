"""Vectorized cross-sectional (panel) coarse screen. Research only, unwired.

Families: cross-sectional momentum / reversal on closed bars ("mom", "rev")
and funding carry ("carry": long the lowest trailing funding, short the
highest). One shared book: at each rebalance bar r every position is closed
at open[r] and the new book opened at open[r] (Freqtrade-style full round
trips, the conservative cost case).

Point-in-time rules:
* signal uses closed bars only (close up to r-1; funding settled at or
  before open[r]);
* eligibility at r: finite signal, finite open[r], positive quote volume in
  every one of the previous 24 bars (trade activity, not archive presence);
* a coin whose bars stop during a hold is closed at its last finite close
  before the exit bar (delisting), never excluded with future knowledge.

Costs: fee_bps per side on every open and close notional. Funding: for a
position held over (open[e], open[x]] every settlement at bar s in e+1..x
charges side * rate[s] * qty * open[s] (longs pay positive rates).

Null: permute signal labels across eligible coins at every rebalance, keep
the family maximum net per draw (placebo for cross-sectional information).
"""

import argparse
import json
import sys
import time
from itertools import product

import numpy as np

FAMILIES = ("mom", "rev", "carry")


def signal(kind, L, skip, close, rate):
    T, N = close.shape
    out = np.full((T, N), np.nan)
    if kind in ("mom", "rev"):
        a = 1 + skip
        b = 1 + skip + L
        if T > b:
            recent = close[b - a:T - a]            # close[r-1-skip] for r = b..T-1
            past = close[:T - b]                   # close[r-1-skip-L]
            with np.errstate(invalid="ignore", divide="ignore"):
                v = recent / past - 1
            out[b:] = v if kind == "mom" else -v
        return out
    # carry: minus trailing mean of settled rates over bars r-L+1..r (settled at or before open[r])
    filled = np.where(np.isfinite(rate), rate, 0.0)
    cnt = np.isfinite(rate).astype(float)
    cs = np.vstack([np.zeros((1, N)), np.cumsum(filled, 0)])
    cc = np.vstack([np.zeros((1, N)), np.cumsum(cnt, 0)])
    r = np.arange(L - 1, T)
    s = cs[r + 1] - cs[r + 1 - L]
    c = cc[r + 1] - cc[r + 1 - L]
    with np.errstate(invalid="ignore", divide="ignore"):
        out[L - 1:] = np.where(c > 0, -s / c, np.nan)
    return out


def eligible(opn, qvol):
    T, N = opn.shape
    act = np.isfinite(qvol) & (qvol > 0)
    cs = np.vstack([np.zeros((1, N)), np.cumsum(act, 0)])
    ok = np.zeros((T, N), dtype=bool)
    ok[24:] = (cs[24:T] - cs[0:T - 24]) == 24      # bars r-24..r-1 all active
    return ok & np.isfinite(opn)


def exit_prices(opn, close, x):
    """Exit at open[x]; if missing, last finite close before x (delisting)."""
    px = opn[x].copy()
    miss = ~np.isfinite(px)
    if miss.any():
        hist = close[:x]
        for j in np.flatnonzero(miss):
            fin = np.flatnonzero(np.isfinite(hist[:, j]))
            px[j] = hist[fin[-1], j] if fin.size else np.nan
    return px


def book(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    k = max(1, int(np.floor(idx.size * q)))
    order = idx[np.argsort(sig_r[idx], kind="stable")]
    return order[-k:], order[:k]                   # longs (highest), shorts (lowest)


def run(opn, close, qvol, rate, *, kind, L, skip, R, q, start, end, capital, fee_bps,
        min_n=6, perm=None, sig=None, ok=None):
    sig = signal(kind, L, skip, close, rate) if sig is None else sig
    ok = eligible(opn, qvol) if ok is None else ok
    fee = fee_bps / 1e4
    rate0 = np.where(np.isfinite(rate), rate, 0.0)
    total, legs, periods = 0.0, 0, 0
    for r in range(start, end - R + 1, R):
        x = r + R
        s = sig[r] if perm is None else perm(sig[r], ok[r])
        b = book(s, ok[r], q, min_n)
        if b is None:
            continue
        longs, shorts = b
        names = np.r_[longs, shorts]
        side = np.r_[np.ones(longs.size), -np.ones(shorts.size)]
        notional = np.r_[np.full(longs.size, capital / 2 / longs.size),
                         np.full(shorts.size, capital / 2 / shorts.size)]
        p0 = opn[r, names]
        qty = notional / p0
        p1 = exit_prices(opn[:, names], close[:, names], x)
        gross = side * qty * (p1 - p0)
        cost = fee * qty * (p0 + p1)
        seg = slice(r + 1, x + 1)
        mark = np.where(np.isfinite(opn[seg][:, names]), opn[seg][:, names], 0.0)
        fund = -side * qty * (rate0[seg][:, names] * mark).sum(0)
        total += float(np.nansum(gross - cost + fund))
        legs += names.size
        periods += 1
    return total, legs, periods


def screen(opn, close, qvol, rate, grid, **kw):
    ok = eligible(opn, qvol)
    cache, out = {}, []
    for kind, L, skip, R, q in grid:
        key = (kind, L, skip)
        if key not in cache:
            cache[key] = signal(kind, L, skip, close, rate)
        net, legs, periods = run(opn, close, qvol, rate, kind=kind, L=L, skip=skip, R=R, q=q,
                                 sig=cache[key], ok=ok, **kw)
        out.append(dict(kind=kind, lookback=L, skip=skip, rebalance=R, quantile=q,
                        net_usdt=net, legs=legs, periods=periods))
    return out


def family_max_null(opn, close, qvol, rate, grid, *, draws, seed, **kw):
    rng = np.random.default_rng(seed)
    ok = eligible(opn, qvol)
    sigs = {}
    maxima = []
    for _ in range(draws):
        local = np.random.default_rng(rng.integers(1 << 32))

        def perm(s, m, local=local):
            s = s.copy()
            idx = np.flatnonzero(m & np.isfinite(s))
            s[idx] = s[local.permutation(idx)]
            return s
        best = -np.inf
        for kind, L, skip, R, q in grid:
            key = (kind, L, skip)
            if key not in sigs:
                sigs[key] = signal(kind, L, skip, close, rate)
            net, _, _ = run(opn, close, qvol, rate, kind=kind, L=L, skip=skip, R=R, q=q,
                            sig=sigs[key], ok=ok, perm=perm, **kw)
            best = max(best, net)
        maxima.append(best)
    return sorted(maxima)


def synthetic(T=6000, N=40, seed=0, drift_signal=0.0):
    rng = np.random.default_rng(seed)
    mkt = rng.normal(0, 0.006, T)
    beta = rng.uniform(0.6, 1.6, N)
    alpha = rng.normal(0, 1, N)
    eps = rng.normal(0, 0.01, (T, N))
    ret = mkt[:, None] * beta + eps
    if drift_signal:
        # persistent component: past winners keep drifting (momentum by construction)
        mom = np.zeros((T, N))
        for t in range(1, T):
            mom[t] = 0.995 * mom[t - 1] + ret[t - 1]
        ret = ret + drift_signal * np.tanh(mom)
    close = 50 * np.exp(np.cumsum(ret, 0)) * np.exp(alpha * 0.1)
    opn = np.vstack([close[:1], close[:-1]]) * (1 + rng.normal(0, 2e-4, (T, N)))
    qvol = np.abs(rng.normal(1e6, 2e5, (T, N)))
    qvol[rng.random((T, N)) < 0.004] = 0.0          # sporadic no-trade hours
    rate = np.full((T, N), np.nan)
    rate[::8] = rng.normal(1e-4, 2e-4, (T // 8 + (T % 8 > 0), N))
    # listings / delistings
    for j in range(0, N, 7):
        cut = rng.integers(T // 3, T - 200)
        opn[cut:, j] = close[cut:, j] = qvol[cut:, j] = np.nan
        rate[cut:, j] = np.nan
    for j in range(3, N, 9):
        lst = rng.integers(100, T // 3)
        opn[:lst, j] = close[:lst, j] = qvol[:lst, j] = np.nan
        rate[:lst, j] = np.nan
    return opn, close, qvol, rate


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
            opn, close, qvol, rate = synthetic(drift_signal=drift)
            grid = default_grid()
            t0 = time.perf_counter()
            res = screen(opn, close, qvol, rate, grid, start=800, end=opn.shape[0] - 1,
                         capital=a.capital, fee_bps=a.fee_bps)
            dt = time.perf_counter() - t0
            best = max(res, key=lambda r: r["net_usdt"])
            line = dict(planted_drift=drift, coords=len(res), seconds=round(dt, 2),
                        coords_per_sec=round(len(res) / dt, 1), best=best)
            if a.draws:
                null = family_max_null(opn, close, qvol, rate, grid, draws=a.draws, seed=1, start=800,
                                       end=opn.shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps)
                line["null_family_max_p95"] = null[int(0.95 * (len(null) - 1))]
                line["best_beats_null"] = best["net_usdt"] > line["null_family_max_p95"]
            print(json.dumps(line, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
