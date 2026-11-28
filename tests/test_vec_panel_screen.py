"""Panel screen must equal a literal per-coin loop of the stated rules."""

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vec_panel_screen as v  # noqa: E402


def literal(opn, close, qvol, rate, kind, L, skip, R, q, start, end, capital, fee_bps, min_n=6):
    T, N = opn.shape
    fee = fee_bps / 1e4
    total = 0.0
    for r in range(start, end - R + 1, R):
        x = r + R
        cand = []
        for j in range(N):
            if not math.isfinite(opn[r, j]):
                continue
            if r < 24 or not all(math.isfinite(qvol[t, j]) and qvol[t, j] > 0 for t in range(r - 24, r)):
                continue
            if kind in ("mom", "rev"):
                i1, i0 = r - 1 - skip, r - 1 - skip - L
                if i0 < 0:
                    continue
                s = close[i1, j] / close[i0, j] - 1
                if not math.isfinite(s):
                    continue
                s = s if kind == "mom" else -s
            else:
                vals = [rate[t, j] for t in range(r - L + 1, r + 1) if t >= 0 and math.isfinite(rate[t, j])]
                if r - L + 1 < 0 or not vals:
                    continue
                s = -sum(vals) / len(vals)
            cand.append((s, j))
        if len(cand) < max(min_n, 2):
            continue
        cand.sort(key=lambda z: z[0])
        k = max(1, int(np.floor(len(cand) * q)))
        shorts = [j for _, j in cand[:k]]
        longs = [j for _, j in cand[-k:]]
        for group, side in ((longs, 1.0), (shorts, -1.0)):
            for j in group:
                p0 = opn[r, j]
                qty = capital / 2 / len(group) / p0
                p1 = opn[x, j]
                if not math.isfinite(p1):
                    p1 = [close[t, j] for t in range(x) if math.isfinite(close[t, j])][-1]
                f = sum(rate[t, j] * opn[t, j] for t in range(r + 1, x + 1)
                        if math.isfinite(rate[t, j]) and math.isfinite(opn[t, j]))
                total += side * qty * (p1 - p0) - fee * qty * (p0 + p1) - side * qty * f
    return total


def test_panel_equals_literal():
    opn, close, qvol, rate = v.synthetic(T=1400, N=22, seed=5)
    cases = [("mom", 24, 0, 24, 0.2), ("mom", 168, 24, 168, 1 / 3), ("rev", 72, 0, 24, 0.2),
             ("carry", 72, 0, 24, 0.2), ("carry", 168, 0, 168, 1 / 3)]
    res = v.screen(opn, close, qvol, rate, cases, start=400, end=1399, capital=600.0, fee_bps=15.0)
    for c, r in zip(cases, res):
        want = literal(opn, close, qvol, rate, *c, start=400, end=1399, capital=600.0, fee_bps=15.0)
        assert r["periods"] > 0, c
        assert math.isclose(r["net_usdt"], want, rel_tol=1e-9, abs_tol=1e-7), (c, r["net_usdt"], want)


def test_planted_momentum_beats_null_and_pure_noise_does_not():
    grid = [("mom", L, 0, 168, 0.2) for L in (168, 336)] + [("rev", 168, 0, 168, 0.2)]
    kw = dict(start=800, capital=600.0, fee_bps=5.0)
    for drift, expect in ((0.004, True), (0.0, False)):
        opn, close, qvol, rate = v.synthetic(T=5000, N=40, seed=11, drift_signal=drift)
        res = v.screen(opn, close, qvol, rate, grid, end=4999, **kw)
        best = max(r["net_usdt"] for r in res)
        null = v.family_max_null(opn, close, qvol, rate, grid, draws=40, seed=2, end=4999, **kw)
        assert (best > null[int(0.95 * (len(null) - 1))]) is expect, (drift, best, null[-3:])
