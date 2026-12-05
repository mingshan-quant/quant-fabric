"""Formulaic alpha factory over the cross-sectional panel. Research only, coarse tier, unwired.

A WorldQuant-style generator of non-blind hypotheses: a fixed list of templates, each grounded in a known
anomaly family (momentum, short-term reversal, volume-price divergence, low volatility, funding/crowding,
liquidity), is expanded over a small field and window grammar (depth <= 2) into distinct canonical
expressions. Every expression is evaluated on the panel that tools/panel_from_pit.load returns and traded
with the vec_panel_screen book; each template family is one family-max null; families are corrected
together by Benjamini-Yekutieli. Survivors are coarse-screen diagnostics, never qualification.

Point-in-time rules (same as vec_panel_screen):
* a field value at row t uses only bars < t: closes and quote volumes up to t-1, and funding
  settlements whose own millisecond time is strictly before ms[t]; every operator reads only rows <= t
  of its inputs, so a signal at decision row r uses data strictly before r (tested by perturbing every
  input at hours >= r, for every operator and window);
* funding_rate_last is NaN when the coin has no close in the previous hour, and, when cost coverage is
  given, when the previous hour's funding is unproven (a missed settlement could be the latest one);
* entry at opn[r], exit at opn[r+R], fee_bps per side, funding from cumulative per-unit sums over
  (ms[r], ms[r+R]]; an unpriced exit or an unproven held cost hour is UNKNOWN: the account path stops,
  the coordinate is INCOMPLETE (net None). Never filled at an earlier price. A short whose sampled price
  reached twice its entry is liquidated (vec_panel_screen, "Liquidation"; full rotation): it loses its
  isolated margin, and its unsampled timing leaves net in [net_usdt, net_usdt_high]. An INCOMPLETE observed
  coordinate makes its family UNKNOWN; otherwise the family p is bounded by vec_panel_screen.bounded_verdict
  over unknown and bounded draws, and decided only where both ends agree (BEATS reports the upper p).

Trading engine: `Book` is a vectorized, faithful equivalent of vec_panel_screen.run/book (same
eligibility, quantile, tie rule, disjoint sides, equity path, ruin and INCOMPLETE semantics; tested equal
to 1e-9). The null relabels coins exactly as run(keys=...) does, with the same rng key sequence as
family_max_null, vectorized over draws; early NOT follows family_verdict_early_not (fixed B; stop only
when no draw can be UNKNOWN; BEATS never early). `fees` selects vec_panel_screen's fee model for the
observed run and every null draw alike: "full_rotation" (default) or "turnover" (fees on traded quantity
only, affordable 1x quantities after boundary fees, a short re-margined unless at a new low of its spell).
Price and funding coverage are checked on positions the account actually holds.

Grammar: fields FIELDS, operators OPS, windows WINDOWS. Canonical form: neg(neg(x)) -> x, neg pulled out
of linear operators, commutative arguments sorted, x op x rejected, and at the root an outermost
cs_rank is dropped (the book reads only the cross-sectional order); a root sign() is rejected (an
all-tie score would be ordered by column index). Depth counts operators other than neg.

Inputs: the five BASE_FIELDS need only what panel_from_pit.load returns. EXTRA_FIELDS read its opt-in
extras (EXTRAS: high/low, number of trades, taker-buy quote volume, the bar's own quote volume), each from
the last closed hour only, and feed the hl_range templates and two more families, EXTRA_FAMILIES
(order_flow, activity). They are enumerated only on request (fields=, CLI --extended-fields): FAMILIES, the
default enumeration and every id minted from it are unchanged. Panel.eval raises
alpha_field_unavailable:<name> for a field whose input the panel lacks; factory does not evaluate such an
expression: it is listed in `wait_fields`, and a family with no evaluable expression has status WAIT_FIELDS
(not tested, not in the FDR count).

Diversity (BRAIN-style self-correlation): pooled Pearson correlation of cross-sectional percentile
ranks over eligible rebalance cells defined for both signals. A candidate whose correlation with any
accepted alpha exceeds rho_max is REDUNDANT: reported, but excluded from its family statistic and from
net-new counting. The correlation is signed: neg(x) is the mirror book (as mom/rev in default_grid).

Identity: id = sha256 of (canonical expression, R, q, window, pool, fee, capital, min_n), plus the fee
model when it is not the default (ids minted before the option are unchanged). An effective
test is a NEW, COMPLETE coordinate in a family whose verdict is not UNKNOWN; net-new counting uses
research_batch.commit_new when that module is present, else the same locked append below.

Power: the smallest Monte-Carlo p is 1/(B+1); with the six default families BY's first-rank level is
0.05/(6 * H_6) = 0.0034, requiring B >= 293 for that rank. Several families can pass together at a
later rank with fewer draws; `fdr_power` reports both resolution conditions, not empirical power.
--draws-for-power retains the first-rank budget from the family count planned before reading data.

Caveats: families share fields (e.g. volume_price templates carry a momentum term), so family nulls are
dependent; BY is valid under any dependence. Rolling mean/std/corr use causal prefix sums shifted by each
column's first finite value, with windows whose relative variance is below TOL treated as flat (exact
ties survive funding plateaus). Coverage masks (cost_known) are data-quality metadata that a later
settlement can resolve; they only remove values, as in vec_panel_screen's carry signal.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import OrderedDict, namedtuple
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]
import vec_panel_screen as V  # noqa: E402

try:                                   # the batch runner, once merged, owns FDR and net-new counting
    import research_batch as _RB       # noqa: E402
except ImportError:
    _RB = None

HOUR = V.HOUR
WINDOWS = (6, 24, 72, 168)
SCOPE = dict(scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")
FAMILIES = ("momentum", "reversal", "volume_price", "volatility", "funding", "liquidity")
EXTRA_FAMILIES = ("order_flow", "activity")        # read panel extras; never in the default enumeration
ALL_FAMILIES = FAMILIES + EXTRA_FAMILIES
TOL = 1e-10                            # relative variance below which a rolling window is flat


# ---------------------------------------------------------------- operators (all causal in rows)

def _csum(a):
    return np.cumsum(np.vstack([np.zeros((1,) + a.shape[1:], dtype=a.dtype), a]), 0)


def _ref(x):
    """Per column, the first finite value: a causal shift (no window that ends before it is finite)."""
    fin = np.isfinite(x)
    first = x[np.argmax(fin, 0), np.arange(x.shape[1])]
    return np.where(fin.any(0), first, 0.0)


def _bad(x, d):
    c = _csum((~np.isfinite(x)).astype(np.int64))
    return (c[d:] - c[:-d]) > 0


def _moments(x, d):
    fin = np.isfinite(x)
    z = np.where(fin, x - _ref(x), 0.0)
    c1, c2 = _csum(z), _csum(z * z)
    s1, s2 = (c1[d:] - c1[:-d]) / d, (c2[d:] - c2[:-d]) / d
    var = s2 - s1 * s1
    flat = var <= TOL * s2                                    # constant window (incl. s2 == 0)
    return s1, np.where(flat, 0.0, var), flat


def cs_rank(x):
    """Cross-sectional percentile rank per row in (0, 1]: (less + (equal + 1) / 2) / n; ties average."""
    T, N = x.shape
    fin = np.isfinite(x)
    xs = np.where(fin, x, np.inf)
    order = np.argsort(xs, 1, kind="stable")
    s = np.take_along_axis(xs, order, 1)
    pos = np.broadcast_to(np.arange(N), (T, N))
    new = np.ones((T, N), bool)
    new[:, 1:] = s[:, 1:] != s[:, :-1]
    last = np.ones((T, N), bool)
    last[:, :-1] = new[:, 1:]
    lo = np.maximum.accumulate(np.where(new, pos, 0), 1)
    hi = np.minimum.accumulate(np.where(last, pos, N)[:, ::-1], 1)[:, ::-1]
    n = fin.sum(1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        pct = ((lo + hi) / 2 + 1) / n
    out = np.empty((T, N))
    np.put_along_axis(out, order, pct, 1)
    return np.where(fin, out, np.nan)


def ts_mean(x, d):
    """Each window is summed on its own, so the value at r is the same bytes whatever row the panel starts on:
    a prefix-sum shifted by the first finite value let a later start move a tied k/d score by one ulp and pick
    a different coin into the book (recursive start-length counterexample, #949)."""
    out = np.full(x.shape, np.nan)
    if x.shape[0] >= d:
        # Flatness is judged inside the window as well: its own first row centres the variance and its own
        # level scales it, so a far-away first finite value cannot make a window "flat" (Main 7441386432).
        # The d rows are added one at a time in window order: same bytes for any start, and only (T, N)
        # arrays are held, not a (T, N, d) window view (Main 7441541142: 0.75 GB at d=168, 9000x30).
        v = np.where(np.isfinite(x), x, 0.0)
        n = x.shape[0] - d + 1
        head = v[:n]
        s = np.zeros(head.shape)
        sq, z1, z2 = s.copy(), s.copy(), s.copy()
        for k in range(d):
            row = v[k:k + n]
            z = row - head
            s += row
            sq += row * row
            z1 += z
            z2 += z * z
        flat = z2 / d - (z1 / d) ** 2 <= TOL * (sq / d)
        out[d - 1:] = np.where(_bad(x, d), np.nan, np.where(flat, x[d - 1:], s / d))
    return out


def ts_std(x, d):
    out = np.full(x.shape, np.nan)
    if x.shape[0] >= d:
        _, var, _ = _moments(x, d)
        out[d - 1:] = np.where(_bad(x, d), np.nan, np.sqrt(var))
    return out


def delta(x, d):
    out = np.full(x.shape, np.nan)
    if x.shape[0] > d:
        out[d:] = x[d:] - x[:-d]
    return out


def ts_rank(x, d):
    """Percentile of x[t] within x[t-d+1..t], in (0, 1]; NaN if the window holds a NaN."""
    T, N = x.shape
    out = np.full((T, N), np.nan)
    if T < d:
        return out
    cur = x[d - 1:]
    less, leq = np.zeros(cur.shape, np.int32), np.zeros(cur.shape, np.int32)
    with np.errstate(invalid="ignore"):
        for k in range(d):                                    # lag by lag: contiguous O(T*N*d)
            w = x[k:T - d + 1 + k]
            np.add(less, w < cur, out=less)
            np.add(leq, w <= cur, out=leq)
    out[d - 1:] = (less + leq + 1) / (2 * d)                  # (less + (equal + 1) / 2) / d
    out[d - 1:][_bad(x, d)] = np.nan
    return out


def ts_corr(x, y, d):
    out = np.full(x.shape, np.nan)
    if x.shape[0] < d:
        return out
    fx, fy = np.isfinite(x), np.isfinite(y)
    zx, zy = np.where(fx, x - _ref(x), 0.0), np.where(fy, y - _ref(y), 0.0)
    roll = lambda a: (lambda c: (c[d:] - c[:-d]) / d)(_csum(a))
    mx, my, sxx, syy, sxy = roll(zx), roll(zy), roll(zx * zx), roll(zy * zy), roll(zx * zy)
    vx, vy, cov = sxx - mx * mx, syy - my * my, sxy - mx * my
    flat = (vx <= TOL * sxx) | (vy <= TOL * syy)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.clip(cov / np.sqrt(vx * vy), -1.0, 1.0)
    out[d - 1:] = np.where(flat | _bad(x, d) | _bad(y, d), np.nan, r)
    return out


Op = namedtuple("Op", "arity windowed commutative fn doc")
OPS = {
    "neg": Op(1, False, False, lambda x: -x, "direction of the bet (mirror book)"),
    "sign": Op(1, False, False, np.sign, "direction of each value (discreteness)"),
    "cs_rank": Op(1, False, False, cs_rank, "cross-sectional percentile rank per hour"),
    "ts_mean": Op(1, True, False, ts_mean, "trailing mean over d rows"),
    "ts_std": Op(1, True, False, ts_std, "trailing population std over d rows"),
    "delta": Op(1, True, False, delta, "x[t] - x[t-d]"),
    "ts_rank": Op(1, True, False, ts_rank, "percentile of the current value in its trailing d rows"),
    "ts_corr": Op(2, True, True, ts_corr, "trailing Pearson correlation over d rows"),
    "rank_mul": Op(2, False, True, lambda a, b: cs_rank(a) * cs_rank(b), "product of two ranked terms"),
    "rank_div": Op(2, False, False, lambda a, b: cs_rank(a) / cs_rank(b), "ratio of two ranked terms"),
}


# ---------------------------------------------------------------- fields (row t uses bars < t)

def _lag_ret(close, L):
    """close[t-1] / close[t-1-L] - 1, the exact expression of vec_panel_screen.signal('mom', L, 0)."""
    T, N = close.shape
    out = np.full((T, N), np.nan)
    a, b = 1, 1 + L
    if T > b:
        with np.errstate(invalid="ignore", divide="ignore"):
            out[b:] = close[b - a:T - a] / close[:T - b] - 1
    return out


def _prev(a, fill):
    return np.vstack([np.full((1,) + a.shape[1:], fill, dtype=a.dtype), a[:-1]])


def _f_log_qvol(p):
    v = _prev(p.qvol, np.nan)
    ok = np.isfinite(v) & (v >= 0)
    return np.where(ok, np.log1p(np.where(ok, v, 0.0)), np.nan)


def _f_funding_last(p):
    T, N = p.close.shape
    out = np.full((T, N), np.nan)
    known = None if p.cost_known is None else np.asarray(p.cost_known, bool)
    hours = np.arange(T)
    for j, (ev, rate, _mark) in enumerate(p.funding):
        ev, rate = np.asarray(ev, np.int64), np.asarray(rate, float)
        if not ev.size:
            continue
        o = np.argsort(ev, kind="stable")
        ev, rate = ev[o], rate[o]
        start = np.flatnonzero(np.r_[True, ev[1:] != ev[:-1]])
        stamps, rates = ev[start], np.add.reduceat(rate, start)   # same-time settlements add up
        i = np.searchsorted(stamps, p.ms, "left") - 1             # latest settlement time < ms[t]
        rows = np.flatnonzero(i >= 0)
        if known is not None:
            settlement_hours = np.searchsorted(p.ms, stamps[i[rows]], "right") - 1
            # A gap may conceal a newer settlement. Only a proven later settlement restores the rate.
            latest_gap = np.r_[-1, np.maximum.accumulate(np.where(known[:, j], -1, hours))]
            rows = rows[settlement_hours > latest_gap[rows]]
        out[rows, j] = rates[i[rows]]
    out[~np.isfinite(_prev(p.close, np.nan))] = np.nan
    return out


def _f_rvol(p):
    T, N = p.close.shape
    lr = np.full((T, N), np.nan)
    if T > 2:
        with np.errstate(invalid="ignore", divide="ignore"):
            lr[2:] = np.log(p.close[1:T - 1] / p.close[:T - 2])
    return ts_std(lr, 24)


def _f_hl(p):
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.log(_prev(p.high, np.nan) / _prev(p.low, np.nan))


def _bar_quote(p):
    """Quote volume of the last closed hour: the bar's own figure when the loader gives it, else qvol."""
    return _prev(p.qvol if p.quote_volume is None else p.quote_volume, np.nan)


def _f_taker_imb(p):
    v, buy = _prev(p.quote_volume, np.nan), _prev(p.taker_quote, np.nan)     # the bar's own figure only
    ok = np.isfinite(v) & np.isfinite(buy) & (v > 0) & (buy >= 0)
    return np.where(ok, 2 * np.where(ok, buy, 0.0) / np.where(ok, v, 1.0) - 1, np.nan)


def _f_trade_size(p):
    v, n = _bar_quote(p), _prev(p.count, np.nan)
    ok = np.isfinite(v) & np.isfinite(n) & (v > 0) & (n > 0)
    return np.where(ok, np.log(np.where(ok, v, 1.0) / np.where(ok, n, 1.0)), np.nan)


def _f_trades(p):
    n = _prev(p.count, np.nan)
    ok = np.isfinite(n) & (n >= 0)
    return np.where(ok, np.log1p(np.where(ok, n, 0.0)), np.nan)


Field = namedtuple("Field", "fn lookback needs doc")
FIELDS = {
    "ret_1h": Field(lambda p: _lag_ret(p.close, 1), 2, "close", "last closed hour's return"),
    "ret_24h": Field(lambda p: _lag_ret(p.close, 24), 25, "close", "return over the last 24 closed hours"),
    "log_qvol": Field(_f_log_qvol, 1, "qvol", "log(1 + quote volume) of the last closed hour: liquidity/attention"),
    "funding_rate_last": Field(_f_funding_last, 1, "funding",
                               "latest settled funding rate before the decision: long crowding pays it"),
    "rvol_24h": Field(_f_rvol, 25, "close", "std of hourly log returns over the last 24 closed hours: risk"),
    "hl_range": Field(_f_hl, 1, "high_low", "log(high / low) of the last closed hour: intrabar range volatility"),
    "taker_imb": Field(_f_taker_imb, 1, "taker_quote",
                       "2 * taker-buy quote volume / quote volume - 1 of the last closed hour: signed order flow "
                       "in [-1, 1]; NaN without quote volume"),
    "trade_size": Field(_f_trade_size, 1, "count",
                        "log(quote volume / number of trades) of the last closed hour: average trade size; NaN "
                        "without a trade"),
    "trades": Field(_f_trades, 1, "count", "log(1 + number of trades) of the last closed hour: activity"),
}
EXTRAS = ("high", "low", "quote_volume", "count", "taker_quote")       # Panel inputs beyond the load tuple
INPUTS = {"high_low": ("high", "low"), "taker_quote": ("taker_quote", "quote_volume"), "count": ("count",)}   # Field.needs
BASE_FIELDS = ("ret_1h", "ret_24h", "log_qvol", "funding_rate_last", "rvol_24h")       # no extras needed
EXTRA_FIELDS = tuple(f for f in FIELDS if f not in BASE_FIELDS)


# ---------------------------------------------------------------- expressions

def _text(node):
    if isinstance(node, str):
        return node
    op, args, d = node
    return op + "(" + ",".join([_text(a) for a in args] + ([str(d)] if d is not None else [])) + ")"


def parse(text):
    toks = re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\d+|[(),]|\S", text)
    pos = [0]

    def take(want=None):
        if pos[0] >= len(toks):
            raise ValueError("alpha_parse_end:" + text)
        t = toks[pos[0]]
        if want is not None and t != want:
            raise ValueError("alpha_parse_expected_" + want + ":" + text)
        pos[0] += 1
        return t

    def expr():
        name = take()
        if name in FIELDS:
            return name
        if name not in OPS:
            raise ValueError("alpha_unknown_name:" + name)
        op = OPS[name]
        take("(")
        args = [expr()]
        for _ in range(op.arity - 1):
            take(",")
            args.append(expr())
        d = None
        if op.windowed:
            take(",")
            d = take()
            if not d.isdigit() or int(d) < 2:
                raise ValueError("alpha_bad_window:" + text)
            d = int(d)
        take(")")
        return (name, tuple(args), d)

    node = expr()
    if pos[0] != len(toks):
        raise ValueError("alpha_parse_trailing:" + text)
    return node


def _is(node, op):
    return not isinstance(node, str) and node[0] == op


def _canon(node):
    if isinstance(node, str):
        return node
    op, args, d = node
    args = tuple(_canon(a) for a in args)
    if op == "neg":
        return args[0][1][0] if _is(args[0], "neg") else ("neg", args, None)
    if op in ("ts_mean", "delta") and _is(args[0], "neg"):          # linear: neg commutes outward
        return ("neg", ((op, (args[0][1][0],), d),), None)
    if op == "ts_std" and _is(args[0], "neg"):
        return ("ts_std", (args[0][1][0],), d)
    if op == "sign":
        if _is(args[0], "sign"):
            return args[0]
        if _is(args[0], "neg"):                                     # odd: neg commutes outward; the sign left
            return ("neg", (_canon(("sign", (args[0][1][0],), None)),), None)   # behind may sit on a sign again
    if op == "cs_rank" and _is(args[0], "cs_rank"):
        return args[0]
    if op == "ts_corr":
        flip = False
        un = []
        for a in args:
            if _is(a, "neg"):
                flip, a = not flip, a[1][0]
            un.append(a)
        args = tuple(un)
    if OPS[op].arity == 2:
        if _text(args[0]) == _text(args[1]):
            raise ValueError("alpha_trivial_same_arguments:" + _text(node))
        if OPS[op].commutative:
            args = tuple(sorted(args, key=_text))
    out = (op, args, d)
    return ("neg", (out,), None) if op == "ts_corr" and flip else out


def canonical(expr):
    """Canonical trading form (node). Raises ValueError for a trivial or degenerate expression."""
    node = _canon(parse(expr) if isinstance(expr, str) else expr)
    flip = False
    while not isinstance(node, str) and node[0] in ("neg", "cs_rank"):
        flip ^= node[0] == "neg"
        node = node[1][0]
    if _is(node, "sign"):
        raise ValueError("alpha_root_sign_all_ties")
    return ("neg", (node,), None) if flip else node


def depth(node):
    if isinstance(node, str):
        return 0
    inner = max(depth(a) for a in node[1])
    return inner if node[0] == "neg" else inner + 1


def lookback(node):
    """Bars before r that the value at r can read (warmup planning only)."""
    if isinstance(node, str):
        return FIELDS[node].lookback
    op, args, d = node
    inner = max(lookback(a) for a in args)
    return inner + d if op == "delta" else inner + d - 1 if OPS[op].windowed else inner


def fields_of(node):
    return {node} if isinstance(node, str) else set().union(*(fields_of(a) for a in node[1]))


D_ALL = WINDOWS
TEMPLATES = (
    # family, template, slots, economic meaning (literature sign)
    ("momentum", "ts_mean({f},{d})", dict(f=("ret_1h", "ret_24h"), d=(24, 72, 168)),
     "past relative winners keep winning (Jegadeesh-Titman; crypto: Liu-Tsyvinski-Wu)"),
    ("momentum", "ts_mean(cs_rank({f}),{d})", dict(f=("ret_1h", "ret_24h"), d=(24, 72, 168)),
     "outlier-robust momentum: trailing mean cross-sectional rank"),
    ("momentum", "ts_mean(sign({f}),{d})", dict(f=("ret_1h", "ret_24h"), d=(24, 72, 168)),
     "information discreteness: steady drift beats a few jumps (frog in the pan)"),
    ("momentum", "ts_rank({f},{d})", dict(f=("ret_24h",), d=(72, 168)),
     "time-series momentum: return high against its own history"),
    ("momentum", "rank_div(ts_mean(ret_1h,{d}),rvol_24h)", dict(d=(24, 72, 168)),
     "volatility-scaled momentum"),
    ("momentum", "rank_div(ts_mean(ret_1h,{d}),ts_std(ret_1h,{d}))", dict(d=(72, 168)),
     "trailing Sharpe ratio momentum"),
    ("momentum", "delta(ret_24h,{d})", dict(d=(24, 72)), "trend acceleration"),
    ("reversal", "neg({f})", dict(f=("ret_1h", "ret_24h")),
     "short-term reversal: liquidity providers are paid to absorb flow (Lehmann; Jegadeesh)"),
    ("reversal", "neg(ts_mean({f},{d}))", dict(f=("ret_1h",), d=(6, 24)), "few-hour overreaction reverts"),
    ("reversal", "neg(ts_mean(cs_rank(ret_1h),{d}))", dict(d=(6, 24)), "rank reversal, outlier-robust"),
    ("reversal", "neg(ts_rank({f},{d}))", dict(f=("ret_1h", "ret_24h"), d=(24, 72)),
     "a return extreme against its own history reverts"),
    ("reversal", "neg(delta(ret_24h,{d}))", dict(d=(6,)), "the latest acceleration reverts"),
    ("reversal", "neg(rank_div({f},rvol_24h))", dict(f=("ret_1h", "ret_24h")), "volatility-scaled reversal"),
    ("volume_price", "neg(ts_corr({f},log_qvol,{d}))", dict(f=("ret_1h", "ret_24h"), d=D_ALL[1:]),
     "price-volume co-movement reverts (WorldQuant 101 #6 style)"),
    ("volume_price", "neg(ts_corr(cs_rank(ret_1h),cs_rank(log_qvol),{d}))", dict(d=D_ALL[1:]),
     "rank price-volume correlation (101 #3 style)"),
    ("volume_price", "neg(ts_corr(ret_1h,delta(log_qvol,{e}),{d}))", dict(e=(24,), d=D_ALL[1:]),
     "return against volume change (101 #1/#2 style)"),
    ("volume_price", "rank_mul(ret_24h,delta(log_qvol,{d}))", dict(d=(24, 72)),
     "a move confirmed by rising volume continues"),
    ("volume_price", "neg(rank_div(ret_24h,ts_rank(log_qvol,{d})))", dict(d=(72, 168)),
     "a move on abnormally low volume reverts"),
    ("volume_price", "rank_mul(ts_mean(ret_1h,{d}),ts_rank(log_qvol,{d}))", dict(d=(24, 72)),
     "high-volume return premium (Gervais-Kaniel-Mingelgrin)"),
    ("volatility", "neg(rvol_24h)", {}, "low-volatility anomaly (Ang-Hodrick-Xing-Zhang)"),
    ("volatility", "neg(ts_std(ret_1h,{d}))", dict(d=(24, 72, 168)), "low realized volatility"),
    ("volatility", "neg(ts_std(ret_24h,{d}))", dict(d=(72, 168)), "low daily-return volatility"),
    ("volatility", "neg(ts_mean(rvol_24h,{d}))", dict(d=(72, 168)), "persistently low volatility"),
    ("volatility", "neg(ts_mean(cs_rank(rvol_24h),{d}))", dict(d=(72, 168)), "low volatility rank"),
    ("volatility", "neg(ts_rank(rvol_24h,{d}))", dict(d=(72, 168)), "volatility low against its own history"),
    ("volatility", "neg(delta(rvol_24h,{d}))", dict(d=(24, 72)), "falling volatility"),
    ("volatility", "neg(ts_std(rvol_24h,{d}))", dict(d=(72, 168)), "low volatility of volatility"),
    ("volatility", "neg(rank_mul(rvol_24h,ts_rank(ret_1h,{d})))", dict(d=(24, 72)),
     "lottery demand: volatile coins after an extreme up hour are overpriced (MAX effect)"),
    ("volatility", "neg(ts_mean(hl_range,{d}))", dict(d=(24, 72, 168)), "low intrabar range volatility"),
    ("funding", "neg(funding_rate_last)", {}, "carry: long the coins whose longs are paid"),
    ("funding", "neg(ts_mean(funding_rate_last,{d}))", dict(d=(24, 72, 168)), "persistent crowding pays out"),
    ("funding", "neg(ts_mean(cs_rank(funding_rate_last),{d}))", dict(d=(24, 72, 168)), "funding rank carry"),
    ("funding", "neg(delta(funding_rate_last,{d}))", dict(d=(24, 72)), "crowding building up reverts"),
    ("funding", "neg(ts_rank(funding_rate_last,{d}))", dict(d=(72, 168)), "funding high against its own history"),
    ("funding", "neg(ts_std(funding_rate_last,{d}))", dict(d=(72, 168)), "unstable funding: fragile positioning"),
    ("funding", "neg(rank_mul(funding_rate_last,{f}))",
     dict(f=("ret_24h", "ts_mean(ret_1h,72)", "ts_mean(ret_1h,168)")), "crowded momentum unwinds"),
    ("funding", "neg(ts_corr(funding_rate_last,ret_24h,{d}))", dict(d=(72, 168)), "funding chasing price"),
    ("liquidity", "neg(log_qvol)", {}, "illiquidity premium (Amihud; size)"),
    ("liquidity", "neg(ts_mean(log_qvol,{d}))", dict(d=(24, 72, 168)), "persistently thin trading is paid"),
    ("liquidity", "neg(ts_mean(cs_rank(log_qvol),{d}))", dict(d=(72, 168)), "low turnover rank"),
    ("liquidity", "delta(log_qvol,{d})", dict(d=(24, 72)), "attention: a volume surge precedes inflows"),
    ("liquidity", "ts_rank(log_qvol,{d})", dict(d=(72, 168)), "abnormal volume against its own history"),
    ("liquidity", "neg(ts_std(log_qvol,{d}))", dict(d=(24, 72, 168)), "volume volatility is priced (Chordia et al.)"),
    ("liquidity", "rank_div(rvol_24h,ts_mean(log_qvol,{d}))", dict(d=(24, 72, 168)),
     "Amihud-style price impact: volatility per unit of volume"),
    ("liquidity", "rank_div(ts_std(ret_1h,{d}),ts_mean(log_qvol,{d}))", dict(d=(72, 168)),
     "Amihud-style price impact, matched windows"),
    # EXTRA_FAMILIES: appended, so the six lists above and their expressions, order and ids do not move
    ("order_flow", "ts_mean(taker_imb,{d})", dict(d=(6, 24, 72)),
     "persistent net taker buying continues: order flow is autocorrelated (Chordia-Subrahmanyam)"),
    ("order_flow", "ts_mean(cs_rank(taker_imb),{d})", dict(d=(24, 72)), "flow persistence, outlier-robust rank"),
    ("order_flow", "neg(taker_imb)", {},
     "the last hour's taker pressure is transitory price impact and reverts (Chordia-Roll-Subrahmanyam)"),
    ("order_flow", "neg(ts_rank(taker_imb,{d}))", dict(d=(24, 72)),
     "one-sided flow at an extreme of its own history is exhausted and reverts"),
    ("order_flow", "neg(rank_mul(ret_1h,taker_imb))", {},
     "a one-hour move pushed by taker flow is price pressure and reverts (Hendershott-Menkveld)"),
    ("order_flow", "rank_mul(ret_24h,ts_mean(taker_imb,{d}))", dict(d=(24, 72)),
     "a move confirmed by sustained taker buying is informed and continues"),
    ("order_flow", "ts_corr(ret_1h,taker_imb,{d})", dict(d=D_ALL[1:]),
     "returns explained by taker flow: flow toxicity is a priced risk (Easley-Hvidkjaer-O'Hara)"),
    ("activity", "ts_mean(trade_size,{d})", dict(d=(24, 72, 168)),
     "small average trades mark retail-dominated coins, which are overpriced (Barber-Odean; Kumar)"),
    ("activity", "delta(trade_size,{d})", dict(d=(24, 72)),
     "rising trade size: larger participants arriving (stealth trading, Barclay-Warner)"),
    ("activity", "rank_mul(ret_24h,delta(trade_size,{d}))", dict(d=(24, 72)),
     "a move on growing trade size is institutional and continues; on shrinking size it is retail"),
    ("activity", "delta(trades,{d})", dict(d=(24, 72)),
     "attention: a surge in the number of trades precedes inflows (Barber-Odean)"),
    ("activity", "ts_rank(trades,{d})", dict(d=(72, 168)),
     "abnormal trade count against its own history: trades, not size, carry the volume premium "
     "(Jones-Kaul-Lipson)"),
    ("activity", "neg(ts_mean(trades,{d}))", dict(d=(72, 168)),
     "neglected coins are paid for low investor recognition (Merton)"),
    ("activity", "neg(rank_mul(ret_24h,ts_rank(trades,{d})))", dict(d=(72, 168)),
     "a rally on abnormal trade count is attention-driven and reverts (Da-Engelberg-Gao)"),
)

Alpha = namedtuple("Alpha", "expr family template")


def enumerate_expressions(max_count=None, seed=0, fields=None, both_signs=False):
    """Deterministic list of distinct canonical expressions (Alpha(expr, family, template)).

    Each family's expressions are shuffled by `seed` and the families are interleaved round-robin, so a
    truncated list keeps every family and the list for a smaller max_count is a prefix of a larger one.
    `fields` restricts to the fields available (default BASE_FIELDS: those panel_from_pit.load provides
    without extras; the EXTRA_FAMILIES, appended after FAMILIES, then stay empty and change nothing).
    """
    have = set(fields) if fields is not None else set(BASE_FIELDS)
    seen, fam = set(), OrderedDict((f, []) for f in FAMILIES)
    for family, tpl, slots, _doc in TEMPLATES:
        names = sorted(slots)
        for values in product(*(slots[n] for n in names)):
            node = canonical(tpl.format(**dict(zip(names, values))))
            if depth(node) > 2 or not fields_of(node) <= have:
                continue
            for n in ([node, canonical(("neg", (node,), None))] if both_signs else [node]):
                text = _text(n)
                if text not in seen:
                    seen.add(text)
                    fam.setdefault(family, []).append(Alpha(text, family, tpl))
    rng = np.random.default_rng(seed)
    lists = [[xs[i] for i in rng.permutation(len(xs))] for xs in fam.values()]
    out = [a for group in zip(*[xs + [None] * (max(map(len, lists)) - len(xs)) for xs in lists])
           for a in group if a is not None]
    return out if max_count is None else out[:max_count]


# ---------------------------------------------------------------- evaluation

def _extras(extras, high=None, low=None):
    """The extra inputs actually given, by EXTRAS name (None entries dropped)."""
    given = dict(extras or {}, **{k: v for k, v in (("high", high), ("low", low)) if v is not None})
    given = {k: v for k, v in given.items() if v is not None}
    if set(given) - set(EXTRAS):
        raise ValueError("alpha_extras_unknown:" + ",".join(sorted(set(given) - set(EXTRAS))))
    return given


class Panel:
    """Panel arrays plus an LRU cache of evaluated sub-expressions (read-only arrays).

    `extras`: any of EXTRAS as (T, N) arrays aligned like close (the dict panel_from_pit.load(extras=True)
    returns); high/low given by keyword win. A field whose input is absent is unavailable. Arrays that break
    panel_from_pit.extras_problem (e.g. taker-buy above quote volume) are refused, not clipped.
    """

    def __init__(self, ms, opn, close, qvol, funding, cost_known=None, high=None, low=None,
                 cache_bytes=1 << 30, extras=None):
        self.ms, self.opn, self.close, self.qvol, self.funding = ms, opn, close, qvol, funding
        self.cost_known = cost_known
        given = _extras(extras, high, low)
        for name in EXTRAS:
            value = given.get(name)
            if value is not None:
                value = np.asarray(value, float)
                if value.shape != np.shape(close):
                    raise ValueError("alpha_extras_shape:" + name)
            setattr(self, name, value)
        if given:                              # the loaders' contract, also for arrays handed in directly
            from panel_from_pit import extras_problem
            problem = extras_problem(**{name: getattr(self, name) for name in EXTRAS})
            if problem:
                raise ValueError("alpha_extras_contract:" + problem)
        self.cache, self.cache_bytes, self._bytes = OrderedDict(), cache_bytes, 0

    def available(self):
        return {n for n, f in FIELDS.items() if all(getattr(self, k) is not None for k in INPUTS.get(f.needs, ()))}

    def eval(self, expr):
        return self._eval(parse(expr) if isinstance(expr, str) else expr)

    def _eval(self, node):
        key = _text(node)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if isinstance(node, str):
            if node not in self.available():
                raise ValueError("alpha_field_unavailable:" + node)
            val = FIELDS[node].fn(self)
        else:
            op, args, d = node
            vals = [self._eval(a) for a in args]
            with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
                val = OPS[op].fn(*vals, d) if OPS[op].windowed else OPS[op].fn(*vals)
        val = np.where(np.isfinite(val), val, np.nan)
        val.flags.writeable = False
        self.cache[key] = val
        self._bytes += val.nbytes
        while self._bytes > self.cache_bytes and len(self.cache) > 1:
            self._bytes -= self.cache.popitem(last=False)[1].nbytes
        return val


def _book_layout(S, valid, q, min_n):
    n = valid.sum(-1)
    k = np.maximum(1, np.floor(n * q).astype(np.int64))
    hi = np.where(valid, S, -np.inf).max(-1)
    lo = np.where(valid, S, np.inf).min(-1)
    booked = (n >= max(min_n, 2)) & (2 * k <= n) & (hi != lo)
    return n, k, booked


def _books(S, valid, q, min_n):
    """vec_panel_screen.book over (..., P, N) scores at once: long/short masks, booked (..., P), k (P,)."""
    _, k, booked = _book_layout(S, valid, q, min_n)
    N = S.shape[-1]
    idx = np.broadcast_to(np.arange(N), S.shape)
    order = np.argsort(np.where(valid, -S, np.inf), -1, kind="stable")   # stable = lowest column on ties
    rank = np.empty(S.shape, np.int64)
    np.put_along_axis(rank, order, idx, -1)
    longs = valid & (rank < k[:, None])
    order = np.argsort(np.where(valid & ~longs, S, np.inf), -1, kind="stable")
    np.put_along_axis(rank, order, idx, -1)
    shorts = valid & ~longs & (rank < k[:, None])
    m = booked[..., None]
    return longs & m, shorts & m, booked, k


def _null_book_cutoffs(S, valid, q, min_n):
    """One set of score cutoffs for every relabelling of the same eligible scores."""
    n, k, booked = _book_layout(S, valid, q, min_n)
    ordered = np.sort(np.where(valid, S, np.inf), axis=-1)
    lower = np.take_along_axis(ordered, np.minimum(k - 1, S.shape[-1] - 1)[:, None], -1)
    upper = np.take_along_axis(ordered, np.maximum(n - k, 0)[:, None], -1)
    long_ties = k[:, None] - (valid & (S > upper)).sum(-1, keepdims=True)
    short_ties = k[:, None] - (valid & (S < lower)).sum(-1, keepdims=True)
    return lower, upper, long_ties, short_ties, booked, k


def _null_books(S, valid, cutoffs):
    """Apply the same stable column tie-break as _books, allocating longs first."""
    lower, upper, long_ties, short_ties, booked, k = cutoffs
    at_upper = valid & (S == upper)
    longs = (valid & (S > upper)) | (at_upper & (np.cumsum(at_upper, axis=-1) <= long_ties))
    remaining = valid & ~longs
    at_lower = remaining & (S == lower)
    shorts = (remaining & (S < lower)) | (at_lower & (np.cumsum(at_lower, axis=-1) <= short_ties))
    mask = np.broadcast_to(booked, S.shape[:-1])
    return longs & mask[..., None], shorts & mask[..., None], mask, k


def _relabel(S, valid, kr, *, ordered=False):
    """Apply key ranks, or a shared draw's precomputed key order, to eligible scores."""
    order = kr if ordered else np.argsort(kr, -1, kind="stable")
    ordered_scores = np.take_along_axis(S[None], order, axis=-1)
    if ordered_scores.dtype == np.float64 and valid.all():
        return ordered_scores
    ordered_valid = np.take_along_axis(valid[None], order, axis=-1)
    out = np.full(order.shape, np.nan)
    # Each draw retains the same eligible count in each row, including empty rows.
    out[:, valid] = ordered_scores[ordered_valid].reshape(order.shape[0], int(valid.sum()))
    return out


def _account(g, nunk, nlegs, booked_idx, P, capital, nliq=None, g_high=None):
    """The run() equity loop over booked periods; ruin is checked at every later rebalance row.

    nliq (D, P): liquidated legs per period, g_high their upper-bound book return (vec_panel_screen, "Liquidation"):
    adds liquidated (legs on periods the path reached) and net_high; a path that liquidated and ends ruined is
    incomplete, its liquidated legs counted as unknown, exactly as run() does."""
    D = g.shape[0]
    nq = np.zeros_like(nunk) if nliq is None else nliq
    gh = g if g_high is None else g_high
    if D == 1:
        eq, known, legs, periods, unk, ruined, inc = float(capital), 0.0, 0, 0, 0, False, False
        growth, liq, spread = 1.0, 0, False
        gl, nu, nl, ql, hl = g[0].tolist(), nunk[0].tolist(), nlegs[0].tolist(), nq[0].tolist(), gh[0].tolist()
        for p in booked_idx.tolist():
            if eq <= 0:
                ruined = True
                break
            net = eq * gl[p]
            known += net
            periods += 1
            legs += nl[p]
            unk += nu[p]
            liq += ql[p]
            if nu[p]:
                inc = True
                break
            growth *= 1 + hl[p]
            spread = spread or hl[p] != gl[p]
            eq += net
        else:
            if booked_idx.size and booked_idx[-1] < P - 1 and eq <= 0:
                ruined = True
        if liq and not inc and (ruined or eq <= 0):
            inc, unk = True, liq
        a = lambda v, t=float: np.array([v], dtype=t)
        high = max(eq - capital, capital * growth - capital) if spread else eq - capital
        return dict(net=a(np.nan if inc else eq - capital), known=a(known), legs=a(legs, np.int64),
                    periods=a(periods, np.int64), unknown=a(unk, np.int64), ruined=a(ruined, bool),
                    incomplete=a(inc, bool), liquidated=a(liq, np.int64), net_high=a(np.nan if inc else high))
    eq, known, growth, spread = np.full(D, float(capital)), np.zeros(D), np.ones(D), np.zeros(D, bool)
    legs, periods, unk, liq = (np.zeros(D, np.int64) for _ in range(4))
    ruined, inc, live = np.zeros(D, bool), np.zeros(D, bool), np.ones(D, bool)
    for p in booked_idx.tolist():
        z = live & (eq <= 0)
        ruined |= z
        live &= ~z
        if not live.any():
            break
        net = eq * g[:, p]
        known = np.where(live, known + net, known)
        periods += live
        legs += np.where(live, nlegs[:, p], 0)
        liq += np.where(live, nq[:, p], 0)
        u = np.where(live, nunk[:, p], 0)
        unk += u
        stop = u > 0
        inc |= stop
        live &= ~stop
        growth = np.where(live, growth * (1 + gh[:, p]), growth)
        spread |= live & (gh[:, p] != g[:, p])
        eq = np.where(live, eq + net, eq)
    else:
        if booked_idx.size and booked_idx[-1] < P - 1:
            ruined |= live & (eq <= 0)
    through = (liq > 0) & ~inc & (ruined | (eq <= 0))
    unk = np.where(through, liq, unk)
    inc = inc | through
    high = np.where(spread, np.maximum(eq - capital, capital * growth - capital), eq - capital)
    return dict(net=np.where(inc, np.nan, eq - capital), known=known, legs=legs, periods=periods,
                unknown=unk, ruined=ruined, incomplete=inc, liquidated=liq, net_high=np.where(inc, np.nan, high))


class Book:
    """Faithful vectorized equivalent of vec_panel_screen.run for one rebalance period R, in either fee model."""

    def __init__(self, ms, opn, ok, funding, ckbad, *, R, q, start, end, min_n, capital, fee_bps,
                 fees=V.FULL_ROTATION, verified_settlement_marks=False):
        self.R, self.q, self.min_n, self.capital, self.fees = R, q, min_n, capital, V.fee_model(fees)
        self.rows = np.arange(start, end - R + 1, R)
        self.risk = V.ExecutionRisk(ms, opn, funding, self.rows, R, fee_bps,
                                    verified_settlement_marks=verified_settlement_marks)
        x = self.rows + R
        self.ok = ok[self.rows]
        p0, p1 = opn[self.rows], opn[x]
        f = self.risk.funding_per_unit
        known = np.ones_like(p1, dtype=bool)
        if ckbad is not None:
            known &= (ckbad[x + 1] - ckbad[self.rows]) == 0
        fee = fee_bps / 1e4
        self.known_long = known & ~self.risk.long_bad
        self.known_short = known & ~self.risk.short_bad
        # full rotation prices a doubled short as liquidated, within bounds; turnover leaves it UNKNOWN
        self.liq = known & self.risk.short_liq if self.fees == V.FULL_ROTATION else np.zeros_like(known)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.uL = np.where(self.known_long, ((p1 - p0) - fee * (p0 + p1) - f) / p0, 0.0)
            self.uS = np.where(self.known_short, (-(p1 - p0) - fee * (p0 + p1) + f) / p0, 0.0)
            low, high = self.risk.liq_funding[..., 0], self.risk.liq_funding[..., 1]
            self.uQ = np.where(self.liq, (-p0 - fee * p0 + low) / p0, 0.0)       # lower bound, per unit notional
            self.uQ_spread = np.where(self.liq, (high - low) / p0, 0.0)
            if self.fees == V.TURNOVER:                       # per unit of entry notional, fees apart
                self.fee, self.rel, self.fell = fee, p1 / p0, p1 <= p0
                self.gL = np.where(self.known_long, ((p1 - p0) - f) / p0, 0.0)
                self.gS = np.where(self.known_short, (-(p1 - p0) + f) / p0, 0.0)

    def _turnover(self, valid, longs, shorts, booked, k):
        """vec_panel_screen._run_turnover over D draws: books first, then one equity loop over periods."""
        D, P, _ = longs.shape
        risk = self.risk
        stay_long, stay_short = np.zeros_like(longs), np.zeros_like(shorts)      # carried in from period p-1
        stay_long[:, 1:] = longs[:, 1:] & longs[:, :-1]
        # A short is carried only at a new low of its spell. Every carried step is at a new low, so the spell
        # low is the open of the period before: the boundary open must not be above it, or the leg re-margins.
        stay_short[:, 1:] = shorts[:, 1:] & shorts[:, :-1] & self.fell[:-1]
        known_long, known_short = longs & self.known_long, shorts & self.known_short
        booked_idx = np.flatnonzero(booked).tolist()
        funding_checks = booked & (valid & risk.high_funding).any(-1)
        for i in np.flatnonzero(funding_checks):
            failed = risk.cash_exceeded(i, longs[:, i], shorts[:, i])
            known_long[failed, i] = known_short[failed, i] = False
        known = known_long | known_short
        retained = stay_long | stay_short                      # boundary identity, independent of future coverage
        carried = retained & known
        leaving = known.copy()                                # the exit at x trades unless p+1 keeps the side
        leaving[:, :-1] &= ~(stay_long[:, 1:] | stay_short[:, 1:])
        with np.errstate(invalid="ignore"):
            flat = (np.where(known_long, self.gL, 0.0).sum(-1) + np.where(known_short, self.gS, 0.0).sum(-1)
                    - self.fee * ((known & ~carried).sum(-1) + np.where(leaving, self.rel, 0.0).sum(-1)))
        nunk, nlegs = ((longs | shorts) & ~known).sum(-1), known.sum(-1)
        share = risk.allocation / (2 * k)                     # entry notional per leg, per unit of equity
        eq, total, before = np.full(D, float(self.capital)), np.zeros(D), np.zeros(D)
        legs, periods, unk = (np.zeros(D, np.int64) for _ in range(3))
        ruined, inc, live = np.zeros(D, bool), np.zeros(D, bool), np.ones(D, bool)
        for p in booked_idx:
            if not live.any():
                break
            w = np.maximum(eq, 0.0) * share[p]
            marked = None
            if retained[:, p].any():
                marked = before[:, None] * np.where(retained[:, p], self.rel[p - 1], 0.0)
                w = V.turnover_notional(eq, marked, 2 * k[p], risk.allocation, self.fee)
            traded = live & (w > 0)
            net = w * flat[:, p]
            if marked is not None:
                moved = np.abs(w[:, None] - marked)
                net -= self.fee * np.where(carried[:, p], moved, 0.0).sum(-1)
                # A flat boundary closes the prior positions even if forward data
                # are missing. It earns no return and opens no leg for this period.
                net = np.where(w == 0, -self.fee * marked.sum(-1), net)
            total = np.where(live, total + net, total)
            periods += traded
            legs += np.where(traded, nlegs[:, p], 0)
            u = np.where(traded, nunk[:, p], 0)
            unk += u
            stop = u > 0
            inc |= stop
            live &= ~stop
            eq = np.where(live, eq + net, eq)
            exhausted = live & ~traded & (eq <= 0)
            ruined |= exhausted
            live &= ~exhausted
            before = w
        ruined |= live & (eq <= 0)                            # includes the last charged exit
        res = dict(net=np.where(inc, np.nan, eq - self.capital), known=total, legs=legs, periods=periods,
                   unknown=unk, ruined=ruined, incomplete=inc, liquidated=np.zeros(D, np.int64))
        res["net_high"] = res["net"]                          # turnover prices no liquidation
        uncertain = valid & (~self.known_long | ~self.known_short)          # as full rotation: no new unknown
        res["can_stop"] = not funding_checks.any() and not (booked & uncertain.any(-1)).any()
        return res

    def null_cutoffs(self, S):
        return _null_book_cutoffs(S, self.ok & np.isfinite(S), self.q, self.min_n)

    def run(self, S, kr=None, *, null_cutoffs=None, ordered=False):
        """Score rows at self.rows; optional draw keys are ranks, or column orders when ordered."""
        valid = self.ok & np.isfinite(S)
        Z = S[None] if kr is None else _relabel(S, valid, kr, ordered=ordered)
        if null_cutoffs is None:
            longs, shorts, booked, k = _books(Z, valid, self.q, self.min_n)
        else:
            longs, shorts, booked, k = _null_books(Z, valid, null_cutoffs)
        if self.fees == V.TURNOVER:
            return self._turnover(valid, longs, shorts, booked[0], k)
        liq = shorts & self.liq
        total = (np.where(longs, self.uL, 0.0).sum(-1) + np.where(shorts, self.uS, 0.0).sum(-1)
                 + np.where(liq, self.uQ, 0.0).sum(-1))
        share = self.risk.allocation / (2 * k)
        g = total * share
        g_high = g + np.where(liq, self.uQ_spread, 0.0).sum(-1) * share
        legs = longs | shorts
        known = (longs & self.known_long) | (shorts & self.known_short) | liq
        funding_checks = booked[0] & (valid & self.risk.high_funding).any(-1)
        for i in np.flatnonzero(funding_checks):
            failed = self.risk.cash_exceeded(i, longs[:, i], shorts[:, i])
            known[failed, i] = False
            liq[failed, i] = False
            g[failed, i] = 0.0
            g_high[failed, i] = 0.0
        res = _account(g, (legs & ~known).sum(-1), known.sum(-1), np.flatnonzero(booked[0]),
                       self.rows.size, self.capital, nliq=liq.sum(-1), g_high=g_high)
        # The scalar engine uses the same worst-side check for early stopping.
        uncertain = valid & (~self.known_long | ~self.known_short)
        res["can_stop"] = not funding_checks.any() and not (booked[0] & uncertain.any(-1)).any()
        return res


def _status(res, i=0):
    if res["incomplete"][i]:
        return "INCOMPLETE"
    return "NO_REBALANCE" if res["periods"][i] == 0 else "COMPLETE"


def valid_rho_max(value):
    """Keep the signed correlation cutoff in its domain before selecting or counting alphas."""
    try:
        rho = float(value)
    except (TypeError, ValueError):
        raise ValueError("alpha_rho_max_not_a_number") from None
    if not math.isfinite(rho) or not -1.0 <= rho <= 1.0:
        raise ValueError("alpha_rho_max_outside_minus1_1")
    return rho


class Diversity:
    """Accepted-set self-correlation filter on cross-sectional percentile ranks (pooled, signed)."""

    def __init__(self, rho_max=0.7):
        self.rho_max, self.names, self._K = valid_rho_max(rho_max), [], 0
        self._X = self._X2 = self._M = None

    @staticmethod
    def prepare(sig_rows, ok_rows):
        r = cs_rank(np.where(ok_rows, sig_rows, np.nan)).ravel()
        m = np.isfinite(r)
        x = np.where(m, r, 0.0).astype(np.float32)
        return x, m.astype(np.float32)

    def check(self, x, m):
        """(rho, name) of the most correlated accepted alpha, or (None, None) when there is none."""
        if not self._K:
            return None, None
        X, X2, M = self._X[:self._K], self._X2[:self._K], self._M[:self._K]
        f = lambda v: v.astype(np.float64)                  # float32 products, float64 algebra
        n, sx, sy = f(M @ m), f(X @ m), f(M @ x)
        sxx, syy, sxy = f(X2 @ m), f(M @ (x * x)), f(X @ x)
        with np.errstate(invalid="ignore", divide="ignore"):
            vx, vy = sxx - sx * sx / n, syy - sy * sy / n
            rho = (sxy - sx * sy / n) / np.sqrt(vx * vy)
        rho = np.where((n >= 3) & (vx > 1e-9 * n) & (vy > 1e-9 * n), rho, np.nan)
        if not np.isfinite(rho).any():
            return None, None
        j = int(np.nanargmax(rho))
        return float(rho[j]), self.names[j]

    def add(self, x, m, name):
        if self._X is None or self._K == self._X.shape[0]:
            cap = max(16, 2 * self._K)
            grow = lambda a: np.vstack([a[:self._K], np.zeros((cap - self._K, x.size), np.float32)]) \
                if a is not None else np.zeros((cap, x.size), np.float32)
            self._X, self._X2, self._M = grow(self._X), grow(self._X2), grow(self._M)
        self._X[self._K], self._X2[self._K], self._M[self._K] = x, x * x, m
        self.names.append(name)
        self._K += 1


class _Keys:
    """vec_panel_screen null keys (rng.random(opn.shape) per draw, one seed), kept as per-row column orders."""

    def __init__(self, shape, rows, seed):
        self.shape, self.rows, self.rng, self.orders = shape, rows, np.random.default_rng(seed), []
        self.dtype = np.int16 if shape[1] < np.iinfo(np.int16).max else np.int32

    def get(self, b0, b1):
        while len(self.orders) < b1:
            k = self.rng.random(self.shape)[self.rows]
            self.orders.append(np.argsort(k, 1).astype(self.dtype))
        return np.stack(self.orders[b0:b1])


def _family_verdict(coords, rows, keys, *, draws, alpha, early_not, keep_null):
    """vec_panel_screen.family_verdict_early_not (or the full null) over this family's coordinates.

    With liquidation bounds (rows net_usdt_high) each draw's maximum is a (low, high) pair and the verdict is
    vec_panel_screen.bounded_verdict; `null` then lists the pairs of bounded draws (floats otherwise)."""
    full = dict(early=False, p_low=None, p_high=None)
    best = V._bounds(rows)
    if any(r["net_usdt"] is None for r in rows) or best is None or draws < 1:
        return dict(full, verdict="UNKNOWN", p=None, draws_used=0, draws_computed=0)
    can_stop = early_not and all(c["can_stop"] for c in coords)          # False once a short can liquidate
    planned = [(c, c["book"].null_cutoffs(c["S"])) for c in coords]
    h, pairs, b0, step = 0, [], 0, 4
    while b0 < draws:
        b1 = min(draws, b0 + step)
        orders = keys.get(b0, b1)
        fam_max = np.full(b1 - b0, -np.inf)
        fam_high = np.full(b1 - b0, -np.inf)
        fam_unknown = np.zeros(b1 - b0, bool)
        for c, cutoffs in planned:
            res = c["book"].run(c["S"], orders[:, c["pos"]], null_cutoffs=cutoffs, ordered=True)
            done = ~res["incomplete"] & (res["periods"] > 0)
            fam_unknown |= res["incomplete"]
            fam_max = np.where(done, np.maximum(fam_max, np.where(done, res["net"], -np.inf)), fam_max)
            high = res.get("net_high", res["net"])
            fam_high = np.where(done, np.maximum(fam_high, np.where(done, high, -np.inf)), fam_high)
        fam_unknown |= ~np.isfinite(fam_max)
        for i in range(b1 - b0):
            n = b0 + i + 1
            if fam_unknown[i]:
                pairs.append(None)
                continue
            pairs.append((float(fam_max[i]), float(fam_high[i])))
            h += fam_max[i] >= best[1]
            if can_stop and None not in pairs and (1 + h) / (draws + 1) > alpha and n < draws:
                out = dict(verdict="NOT", p=None, p_low=(1 + h) / (draws + 1),
                           p_high=(1 + h + draws - n) / (draws + 1), draws_used=n, early=True, draws_computed=b1)
                return dict(out, null=_null(pairs)) if keep_null else out
        b0, step = b1, min(64, 2 * step)
    out = dict(V.bounded_verdict(draws, best, pairs, alpha), draws_computed=draws)
    return dict(out, null=_null(pairs)) if keep_null else out


def _null(pairs):
    return [None if m is None else m[0] if m[0] == m[1] else list(m) for m in pairs]


# ---------------------------------------------------------------- FDR and counting (research_batch)

def _bh_local(pvalues, alpha, dependence="by"):
    if dependence not in ("by", "bh"):
        raise ValueError("fdr_dependence_unknown:" + str(dependence))
    ranked = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    m, cut = len(pvalues), -1
    if not m:
        return set()
    level = alpha / (sum(1.0 / i for i in range(1, m + 1)) if dependence == "by" else 1.0)
    for k, (p, _) in enumerate(ranked, 1):
        if p <= level * k / m:
            cut = k
    return {i for _, i in ranked[:cut]} if cut > 0 else set()


def _fdr_power_local(m, draws, alpha, dependence="by"):
    """Fallback resolution diagnostic; min_draws_for_one remains the first-rank budget."""
    if not m:
        return dict(m=0, first_rank_level=None, min_p=None, any_can_survive=False,
                    first_rank_can_survive=False, min_draws_for_one=None)
    c = sum(1.0 / i for i in range(1, m + 1)) if dependence == "by" else 1.0
    family_level = alpha / c
    # Match bh's operation order, including floating-point rounding at each rank.
    level = family_level * 1 / m
    last_level = family_level * m / m
    min_p = 1.0 / (draws + 1)
    need = math.ceil(1.0 / level) - 1
    # Find the actual minimum; reciprocal rounding and large-integer plateaus can shift it.
    if 1.0 / (need + 1) > level:
        need = math.ceil(math.nextafter(1.0 / level, math.inf)) - 1
    lower = -1
    while need - lower > 1:
        mid = (lower + need) // 2
        if 1.0 / (mid + 1) <= level:
            need = mid
        else:
            lower = mid
    return dict(m=m, first_rank_level=level, min_p=min_p, any_can_survive=min_p <= last_level,
                first_rank_can_survive=min_p <= level,
                min_draws_for_one=need)


def _commit_new_local(record, ids):
    import fcntl
    with open(record, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            fh.seek(0)
            have, fresh = set(fh.read().split()), []
            for q in ids:
                if q not in have:
                    have.add(q)
                    fresh.append(q)
            if fresh:
                fh.write("".join(q + "\n" for q in fresh))
                fh.flush()
                os.fsync(fh.fileno())
            return fresh
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


bh = getattr(_RB, "bh", _bh_local)
fdr_power = getattr(_RB, "fdr_power", _fdr_power_local)
commit_new = getattr(_RB, "commit_new", _commit_new_local)


def _iso(ms):
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def alpha_id(expr, rebalance, quantile, window, pool, fee_bps, capital, min_n, fees=V.FULL_ROTATION):
    body = dict(kind="alpha_factory", expr=expr, rebalance=int(rebalance), quantile=float(quantile),
                window=list(window), pool=sorted(pool), fee_bps=float(fee_bps), capital=float(capital),
                min_n=int(min_n))
    if V.fee_model(fees) != V.FULL_ROTATION:                  # the default keeps every id minted before the option
        body["fee_model"] = fees
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _json_digest(value):
    body = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


def attempt_id(qid, attempt):
    """Identify a run of the same question under one actual input and evaluation contract."""
    return _attempt_from_digest(qid, _json_digest(attempt or {}))


def _attempt_from_digest(qid, digest):
    return _json_digest(dict(question=qid, attempt_sha256=digest))


def _array_evidence(values):
    if values is None:
        return None
    native = np.asarray(values)
    if native.dtype.kind not in "biuf":
        raise TypeError("alpha_attempt_numeric_array_required")
    # Normalize byte order and storage layout but retain dtype and shape.
    packed = np.ascontiguousarray(native, dtype=native.dtype.newbyteorder("<"))
    return dict(shape=list(native.shape), dtype=packed.dtype.str,
                sha256=hashlib.sha256(packed.reshape(-1).view(np.uint8)).hexdigest())


def _batch_attempt(attempt, data, funding, policy, compiled, symbols):
    libraries = {"factory": __file__, "vector_screen": V.__file__}
    if _RB is not None:
        libraries["research_batch"] = _RB.__file__
    return dict(attempt or {}, actual_evaluation=dict(
        schema="alpha_factory_evaluation_v1",
        arrays={key: _array_evidence(value) for key, value in data.items()},
        funding=[[_array_evidence(column) for column in row] for row in funding],
        ordered_symbols=symbols,
        ordered_expressions=[[_text(node), family] for node, family in compiled],
        policy=policy,
        sources={key: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                 for key, path in libraries.items()},
        numpy_version=np.__version__,
    ))


ELIGIBILITY_HOURS = 24


def warmup_split(alphas, warmup_hours):
    """Split expressions into those whose lookback plus the eligibility window fits in the warmup and those that
    must WAIT_WARMUP; a short-warmup expression is never scored on the back half of the window as complete."""
    ready, wait = [], []
    for a in alphas:
        expr = a.expr if isinstance(a, Alpha) else a[0]
        need = lookback(parse(expr)) + ELIGIBILITY_HOURS
        (ready if need <= warmup_hours else wait).append((a, need))
    return [a for a, _ in ready], [dict(expr=_text(canonical(a.expr if isinstance(a, Alpha) else a[0])),
                                        need_hours=int(n)) for a, n in wait]


# ---------------------------------------------------------------- the factory

def factory(ms, opn, close, qvol, funding, alphas, *, start, end, cost_known=None, high=None, low=None,
            rebalances=(24, 168), q=0.2, min_n=6, capital=600.0, fee_bps=15.0, draws=0, seed=1, rho_max=0.7,
            alpha=0.05, fdr="by", early_not=True, window=None, pool=None, keep_null=False, div_cells=1 << 16,
            attempt=None, fees=V.FULL_ROTATION, extras=None, verified_settlement_marks=False):
    rho_max = valid_rho_max(rho_max)
    fees = V.fee_model(fees)
    t0 = time.perf_counter()
    T, N = opn.shape
    rebalances = tuple(rebalances)
    compiled = []
    for member in alphas:
        expr, family = (member.expr, member.family) if isinstance(member, Alpha) else (member[0], member[1])
        compiled.append((canonical(expr), family))
    ordered_symbols = list(pool) if pool is not None else ["C%d" % j for j in range(N)]
    policy = dict(start=start, end=end, rebalances=list(rebalances), quantile=q, min_n=min_n,
                  capital=capital, fee_bps=fee_bps, execution_model=V.EXECUTION_MODEL,
                  verified_settlement_marks=verified_settlement_marks, draws=draws, seed=seed, rho_max=rho_max,
                  alpha=alpha, fdr=fdr, early_not=early_not, keep_null=keep_null, div_cells=div_cells)
    if fees != V.FULL_ROTATION:
        policy["fee_model"] = fees
    given = _extras(extras, high, low)
    attempt = _batch_attempt(
        attempt, dict(clock=ms, open=opn, close=close, quote_volume=qvol, cost_known=cost_known,
                      high=given.get("high"), low=given.get("low"),
                      **{"extra_" + k: given[k] for k in EXTRAS[2:] if k in given}),   # none: the evidence of before
        funding, policy, compiled, ordered_symbols,
    )
    evidence_sha256 = _json_digest(attempt)
    panel = Panel(ms, opn, close, qvol, funding, cost_known=cost_known, extras=given)
    have = panel.available()
    ok = V.eligible(opn, qvol)
    ckbad = None if cost_known is None else _csum((~np.asarray(cost_known, bool)).astype(np.int64))
    books = {R: Book(ms, opn, ok, funding, ckbad, R=R, q=q, start=start, end=end, min_n=min_n, capital=capital,
                     fee_bps=fee_bps, fees=fees,
                     verified_settlement_marks=verified_settlement_marks) for R in rebalances}
    U = np.unique(np.concatenate([b.rows for b in books.values()] + [np.zeros(0, np.int64)])).astype(np.int64)
    pos = {R: np.searchsorted(U, b.rows) for R, b in books.items()}
    keep = max(1, div_cells // max(1, N))
    D = U if U.size <= keep else U[np.unique(np.linspace(0, U.size - 1, keep).astype(np.int64))]
    dpos = np.searchsorted(U, D)
    window = list(window) if window is not None else [_iso(ms[start]), _iso(ms[end])]
    pool = sorted(ordered_symbols) if pool is not None else ordered_symbols
    div = Diversity(rho_max)
    rows, coords, order, waits = [], OrderedDict(), [], []
    for node, family in compiled:
        text = _text(node)
        if family not in coords:
            coords[family] = []
            order.append(family)
        lacking = sorted(fields_of(node) - have)
        if lacking:                                            # an input the panel does not carry: not a test
            waits.append(dict(expr=text, family=family, missing=lacking))
            continue
        sU = panel.eval(node)[U]
        x, m = div.prepare(sU[dpos], ok[D])
        rho, of = div.check(x, m)
        new = rho is None or rho <= rho_max
        if new:
            div.add(x, m, text)
        for R in rebalances:
            b = books[R]
            res = b.run(sU[pos[R]])
            st = _status(res)
            qid = alpha_id(text, R, q, window, pool, fee_bps, capital, min_n, fees)
            rows.append(dict(id=qid, attempt_id=_attempt_from_digest(qid, evidence_sha256), expr=text, family=family,
                             rebalance=R, quantile=q, status=st,
                             net_usdt=None if st == "INCOMPLETE" else float(res["net"][0]),
                             known_net_usdt=float(res["known"][0]), legs=int(res["legs"][0]),
                             periods=int(res["periods"][0]), unknown_legs=int(res["unknown"][0]),
                             ruined=bool(res["ruined"][0]), redundancy="NEW" if new else "REDUNDANT",
                             rho_max_accepted=rho, redundant_of=None if new else of))
            if res["liquidated"][0] and st != "INCOMPLETE":     # keys exist only when a leg was liquidated
                rows[-1].update(liquidated_legs=int(res["liquidated"][0]), net_usdt_high=float(res["net_high"][0]))
            if new:
                coords[family].append(dict(book=b, S=sU[pos[R]], pos=pos[R], can_stop=res["can_stop"], row=rows[-1]))
    t1 = time.perf_counter()
    keys = _Keys(opn.shape, U, seed)
    families = []
    for fam in order:
        cs = coords[fam]
        base = dict(family=fam, expressions=sum(r["family"] == fam for r in rows) // len(rebalances),
                    accepted_coordinates=len(cs))
        lacks = [w for w in waits if w["family"] == fam]
        if lacks:
            base.update(wait_fields=len(lacks), missing=sorted({f for w in lacks for f in w["missing"]}))
        if not cs:
            families.append(dict(base, status="ALL_REDUNDANT" if base["expressions"] else "WAIT_FIELDS",
                                 verdict="UNKNOWN", p=None))
            continue
        frows = [c["row"] for c in cs]
        res = _family_verdict(cs, frows, keys, draws=draws, alpha=alpha, early_not=early_not, keep_null=keep_null)
        done = [r for r in frows if r["status"] == "COMPLETE"]
        best = max(done, key=lambda r: r["net_usdt"]) if done else None
        families.append(dict(base, status="SCREENED", **res, complete=len(done),
                             incomplete=sum(r["status"] == "INCOMPLETE" for r in frows),
                             best=None if best is None else dict(id=best["id"], expr=best["expr"],
                                                                 rebalance=best["rebalance"], net_usdt=best["net_usdt"])))
    tested = [i for i, f in enumerate(families) if f["status"] == "SCREENED"]
    pv = [families[i]["p"] if families[i]["p"] is not None else families[i].get("p_low") for i in tested]
    survivors = {tested[j] for j in bh(pv, alpha, fdr)}
    verdict = {}
    for i, f in enumerate(families):
        f["survives_fdr"] = i in survivors
        verdict[f["family"]] = f["verdict"]
    effective = [r["id"] for r in rows if r["redundancy"] == "NEW" and r["status"] == "COMPLETE"
                 and verdict[r["family"]] != "UNKNOWN"]
    t2 = time.perf_counter()
    n_expr = len(rows) // max(1, len(rebalances))
    held = dict(wait_fields=len(waits)) if waits else {}       # keys that exist only when something waits
    return dict(schema="QF_ALPHA_FACTORY_V1", **SCOPE, window=window, pool=pool, rebalances=list(rebalances),
                execution_model=V.EXECUTION_MODEL, fee_model=fees,
                quantile=q, min_n=min_n, fee_bps=fee_bps, capital=capital, draws=draws, rho_max=rho_max, alpha=alpha,
                fdr=fdr, rows=rows, families=families, fdr_power=fdr_power(len(tested), draws, alpha, fdr),
                counts=dict(expressions=n_expr, coordinates=len(rows),
                            redundant=sum(r["redundancy"] == "REDUNDANT" for r in rows) // max(1, len(rebalances)),
                            complete=sum(r["status"] == "COMPLETE" for r in rows),
                            incomplete=sum(r["status"] == "INCOMPLETE" for r in rows),
                            no_rebalance=sum(r["status"] == "NO_REBALANCE" for r in rows),
                            families=len(families), screened=len(tested), survivors_fdr=len(survivors),
                            effective_tests=len(effective), **held),
                timing=dict(screen_seconds=round(t1 - t0, 4), null_seconds=round(t2 - t1, 4),
                            expressions_per_second=round(n_expr / max(t1 - t0, 1e-9), 2)),
                effective_ids=effective, attempt=attempt, **(dict(wait_fields=waits) if waits else {}))


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _summary(out):
    out = dict(out)
    out.pop("rows", None)
    out.pop("effective_ids", None)
    return out


def _planned_draws(a, alphas):
    """--draws-for-power: the least B at which one family can pass the first BY rank, from the planned m."""
    if not a.draws_for_power:
        return a.draws
    need = fdr_power(len({x.family for x in alphas}), a.draws, a.alpha, a.fdr)["min_draws_for_one"]
    return max(a.draws, need or 0)


def _bench(a):
    data = V.synthetic(T=6000, N=30, seed=0, drift_signal=0.002, gaps=False)
    alphas = enumerate_expressions(a.max_expr, a.seed, both_signs=a.both_signs)
    a.draws = _planned_draws(a, alphas)
    out = factory(*data, alphas, start=800, end=data[1].shape[0] - 1, rebalances=tuple(a.rebalance),
                  q=a.quantile, min_n=6, capital=a.capital, fee_bps=a.fee_bps, draws=a.draws, seed=1,
                  rho_max=a.rho_max, alpha=a.alpha, fdr=a.fdr, window=None, pool=None, fees=a.fees)
    line = dict(bench="synthetic T=6000 N=30 planted drift 0.002", fee_model=out["fee_model"],
                enumerable=len(enumerate_expressions()),
                **out["counts"], **out["timing"], draws=a.draws,
                null_coordinate_draws_per_second=round(
                    sum(f.get("draws_computed", 0) * f["accepted_coordinates"] for f in out["families"])
                    / max(out["timing"]["null_seconds"], 1e-9), 1),
                family_verdicts={f["family"]: dict(verdict=f["verdict"], p=f["p"], p_low=f.get("p_low"),
                                            draws_used=f.get("draws_used"), accepted=f["accepted_coordinates"],
                                            best=f.get("best"))
                          for f in out["families"]})
    print(json.dumps(_clean(line)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bench", action="store_true", help="time the factory on vec_panel_screen.synthetic()")
    p.add_argument("--root")
    p.add_argument("--runtime", help="research runtime whose reserved windows the panel must not touch")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--max-expr", type=int)
    p.add_argument("--seed", type=int, default=0, help="enumeration order seed")
    p.add_argument("--both-signs", action="store_true", help="also enumerate each template's mirror book")
    p.add_argument("--extended-fields", action="store_true",
                   help="also load the kline extras (high/low, trades, taker-buy quote volume) and enumerate the "
                        "templates that read them: hl_range and the order_flow and activity families")
    p.add_argument("--rebalance", type=int, nargs="+", default=[24, 168])
    p.add_argument("--quantile", type=float, default=0.2)
    p.add_argument("--fee-bps", type=float, default=15.0)
    p.add_argument("--fees", choices=V.FEE_MODELS, default=V.FULL_ROTATION,
                   help="full_rotation: every leg pays both sides every period; turnover: only traded quantity")
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    p.add_argument("--warmup-hours", type=int, default=24 * 31)
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--draws-for-power", action="store_true",
                   help="raise --draws so the minimum p can pass the first FDR rank at the planned family count")
    p.add_argument("--rho-max", type=valid_rho_max, default=0.7,
                   help="signed correlation cutoff in [-1, 1] for accepted-set redundancy")
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--fdr", choices=("by", "bh"), default="by")
    p.add_argument("--record", help="locked net-new counter file (research_batch.commit_new)")
    p.add_argument("--exact-settlements",
                   help="JSON mapping symbols to pinned public funding pages, as panel_from_pit --exact-settlements")
    p.add_argument("--summary-only", action="store_true")
    a = p.parse_args(argv)
    if a.bench:
        return _bench(a)
    if not (a.root and a.runtime and a.start and a.end):
        p.error("--root, --runtime, --start and --end are required unless --bench")
    from continuing_plan import node_research, research_reserved_windows
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:
        raise SystemExit("panel_runtime_without_research_configuration")
    import panel_from_pit as L
    lo, hi = L.P.clock(a.start) // HOUR * HOUR, L.P.clock(a.end) // HOUR * HOUR
    if hi <= lo:
        raise SystemExit("alpha_window_empty")
    opts = {"exact_settlements": a.exact_settlements} if a.exact_settlements is not None else {}
    if a.extended_fields:
        opts["extras"] = True
    ms, opn, close, qvol, funding, cost_known, report, *more = L.load(
        a.root, start=_iso(lo - a.warmup_hours * HOUR), end=_iso(hi), symbols=a.symbols,
        reserved=research_reserved_windows(a.runtime), **opts)
    planned = enumerate_expressions(a.max_expr, a.seed, both_signs=a.both_signs,
                                    fields=tuple(FIELDS) if a.extended_fields else None)
    alphas, waiting = warmup_split(planned, a.warmup_hours)
    draws = _planned_draws(a, alphas)
    longest = max((lookback(parse(x.expr)) for x in planned), default=0)
    attempt = dict(warmup_hours=int(a.warmup_hours),
                   evaluator=dict(SCOPE, source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),
                   load_sha256=hashlib.sha256(json.dumps(_clean(report), sort_keys=True,
                                                         separators=(",", ":")).encode()).hexdigest(),
                   exact_settlement_index_sha256=report.get("exact_settlement_index_sha256"))
    base = dict(schema="QF_ALPHA_FACTORY_V1", **SCOPE, load=report, window=[_iso(lo), _iso(hi)], fee_model=a.fees,
                expressions_planned=len(planned), expressions_wait_warmup=len(waiting), wait_warmup=waiting,
                max_lookback_hours=longest, attempt=attempt,
                warmup_covers_lookback=not waiting)          # lookback + the 24h eligibility window, per expression
    if a.extended_fields:
        base["extended_fields"] = True
    missing = sorted(set(a.symbols or ()) - set(report["kept"]))
    if missing:
        out = dict(base, status="WAIT_SYMBOLS", missing=missing)
    elif opn.shape[0] < a.warmup_hours + 2 or not opn.shape[1] or not alphas:
        out = dict(base, status="WAIT_WARMUP")
    else:
        res = factory(ms, opn, close, qvol, funding, alphas, start=a.warmup_hours, end=opn.shape[0] - 1,
                      cost_known=cost_known, rebalances=tuple(a.rebalance), q=a.quantile, min_n=a.min_n,
                      capital=a.capital, fee_bps=a.fee_bps, draws=draws, seed=1, rho_max=a.rho_max,
                      alpha=a.alpha, fdr=a.fdr, window=base["window"], pool=report["kept"], attempt=attempt,
                      fees=a.fees, extras=more[0] if more else None,
                      verified_settlement_marks=L.settlement_marks_verified(report))
        out = dict(base, status="SCREENED", **res)
        ids = res["effective_ids"]
        if a.record:
            fresh = commit_new(a.record, ids)
            out["counts"].update(net_new_effective=len(fresh), recorded=True)
            out["effective_ids"] = fresh
        else:
            out["counts"].update(net_new_effective_unrecorded=len(set(ids)), recorded=False)
        if a.summary_only:
            out = _summary(out)
    print(json.dumps(_clean(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
