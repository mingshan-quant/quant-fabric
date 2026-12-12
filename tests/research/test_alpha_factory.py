"""Alpha factory: point-in-time operators, canonical grammar, equality with vec_panel_screen, diversity, null."""

import hashlib
import io
import json
import math
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "tools"), str(HERE)]
import alpha_factory as A  # noqa: E402
import vec_panel_screen as V  # noqa: E402

H = V.HOUR


def _panel(T=420, N=7, seed=3):
    rng = np.random.default_rng(seed)
    ms = 1_700_000_000_000 // H * H + np.arange(T, dtype=np.int64) * H
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.01, (T, N)), 0))
    opn = np.vstack([close[:1], close[:-1]]) * (1 + rng.normal(0, 2e-4, (T, N)))
    qvol = np.abs(rng.normal(1e6, 2e5, (T, N)))
    qvol[rng.random((T, N)) < 0.01] = 0.0
    close[rng.random((T, N)) < 0.005] = np.nan
    high = close * (1 + np.abs(rng.normal(0, 0.004, (T, N))))
    low = close * (1 - np.abs(rng.normal(0, 0.004, (T, N))))
    funding = []
    for j in range(N):
        bars = np.arange(0, T, 4 if j % 3 == 0 else 8)
        ev = ms[bars] + rng.integers(0, 9, bars.size)
        rate = rng.normal(1e-4, 2e-4, bars.size)
        rate[rng.random(bars.size) < 0.3] = 1e-4                   # plateaus at the default rate
        if j == 1:                                                 # two settlements at one time
            ev, rate = np.r_[ev, ev[bars.size // 2]], np.r_[rate, 5e-4]
        funding.append((ev, rate, close[np.minimum(bars, T - 1), j] if j != 1 else np.r_[close[bars, j], 50.0]))
    cost_known = rng.random((T, N)) > 0.02
    more = np.random.default_rng([seed, 1])                        # a second stream: the arrays above keep their values
    count = np.floor(more.uniform(0, 500, (T, N)))
    count[more.random((T, N)) < 0.02] = 0.0                        # an hour without a trade
    quote = np.where(count > 0, qvol * more.uniform(0.95, 1.05, (T, N)), 0.0)    # the bar's own quote volume
    taker = quote * more.random((T, N))
    for a in (count, quote, taker):
        a[~np.isfinite(close)] = np.nan                            # no candle: no flow columns either
    return dict(ms=ms, opn=opn, close=close, qvol=qvol, funding=funding, cost_known=cost_known, high=high, low=low,
                count=count, taker_quote=taker, quote_volume=quote)


def _perturb(p, r, seed=99):
    rng = np.random.default_rng(seed)
    q = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in p.items()}
    T, N = q["close"].shape
    for k in ("opn", "close", "high", "low"):
        q[k][r:] = rng.uniform(1, 200, (T - r, N))
        q[k][r:][rng.random((T - r, N)) < 0.1] = np.nan
    q["low"][r:] = np.minimum(q["low"][r:], q["high"][r:])     # still a bar: low <= high (extras contract)
    q["qvol"][r:] = rng.uniform(0, 3e6, (T - r, N))
    q["qvol"][r:][rng.random((T - r, N)) < 0.1] = 0.0
    q["cost_known"][r:] = rng.random((T - r, N)) > 0.5
    ms_r = q["ms"][r]
    funding = []
    for ev, rate, mark in p["funding"]:
        keep = ev < ms_r
        extra = ms_r + np.r_[0, rng.integers(0, (T - r) * H, 5)]   # one settles exactly at ms[r]
        funding.append((np.r_[ev[keep], extra], np.r_[rate[keep], rng.normal(0, 1e-2, extra.size)],
                        np.r_[mark[keep], rng.uniform(1, 9, extra.size)]))
    q["funding"] = funding
    more = np.random.default_rng([seed, 1])
    q["count"][r:] = np.floor(more.uniform(0, 900, (T - r, N)))
    q["quote_volume"][r:] = more.uniform(0, 3e6, (T - r, N))
    q["taker_quote"][r:] = q["quote_volume"][r:] * more.random((T - r, N))
    q["quote_volume"][r:][q["count"][r:] == 0] = 0.0          # no trade, no volume (extras contract)
    q["taker_quote"][r:][q["count"][r:] == 0] = 0.0
    for k in FLOW:
        q[k][r:][more.random((T - r, N)) < 0.1] = np.nan
    return q


FLOW = ("count", "taker_quote", "quote_volume")


def _mk(p):
    return A.Panel(p["ms"], p["opn"], p["close"], p["qvol"], p["funding"], cost_known=p["cost_known"],
                   high=p["high"], low=p["low"], extras={k: p[k] for k in FLOW})


def _operator_nodes():
    fields = sorted(A.FIELDS)
    nodes = []
    for f in fields:
        nodes += [f, ("sign", (f,), None), ("neg", (f,), None), ("cs_rank", (f,), None)]
        for op in ("ts_mean", "ts_std", "delta", "ts_rank"):
            nodes += [(op, (f,), d) for d in A.WINDOWS]
    for i, f in enumerate(fields):
        for g in fields[i + 1:]:
            nodes += [("rank_mul", (f, g), None), ("rank_div", (f, g), None), ("rank_div", (g, f), None)]
            nodes += [("ts_corr", (f, g), d) for d in A.WINDOWS]
    return nodes


# (a) ------------------------------------------------------------------------------------------------

def test_no_lookahead_for_every_operator_window_and_enumerated_expression():
    p = _panel()
    nodes = _operator_nodes() + [A.parse(a.expr) for a in
                                 A.enumerate_expressions(fields=set(A.FIELDS), both_signs=True)]
    assert {n[0] for n in nodes if not isinstance(n, str)} == set(A.OPS)
    base = _mk(p)
    T = p["close"].shape[0]
    for r in (200, 333, T - 1):
        moved = _mk(_perturb(p, r))
        for node in nodes:
            a, b = base.eval(node), moved.eval(node)
            np.testing.assert_array_equal(a[:r + 1], b[:r + 1], err_msg=A._text(node) + " r=%d" % r)
    # not vacuous: data of hour r-1 does reach the value at r
    r = 300
    moved = _mk(_perturb(p, r - 1))
    for f in ("ret_1h", "log_qvol", "rvol_24h", "hl_range"):
        assert not np.array_equal(base.eval(f)[r], moved.eval(f)[r], equal_nan=True), f
    q = _perturb(p, r)
    ev, rate, mark = q["funding"][2]
    q["funding"][2] = (np.r_[ev, p["ms"][r] - 1], np.r_[rate, 0.0123], np.r_[mark, 9.0])
    q["cost_known"][:] = True
    assert _mk(q).eval("funding_rate_last")[r, 2] == 0.0123


def test_funding_last_uses_strictly_earlier_settlements_and_proven_coverage():
    p = _panel(T=60, N=3)
    ms = p["ms"]
    p["funding"] = [(np.array([ms[10] + 3, ms[18] + 3, ms[35]]), np.array([1e-4, 3e-4, -2e-4]), np.ones(3)),
                    (np.array([ms[10], ms[10]]), np.array([1e-4, 2e-4]), np.array([1.0, 1.0])),
                    (np.array([], dtype=np.int64), np.array([]), np.array([]))]
    p["close"][:] = 10.0
    p["cost_known"][:] = True
    p["cost_known"][29, 0] = False
    f = _mk(p).eval("funding_rate_last")
    assert np.isnan(f[10, 0]) and f[11, 0] == 1e-4 and f[18, 0] == 1e-4 and f[19, 0] == 3e-4
    assert np.isnan(f[30:36, 0]).all()  # covered hours alone cannot revive a rate from before a gap
    assert f[36, 0] == -2e-4
    assert math.isclose(f[31, 1], 3e-4)  # the gap only invalidates the affected market
    assert math.isclose(f[11, 1], 3e-4) and np.isnan(f[:, 2]).all()  # same-time settlements add


def test_rolling_operators_match_literal_windows():
    p = _panel(T=200, N=4)
    pan = _mk(p)
    x = np.array(pan.eval("log_qvol"))
    y = np.array(pan.eval("ret_1h"))
    for d in (6, 24):
        for t in (d + 5, 120, 199):
            for j in range(4):
                w, v = x[t - d + 1:t + 1, j], y[t - d + 1:t + 1, j]
                if not (np.isfinite(w).all() and np.isfinite(v).all()):
                    continue
                assert math.isclose(A.ts_mean(x, d)[t, j], w.mean(), rel_tol=1e-12)
                assert math.isclose(A.ts_std(x, d)[t, j], w.std(), rel_tol=1e-7)
                assert math.isclose(A.ts_corr(x, y, d)[t, j], np.corrcoef(w, v)[0, 1], abs_tol=1e-8)
                assert A.ts_rank(x, d)[t, j] == ((w < w[-1]).sum() + ((w == w[-1]).sum() + 1) / 2) / d
    flat = np.full((50, 2), 1.5e-4)
    flat[:10, 0] = 7e-3
    assert (A.ts_std(flat, 6)[20:] == 0).all() and (A.ts_mean(flat, 6)[20:] == 1.5e-4).all()
    assert np.isnan(A.ts_corr(flat, x[:50, :2], 6)[20:]).all()       # zero variance: undefined
    r = A.cs_rank(np.array([[3.0, 1.0, 1.0, np.nan, 2.0]]))
    np.testing.assert_array_equal(r, [[1.0, 0.375, 0.375, np.nan, 0.75]])


# (b) ------------------------------------------------------------------------------------------------

def _walk(node):
    yield node
    if not isinstance(node, str):
        for a in node[1]:
            yield from _walk(a)


def test_enumeration_is_deterministic_distinct_and_canonical():
    a, b = A.enumerate_expressions(), A.enumerate_expressions()
    assert a == b and len(a) > 100
    texts = [x.expr for x in a]
    assert len(set(texts)) == len(texts)
    assert {x.family for x in a} == set(A.FAMILIES)
    for x in a:
        node = A.parse(x.expr)
        assert A._text(A.canonical(x.expr)) == x.expr
        assert A.depth(node) <= 2 and "neg(neg(" not in x.expr
        assert not A._is(node, "cs_rank") and not A._is(node, "sign")
        assert A.lookback(node) <= 24 * 31
        for n in _walk(node):
            if not isinstance(n, str) and A.OPS[n[0]].commutative:
                assert [A._text(c) for c in n[1]] == sorted(A._text(c) for c in n[1]), x.expr
    other = A.enumerate_expressions(seed=7)
    assert set(other) == set(a) and other != a
    assert A.enumerate_expressions(10, seed=7) == other[:10]
    assert {x.family for x in other[:len(A.FAMILIES)]} == set(A.FAMILIES)
    assert "hl_range" not in "".join(texts)
    assert any("hl_range" in x.expr for x in A.enumerate_expressions(fields=set(A.FIELDS)))


def test_canonical_rules():
    c = lambda s: A._text(A.canonical(s))
    assert c("neg(neg(ret_1h))") == "ret_1h"
    assert c("cs_rank(ts_mean(ret_1h,24))") == "ts_mean(ret_1h,24)"
    assert c("neg(cs_rank(neg(ret_24h)))") == "ret_24h"
    assert c("ts_mean(neg(ret_1h),24)") == "neg(ts_mean(ret_1h,24))"
    assert c("ts_std(neg(ret_1h),24)") == "ts_std(ret_1h,24)"
    assert c("rank_mul(ret_24h,log_qvol)") == c("rank_mul(log_qvol,ret_24h)") == "rank_mul(log_qvol,ret_24h)"
    assert c("ts_corr(neg(ret_1h),log_qvol,24)") == "neg(ts_corr(log_qvol,ret_1h,24))"
    assert c("ts_mean(cs_rank(cs_rank(ret_1h)),24)") == "ts_mean(cs_rank(ret_1h),24)"
    for bad in ("ts_corr(ret_1h,ret_1h,24)", "rank_mul(ret_1h,ret_1h)", "rank_div(log_qvol,log_qvol)",
                "sign(ret_1h)", "neg(cs_rank(sign(ret_1h)))", "ts_mean(ret_1h)", "foo(ret_1h)", "ret_1h)"):
        with pytest.raises(ValueError):
            A.canonical(bad)


# (c) ------------------------------------------------------------------------------------------------

KEYS = ("status", "legs", "periods", "unknown_legs", "ruined")


def _same(mine, ref):
    for k in KEYS:
        assert mine[k] == ref[k], (k, mine, ref)
    assert (mine["net_usdt"] is None) == (ref["net_usdt"] is None)
    if ref["net_usdt"] is not None:
        assert math.isclose(mine["net_usdt"], ref["net_usdt"], rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(mine["known_net_usdt"], ref["known_net_usdt"], rel_tol=1e-9, abs_tol=1e-9)


@pytest.mark.parametrize("gaps", [False, True])
def test_mom_and_rev_equal_vec_panel_screen(gaps):
    data = V.synthetic(T=1400, N=22, seed=5, gaps=gaps)
    kw = dict(start=400, end=1399, capital=600.0, fee_bps=15.0)
    np.testing.assert_array_equal(A.Panel(*data).eval("ret_24h"), V.signal("mom", 24, 0, data[0], data[2], data[4]))
    grid = [(k, 24, 0, R, 0.2) for k in ("mom", "rev") for R in (24, 168)]
    ref = V.screen(*data, grid, **kw)
    out = A.factory(*data, [("cs_rank(ret_24h)", "momentum"), ("neg(ret_24h)", "reversal")], q=0.2, min_n=6, **kw)
    assert [r["expr"] for r in out["rows"]] == ["ret_24h"] * 2 + ["neg(ret_24h)"] * 2
    assert all(r["redundancy"] == "NEW" for r in out["rows"])        # a mirror book is not a copy
    for mine, r in zip(out["rows"], ref):
        _same(mine, r)
    assert gaps or all(r["status"] == "COMPLETE" for r in ref)
    assert not gaps or any(r["status"] == "INCOMPLETE" for r in ref)


def test_family_null_equals_vec_panel_screen_max_null_and_early_not():
    data = V.synthetic(T=1600, N=20, seed=8, gaps=False)
    kw = dict(start=400, end=1599, capital=600.0, fee_bps=15.0)
    grid = [("mom", 24, 0, R, 0.2) for R in (24, 168)]
    out = A.factory(*data, [("ret_24h", "momentum")], draws=7, seed=4, early_not=False, keep_null=True, **kw)
    ref = V.family_max_null(*data, grid, draws=7, seed=4, **kw)
    assert len(out["families"][0]["null"]) == 7
    for m, r in zip(out["families"][0]["null"], ref):
        assert math.isclose(m, r, rel_tol=1e-9, abs_tol=1e-9)
    assert (out["families"][0]["verdict"], out["families"][0]["p"]) == V.family_verdict(V.screen(*data, grid, **kw), ref)
    for drift in (0.0, 0.003):
        data = V.synthetic(T=2500, N=24, seed=1, drift_signal=drift, gaps=False)
        kw["end"] = 2499
        rows = V.screen(*data, grid, **kw)
        want = V.family_verdict_early_not(*data, grid, rows, draws=39, seed=1, **kw)
        got = A.factory(*data, [("ret_24h", "momentum")], draws=39, seed=1, **kw)["families"][0]
        assert [got[k] for k in ("verdict", "draws_used", "early")] == [want[k] for k in ("verdict", "draws_used", "early")]
        for k in ("p", "p_low", "p_high"):
            assert (got[k] is None and want[k] is None) or math.isclose(got[k], want[k]), (drift, k)


@pytest.mark.parametrize("quantile", [0.2, 1 / 3, 0.5])
def test_relabelled_books_match_stable_sorts_with_tied_cutoffs_and_missing_scores(quantile):
    scores = np.array([[3, 2, 2, 2, 2, 1], [2, 2, np.nan, 1, 1, 2], [1, 1, 1, 1, 1, 1],
                       [3, np.nan, 1, np.nan, 0, -0.0], [np.nan] * 6])
    valid = np.isfinite(scores)
    valid[1, 0] = False
    rng = np.random.default_rng(16)
    order = np.argsort(rng.random((65, *scores.shape)), axis=-1)
    relabelled = A._relabel(scores, valid, order)
    for min_n in (2, 5):
        expected = A._books(relabelled, valid, quantile, min_n)
        cutoffs = A._null_book_cutoffs(scores, valid, quantile, min_n)
        actual = A._null_books(relabelled, valid, cutoffs)
        for old, new in zip(expected, actual, strict=True):
            np.testing.assert_array_equal(old, new)


def test_shared_draw_order_matches_scalar_relabelling_for_distinct_masks():
    scores = np.array([[2., -0., 2., 1.], [3., 2., 1., 0.], [-0., 0., 4., 2.]])
    masks = (np.ones_like(scores, dtype=bool),
             np.array([[False, True, True, False], [False] * 4, [True, False, True, True]]))
    rows = np.array([1, 3, 6])
    keys = A._Keys((8, 4), rows, 42)
    rng = np.random.default_rng(42)
    raw = np.array([rng.random((8, 4))[rows] for _ in range(7)])
    orders = np.concatenate([keys.get(0, 3), keys.get(3, 7)])
    for valid in masks:
        expected = np.full(raw.shape, np.nan)
        for d, draw in enumerate(raw):
            for p, eligible in enumerate(valid):
                columns = np.flatnonzero(eligible)
                expected[d, p, columns] = scores[p, columns[np.argsort(draw[p, columns])]]
        result = A._relabel(scores, valid, orders, ordered=True)
        assert result.tobytes() == expected.tobytes()


def test_partial_null_bound_survives_vectorized_evaluation_and_serialization():
    maxima = np.array([11.0] * 11 + [np.nan] * 19 + [0.0] * 9)
    keys = mock.Mock()
    keys.get.side_effect = lambda lo, hi: np.arange(lo, hi)[:, None, None]
    book = mock.Mock()

    def run(_signal, draw_ids, *, null_cutoffs, ordered):
        assert ordered
        values = maxima[draw_ids[:, 0, 0]]
        return dict(net=values, incomplete=np.isnan(values), periods=np.ones(len(values)))

    book.run.side_effect = run
    coordinates = [dict(book=book, S=None, pos=[0], can_stop=False)]
    rows = [dict(net_usdt=10.0, status="COMPLETE")]
    result = A._family_verdict(coordinates, rows, keys, draws=39, alpha=0.05, early_not=True, keep_null=True)
    assert (result["verdict"], result["p"], result["p_low"]) == ("UNKNOWN", None, None)
    assert result["null"].count(None) == 19
    assert json.loads(json.dumps(result["incomplete_null"])) == dict(draws=39, unknown_draws=19,
        known_exceedances=11, p_lower=0.3, p_upper=0.775, alpha=0.05, excludes_promotion=True)


def _engine_cases():
    for gaps, holes in ((False, 2e-5), (True, 0.0)):
        ms, opn, close, qvol, funding = V.synthetic(T=1500, N=18, seed=12, gaps=gaps)
        yield ms, opn, close, qvol, funding, np.random.default_rng(0).random(opn.shape) >= holes


def test_engine_equals_run_for_arbitrary_signals_relabelled_draws_and_cost_coverage():
    statuses = set()
    for ms, opn, close, qvol, funding, cost_known in _engine_cases():
        statuses |= _engine_case(ms, opn, close, qvol, funding, cost_known)
    assert statuses >= {"COMPLETE", "INCOMPLETE"}, statuses


def test_book_relabel_can_expose_mark_risk_not_seen_in_observed_book():
    ms = np.arange(45, dtype=np.int64) * V.HOUR
    opn = np.full((45, 3), 100.)
    ok = np.ones_like(opn, dtype=bool)
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    funding = [empty, (np.array([ms[31] + 3]), np.array([0.]), np.array([203.])), empty]
    book = A.Book(ms, opn, ok, funding, None,
                  R=10, q=.25, start=30, end=40, min_n=3, capital=600., fee_bps=35., verified_settlement_marks=True)
    scores = np.array([[1., 0., -1.]])
    result = book.run(scores)
    assert not result["can_stop"] and not result["incomplete"][0]
    preview = book.run(scores, np.array([[[0, 2, 1]]], dtype=np.int16))
    # the relabelled short's mark reached 2x its entry: liquidated and priced, not unknown; still no early stop
    assert not preview["incomplete"][0] and preview["unknown"][0] == 0 and preview["liquidated"][0] == 1
    assert preview["net"][0] == preview["net_high"][0]          # funding 0: both ends of the bound agree


def _engine_case(ms, opn, close, qvol, funding, cost_known):
    kw = dict(start=300, end=1499, capital=600.0, fee_bps=10.0)
    exprs = ["ts_corr(log_qvol,ret_1h,24)", "neg(ts_rank(funding_rate_last,72))", "rank_div(rvol_24h,ts_mean(log_qvol,24))",
             "ts_mean(sign(ret_1h),24)"]
    out = A.factory(ms, opn, close, qvol, funding, [(e, "x%d" % i) for i, e in enumerate(exprs)], cost_known=cost_known,
                    rebalances=(24, 168), min_n=5, q=1 / 3, **kw)
    pan = A.Panel(ms, opn, close, qvol, funding, cost_known=cost_known)
    rng = np.random.default_rng(5)
    keys = [rng.random(opn.shape) for _ in range(3)]
    statuses = set()
    for row in out["rows"]:
        sig = np.array(pan.eval(row["expr"]))
        net, known, legs, periods, unknown, ruined = V.run(ms, opn, close, qvol, funding, kind=None, L=None, skip=None,
                                                           R=row["rebalance"], q=1 / 3, min_n=5, sig=sig,
                                                           cost_known=cost_known, **kw)
        _same(row, dict(status="INCOMPLETE" if net is None else "NO_REBALANCE" if periods == 0 else "COMPLETE",
                        net_usdt=net, known_net_usdt=known, legs=legs, periods=periods, unknown_legs=unknown,
                        ruined=ruined))
        statuses.add(row["status"])
        ok = V.eligible(opn, qvol)
        book = A.Book(ms, opn, ok, funding, A._csum((~cost_known).astype(np.int64)),
                      R=row["rebalance"], q=1 / 3, start=kw["start"], end=kw["end"], min_n=5, capital=600.0,
                      fee_bps=10.0)
        kr = np.stack([np.argsort(np.argsort(k[book.rows], 1), 1) for k in keys]).astype(np.int16)
        res = book.run(sig[book.rows], kr)
        for b, k in enumerate(keys):
            net = V.run(ms, opn, close, qvol, funding, kind=None, L=None, skip=None, R=row["rebalance"], q=1 / 3,
                        min_n=5, sig=sig, keys=k, cost_known=cost_known, **kw)
            assert bool(res["incomplete"][b]) == (net[0] is None)
            assert res["periods"][b] == net[3] and res["unknown"][b] == net[4] and res["legs"][b] == net[2]
            if net[0] is not None:
                assert math.isclose(res["net"][b], net[0], rel_tol=1e-9, abs_tol=1e-9)
    return statuses


def test_vectorized_book_matches_book_on_random_ties():
    rng = np.random.default_rng(7)
    for _ in range(300):
        n = int(rng.integers(2, 14))
        s = rng.integers(0, 3, (6, n)).astype(float)
        ok = rng.random((6, n)) > 0.2
        s[rng.random((6, n)) < 0.1] = np.nan
        for q in (0.2, 1 / 3, 0.5):
            longs, shorts, booked, _ = A._books(s[None], ok & np.isfinite(s), q, 3)
            for p in range(6):
                want = V.book(s[p], ok[p], q, 3)
                assert bool(booked[0, p]) == (want is not None)
                if want is not None:
                    assert list(np.flatnonzero(longs[0, p])) == sorted(want[0])
                    assert list(np.flatnonzero(shorts[0, p])) == sorted(want[1])


# (d) ------------------------------------------------------------------------------------------------

def test_redundancy_marks_a_scaled_copy_and_keeps_a_mirror_or_independent_signal():
    rng = np.random.default_rng(1)
    sig = rng.normal(size=(60, 25))
    ok = rng.random((60, 25)) > 0.1
    div = A.Diversity(0.7)
    x, m = div.prepare(sig, ok)
    assert div.check(x, m) == (None, None)
    div.add(x, m, "a")
    rho, of = div.check(*div.prepare(3.0 * sig + 1.0, ok))
    assert of == "a" and rho > 0.9999 and rho > div.rho_max
    rho, _ = div.check(*div.prepare(-sig, ok))
    assert rho < -0.999                                            # signed: the mirror is a new bet
    rho, _ = div.check(*div.prepare(rng.normal(size=sig.shape), ok))
    assert abs(rho) < 0.1
    data = V.synthetic(T=1200, N=20, seed=3, gaps=False)
    out = A.factory(*data, [("ret_24h", "momentum"), ("ts_mean(ret_1h,24)", "momentum"),
                            ("neg(ret_24h)", "reversal")], start=300, end=1199, rebalances=(24,), draws=0)
    red = {r["expr"]: r for r in out["rows"]}
    assert red["ts_mean(ret_1h,24)"]["redundancy"] == "REDUNDANT"
    assert red["ts_mean(ret_1h,24)"]["redundant_of"] == "ret_24h"
    assert red["neg(ret_24h)"]["redundancy"] == "NEW" and out["counts"]["redundant"] == 1
    assert out["families"][0]["accepted_coordinates"] == 1


# (e) ------------------------------------------------------------------------------------------------

MOMENTUM = [("ts_mean(ret_1h,168)", "momentum"), ("ts_mean(cs_rank(ret_1h),168)", "momentum"),
            ("ts_mean(ret_1h,72)", "momentum")]
NOISE = [("neg(log_qvol)", "liquidity"), ("delta(log_qvol,24)", "liquidity"),
         ("neg(ts_std(log_qvol,72))", "liquidity")]


@pytest.mark.parametrize("seed", [12, 13])
def test_planted_signal_family_beats_null_while_noise_families_do_not(seed):
    # synthetic volume is iid noise: its family p is ~uniform over data seeds (seed 11 lands on 0.05)
    kw = dict(start=800, rebalances=(168,), q=0.2, min_n=6, capital=600.0, fee_bps=5.0, draws=39, seed=2)
    data = V.synthetic(T=4000, N=30, seed=seed, drift_signal=0.004, gaps=False)
    out = A.factory(*data, MOMENTUM + NOISE, end=3999, early_not=False, **kw)
    fam = {f["family"]: f for f in out["families"]}
    assert fam["momentum"]["verdict"] == "BEATS" and fam["momentum"]["p"] <= 0.05
    assert fam["liquidity"]["verdict"] == "NOT" and fam["liquidity"]["p"] > 0.05
    assert out["fdr_power"]["m"] == 2
    noise = V.synthetic(T=4000, N=30, seed=seed, drift_signal=0.0, gaps=False)
    for early in (False, True):
        f = A.factory(*noise, MOMENTUM, end=3999, early_not=early, **kw)["families"][0]
        assert f["verdict"] == "NOT" and (f["p"] if f["p"] is not None else f["p_low"]) > 0.05


# (f) ------------------------------------------------------------------------------------------------

def test_nan_exit_makes_coordinate_incomplete_and_family_unknown():
    ms, opn, close, qvol, funding = V.synthetic(T=1500, N=24, seed=0, gaps=False)
    kw = dict(start=400, end=1499, rebalances=(24,), q=0.2, min_n=6, capital=600.0, fee_bps=15.0)
    expr = [("ts_mean(ret_1h,72)", "momentum")]
    clean = A.factory(ms, opn, close, qvol, funding, expr, draws=19, seed=1, **kw)
    assert clean["rows"][0]["status"] == "COMPLETE" and clean["families"][0]["verdict"] != "UNKNOWN"
    sig = np.array(A.Panel(ms, opn, close, qvol, funding).eval(expr[0][0]))
    ok = V.eligible(opn, qvol)
    r0 = 400 + 24 * 10
    longs, shorts = V.book(sig[r0], ok[r0], 0.2, 6)
    broken = opn.copy()
    broken[r0 + 24, longs[0]] = np.nan                            # a booked long has no exit price
    out = A.factory(ms, broken, close, qvol, funding, expr, draws=19, seed=1, **kw)
    row = out["rows"][0]
    want = V.run(ms, broken, close, qvol, funding, kind=None, L=None, skip=None, R=24, q=0.2, start=400, end=1499,
                 capital=600.0, fee_bps=15.0, sig=sig)
    assert row["status"] == "INCOMPLETE" and row["net_usdt"] is None and want[0] is None
    assert row["unknown_legs"] == want[4] == 1 and math.isclose(row["known_net_usdt"], want[1], rel_tol=1e-9)
    assert out["families"][0]["verdict"] == "UNKNOWN" and out["counts"]["effective_tests"] == 0
    # an eligible coin that is not booked by the observation still blocks the early NOT stop
    idx = np.flatnonzero(ok[r0] & np.isfinite(sig[r0]))
    j = [c for c in idx if c not in set(longs) | set(shorts)][0]
    broken = opn.copy()
    broken[r0 + 24, j] = np.nan
    out = A.factory(ms, broken, close, qvol, funding, expr, draws=19, seed=1, **kw)
    f = out["families"][0]
    assert out["rows"][0]["status"] == "COMPLETE" and not f["early"] and f["draws_used"] in (0, 19)
    # an unproven held funding hour is INCOMPLETE too, never charged as zero
    ck = np.ones(opn.shape, bool)
    ck[r0 + 5, longs[0]] = False
    out = A.factory(ms, opn, close, qvol, funding, expr, cost_known=ck, draws=0, **kw)
    assert out["rows"][0]["status"] == "INCOMPLETE"


# (g) ------------------------------------------------------------------------------------------------

def _cli_root(tmp_path, fixture="Fixture"):
    import test_panel_from_pit as TP
    root = tmp_path / "inputs"
    src = getattr(TP, fixture)()
    TP.P.initialize(root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
    TP.P.discover(root, requests=100, read=src.read)
    TP.P.collect(root, files=1000, read=src.read)
    return root


def _run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        assert A.main(argv) == 0
    return json.loads(out.getvalue())


def test_cli_smoke_on_pit_fixture_counts_net_new_once(tmp_path):
    import continuing_plan as C
    root = _cli_root(tmp_path)
    record = tmp_path / "seen.txt"
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-02T07:00:00Z",
            "--end", "2025-01-04T00:00:00Z", "--warmup-hours", "31", "--min-n", "2", "--draws", "3",
            "--max-expr", "40", "--record", str(record)]
    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}):
        first = _run(args)
        second = _run(args)
        waiting = _run(args[:-2] + ["--symbols", "AAAUSDT", "NOPEUSDT"])
    assert first["status"] == "SCREENED" and first["load"]["reserved_checked"]
    ready = first["counts"]["expressions"]
    assert ready + first["expressions_wait_warmup"] == 40 and first["counts"]["coordinates"] == 2 * ready
    assert all(w["need_hours"] > 31 for w in first["wait_warmup"]) and first["expressions_wait_warmup"] > 0
    assert first["warmup_covers_lookback"] is (first["expressions_wait_warmup"] == 0)
    assert all(len(r["attempt_id"]) == 64 for r in first["rows"])
    assert first["window"] == ["2025-01-02T07:00:00Z", "2025-01-04T00:00:00Z"]
    assert first["pool"] == ["AAAUSDT", "BBBUSDT", "LATEUSDT"]
    assert first["families"] and {f["family"] for f in first["families"]} <= set(A.FAMILIES)
    assert all(len(r["id"]) == 64 for r in first["rows"])
    assert first["counts"]["complete"] > 0 and first["counts"]["net_new_effective"] == first["counts"]["effective_tests"] > 0
    assert record.read_text().split() == first["effective_ids"]
    assert second["counts"]["net_new_effective"] == 0 and second["counts"]["effective_tests"] > 0
    assert waiting["status"] == "WAIT_SYMBOLS" and waiting["missing"] == ["NOPEUSDT"] and "rows" not in waiting
    with pytest.raises(SystemExit, match="panel_runtime_without_research_configuration"):
        A.main(args[:3] + [str(tmp_path / "absent")] + args[4:])


def test_bench_reports_throughput():
    out = io.StringIO()
    with redirect_stdout(out):
        A.main(["--bench", "--max-expr", "12"])
    line = json.loads(out.getvalue())
    assert line["expressions"] == 12 and line["expressions_per_second"] > 0 and line["enumerable"] > 100
    from types import SimpleNamespace
    a = SimpleNamespace(draws=39, draws_for_power=True, alpha=0.05, fdr="by")
    assert A._planned_draws(a, A.enumerate_expressions()) == 293        # 6 families under BY
    assert A.fdr_power(6, 293, 0.05, "by")["first_rank_can_survive"] and not A.fdr_power(6, 292, 0.05, "by")["first_rank_can_survive"]


def test_commit_new_appends_each_id_once(tmp_path):
    rec = tmp_path / "r.txt"
    a, b, c = ("a" * 64, "b" * 64, "c" * 64)       # ids are sha256 hex, as research_batch enforces
    assert A.commit_new(rec, [a, b, a]) == [a, b]
    assert A.commit_new(rec, [b, c]) == [c]
    assert A.bh([0.001, 0.5, None], 0.05, "by") == {0} and A.bh([0.04, 0.5], 0.05, "by") == set()


@pytest.mark.parametrize("rho", [-2.0, 1.1, float("nan"), float("inf"), -float("inf")])
def test_factory_rejects_invalid_correlation_before_evaluation(rho):
    data = V.synthetic(T=600, N=10, seed=7, drift_signal=0.002, gaps=False)
    alphas = [("ret_24h", "momentum"), ("neg(ret_24h)", "reversal"),
              ("ret_1h", "momentum"), ("log_qvol", "liquidity")]
    with mock.patch.object(A, "Panel", wraps=A.Panel) as panel:
        with pytest.raises(ValueError, match="alpha_rho_max_outside_minus1_1"):
            A.factory(*data, alphas, start=180, end=599, rebalances=(24,), min_n=6,
                      rho_max=rho, draws=9)
    panel.assert_not_called()


def test_factory_keeps_signed_cutoff_and_default_results():
    data = V.synthetic(T=1200, N=20, seed=3, gaps=False)
    alphas = [("ret_24h", "momentum"), ("ts_mean(ret_1h,24)", "momentum"),
              ("neg(ret_24h)", "reversal")]
    settings = dict(start=300, end=1199, rebalances=(24,), draws=3)
    default = A.factory(*data, alphas, **settings)
    explicit = A.factory(*data, alphas, rho_max=0.7, **settings)
    for field in ("rows", "families", "counts", "effective_ids"):
        assert default[field] == explicit[field]
    negative = A.factory(*data, alphas, rho_max=-0.4, **settings)
    rows = {r["expr"]: r for r in negative["rows"]}
    assert negative["rho_max"] == -0.4
    assert rows["neg(ret_24h)"]["redundancy"] == "NEW"
    assert rows["ts_mean(ret_1h,24)"]["redundancy"] == "REDUNDANT"


@pytest.mark.parametrize("rho", ["-2", "1.1", "nan", "inf", "-inf"])
def test_cli_invalid_correlation_preserves_counter_before_reading_pit(tmp_path, capsys, rho):
    import continuing_plan as C
    import panel_from_pit as L
    root = _cli_root(tmp_path)
    record = tmp_path / "seen.txt"
    original = "a" * 64 + "\n"
    record.write_text(original)
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-02T07:00:00Z",
            "--end", "2025-01-04T00:00:00Z", "--warmup-hours", "31", "--min-n", "2", "--draws", "3",
            "--max-expr", "40", "--record", str(record), "--rho-max=" + rho]
    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}), \
            mock.patch.object(L, "load", wraps=L.load) as load, \
            mock.patch.object(A, "commit_new", wraps=A.commit_new) as commit:
        with pytest.raises(SystemExit) as stopped:
            A.main(args)
    assert stopped.value.code == 2
    output = capsys.readouterr()
    assert output.out == "" and "--rho-max" in output.err
    load.assert_not_called()
    commit.assert_not_called()
    assert record.read_text() == original


@pytest.mark.parametrize("rho", [-1.0, -0.4, 0.7, 1.0])
def test_signed_correlation_boundaries_keep_real_cli_and_counter_working(tmp_path, rho):
    import continuing_plan as C
    root = _cli_root(tmp_path)
    record = tmp_path / "seen.txt"
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-02T07:00:00Z",
            "--end", "2025-01-04T00:00:00Z", "--warmup-hours", "31", "--min-n", "2", "--draws", "3",
            "--max-expr", "40", "--record", str(record), "--rho-max=" + str(rho)]
    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}):
        first = _run(args)
        again = _run(args)
    assert first["status"] == "SCREENED" and first["rho_max"] == rho
    assert first["counts"]["net_new_effective"] > 0
    assert record.read_text().split() == first["effective_ids"]
    assert again["counts"]["net_new_effective"] == 0
    assert again["counts"]["effective_tests"] == first["counts"]["effective_tests"]


def test_short_warmup_expressions_wait_and_never_count(tmp_path):
    exprs = [A.Alpha("ts_mean(ret_24h, 168)", "momentum", "t"), A.Alpha("ret_24h", "momentum", "t")]
    ready, wait = A.warmup_split(exprs, A.lookback(A.parse("ret_24h")) + 24)
    assert [a.expr for a in ready] == ["ret_24h"]
    assert len(wait) == 1 and wait[0]["need_hours"] == A.lookback(A.parse("ts_mean(ret_24h, 168)")) + 24
    ready, wait = A.warmup_split(exprs, 744)
    assert len(ready) == 2 and wait == []


def test_attempt_id_separates_inputs_but_keeps_question():
    q = "a" * 64
    assert A.attempt_id(q, dict(warmup_hours=24)) != A.attempt_id(q, dict(warmup_hours=744))
    assert A.attempt_id(q, dict(warmup_hours=24)) == A.attempt_id(q, dict(warmup_hours=24))


def test_factory_attempt_binds_configuration_and_real_arrays():
    data = V.synthetic(T=480, N=8, seed=22, gaps=False)
    alphas = [("ret_24h", "momentum"), ("neg(ret_24h)", "reversal")]
    settings = dict(start=72, end=479, min_n=6, rebalances=(24,), draws=3)
    base = A.factory(*data, alphas, **settings)
    again = A.factory(*data, alphas, **settings)
    changed_draws = A.factory(*data, alphas, **dict(settings, draws=7))
    changed_correlation = A.factory(*data, alphas, **dict(settings, rho_max=0.99))
    changed_order = A.factory(*data, list(reversed(alphas)), **settings)
    changed_family = A.factory(*data, [("ret_24h", "liquidity"), alphas[1]], **settings)
    unequal = list(data)
    unequal[2] = data[2].copy()
    unequal[2][71, 0] *= 1.01
    changed_prices = A.factory(*unequal, alphas, **settings)
    def ids(out):
        return {r["id"]: r["attempt_id"] for r in out["rows"]}
    assert ids(again) == ids(base)
    for row in base["rows"]:
        assert row["attempt_id"] == A.attempt_id(row["id"], base["attempt"])
    for out in (changed_draws, changed_correlation, changed_order, changed_family, changed_prices):
        assert ids(out).keys() == ids(base).keys()
        assert all(ids(out)[k] != v for k, v in ids(base).items())


def test_cli_passes_exact_settlements_and_refuses_missing_pages(tmp_path):
    import continuing_plan as C
    import panel_from_pit as L
    root = _cli_root(tmp_path)
    end = "2025-01-04T00:00:00Z"
    base = L.load(root, start="2025-01-01T00:00:00Z", end=end, symbols=["BBBUSDT"])
    stamps, rates, _ = base[4][0]
    events = [dict(symbol="BBBUSDT", fundingTime=int(t), fundingRate=str(r), markPrice="21.5")
              for t, r in zip(stamps, rates)]
    raw = json.dumps(events).encode()
    page = tmp_path / "settlement.json"
    page.write_bytes(raw)
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"BBBUSDT": [dict(path=str(page), bytes=len(raw), sha256=L.P.digest(raw))]}))
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-02T07:00:00Z", "--end", end,
            "--warmup-hours", "31", "--min-n", "1", "--draws", "0", "--max-expr", "40",
            "--exact-settlements", str(index)]
    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}):
        out = _run(args + ["--symbols", "BBBUSDT"])
        plain = _run(args[:-2] + ["--symbols", "BBBUSDT"])
        with pytest.raises(ValueError, match="panel_exact_pages_missing:AAAUSDT"):
            A.main(args + ["--symbols", "AAAUSDT", "BBBUSDT"])
    assert out["load"]["settlement_mark"]["exact"] == len(stamps) > 0
    assert out["attempt"]["exact_settlement_index_sha256"] == L.P.digest(index.read_bytes())
    assert plain["attempt"]["exact_settlement_index_sha256"] is None
    same = {r["id"]: r["attempt_id"] for r in plain["rows"]}
    assert same and all(r["id"] in same and same[r["id"]] != r["attempt_id"] for r in out["rows"])


# (h) fee model: "full_rotation" (default) and "turnover" ------------------------------------------------

GOLDEN_ALPHA_ID = "8047fa3b36742470b77661b345eca8aa117d6d21d65dec12776bbb77c6e68118"   # origin/main e5bc694f


def _turnover_cases():
    yield from _engine_cases()
    # no gaps and no cost holes, but every fourth coin drifts up e^3 over the panel: a short on one of them is
    # above its spell low at most boundaries and re-margins, while it never doubles inside a single period
    ms, opn, close, qvol, funding = V.synthetic(T=1500, N=18, seed=12, gaps=False)
    climb = np.linspace(0, 3.0, 1500)
    opn, close = opn.copy(), close.copy()
    opn[:, ::4] *= np.exp(climb)[:, None]
    close[:, ::4] *= np.exp(climb)[:, None]
    funding = [(ev, rate, mark * np.exp(np.interp(ev, ms, climb)) if j % 4 == 0 else mark)
               for j, (ev, rate, mark) in enumerate(funding)]
    yield ms, opn, close, qvol, funding, np.ones(opn.shape, bool)


def test_turnover_engine_equals_run_for_arbitrary_signals_relabelled_draws_and_cost_coverage():
    kw = dict(start=300, end=1499, capital=600.0, fee_bps=10.0)
    exprs = ["ts_corr(log_qvol,ret_1h,24)", "neg(ts_rank(funding_rate_last,72))", "rank_div(rvol_24h,ts_mean(log_qvol,24))",
             "ts_mean(sign(ret_1h),24)"]
    statuses, moved, stopped_draws = set(), 0, 0
    for ms, opn, close, qvol, funding, cost_known in _turnover_cases():
        common = dict(cost_known=cost_known, rebalances=(24, 168), min_n=5, q=1 / 3, **kw)
        alphas = [(e, "x%d" % i) for i, e in enumerate(exprs)]
        out = A.factory(ms, opn, close, qvol, funding, alphas, fees="turnover", **common)
        plain = A.factory(ms, opn, close, qvol, funding, alphas, **common)
        pan = A.Panel(ms, opn, close, qvol, funding, cost_known=cost_known)
        ok = V.eligible(opn, qvol)
        rng = np.random.default_rng(5)
        keys = [rng.random(opn.shape) for _ in range(3)]
        for row, old in zip(out["rows"], plain["rows"]):
            sig = np.array(pan.eval(row["expr"]))

            def scalar(**extra):
                return V.run(ms, opn, close, qvol, funding, kind=None, L=None, skip=None, R=row["rebalance"],
                             q=1 / 3, min_n=5, sig=sig, cost_known=cost_known, **kw, **extra)
            net, known, legs, periods, unknown, ruined = scalar(fees="turnover")
            _same(row, dict(status="INCOMPLETE" if net is None else "NO_REBALANCE" if periods == 0 else "COMPLETE",
                            net_usdt=net, known_net_usdt=known, legs=legs, periods=periods, unknown_legs=unknown,
                            ruined=ruined))
            statuses.add(row["status"])
            assert [row[k] for k in KEYS] == [old[k] for k in KEYS]          # the fee model adds no unknown outcome
            moved += row["status"] == "COMPLETE" and row["net_usdt"] > old["net_usdt"]
            book = A.Book(ms, opn, ok, funding, A._csum((~cost_known).astype(np.int64)), R=row["rebalance"],
                          q=1 / 3, start=kw["start"], end=kw["end"], min_n=5, capital=600.0, fee_bps=10.0,
                          fees="turnover")
            kr = np.stack([np.argsort(np.argsort(k[book.rows], 1), 1) for k in keys]).astype(np.int16)
            res = book.run(sig[book.rows], kr)
            for b, k in enumerate(keys):
                net, known, legs, periods, unknown, ruined = scalar(fees="turnover", keys=k)
                assert bool(res["incomplete"][b]) == (net is None)
                assert (res["legs"][b], res["periods"][b], res["unknown"][b], bool(res["ruined"][b])) == \
                    (legs, periods, unknown, ruined)
                assert math.isclose(res["known"][b], known, rel_tol=1e-9, abs_tol=1e-9)
                if net is not None:
                    assert math.isclose(res["net"][b], net, rel_tol=1e-9, abs_tol=1e-9)
                plain_draw = scalar(keys=k)                               # the same draw under full rotation
                assert (plain_draw[0] is None, *plain_draw[2:]) == (net is None, legs, periods, unknown, ruined)
                stopped_draws += net is None
    assert statuses >= {"COMPLETE", "INCOMPLETE"}, statuses
    assert moved > 10 and stopped_draws > 10, (moved, stopped_draws)      # fees did change; UNKNOWN draws were seen


def test_turnover_family_null_equals_vec_panel_screen_and_moves_with_the_fee_model():
    data = V.synthetic(T=1600, N=20, seed=8, gaps=False)
    kw = dict(start=400, end=1599, capital=600.0, fee_bps=15.0)
    grid = [("mom", 24, 0, R, 0.2) for R in (24, 168)]
    out = A.factory(*data, [("ret_24h", "momentum")], draws=7, seed=4, early_not=False, keep_null=True,
                    fees="turnover", **kw)
    null = out["families"][0]["null"]
    ref = V.family_max_null(*data, grid, draws=7, seed=4, fees="turnover", **kw)
    assert len(null) == 7 and all(math.isclose(m, r, rel_tol=1e-9, abs_tol=1e-9) for m, r in zip(null, ref))
    # the same relabelled books priced by full rotation are a different distribution: the factory's null
    # is drawn under the fee model of its observed run
    assert all(m > r for m, r in zip(null, V.family_max_null(*data, grid, draws=7, seed=4, **kw)))
    rows = V.screen(*data, grid, fees="turnover", **kw)
    assert (out["families"][0]["verdict"], out["families"][0]["p"]) == V.family_verdict(rows, ref)
    for mine, r in zip(out["rows"], rows):
        _same(mine, r)
    for drift in (0.0, 0.003):
        data = V.synthetic(T=2500, N=24, seed=1, drift_signal=drift, gaps=False)
        kw["end"] = 2499
        rows = V.screen(*data, grid, fees="turnover", **kw)
        want = V.family_verdict_early_not(*data, grid, rows, draws=39, seed=1, fees="turnover", **kw)
        got = A.factory(*data, [("ret_24h", "momentum")], draws=39, seed=1, fees="turnover", **kw)["families"][0]
        assert [got[k] for k in ("verdict", "draws_used", "early")] == [want[k] for k in ("verdict", "draws_used", "early")]
        for k in ("p", "p_low", "p_high"):
            assert (got[k] is None and want[k] is None) or math.isclose(got[k], want[k]), (drift, k)


def test_turnover_book_remargins_a_rising_short_and_carries_one_at_a_new_spell_low():
    ms = np.arange(65, dtype=np.int64) * V.HOUR
    ok = np.ones((65, 3), dtype=bool)
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    kw = dict(R=10, q=.25, start=30, end=60, min_n=3, capital=600., fee_bps=35.)
    scores = np.array([[1., 0., -1.]] * 3)                        # long coin 0 (flat), short coin 2, three times
    for opens, short_carries in (((150., 225.), 0), ((90., 95.), 1), ((90., 80.), 2)):
        opn = np.full((65, 3), 100.)
        opn[40:, 2], opn[50:, 2] = opens                          # the short's opens at the two boundaries
        full = A.Book(ms, opn, ok, [empty] * 3, None, **kw).run(scores)
        turn, stats = A.Book(ms, opn, ok, [empty] * 3, None, fees="turnover", **kw).run(scores), {}
        ref = V.run(ms, opn, opn, opn, [empty] * 3, kind=None, L=None, skip=None, sig=np.tile(scores[0], (65, 1)),
                    ok=ok, fees="turnover", stats=stats, **kw)
        for res in (full, turn):                                  # x1.5 twice is complete in both models, and
            assert not res["incomplete"][0] and res["can_stop"]   # no draw can be UNKNOWN: early NOT as before
            assert (res["legs"][0], res["periods"][0], res["unknown"][0]) == (6, 3, 0)
        assert math.isclose(turn["net"][0], ref[0], rel_tol=1e-12)
        assert stats["continued_legs"] == 2 + short_carries       # the long is carried at both boundaries
    with pytest.raises(ValueError, match="panel_fee_model_unknown"):
        A.Book(ms, opn, ok, [empty] * 3, None, fees="rotation", **kw)


@pytest.mark.parametrize("bps,long_at_boundary,short_at_boundary,funding_paid,expected", [
    (35., .6868930612244947, 199.99, 11.99, "ruined"),
    (500., 4.7, 199., 0., "ruined"),
    (35., .689965, 199.99, 11.99, "resized"),
    (35., .688965, 199.99, 11.99, "flat"),
])
def test_turnover_settles_boundary_before_next_interval(bps, long_at_boundary, short_at_boundary,
                                                        funding_paid, expected):
    capital, fee = 600., bps / 1e4
    first = capital * .98 / (1 + fee) / 2
    ms = np.arange(61) * V.HOUR
    p = np.full((61, 3), 100.)
    p[40:, 0], p[40:, 2] = long_at_boundary, short_at_boundary
    p[50:, 0] *= 100                                         # a later rally cannot rescue an insolvent account
    score = np.tile([1., 0., -1.], (61, 1))
    ok = np.ones_like(p, dtype=bool)
    empty = (np.array([], dtype=int), np.array([]), np.array([]))
    funding = [(ms[31:32], np.array([funding_paid / first]), np.array([100.])), empty, empty]
    limits = dict(R=10, q=.25, start=30, end=50, capital=capital, fee_bps=bps, min_n=3)

    # Independent cash ledger: both initial opens, the exit of the rising short, then
    # the reduction of the retained long. The new short is a fresh 1x isolated leg.
    old_long, old_short = first * p[40, 0] / 100, first * p[40, 2] / 100
    before = capital + old_long - old_short - funding_paid - fee * (2 * first + old_short)
    legacy_target = .98 * before / (1 + fee) / 2
    assert before > 0 and old_long > legacy_target
    after_fees = before - fee * old_long                      # fee*((old_long-w) + w) at this boundary
    if expected == "resized":
        assert 0 < after_fees < legacy_target                  # even the one legacy short margin is excessive
        new_leg = (.98 * before - fee * old_long) / 2
        assert 0 < 2 * new_leg <= after_fees
    else:
        assert (after_fees <= 0) == (expected == "ruined")
        assert .98 * before < fee * old_long
        new_leg = 0.
    final = after_fees + 99 * new_leg - fee * (100 + 1) * new_leg
    trace, stats = [], {}
    scalar = V.run(ms, p, p, p, funding, kind=None, L=None, skip=None, fees="turnover", sig=score, ok=ok,
                   stats=stats, trace=trace, **limits)
    book = A.Book(ms, p, ok, funding, None, fees="turnover", **limits)
    engine = book.run(score[book.rows])
    expected_legs = 4 if new_leg else 2
    for net, known, legs, periods, unknown, ruined in (
        scalar, tuple(engine[key][0] for key in ("net", "known", "legs", "periods", "unknown", "ruined"))
    ):
        assert capital + net == pytest.approx(final, abs=1e-10)
        assert known == pytest.approx(net, abs=1e-10)
        assert (legs, periods, unknown, ruined) == (expected_legs, expected_legs // 2, 0, expected == "ruined")
    expected_fees = fee * (2 * first + old_short + old_long + 101 * new_leg)
    assert stats["fees_usdt"] == pytest.approx(expected_fees)
    assert len(trace) == expected_legs // 2 and sum(step[1] for step in trace) == pytest.approx(final - capital)

    if expected == "ruined":
        limits["end"] = 40                                    # compulsory exit is the final observation
        terminal = V.run(ms, p, p, p, funding, kind=None, L=None, skip=None, fees="turnover", sig=score, ok=ok,
                         **limits)
        book = A.Book(ms, p, ok, funding, None, fees="turnover", **limits)
        assert terminal[5] and book.run(score[book.rows])["ruined"][0]
    if expected == "flat":
        limits["end"] = 60                                    # a solvent flat book can enter the next period
        next_leg = final * .98 / (1 + fee) / 2
        final -= 4 * fee * next_leg
        recovered = V.run(ms, p, p, p, funding, kind=None, L=None, skip=None, fees="turnover", sig=score, ok=ok,
                          **limits)
        book = A.Book(ms, p, ok, funding, None, fees="turnover", **limits)
        vector = book.run(score[book.rows])
        assert recovered[2:] == (4, 2, 0, False)
        assert 600 + recovered[0] == pytest.approx(final, abs=1e-10)
        assert vector["legs"][0] == 4 and not vector["ruined"][0]
        assert 600 + vector["net"][0] == pytest.approx(final, abs=1e-10)


def test_turnover_book_and_run_agree_on_ruin():
    T, N = 75, 4
    ms = np.arange(T, dtype=np.int64) * V.HOUR
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    kw = dict(R=10, q=.25, start=30, end=70, capital=600.0, fee_bps=500.0, min_n=4)
    seen = set()
    for crash_at in (40, 50, 60):
        for last_booked in (True, False):
            opn, qvol = np.full((T, N), 100.0), np.ones((T, N))
            sig = np.tile([3.0, 2.0, 1.0, 0.0], (T, 1))               # long coin 0, short coin 3, carried throughout
            opn[crash_at:, 0], opn[crash_at:, 3] = 1.0, 199.0         # both legs lose 99% in one period
            if not last_booked:
                sig[60] = 0.0                                         # no book in the last period
            for fees in V.FEE_MODELS:
                ref = V.run(ms, opn, opn, qvol, [empty] * N, kind=None, L=None, skip=None, sig=sig, fees=fees, **kw)
                book = A.Book(ms, opn, V.eligible(opn, qvol), [empty] * N, None, fees=fees, **kw)
                res = book.run(sig[book.rows])
                assert not res["incomplete"][0] and math.isclose(res["net"][0], ref[0], rel_tol=1e-9)
                assert (res["legs"][0], res["periods"][0], res["unknown"][0], bool(res["ruined"][0])) == ref[2:]
                seen.add((fees, ref[5]))
    assert seen == {("full_rotation", True), ("turnover", True), ("turnover", False)}


def test_fee_model_enters_ids_only_when_it_is_not_the_default():
    args = ("neg(ret_24h)", 24, 0.2, ["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"],
            ["BBBUSDT", "AAAUSDT", "CCCUSDT"], 5.0, 600.0, 30)
    assert A.alpha_id(*args) == A.alpha_id(*args, fees="full_rotation") == GOLDEN_ALPHA_ID
    assert A.alpha_id(*args, fees="turnover") != GOLDEN_ALPHA_ID
    with pytest.raises(ValueError, match="panel_fee_model_unknown"):
        A.alpha_id(*args, fees="rotation")
    data = V.synthetic(T=480, N=8, seed=22, gaps=False)
    alphas = [("ret_24h", "momentum"), ("neg(ret_24h)", "reversal")]
    settings = dict(start=72, end=479, min_n=6, rebalances=(24,), draws=3)
    base = A.factory(*data, alphas, **settings)
    explicit = A.factory(*data, alphas, fees="full_rotation", **settings)
    turn = A.factory(*data, alphas, fees="turnover", **settings)
    assert (base["fee_model"], turn["fee_model"]) == ("full_rotation", "turnover")
    assert base["execution_model"] == turn["execution_model"] == V.EXECUTION_MODEL
    for field in ("rows", "families", "counts", "effective_ids", "attempt"):
        assert base[field] == explicit[field], field             # the default, named or not, bit for bit
    assert "fee_model" not in base["attempt"]["actual_evaluation"]["policy"]
    assert turn["attempt"]["actual_evaluation"]["policy"]["fee_model"] == "turnover"
    identity = lambda out: (out["quantile"], out["window"], out["pool"], out["fee_bps"], out["capital"], out["min_n"])
    for old, new in zip(base["rows"], turn["rows"]):
        assert old["expr"] == new["expr"] and old["attempt_id"] != new["attempt_id"]
        assert old["id"] == A.alpha_id(old["expr"], 24, *identity(base))
        assert new["id"] == A.alpha_id(new["expr"], 24, *identity(turn), fees="turnover") != old["id"]
        assert new["attempt_id"] == A.attempt_id(new["id"], turn["attempt"])
    assert base["effective_ids"] and set(base["effective_ids"]).isdisjoint(turn["effective_ids"])
    with mock.patch.object(A, "Panel", wraps=A.Panel) as panel:
        with pytest.raises(ValueError, match="panel_fee_model_unknown"):
            A.factory(*data, alphas, fees="rotation", **settings)
    panel.assert_not_called()


def test_cli_fees_option_is_reported_and_mints_other_ids(tmp_path, capsys):
    import continuing_plan as C
    root = _cli_root(tmp_path)
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-02T07:00:00Z",
            "--end", "2025-01-04T00:00:00Z", "--warmup-hours", "31", "--min-n", "2", "--draws", "3",
            "--max-expr", "40"]
    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}):
        plain = _run(args)
        named = _run(args + ["--fees", "full_rotation"])
        turn = _run(args + ["--fees", "turnover"])
        waiting = _run(args + ["--fees", "turnover", "--symbols", "AAAUSDT", "NOPEUSDT"])
    assert (plain["fee_model"], named["fee_model"], turn["fee_model"]) == ("full_rotation",) * 2 + ("turnover",)
    assert (waiting["status"], waiting["fee_model"]) == ("WAIT_SYMBOLS", "turnover")
    assert [r["id"] for r in plain["rows"]] == [r["id"] for r in named["rows"]]
    assert plain["rows"] and {r["id"] for r in plain["rows"]}.isdisjoint(r["id"] for r in turn["rows"])
    assert [r["expr"] for r in plain["rows"]] == [r["expr"] for r in turn["rows"]]
    with pytest.raises(SystemExit) as stopped:
        A.main(args + ["--fees", "rotation"])
    assert stopped.value.code == 2 and "--fees" in capsys.readouterr().err


def test_canonical_is_a_fixed_point_when_neg_leaves_a_sign_on_a_sign():
    # sign(neg(sign(x))) moved the neg outward and left sign(sign(x)) behind: a second pass gave another
    # form, so one book had two ids. Found by enumerating the language (tools/alpha_grammar.py).
    for source, form in (("ts_mean(sign(neg(sign(ret_1h))),24)", "neg(ts_mean(sign(ret_1h),24))"),
                         ("delta(sign(neg(sign(ret_24h))),6)", "neg(delta(sign(ret_24h),6))"),
                         ("ts_std(sign(neg(sign(neg(ret_1h)))),72)", "ts_std(sign(ret_1h),72)")):
        once = A.canonical(source)
        assert A._text(once) == form, source
        assert A.canonical(once) == once, source
    for alpha in A.enumerate_expressions():                    # every existing template keeps its text and id
        assert A._text(A.canonical(alpha.expr)) == alpha.expr


# (i) extra inputs: taker flow, trade size and trade count, and the two families that read them ----------

OLD_FIELDS = A.BASE_FIELDS + ("hl_range",)                         # every field before the extras
GOLDEN = dict(                                                     # origin/claude/alpha-grammar 26b136f6
    enumeration="d3a8a17e45c3ba70e51f5ebf557897e5e491398d0eeeddb9502cd9fe46fa31e8",
    seed7="a5d0b33d7eccd7d5b1afbc96b9758e7c7bd3b230d373e48f73c4092505ee2b0c",
    both_signs="de8ac8b6cc777de4b8e604380f76cff88ce855406b46c198e6d1dfeaf78c7778",
    with_hl_range="7f697e886ca7d94a0e711bb213f776423c3d11fe5dc1f8c1be2ac24f87604808",
    ids="01405688d6cf0d003936187fcf7ea6000aafdf78f145a32d7653bb2971fc0ab8",
    templates="0d895aaee22e26a54833a7e5a7bba257bf9dc984ae11ac5ea47acac19aeefdb6",
    coordinates=dict(momentum="b1b2299f6a3d61f725a22c6a0fc93a736b8190929e73a68b398b48886aac29ca",
                     reversal="59b9a57c37c61caaf685ef8f28324e9b77e7621a2b6b0446b0fbd5101509acad",
                     volume_price="5a211c0f6b2e5b9ef6d4798f33fc7530364982067ab2eeb2471e450cfdb5bcdf",
                     volatility="3a6a9aae892f67e65c8835b00c87736f4cd113df1d65a38006a15971c25556aa",
                     funding="4a7622665b8cc1ac44b56c732ccb772d4a6c250ad76ae57ee4dad96ed84cc5fc",
                     liquidity="c79f32da1c93e9f9bd066a457bfef3747245e17ab6c80dbc4e196443b875f1ff"))


def _sha(value):                                                   # as run_research_block._sha (coordinates_sha256)
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _flow(close, qvol, seed=11):
    """Synthetic extras for a panel without gaps: every EXTRAS array, independent of prices and of each other."""
    rng = np.random.default_rng(seed)
    quote = (qvol + 1.0) * rng.uniform(0.97, 1.03, close.shape)    # positive also in an hour the panel shows as 0
    spread = np.abs(rng.normal(0, 0.004, (2,) + close.shape))
    return dict(high=close * (1 + spread[0]), low=close * (1 - spread[1]), quote_volume=quote,
                count=np.floor(rng.lognormal(5, 1, close.shape)) + 1, taker_quote=quote * rng.beta(5, 5, close.shape))


def test_the_112_existing_expressions_their_ids_and_family_hashes_do_not_move():
    listed = lambda xs: [list(x) for x in xs]
    old = A.enumerate_expressions()
    assert len(old) == 112 and _sha(listed(old)) == GOLDEN["enumeration"]
    assert _sha(listed(A.enumerate_expressions(seed=7))) == GOLDEN["seed7"]
    assert _sha(listed(A.enumerate_expressions(both_signs=True))) == GOLDEN["both_signs"]
    question = (24, 0.2, ["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"], ["BBBUSDT", "AAAUSDT", "CCCUSDT"],
                5.0, 600.0, 30)
    assert _sha([A.alpha_id(x.expr, *question) for x in old]) == GOLDEN["ids"]
    assert A.FAMILIES == tuple(GOLDEN["coordinates"]) and A.ALL_FAMILIES == A.FAMILIES + ("order_flow", "activity")
    for family, digest in GOLDEN["coordinates"].items():           # what a block of generator alpha:<family> hashes
        assert _sha([x.expr for x in old if x.family == family]) == digest, family
    six = [[f, t, {k: list(v) for k, v in slots.items()}, doc] for f, t, slots, doc in A.TEMPLATES if f in A.FAMILIES]
    assert len(six) == 45 and _sha(six) == GOLDEN["templates"]
    assert {f for f, *_ in A.TEMPLATES[:45]} == set(A.FAMILIES)
    assert {f for f, *_ in A.TEMPLATES[45:]} == set(A.EXTRA_FAMILIES)
    # the old families give the same list whatever fields are added: the extra families are shuffled after them
    assert A.BASE_FIELDS == ("ret_1h", "ret_24h", "log_qvol", "funding_rate_last", "rvol_24h")
    assert old == A.enumerate_expressions(fields=A.BASE_FIELDS)
    with_hl = A.enumerate_expressions(fields=OLD_FIELDS)
    assert len(with_hl) == 115 and _sha(listed(with_hl)) == GOLDEN["with_hl_range"]
    assert {x for x in with_hl if "hl_range" not in x.expr} == set(old)
    every = A.enumerate_expressions(fields=A.FIELDS)
    assert tuple(A.FIELDS) == OLD_FIELDS + ("taker_imb", "trade_size", "trades") == A.BASE_FIELDS + A.EXTRA_FIELDS
    assert [x for x in every if x.family in A.FAMILIES] == with_hl and len(every) == 144
    assert {x.family for x in every[:8]} == set(A.ALL_FAMILIES)   # a truncated list keeps every family


def _tiny():
    T, N = 6, 3
    ms = 1_700_000_000_000 // H * H + np.arange(T, dtype=np.int64) * H
    close = np.full((T, N), 10.0)
    base = dict(ms=ms, opn=close.copy(), close=close, qvol=np.full((T, N), 500.0),
                funding=[(np.zeros(0, np.int64), np.zeros(0), np.zeros(0))] * N)
    nan = np.nan
    quote = np.array([[100., 80., 0.], [200., nan, 50.], [40., 10., 10.], [8., 8., 8.], [1., 2., 4.], [9., 9., 9.]])
    taker = np.array([[25., 80., 0.], [150., 5., nan], [0., 5., 10.], [4., 2., 6.], [1., 1., 1.], [3., 3., 3.]])
    count = np.array([[4., 3., 0.], [50., 7., nan], [1., 2., 5.], [16., 2., 1.], [1., 1., 1.], [3., 3., 3.]])
    return base, dict(quote_volume=quote, taker_quote=taker, count=count)


def test_extra_fields_in_closed_form_from_the_last_closed_hour_only():
    base, extras = _tiny()
    nan, log = np.nan, np.log
    pan = A.Panel(**base, extras=extras)
    # row t reads bar t-1: 2 * taker / quote - 1; NaN without quote volume (0 or missing) or without taker volume
    np.testing.assert_array_equal(pan.eval("taker_imb"), [
        [nan, nan, nan], [-0.5, 1.0, nan], [0.5, nan, nan], [-1.0, 0.0, 1.0], [0.0, -0.5, 0.5], [1.0, 0.0, -0.5]])
    # log(quote / trades); NaN without a trade (0 or missing) or without quote volume; negative below one unit
    np.testing.assert_array_equal(pan.eval("trade_size"), [
        [nan, nan, nan], [log(25.0), log(80.0 / 3.0), nan], [log(4.0), nan, nan], [log(40.0), log(5.0), log(2.0)],
        [log(0.5), log(4.0), log(8.0)], [0.0, log(2.0), log(4.0)]])
    assert pan.eval("trade_size")[4, 0] < 0
    # log(1 + trades), as the field computes it (np.log1p; log(n + 1) may differ by 1 ulp, Main 6118828762):
    # an hour without a trade is 0, a missing bar is NaN
    np.testing.assert_array_equal(pan.eval("trades"), np.log1p(np.vstack([[nan] * 3, extras["count"][:-1]])))
    assert pan.eval("trades")[1].tolist() == [np.log1p(4.0), np.log1p(3.0), 0.0] and np.isnan(pan.eval("trades")[2, 2])
    imb = pan.eval("taker_imb")
    assert np.nanmin(imb) == -1.0 and np.nanmax(imb) == 1.0
    # without the bar's own quote volume: trade_size divides the panel's qvol (500 everywhere); taker_imb is
    # unavailable, since taker-buy volume is bounded only by the bar's own quote volume (GPT 6116213906)
    fallback = A.Panel(**base, extras=dict(taker_quote=extras["taker_quote"], count=extras["count"]))
    assert "taker_imb" not in fallback.available()
    assert fallback.eval("trade_size")[1, 0] == log(500.0 / 4.0) and fallback.eval("trades")[1, 0] == np.log1p(4.0)
    # point in time: bar t (and later) does not reach row t; bar t-1 does
    for name in A.EXTRA_FIELDS[1:]:
        for r in (2, 4):
            late = {k: v.copy() for k, v in extras.items()}
            for v in late.values():
                v[r:] = v[r:] * 3 + 7
            np.testing.assert_array_equal(A.Panel(**base, extras=late).eval(name)[:r + 1], pan.eval(name)[:r + 1])
            for v in late.values():
                v[r - 1] = v[r - 1] * 3 + 7
            assert not np.array_equal(A.Panel(**base, extras=late).eval(name)[r], pan.eval(name)[r], equal_nan=True)
    assert all(A.FIELDS[f].lookback == 1 for f in A.EXTRA_FIELDS)


def test_no_lookahead_is_not_vacuous_for_the_extra_fields():
    p = _panel()
    base, r = _mk(p), 300
    for f in A.EXTRA_FIELDS:                                       # _perturb moves every extra at hours >= its row
        np.testing.assert_array_equal(base.eval(f)[:r + 1], _mk(_perturb(p, r)).eval(f)[:r + 1])
        assert not np.array_equal(base.eval(f)[r], _mk(_perturb(p, r - 1)).eval(f)[r], equal_nan=True), f
        assert np.isfinite(base.eval(f)[1:]).mean() > 0.9


def test_a_field_without_its_input_is_unavailable_as_hl_range_is():
    base, extras = _tiny()
    high, low = base["close"] * 1.01, base["close"] * 0.99
    bare = A.Panel(**base)                                         # an old caller: no extras
    assert bare.available() == set(A.BASE_FIELDS)
    for f in A.EXTRA_FIELDS:
        for expr in (f, "ts_mean(%s,2)" % f, "rank_mul(ret_1h,%s)" % f):
            with pytest.raises(ValueError, match="^alpha_field_unavailable:%s$" % f):
                bare.eval(expr)
    have = lambda **kw: A.Panel(**base, **kw).available() - set(A.BASE_FIELDS)
    assert have(extras=dict(count=extras["count"])) == {"trade_size", "trades"}
    assert have(extras=dict(taker_quote=extras["taker_quote"])) == set()
    assert have(extras=dict(taker_quote=extras["taker_quote"], quote_volume=extras["quote_volume"])) == {"taker_imb"}
    assert have(extras=dict(quote_volume=extras["quote_volume"])) == set()
    assert have(high=high, low=low) == have(extras=dict(high=high, low=low)) == {"hl_range"}
    assert have(high=high) == have(extras=dict(low=low, count=None)) == set()
    assert have(extras=dict(extras, high=high, low=low)) == set(A.EXTRA_FIELDS)
    assert A.Panel(**base, high=high, extras=dict(high=low, low=low)).high is high        # the keyword wins
    np.testing.assert_array_equal(A.Panel(**base, extras=dict(high=high, low=low)).eval("hl_range"),
                                  A.Panel(**base, high=high, low=low).eval("hl_range"))
    with pytest.raises(ValueError, match="alpha_extras_unknown:volume"):
        A.Panel(**base, extras=dict(volume=high))
    with pytest.raises(ValueError, match="alpha_extras_shape:count"):
        A.Panel(**base, extras=dict(count=extras["count"][1:]))


def test_extra_family_templates_parse_are_canonical_and_evaluate():
    every = A.enumerate_expressions(fields=A.FIELDS)
    new = [x for x in every if x.family in A.EXTRA_FAMILIES]
    assert [sum(x.family == f for x in new) for f in A.EXTRA_FAMILIES] == [14, 15]
    flow_only = A.enumerate_expressions(fields=A.BASE_FIELDS + ("taker_imb",))
    assert {x.family for x in flow_only} == set(A.FAMILIES) | {"order_flow"} and len(flow_only) == 112 + 14
    data = V.synthetic(T=600, N=12, seed=4, gaps=False)
    pan = A.Panel(*data, extras=_flow(data[2], data[3]))
    doc = {(f, t): d for f, t, _, d in A.TEMPLATES}
    for x in new:
        node = A.parse(x.expr)
        assert A._text(A.canonical(x.expr)) == x.expr and A.canonical(node) == node
        assert A.depth(node) <= 2 and A.lookback(node) + A.ELIGIBILITY_HOURS <= 744
        read = A.fields_of(node)
        assert ("taker_imb" in read) == (x.family == "order_flow")
        assert x.family != "activity" or read & {"trade_size", "trades"}
        assert read <= {"ret_1h", "ret_24h", "taker_imb", "trade_size", "trades"} and len(doc[x.family, x.template]) > 30
        values = pan.eval(x.expr)[400:]                            # the synthetic panel has one coin with a gap
        assert np.isfinite(values).mean() > 0.8 and (np.nanstd(values, 1) > 0).all(), x.expr
    mirrored = A.enumerate_expressions(fields=A.FIELDS, both_signs=True)
    assert sum(x.family in A.EXTRA_FAMILIES for x in mirrored) == 2 * len(new)


def test_factory_screens_the_extra_families_and_leaves_the_old_ones_as_they_were():
    data = V.synthetic(T=1400, N=24, seed=2, gaps=False)
    extras = _flow(data[2], data[3])
    old = A.enumerate_expressions(30)
    new = [x for x in A.enumerate_expressions(fields=A.FIELDS) if x.family in A.EXTRA_FAMILIES]
    settings = dict(start=700, end=1399, rebalances=(24,), min_n=6, draws=19, seed=1)
    assert A.warmup_split(old + new, 700) == (old + new, []) and {x.family for x in old} == set(A.FAMILIES)
    rows = lambda out: [{k: v for k, v in r.items() if k != "attempt_id"} for r in out["rows"]]
    verdicts = lambda out: [{k: v for k, v in f.items() if k != "survives_fdr"} for f in out["families"]]
    arrays = lambda out: out["attempt"]["actual_evaluation"]["arrays"]
    plain = A.factory(*data, old, **settings)
    assert "wait_fields" not in plain and "wait_fields" not in plain["counts"]
    assert set(arrays(plain)) == {"clock", "open", "close", "quote_volume", "cost_known", "high", "low"}
    # the same questions on a panel that also carries extras: every result identical, another attempt
    fed = A.factory(*data, old, extras=extras, **settings)
    assert rows(fed) == rows(plain) and fed["families"] == plain["families"] and fed["counts"] == plain["counts"]
    assert fed["effective_ids"] == plain["effective_ids"] and len(plain["rows"]) == 30
    assert all(a["attempt_id"] != b["attempt_id"] for a, b in zip(plain["rows"], fed["rows"]))
    assert set(arrays(fed)) - set(arrays(plain)) == {"extra_quote_volume", "extra_count", "extra_taker_quote"}
    assert arrays(plain)["high"] is None and arrays(fed)["high"]["shape"] == [1400, 24]
    # with the extra families after them
    out = A.factory(*data, old + new, extras=extras, **settings)
    fam = {f["family"]: f for f in out["families"]}
    assert rows(out)[:30] == rows(plain) and verdicts(out)[:6] == verdicts(plain)
    assert [(f, fam[f]["status"], fam[f]["expressions"]) for f in A.EXTRA_FAMILIES] == [
        ("order_flow", "SCREENED", 14), ("activity", "SCREENED", 15)]
    for f in A.EXTRA_FAMILIES:
        assert fam[f]["verdict"] in ("BEATS", "NOT") and fam[f]["complete"] == fam[f]["accepted_coordinates"] > 5
    assert out["counts"]["screened"] == 8 and "wait_fields" not in out
    assert len({r["id"] for r in out["rows"]}) == 59 == out["counts"]["complete"]
    # the same request on a panel without extras: no error, the extra families wait and are not tested
    bare = A.factory(*data, old + new, **settings)
    fam = {f["family"]: f for f in bare["families"]}
    for family, missing, n in (("order_flow", ["taker_imb"], 14), ("activity", ["trade_size", "trades"], 15)):
        assert fam[family] == dict(family=family, expressions=0, accepted_coordinates=0, wait_fields=n, missing=missing,
                                   status="WAIT_FIELDS", verdict="UNKNOWN", p=None, survives_fdr=False)
    assert rows(bare) == rows(plain) and bare["families"][:6] == plain["families"]
    assert bare["effective_ids"] == plain["effective_ids"] and bare["fdr_power"] == plain["fdr_power"]
    assert bare["counts"] == dict(plain["counts"], families=8, wait_fields=29)
    assert [(w["expr"], w["family"]) for w in bare["wait_fields"]] == [(x.expr, x.family) for x in new]
    assert all(w["missing"] == sorted(A.fields_of(A.parse(w["expr"])) - set(A.BASE_FIELDS)) for w in bare["wait_fields"])
    json.dumps(A._clean(bare))
    # one input present, another absent; and a family that keeps its evaluable part
    mixed = [("neg(rvol_24h)", "volatility"), ("neg(ts_mean(hl_range,24))", "volatility"), ("neg(taker_imb)", "order_flow")]
    half = A.factory(*data, mixed, high=extras["high"], low=extras["low"], **settings)
    assert [(f["family"], f["status"], f["expressions"]) for f in half["families"]] == [
        ("volatility", "SCREENED", 2), ("order_flow", "WAIT_FIELDS", 0)]
    none = A.factory(*data, mixed, **settings)
    assert [(f["family"], f["status"], f["expressions"], f["wait_fields"], f["missing"]) for f in none["families"]] == [
        ("volatility", "SCREENED", 1, 1, ["hl_range"]), ("order_flow", "WAIT_FIELDS", 0, 1, ["taker_imb"])]
    assert [r["expr"] for r in none["rows"]] == ["neg(rvol_24h)"] and none["counts"]["wait_fields"] == 2
    with pytest.raises(ValueError, match="alpha_extras_unknown:volume"):
        A.factory(*data, mixed, extras=dict(volume=extras["count"]), **settings)


def test_cli_extended_fields_loads_the_extras_and_waits_for_an_input_the_panel_lacks(tmp_path):
    import continuing_plan as C
    import panel_from_pit as L
    root = _cli_root(tmp_path, "FlowFixture")
    args = ["--root", str(root), "--runtime", str(tmp_path), "--start", "2025-01-03T00:00:00Z",
            "--end", "2025-01-03T16:00:00Z", "--warmup-hours", "48", "--min-n", "2", "--draws", "3",
            "--rebalance", "4", "8"]                               # ends at the last settlement the archive proves
    real = L.load

    def high_low_only(*a, **kw):                                   # a source that has candles' range and no flow
        *head, more = real(*a, **kw)
        return (*head, {k: v for k, v in more.items() if k in ("high", "low")})

    with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
            mock.patch.object(C, "research_reserved_windows", return_value={}):
        with mock.patch.object(L, "load", wraps=real) as load:
            plain = _run(args)
        assert "extras" not in load.call_args.kwargs               # the default call is the call of before
        with mock.patch.object(L, "load", wraps=real) as load:
            wide = _run(args + ["--extended-fields"])
        assert load.call_args.kwargs["extras"] is True
        with mock.patch.object(L, "load", side_effect=high_low_only):
            waiting = _run(args + ["--extended-fields"])
    assert plain["expressions_planned"] == 112 and "extended_fields" not in plain and "wait_fields" not in plain
    assert plain["rows"] and {f["family"] for f in plain["families"]} <= set(A.FAMILIES)
    assert wide["expressions_planned"] == 144 and wide["extended_fields"] is True and wide["status"] == "SCREENED"
    fam = {f["family"]: f for f in wide["families"]}
    assert set(A.EXTRA_FAMILIES) <= set(fam) <= set(A.ALL_FAMILIES) and "wait_fields" not in wide
    ready = {f: sorted({r["expr"] for r in wide["rows"] if r["family"] == f}) for f in A.EXTRA_FAMILIES}
    assert ready == dict(activity=["ts_mean(trade_size,24)"], order_flow=[
        "neg(rank_mul(ret_1h,taker_imb))", "neg(taker_imb)", "neg(ts_rank(taker_imb,24))",
        "ts_mean(cs_rank(taker_imb),24)", "ts_mean(taker_imb,24)", "ts_mean(taker_imb,6)"])
    for f in A.EXTRA_FAMILIES:                                     # FlowFixture's columns differ by coin: real books
        assert fam[f]["status"] == "SCREENED" and fam[f]["complete"] > 0, fam[f]
    old_ids = {(r["expr"], r["rebalance"]): r["id"] for r in plain["rows"]}
    wide_ids = {(r["expr"], r["rebalance"]): r["id"] for r in wide["rows"]}
    assert old_ids and old_ids.items() <= wide_ids.items()         # the same question keeps its id
    assert any("hl_range" in e for e, _ in wide_ids) and not any("hl_range" in e for e, _ in old_ids)
    fam = {f["family"]: f for f in waiting["families"]}
    assert waiting["status"] == "SCREENED" and waiting["counts"]["wait_fields"] == 7
    assert [(fam[f]["status"], fam[f]["missing"]) for f in A.EXTRA_FAMILIES] == [
        ("WAIT_FIELDS", ["taker_imb"]), ("WAIT_FIELDS", ["trade_size"])]
    assert {(r["expr"], r["rebalance"]): r["id"] for r in waiting["rows"]}.items() <= wide_ids.items()
    assert any("hl_range" in r["expr"] for r in waiting["rows"])   # the input it does have is used


def test_impossible_extras_are_refused_at_the_panel_not_clipped():
    """GPT 6116213906: taker-buy quote volume above the bar's quote volume gave taker_imb up to 3.0."""
    base, extras = _tiny()
    high, low = base["close"] * 1.01, base["close"] * 0.99
    A.Panel(**base, high=high, low=low, extras=extras)            # the valid panel, every boundary included
    bad = []
    over = dict(extras, taker_quote=extras["taker_quote"].copy()); over["taker_quote"][2, 0] = 40.0 + 1e-9
    bad.append((dict(extras=over), "taker_above_quote_volume"))
    frac = dict(extras, count=extras["count"].copy()); frac["count"][3, 1] = 2.5
    bad.append((dict(extras=frac), "count_not_integer"))
    neg = dict(extras, quote_volume=extras["quote_volume"].copy()); neg["quote_volume"][4, 2] = -1.0
    bad.append((dict(extras=neg), "negative_or_infinite:quote_volume"))
    inf = dict(extras, count=extras["count"].copy()); inf["count"][0, 0] = np.inf
    bad.append((dict(extras=inf), "negative_or_infinite:count"))
    bad.append((dict(high=low, low=high), "low_above_high"))
    zero = low.copy(); zero[1, 1] = 0.0
    bad.append((dict(high=high, low=zero), "nonpositive_price:low"))
    idle = dict(extras, count=extras["count"].copy()); idle["count"][3, 1] = 0.0      # (8, 2, 0): GPT 6118869886
    bad.append((dict(extras=idle), "volume_without_trades"))
    for kw, rule in bad:
        with pytest.raises(ValueError, match="^alpha_extras_contract:%s$" % rule):
            A.Panel(**base, **kw)
    with pytest.raises(ValueError, match="^alpha_extras_contract:taker_above_quote_volume$"):
        A.factory(*(base[k] for k in ("ms", "opn", "close", "qvol", "funding")), [A.Alpha("taker_imb", "order_flow", "")],
                  start=1, end=5, rebalances=(24,), extras=over)


def _pumped(data, j=7, at=2500, hours=60, factor=2.6):
    """Coin j rises `factor`x over `hours` inside one weekly period, then gives part back."""
    ms, opn, close, qvol, funding = data[:5]
    opn, close = opn.copy(), close.copy()
    path = np.r_[np.linspace(0, np.log(factor), hours),
                 np.full(opn.shape[0] - at - hours, np.log(factor) - np.log(1.5))]
    close[at:, j] *= np.exp(path)
    opn[at + 1:, j] *= np.exp(path[:-1])
    return ms, opn, close, qvol, funding


@pytest.mark.parametrize("seed", [12, 13])
def test_unverified_doubling_in_a_week_remains_unknown(seed):
    # The pump changes the contract series alone. It supplies no original settlement mark evidence.
    kw = dict(start=800, rebalances=(168,), q=0.2, min_n=6, capital=600.0, fee_bps=5.0, draws=39, seed=2)
    clean = V.synthetic(T=4000, N=30, seed=seed, drift_signal=0.004, gaps=False)
    out = {name: A.factory(*data, MOMENTUM + NOISE, end=3999, early_not=False, **kw)
           for name, data in (("clean", clean), ("pumped", _pumped(clean)))}
    fam = {name: {f["family"]: f for f in o["families"]} for name, o in out.items()}
    assert fam["clean"]["momentum"]["verdict"] == "BEATS"
    assert fam["pumped"]["momentum"]["verdict"] == "UNKNOWN"
    assert any(r["status"] == "INCOMPLETE" for r in out["pumped"]["rows"])
    assert not any(r.get("liquidated_legs") for r in out["pumped"]["rows"])
    assert len(out["pumped"]["effective_ids"]) < len(out["clean"]["effective_ids"]) == 5
    # the turnover model still has no average entry for a carried short: it keeps the old UNKNOWN
    turn = A.factory(*_pumped(clean), MOMENTUM + NOISE, end=3999, early_not=False, fees="turnover", **kw)
    assert any(r["status"] == "INCOMPLETE" for r in turn["rows"])


def test_engine_equals_run_when_shorts_liquidate_in_observed_and_relabelled_books():
    data = _pumped(V.synthetic(T=1500, N=18, seed=12, gaps=False), j=4, at=700, hours=30, factor=2.4)
    ms, opn, close, qvol, funding = data
    # Add one synthetic point with verified settlement provenance.
    ts, rates, marks = funding[4]
    funding[4] = (np.r_[ts, ms[705] + 1], np.r_[rates, 0.], np.r_[marks, 3 * opn[636, 4]])
    kw = dict(start=300, end=1499, capital=600.0, fee_bps=10.0, verified_settlement_marks=True)
    pan = A.Panel(ms, opn, close, qvol, funding)
    ok = V.eligible(opn, qvol)
    rng = np.random.default_rng(5)
    keys = [rng.random(opn.shape) for _ in range(12)]
    seen = 0
    for expr in ("ret_24h", "neg(ret_24h)", "ts_mean(ret_1h,72)", "neg(ts_rank(log_qvol,24))"):
        sig = np.array(pan.eval(expr))
        for R in (24, 168):
            book = A.Book(ms, opn, ok, funding, None, R=R, q=1 / 3, start=kw["start"], end=kw["end"], min_n=5,
                          capital=600.0, fee_bps=10.0, verified_settlement_marks=True)
            kr = np.stack([np.argsort(np.argsort(k[book.rows], 1), 1) for k in keys]).astype(np.int16)
            res = book.run(sig[book.rows], kr)
            for b, k in enumerate(keys):
                bounds = {}
                net = V.run(ms, opn, close, qvol, funding, kind=None, L=None, skip=None, R=R, q=1 / 3, min_n=5,
                            sig=sig, keys=k, bounds=bounds, **kw)
                assert bool(res["incomplete"][b]) == (net[0] is None)
                assert res["periods"][b] == net[3] and res["unknown"][b] == net[4] and res["legs"][b] == net[2]
                assert res["liquidated"][b] == bounds["liquidated_legs"]
                if net[0] is not None:
                    assert math.isclose(res["net"][b], net[0], rel_tol=1e-9, abs_tol=1e-9)
                    assert math.isclose(res["net_high"][b], bounds["net_high"], rel_tol=1e-9, abs_tol=1e-9)
                    assert res["net"][b] <= res["net_high"][b]
                seen += bounds["liquidated_legs"] > 0
    assert seen                                                # the case exercised a liquidation at least once


def test_engine_equals_run_on_the_cash_after_liquidation_counterexample():
    # Main 6118761280 on #959, both directions, observed book and every relabelling of the two coins
    from test_vec_panel_screen import _liquidated_after
    for rates, want in (((0.01, 0.01), "INCOMPLETE"), ((-0.01, 0.0), "COMPLETE")):
        ms, opn, close, qvol, fund = _liquidated_after(*rates)
        sig = np.tile([0.0, 1.0], (opn.shape[0], 1))             # long coin 1, short coin 0
        kw = dict(start=30, end=80, capital=600.0, fee_bps=5.0, verified_settlement_marks=True)
        book = A.Book(ms, opn, V.eligible(opn, qvol), fund, None, R=50, q=.5, min_n=2, **kw)
        keys = [np.tile(k, (opn.shape[0], 1)) for k in ([0.1, 0.9], [0.9, 0.1])]
        kr = np.stack([np.argsort(np.argsort(k[book.rows], 1), 1) for k in keys]).astype(np.int16)
        res = book.run(sig[book.rows], kr)
        obs = book.run(sig[book.rows])
        assert _status(obs) == want
        for b, k in enumerate(keys):
            bounds = {}
            net = V.run(ms, opn, close, qvol, fund, kind=None, L=None, skip=None, R=50, q=.5, min_n=2, sig=sig,
                        keys=k, bounds=bounds, **kw)
            assert bool(res["incomplete"][b]) == (net[0] is None)
            assert res["unknown"][b] == net[4] and res["liquidated"][b] == bounds["liquidated_legs"]
            if net[0] is not None:
                assert math.isclose(res["net"][b], net[0], rel_tol=1e-12)


def _status(res):
    return A._status(res)


def test_books_do_not_depend_on_the_row_the_panel_starts_on():
    # Recursive (start-length) check, #949: the live panel and the coarse/fine runs load different history
    # starts. With a prefix sum shifted by each column's first finite value, ts_mean of a discrete score
    # (sign, cs_rank: values k/d) moved by one ulp with the start, and the tie at the quantile edge picked a
    # different coin: on main 14-18 of 282 expressions flipped 0.8-1.1% of their books on these panels.
    p, cut, warm = _panel(T=900, N=30, seed=7), 150, 400
    ms = p["ms"][cut]
    q = {k: v[cut:] for k, v in p.items() if isinstance(v, np.ndarray)}
    q["funding"] = [(e[e >= ms], r[e >= ms], m[e >= ms]) for e, r, m in p["funding"]]
    full, late, ok = _mk(p), _mk(q), V.eligible(p["opn"], p["qvol"])
    flipped, checked = [], 0
    for a in A.enumerate_expressions(fields=set(A.FIELDS), both_signs=True):
        node = A.parse(a.expr)
        if A.lookback(node) + 168 > warm:
            continue
        x, y = full.eval(node), late.eval(node)
        for r in range(cut + warm, p["ms"].size - 1, 24):
            one, two = V.book(x[r], ok[r], 0.2, 6), V.book(y[r - cut], ok[r], 0.2, 6)
            checked += 1
            if (one is None) != (two is None) or (one is not None and
                                                  any(not np.array_equal(i, j) for i, j in zip(one, two))):
                flipped.append((a.expr, r))
    assert checked > 3000 and flipped == []


def test_a_far_first_value_does_not_make_a_later_window_flat():
    # Main 7441386432 on #1115: a first finite value of 1e6 used to scale the flatness test, so the window
    # 1..6 counted as flat and returned its last row (6.0) instead of the mean, but only on the longer panel.
    x = np.array([[1e6], [1.], [2.], [3.], [4.], [5.], [6.]])
    assert A.ts_mean(x, 6)[-1, 0] == A.ts_mean(x[1:], 6)[-1, 0] == 3.5
