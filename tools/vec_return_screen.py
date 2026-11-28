"""Vectorized coarse screen for the QFHistoricalReturn recipe family.

Research-only, keyless, no network, no ledger writes. It reproduces the
closed-bar rules of producer/historical_return_strategy.py for one pair:

* signal row t uses bars up to t-1 (closed_return, near_high_ratio,
  volume_mean_ratio exactly as populate_indicators);
* Freqtrade consumes the signal on the next bar: entry at open[t+1];
* custom_exit fires on the bar whose open is entry + hold: exit at open[t+1+H];
* max_open_trades=1: the exit bar cannot also enter, so the next signal row
  is >= entry + H (entries precede exits inside one backtest_loop bar);
* known_exit censoring: date[t] + (1 + H)h < end;
* first tradable signal row is the timerange start (Freqtrade shifts the
  trimmed signals by one bar and drops the first row);
* net = amount*(close-open) - (commission+slippage)*amount*(open+close)
  - sum(fee_per_unit in (open_ms, close_ms]) * amount, as cost_breakdown.

Bars must be contiguous 1h; anything else is reported UNSUPPORTED so the
caller keeps the original native path. Concordance with the native engine
is a claim to test with --compare against existing Freqtrade results, not
an assumption.
"""

import argparse
import json
import math
import sys
import time
from itertools import product

import numpy as np

HOUR = 3_600_000
KINDS = ("past_return", "near_high_ratio", "volume_mean_ratio")


def load_candles(path):
    rows = json.load(open(path))
    a = np.asarray(rows, dtype=float)
    if a.ndim != 2 or a.shape[1] < 6:
        raise ValueError("candles_shape")
    ms = a[:, 0].astype(np.int64)
    if np.any(np.diff(ms) != HOUR):
        raise ValueError("UNSUPPORTED_noncontiguous_bars")
    return ms, a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]


def signal_values(kind, L, opn, high, close, volume):
    """Indicator value at each row t (NaN where the native rule is undefined)."""
    T = close.size
    out = np.full(T, np.nan)
    if kind == "past_return":
        if T > L + 1:
            recent, past = close[L:-1], close[:T - L - 1]
            ok = (recent > 0) & (past > 0)
            out[L + 1:] = np.where(ok, recent / past - 1, np.nan)
        return out
    src = high if kind == "near_high_ratio" else volume
    shifted = np.r_[np.nan, src[:-1]]                 # value of bar t-1 at row t
    w = np.lib.stride_tricks.sliding_window_view(shifted, L)   # rows t = L-1 ..
    if kind == "near_high_ratio":
        agg = w.max(axis=1)
        good = np.all(np.isfinite(w) & (w > 0), axis=1)
        recent = np.r_[np.nan, close[:-1]][L - 1:]
        val = np.where(good & np.isfinite(recent) & (recent > 0), recent / agg, np.nan)
    else:
        agg = w.mean(axis=1)
        good = np.all(np.isfinite(w) & (w >= 0), axis=1) & (agg > 0)
        last = shifted[L - 1:]
        val = np.where(good, last / np.where(agg > 0, agg, np.nan), np.nan)
    out[L - 1:] = val
    return out


def entries(sig_rows, H, first_row, last_row):
    """Greedy non-overlapping entry bars from candidate signal rows."""
    idx = sig_rows[(sig_rows >= first_row) & (sig_rows <= last_row)]
    res, t = [], first_row
    while True:
        j = np.searchsorted(idx, t)
        if j >= idx.size:
            break
        e = int(idx[j]) + 1
        res.append(e)
        t = e + H
    return np.asarray(res, dtype=np.int64)


def evaluate(e, H, opn, ms, fee, stake, cum_fpu, fund_ms, amount_step=None):
    if e.size == 0:
        return 0, 0.0
    x = e + H
    amt = stake / opn[e]
    if amount_step:
        amt = np.floor(amt / amount_step) * amount_step
    gross = amt * (opn[x] - opn[e])
    cost = amt * (opn[e] + opn[x]) * fee
    lo = np.searchsorted(fund_ms, ms[e], "right")
    hi = np.searchsorted(fund_ms, ms[x], "right")
    fund = -(cum_fpu[hi] - cum_fpu[lo]) * amt
    return int(e.size), float((gross - cost + fund).sum())


def screen(ms, opn, high, close, volume, *, start_ms, end_ms, grid, commission_bps,
           slippage_bps, stake, funding=(), minimum_trades=1, amount_step=None):
    fee = (commission_bps + slippage_bps) / 1e4
    fund = sorted(funding)
    fund_ms = np.asarray([f[0] for f in fund], dtype=np.int64)
    cum_fpu = np.r_[0.0, np.cumsum([f[1] for f in fund])]
    first_row = int(np.searchsorted(ms, start_ms))
    out, cache = [], {}
    for kind, L, H, thr in grid:
        if (kind, L) not in cache:
            cache[(kind, L)] = signal_values(kind, L, opn, high, close, volume)
        vals = cache[(kind, L)]
        # known_exit: date[t] + (1+H)h < end  ->  t <= last_row
        last_row = int(np.searchsorted(ms, end_ms - (1 + H) * HOUR, "left")) - 1
        last_row = min(last_row, ms.size - 2 - H)
        with np.errstate(invalid="ignore"):
            hit = vals >= thr if kind == "near_high_ratio" else vals > thr
        e = entries(np.flatnonzero(hit), H, first_row, last_row)
        n, net = evaluate(e, H, opn, ms, fee, stake, cum_fpu, fund_ms, amount_step)
        verdict = "INSUFFICIENT" if n < minimum_trades else "ADVANCE" if net > 0 else "REJECT"
        out.append({"signal_kind": kind, "lookback_hours": L, "hold_hours": H, "threshold": thr,
                    "trades": n, "net_usdt": net, "verdict": verdict,
                    "entry_ms": [int(v) for v in ms[e]]})
    return out


def family_max_null(ms, opn, high, close, volume, *, shifts, seed, **kw):
    """Circular-shift null: rotate the signal inputs against prices, keep the
    family maximum net per draw. Returns the sorted maxima."""
    rng = np.random.default_rng(seed)
    T = close.size
    maxima = []
    for _ in range(shifts):
        k = int(rng.integers(24 * 30, T - 24 * 30))
        res = _shifted_screen(ms, opn, high, close, volume, k, **kw)
        maxima.append(max(r["net_usdt"] for r in res))
    return sorted(maxima)


def _shifted_screen(ms, opn, high, close, volume, k, *, grid, **kw):
    """Signals computed on rotated inputs; P&L on the original open prices."""
    rh, rc, rv = np.roll(high, k), np.roll(close, k), np.roll(volume, k)
    fee = (kw["commission_bps"] + kw["slippage_bps"]) / 1e4
    fund = sorted(kw.get("funding", ()))
    fund_ms = np.asarray([f[0] for f in fund], dtype=np.int64)
    cum_fpu = np.r_[0.0, np.cumsum([f[1] for f in fund])]
    first_row = int(np.searchsorted(ms, kw["start_ms"]))
    out, cache = [], {}
    for kind, L, H, thr in grid:
        if (kind, L) not in cache:
            cache[(kind, L)] = signal_values(kind, L, opn, rh, rc, rv)
        vals = cache[(kind, L)]
        last_row = min(int(np.searchsorted(ms, kw["end_ms"] - (1 + H) * HOUR, "left")) - 1, ms.size - 2 - H)
        with np.errstate(invalid="ignore"):
            hit = vals >= thr if kind == "near_high_ratio" else vals > thr
        e = entries(np.flatnonzero(hit), H, first_row, last_row)
        out.append({"net_usdt": evaluate(e, H, opn, ms, fee, kw["stake"], cum_fpu, fund_ms)[1]})
    return out


def compare(screened, native_trades):
    """Concordance against one native Freqtrade result for the same coordinate."""
    nat_e = sorted(int(t["open_timestamp"]) for t in native_trades)
    nat_net = sum(float(t["profit_abs"]) for t in native_trades)
    return {"entries_equal": nat_e == screened["entry_ms"], "native_trades": len(nat_e),
            "vector_trades": screened["trades"], "native_net": nat_net,
            "vector_net": screened["net_usdt"], "net_diff": screened["net_usdt"] - nat_net}


def _synthetic(T, seed=0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, T)))
    opn = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 1e-4, T))
    high = np.maximum(opn, close) * (1 + np.abs(rng.normal(0, 3e-3, T)))
    high[::5] = np.maximum(opn, close)[::5]          # some bars close at their high
    low = np.minimum(opn, close) * (1 - np.abs(rng.normal(0, 3e-3, T)))
    vol = np.abs(rng.normal(1000, 300, T))
    ms = 1_700_000_000_000 // HOUR * HOUR + np.arange(T, dtype=np.int64) * HOUR
    fund = [(int(ms[i]) + (3 if i % 16 else 0), float(rng.normal(1e-4, 1e-4) * close[i])) for i in range(0, T, 8)]
    return ms, opn, high, low, close, vol, fund


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--bench-hours", type=int, default=0)
    p.add_argument("--candles")
    p.add_argument("--funding", help="JSON [[ms, fee_per_unit], ...]")
    p.add_argument("--start-ms", type=int)
    p.add_argument("--end-ms", type=int)
    p.add_argument("--grid", help="JSON [[kind, L, H, thr], ...]")
    p.add_argument("--commission-bps", type=float, default=5.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--stake", type=float, default=100.0)
    p.add_argument("--minimum-trades", type=int, default=1)
    p.add_argument("--compare", help="JSON {coordinate_key: native trades list}")
    a = p.parse_args(argv)
    if a.bench_hours:
        ms, opn, high, _, close, vol, fund = _synthetic(a.bench_hours)
        grid = [(k, L, H, thr) for k in KINDS for L, H in product(range(6, 174, 6), (12, 24, 48, 96, 168))
                for thr in ((np.arange(20) / 100) if k == "past_return" else
                            (0.80 + np.arange(20) / 100) if k == "near_high_ratio" else (0.5 + np.arange(20) / 10))]
        t0 = time.perf_counter()
        res = screen(ms, opn, high, close, vol, start_ms=int(ms[200]), end_ms=int(ms[-1]), grid=grid,
                     commission_bps=a.commission_bps, slippage_bps=a.slippage_bps, stake=a.stake, funding=fund)
        dt = time.perf_counter() - t0
        print(json.dumps({"evals": len(res), "seconds": round(dt, 3),
                          "evals_per_sec_one_process": round(len(res) / dt, 1), "bars": a.bench_hours,
                          "advance": sum(r["verdict"] == "ADVANCE" for r in res)}))
        return 0
    ms, opn, high, _, close, vol = load_candles(a.candles)
    grid = [tuple(g) for g in json.load(open(a.grid))]
    fund = [tuple(f) for f in json.load(open(a.funding))] if a.funding else ()
    res = screen(ms, opn, high, close, vol, start_ms=a.start_ms, end_ms=a.end_ms, grid=grid,
                 commission_bps=a.commission_bps, slippage_bps=a.slippage_bps, stake=a.stake,
                 funding=fund, minimum_trades=a.minimum_trades)
    if a.compare:
        native = json.load(open(a.compare))
        rows = []
        for r in res:
            key = f'{r["signal_kind"]}:{r["lookback_hours"]}:{r["hold_hours"]}:{r["threshold"]}'
            if key in native:
                rows.append({"key": key, **compare(r, native[key])})
        print(json.dumps({"compared": len(rows), "entries_equal": sum(r["entries_equal"] for r in rows),
                          "max_abs_net_diff": max((abs(r["net_diff"]) for r in rows), default=None),
                          "rows": rows}))
        return 0
    for r in res:
        r.pop("entry_ms")
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
