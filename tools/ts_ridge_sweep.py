"""Walk-forward per-coin time-series Ridge sweep over timeframes and holds. Research only, coarse tier.

The live family is a Ridge regression on 1m candles with a fixed 60m hold; its code locks 1m/60m, so
no other timeframe or hold was ever tested. This sweep tests the same model family on the 1h PIT panel
(tools/panel_from_pit.load) at tf in {1h, 4h} and holds H in {1..24} bars (H*tf <= 96h). Every cell is a
diagnostic: scope COARSE_RESEARCH_ONLY, qualification NOT_GRANTED, and no ranking claim. The cell with the
largest complete net is reported as a diagnostic only, with the number of cells searched and no
multiple-testing correction.

Point-in-time rules:
* bars aggregate UTC-aligned blocks of tf hours; open = the first hour's open (known at the bar start,
  kept when a later hour is missing), close = the last close only if every close of the block is present;
  a trailing block not yet closed has an open and no close;
* features at bar r use closes up to bar r-1 only: log returns over lags {1,2,4,8,24} bars and the
  standard deviation of the 1-bar log return over the 24 bars before r;
* target y[s] = log open[s+H] - log open[s]; a model refit at bar f trains on every valid sample s with
  s + H < f (the target ends strictly before f), standardized with the training statistics only, and
  predicts bars [f, f + refit) only;
* closed-form Ridge with an unpenalized intercept, penalty alpha on the sum of squared errors (the sklearn
  convention); with thousands of samples alpha in {1, 10} is close to OLS.

Trading: decision bars 0, H, 2H, ... (non-overlapping per coin). Enter when |pred| > k * 2 * entry_fee_bps/1e4
(the model's entry gate; entry_fee_bps defaults to fee_bps and is held fixed when only the charged fee changes)
with side sign(pred), fixed notional per coin at open[r], exit at open[r+H]. Fees fee_bps per side on entry
and exit notional; funding side * qty * sum(rate * mark) over settlements in (ms[r], ms[r+H]]. A trade
whose exit open is NaN or that holds any hour in [r, r+H] without proven funding (cost_known False) is
UNKNOWN: it is counted, never filled at an earlier price, and its cell is INCOMPLETE with net None.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]

HOUR = 3_600_000
LAGS = (1, 2, 4, 8, 24)
VOL_BARS = 24
FEATURES = tuple(f"ret_{L}" for L in LAGS) + (f"vol_{VOL_BARS}",)
TFS = (1, 4)
HOLDS = (1, 2, 4, 6, 12, 24)
ALPHAS = (1.0, 10.0)
KS = (0, 1, 2)
SCOPE = dict(scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED", ranking="NONE")


def _cum_fpu(funding):
    """Per coin: sorted settlement ms and cumulative sums of rate * mark (funding per unit)."""
    import vec_panel_screen as V
    return V._cum(funding, "fpu")


def aggregate(ms, opn, close, tf):
    """1h -> tf-hour bars on UTC multiples of tf. Returns bar ms, open, close and each bar's first hour index.

    Open and close keep their own availability (Main 7251538811 on #880): a bar's open is its first
    hour's open and is known at the bar start, so a missing later hour never removes it; a bar's close
    is its last hour's close only when every hourly close in the block is present. A trailing block
    that has not closed yet gives an open (usable as an exit price) and no close.
    """
    T, N = opn.shape
    off = (tf - int(ms[0] // HOUR) % tf) % tf if T else 0
    nb = max(-(-(T - off) // tf), 0)                           # include the open-only trailing block
    first = off + np.arange(nb) * tf
    ao = opn[first].astype(float)
    if tf == 1:
        return ms[first], ao, close[first].astype(float), first
    full = (T - off) // tf
    ac = np.full((nb, N), np.nan)
    if full:
        c = close[off:off + full * tf].reshape(full, tf, N)
        ac[:full] = np.where(np.isfinite(c).all(1), c[:, -1], np.nan)
    return ms[first], ao, ac, first


def features(close_b):
    """(Tb, N, 6) features at bar r from closes up to bar r-1 only."""
    Tb, N = close_b.shape
    with np.errstate(invalid="ignore", divide="ignore"):
        c = np.log(close_b)
    X = np.full((Tb, N, len(FEATURES)), np.nan)
    for i, L in enumerate(LAGS):
        if Tb > L + 1:
            X[L + 1:, :, i] = c[L:Tb - 1] - c[:Tb - 1 - L]
    d = np.full((Tb, N), np.nan)
    d[1:] = c[1:] - c[:-1]                                     # d[t] = 1-bar return ending at close t
    ok = np.isfinite(d)
    z = np.vstack([np.zeros((1, N)), np.cumsum(np.where(ok, d, 0.0), 0)])
    z2 = np.vstack([np.zeros((1, N)), np.cumsum(np.where(ok, d * d, 0.0), 0)])
    zn = np.vstack([np.zeros((1, N)), np.cumsum(ok, 0)])
    if Tb > VOL_BARS:
        r = np.arange(VOL_BARS, Tb)                            # window d[r-24 .. r-1]
        n = zn[r] - zn[r - VOL_BARS]
        s, s2 = z[r] - z[r - VOL_BARS], z2[r] - z2[r - VOL_BARS]
        var = np.maximum((s2 - s * s / VOL_BARS) / (VOL_BARS - 1), 0.0)
        X[VOL_BARS:, :, -1] = np.where(n == VOL_BARS, np.sqrt(var), np.nan)
    return X


def target(open_b, H):
    Tb = open_b.shape[0]
    y = np.full(open_b.shape, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        lo = np.log(open_b)
    if Tb > H:
        y[:Tb - H] = lo[H:] - lo[:Tb - H]
    return y


def fit_predict(X, y, H, refit, min_train, alphas=ALPHAS):
    """Expanding-window Ridge for one coin. X (Tb, F), y (Tb,).

    A refit at bar f uses only samples s with s + H < f and predicts bars [f, f + refit). Returns
    {alpha: preds (Tb,)}, {alpha: standardized coefficients of the last fit or None}, number of fits.
    """
    Tb, F = X.shape
    valid = np.isfinite(X).all(1) & np.isfinite(y)
    Xv = np.where(valid[:, None], X, 0.0)
    yv = np.where(valid, y, 0.0)
    pre = lambda a: np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, 0)])
    cn, Sx, Sy = pre(valid.astype(float)), pre(Xv), pre(yv)
    Sxx, Sxy = pre(Xv[:, :, None] * Xv[:, None, :]), pre(Xv * yv[:, None])
    preds = {a: np.full(Tb, np.nan) for a in alphas}
    coef = {a: None for a in alphas}
    fits = 0
    for f in range(refit, Tb, refit):
        m = f - H                                              # samples s <= f - H - 1
        if m <= 0:
            continue
        n = cn[m]
        if n < max(min_train, F + 2):
            continue
        mu, ybar = Sx[m] / n, Sy[m] / n
        C = Sxx[m] / n - np.outer(mu, mu)
        sd = np.sqrt(np.maximum(np.diag(C), 0.0))
        sd = np.where(sd > 1e-12, sd, 1.0)
        ZZ = C / np.outer(sd, sd) * n
        Zy = (Sxy[m] / n - mu * ybar) / sd * n
        blk = slice(f, min(f + refit, Tb))
        Z = (X[blk] - mu) / sd
        for a in alphas:
            beta = np.linalg.solve(ZZ + a * np.eye(F), Zy)
            preds[a][blk] = ybar + Z @ beta
            coef[a] = beta
        fits += 1
    return preds, coef, fits


def trades(ms_b, first_hour, open_b, pred, H, thr, fee, notional, fpu, bad_cs):
    """Non-overlapping trades of one coin. Returns known-trade arrays and the UNKNOWN count."""
    Tb = open_b.shape[0]
    d = np.arange(0, Tb - H, H)
    p0, p = open_b[d], pred[d]
    take = np.isfinite(p) & np.isfinite(p0) & (np.abs(p) > thr)
    d, p0, side = d[take], p0[take], np.sign(p[take])
    x = d + H
    p1 = open_b[x]
    he, hx = first_hour[d], first_hour[x]
    unknown = ~np.isfinite(p1)
    if bad_cs is not None:
        unknown |= (bad_cs[hx + 1] - bad_cs[he]) > 0           # hours [r, r+H] inclusive
    k = ~unknown
    d, x, p0, p1, side = d[k], x[k], p0[k], p1[k], side[k]
    qty = notional / p0
    ev, cs = fpu
    f = cs[np.searchsorted(ev, ms_b[x], "right")] - cs[np.searchsorted(ev, ms_b[d], "right")]
    gross = side * qty * (p1 - p0)
    fees = fee * qty * (p0 + p1)
    fund = side * qty * f
    return dict(exit_ms=ms_b[x], side=side, gross=gross, fees=fees, funding=fund,
                net=gross - fees - fund), int(unknown.sum())


def _months(exit_ms):
    return np.asarray(exit_ms, dtype="datetime64[ms]").astype("datetime64[M]").astype(str)


def _stats(parts, unknown, notional):
    cat = lambda key: np.concatenate([p[key] for p in parts]) if parts else np.zeros(0)
    net = cat("net")
    n = int(net.size)
    known_net = float(net.sum())
    out = dict(trades=n, unknown_trades=unknown, known_net_usdt=known_net)
    if unknown:
        status = "INCOMPLETE"
    elif n == 0:
        status = "NO_TRADES"
    else:
        status = "COMPLETE"
    out["status"] = status
    if status != "COMPLETE":
        out.update(net_usdt=None, gross_usdt=None, fees_usdt=None, funding_usdt=None, hit_rate=None,
                   mean_net_bp=None, t_stat=None, monthly_net_usdt=None)
        return out
    bp = net / notional * 1e4
    sd = float(bp.std(ddof=1)) if n > 1 else float("nan")
    months = _months(cat("exit_ms"))
    monthly = {}
    for mth in np.unique(months):
        monthly[str(mth)] = float(net[months == mth].sum())
    out.update(net_usdt=known_net, gross_usdt=float(cat("gross").sum()), fees_usdt=float(cat("fees").sum()),
               funding_usdt=float(cat("funding").sum()), hit_rate=float((net > 0).mean()),
               mean_net_bp=float(bp.mean()),
               t_stat=float(bp.mean() / (sd / math.sqrt(n))) if n > 1 and sd > 0 else None,
               monthly_net_usdt=monthly, long_trades=int((cat("side") > 0).sum()))
    return out


def sweep(ms, opn, close, funding, cost_known=None, *, symbols=None, tfs=TFS, holds=HOLDS, alphas=ALPHAS,
          ks=KS, fee_bps=5.0, entry_fee_bps=None, notional=100.0, refit_hours=24 * 30, min_train_hours=24 * 60,
          max_hold_hours=96, null_draws=0, seed=1):
    T, N = opn.shape
    symbols = list(symbols) if symbols is not None else [f"c{j}" for j in range(N)]
    fee = fee_bps / 1e4
    entry_fee = (fee_bps if entry_fee_bps is None else entry_fee_bps) / 1e4
    fpu = _cum_fpu(funding)
    bad = None
    if cost_known is not None:
        bad = np.vstack([np.zeros((1, N), dtype=np.int64), np.cumsum(~np.asarray(cost_known, bool), 0)])
    cells, per_coin, jobs = [], {}, []
    for tf in tfs:
        ms_b, open_b, close_b, first = aggregate(ms, opn, close, tf)
        X = features(close_b)
        refit = max(refit_hours // tf, 1)
        min_train = max(min_train_hours // tf, 1)
        for H in holds:
            if H * tf > max_hold_hours:
                continue
            y = target(open_b, H)
            fitted = [fit_predict(X[:, j], y[:, j], H, refit, min_train, alphas) for j in range(N)]
            for a in alphas:
                for k in ks:
                    thr = k * 2 * entry_fee                    # gate from the entry model, not the charged fee
                    parts, unknown, coins = [], 0, {}
                    for j in range(N):
                        preds, coef, fits = fitted[j]
                        t, u = trades(ms_b, first, open_b[:, j], preds[a], H, thr, fee, notional, fpu[j],
                                      None if bad is None else bad[:, j])
                        parts.append(t)
                        unknown += u
                        row = _stats([t], u, notional)
                        row.pop("monthly_net_usdt", None)
                        row.update(fits=fits, last_coef=None if coef[a] is None else
                                   dict(zip(FEATURES, (float(v) for v in coef[a]))))
                        coins[symbols[j]] = row
                    cell = dict(tf_hours=tf, hold_bars=H, hold_hours=H * tf, alpha=a, k=k,
                                entry_threshold_log_return=thr, entry_fee_bps=entry_fee * 1e4,
                                charged_fee_bps=fee_bps, **_stats(parts, unknown, notional))
                    cells.append(cell)
                    per_coin[len(cells) - 1] = coins
                    jobs.append((ms_b, first, open_b, [f[0][a] for f in fitted], H, thr))
    done = [i for i, c in enumerate(cells) if c["status"] == "COMPLETE"]
    best = max(done, key=lambda i: cells[i]["net_usdt"]) if done else None
    null = None
    if null_draws and best is not None and len(done) == len(cells):
        # Family null: each draw rolls every coin's out-of-sample prediction path by one random
        # circular offset (shared by all cells), keeping each path's own autocorrelation and the
        # price path intact; the family maximum per draw forms the null. INCOMPLETE anywhere -> no p.
        rng = np.random.default_rng(seed)
        maxima = []
        for _ in range(null_draws):
            offs = rng.random(N)
            m = None
            for ms_b, first, open_b, preds, H, thr in jobs:
                tot = 0.0
                for j in range(N):
                    pr = preds[j]
                    sh = np.full_like(pr, np.nan)
                    ok = np.flatnonzero(np.isfinite(pr))
                    if ok.size:
                        sh[ok] = np.roll(pr[ok], int(offs[j] * ok.size))
                    t, u = trades(ms_b, first, open_b[:, j], sh, H, thr, fee, notional, fpu[j],
                                  None if bad is None else bad[:, j])
                    if u:
                        tot = None
                        break
                    tot += float(t["net"].sum())
                if tot is None:
                    m = None
                    break
                m = tot if m is None else max(m, tot)
            maxima.append(m)
        if all(x is not None for x in maxima):
            top = cells[best]["net_usdt"]
            null = dict(draws=null_draws, p=(1 + sum(x >= top for x in maxima)) / (null_draws + 1),
                        method="family max under per-coin circular shift of out-of-sample predictions")
    return dict(**SCOPE, cells_searched=len(cells), family_null=null,
                incomplete=sum(c["status"] == "INCOMPLETE" for c in cells),
                no_trades=sum(c["status"] == "NO_TRADES" for c in cells),
                max_net_complete_cell=None if best is None else dict(
                    note="diagnostic only: largest net among COMPLETE cells of this search, "
                         "no multiple-testing correction, not a ranking or selection",
                    cell=cells[best], per_coin=per_coin[best]),
                cells=cells)


def synthetic(T=24 * 730, N=4, seed=0, phi=0.0, sd=0.01, start_ms=1_704_067_200_000):
    """AR(1) hourly log returns per coin (phi=0: random walk); open[t] = close[t-1]; 8h funding."""
    rng = np.random.default_rng(seed)
    e = rng.normal(0, sd, (T, N))
    d = np.zeros((T, N))
    d[0] = e[0]
    for t in range(1, T):
        d[t] = phi * d[t - 1] + e[t]
    close = 50 * np.exp(np.cumsum(d, 0))
    opn = np.vstack([close[:1] * np.exp(-d[:1]), close[:-1]])
    ms = start_ms // HOUR * HOUR + np.arange(T, dtype=np.int64) * HOUR
    funding = []
    for j in range(N):
        bars = np.arange(0, T, 8)
        funding.append((ms[bars] + 1, rng.normal(1e-4, 1e-4, bars.size), opn[bars, j]))
    return ms, opn, close, funding, np.ones((T, N), dtype=bool)


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    return x


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root")
    p.add_argument("--runtime", help="research runtime whose reserved (frozen validation) windows the panel must not touch")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--fee-bps", type=float, default=5.0, help="fee charged per side")
    p.add_argument("--entry-fee-bps", type=float,
                   help="fee the entry gate k*2*fee assumes (default: --fee-bps); fix it to stress costs only")
    p.add_argument("--notional", type=float, default=100.0)
    p.add_argument("--refit-hours", type=int, default=24 * 30)
    p.add_argument("--min-train-hours", type=int, default=24 * 60)
    p.add_argument("--null-draws", type=int, default=0)
    p.add_argument("--bench", action="store_true", help="synthetic 2-year x 4-coin timing run, no data read")
    a = p.parse_args(argv)
    kw = dict(fee_bps=a.fee_bps, entry_fee_bps=a.entry_fee_bps, notional=a.notional, refit_hours=a.refit_hours, min_train_hours=a.min_train_hours,
              null_draws=a.null_draws)
    if a.bench:
        for phi in (0.0, 0.2):
            ms, opn, close, funding, known = synthetic(phi=phi)
            t0 = time.perf_counter()
            res = sweep(ms, opn, close, funding, known, **kw)
            best = res["max_net_complete_cell"]
            print(json.dumps(_clean(dict(synthetic_phi=phi, hours=int(ms.size), coins=opn.shape[1],
                                         cells=res["cells_searched"], seconds=round(time.perf_counter() - t0, 3),
                                         max_net_cell={k: best["cell"][k] for k in ("tf_hours", "hold_bars", "alpha",
                                                       "k", "net_usdt", "t_stat")} if best else None,
                                         family_null=res["family_null"]))))
        return 0
    if not a.root or not a.runtime:
        raise SystemExit("ts_ridge_sweep_needs_root_and_runtime")
    import panel_from_pit as L
    from continuing_plan import node_research, research_reserved_windows
    # "checked" needs an actual research configuration, not just a path (as panel_from_pit.main)
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:
        raise SystemExit("panel_runtime_without_research_configuration")
    ms, opn, close, qvol, funding, cost_known, report = L.load(
        a.root, start=a.start, end=a.end, symbols=a.symbols, reserved=research_reserved_windows(a.runtime))
    out = dict(schema="QF_TS_RIDGE_SWEEP_V1", **SCOPE, load=report,
               params=dict(tfs=TFS, holds=HOLDS, alphas=ALPHAS, ks=KS, features=FEATURES, **kw))
    missing = sorted(set(a.symbols or ()) - set(report["kept"]))
    if missing:
        # an explicit frozen pool keeps its denominator: a missing coin is WAIT, never a subset family
        # value (Main 7251538811 on #880); a subset is compared only when it is itself pre-declared
        out.update(status="WAIT_SYMBOLS", requested=sorted(a.symbols), missing=missing, sweep=None)
    elif opn.shape[1]:
        out["sweep"] = sweep(ms, opn, close, funding, cost_known, symbols=report["kept"], **kw)
    else:
        out["sweep"] = None
    print(json.dumps(_clean(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
