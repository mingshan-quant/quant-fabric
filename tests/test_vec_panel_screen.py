"""Panel screen: literal-loop equality plus the review counterexamples on #840."""

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vec_panel_screen as v  # noqa: E402

H = v.HOUR


def literal(ms, opn, close, qvol, funding, kind, L, skip, R, q, start, end, capital, fee_bps, min_n=6):
    T, N = opn.shape
    fee, equity, unknown, known = fee_bps / 1e4, float(capital), 0, 0.0
    for r in range(start, end - R + 1, R):
        if equity <= 0:
            break
        x, cand = r + R, []
        for j in range(N):
            if not math.isfinite(opn[r, j]) or r < 24:
                continue
            if not all(math.isfinite(qvol[t, j]) and qvol[t, j] > 0 for t in range(r - 24, r)):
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
                ev, rate, _ = funding[j]
                vals = [rt for t, rt in zip(ev, rate) if ms[r] - L * H <= t < ms[r]]
                if not vals:
                    continue
                s = -sum(vals)
            cand.append((s, j))
        if len(cand) < max(min_n, 2):
            continue
        if max(z[0] for z in cand) == min(z[0] for z in cand):
            continue
        k = max(1, int(np.floor(len(cand) * q)))
        if 2 * k > len(cand):
            continue
        longs = [j for _, j in sorted(cand, key=lambda z: (-z[0], z[1]))[:k]]
        shorts = [j for _, j in sorted((z for z in cand if z[1] not in longs), key=lambda z: (z[0], z[1]))[:k]]
        net = 0.0
        for group, side in ((longs, 1.0), (shorts, -1.0)):
            for j in group:
                p0, p1 = opn[r, j], opn[x, j]
                if not math.isfinite(p1):
                    unknown += 1
                    continue
                qty = equity * .98 / (1 + fee) / 2 / len(group) / p0
                ev, rate, mark = funding[j]
                f = sum(rt * mk for t, rt, mk in zip(ev, rate, mark) if ms[r] < t <= ms[x])
                net += side * qty * (p1 - p0) - fee * qty * (p0 + p1) - side * qty * f
        if unknown:
            return None, known + net, unknown
        known += net
        equity += net
    return equity - capital, known, unknown


import pytest


@pytest.mark.parametrize("gaps", [False, True])
def test_panel_equals_literal(gaps):
    data = v.synthetic(T=1400, N=22, seed=5, gaps=gaps)
    cases = [("mom", 24, 0, 24, 0.2), ("mom", 168, 24, 168, 1 / 3), ("rev", 72, 0, 24, 0.2),
             ("carry", 72, 0, 24, 0.2), ("carry", 168, 0, 168, 1 / 3)]
    kw = dict(start=400, end=1399, capital=600.0, fee_bps=15.0)
    res = v.screen(*data, cases, **kw)
    for c, r in zip(cases, res):
        want, known, unknown = literal(*data, *c, **kw)
        assert r["periods"] > 0, c
        assert r["unknown_legs"] == unknown, c
        assert (r["net_usdt"] is None) == (want is None), c
        if want is not None:
            assert math.isclose(r["net_usdt"], want, rel_tol=1e-9, abs_tol=1e-7), (c, r["net_usdt"], want)
        assert math.isclose(r["known_net_usdt"], known, rel_tol=1e-9, abs_tol=1e-7), c
        assert gaps or r["status"] == "COMPLETE", c


def _two_coins(T=80):
    ms = np.arange(T, dtype=np.int64) * H
    opn = np.full((T, 2), 100.0)
    close = opn.copy()
    qvol = np.ones((T, 2))
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    return ms, opn, close, qvol, [empty, empty]


def test_equity_is_not_refilled_after_loss():
    ms, opn, close, qvol, fund = _two_coins()
    close[:30, 0], close[:30, 1], close[24] = 90.0, 110.0, 100.0   # coin 1 strong -> long 1, short 0
    opn[40:, 1], opn[40:, 0] = 10.0, 190.0           # period 1: both legs lose 270 of 300
    close[39, 1] = 105.0                              # period 2: long coin 1 again
    opn[50:, 1] = 20.0                                # period 2: long doubles
    res = v.screen(ms, opn, close, qvol, fund, [("mom", 5, 0, 10, 0.5)], start=30, end=79,
                   capital=600.0, fee_bps=0.0, min_n=2)[0]
    # The second long can use only its share of 70.8 after the first loss.
    assert math.isclose(res["net_usdt"], -494.508), res
    assert res["periods"] == 2 and not res["ruined"]      # periods 3-4 tie on every score -> no book


def test_missing_exit_price_is_unknown_not_filled_from_earlier_close():
    ms, opn, close, qvol, fund = _two_coins()
    close[:30, 1], close[24] = 110.0, 100.0
    opn[40, 1] = np.nan                               # halted at the exit bar, back at bar 41
    close[39, 1] = 125.0
    res = v.screen(ms, opn, close, qvol, fund, [("mom", 5, 0, 10, 0.5)], start=30, end=41,
                   capital=600.0, fee_bps=0.0, min_n=2)[0]
    assert res["unknown_legs"] == 1 and res["net_usdt"] is None and res["status"] == "INCOMPLETE"


def test_carry_signal_ignores_settlement_after_decision_open():
    ms, opn, close, qvol, _ = _two_coins()
    r = 40
    early = np.array([ms[r] - 8 * H]), np.array([0.0010]), np.array([100.0])
    # coin 0's settlement lands 8 ms after the decision open: unknowable at ms[r]
    late = np.array([ms[r] - 8 * H, ms[r] + 8]), np.array([0.0001, 0.0200]), np.array([100.0, 145.93])
    s = v.signal("carry", 24, 0, ms, close, [late, early])
    assert s[r, 0] > s[r, 1]                          # coin 0 still the lower trailing funding
    # and the late event is charged at its own mark to a leg held over it
    res = v.screen(ms, opn, close, qvol, [late, early], [("carry", 24, 0, 8, 0.5)], start=r, end=48,
                   capital=600.0, fee_bps=0.0, min_n=2)[0]
    assert math.isclose(res["net_usdt"], -(294 / 100.0) * 0.02 * 145.93)


def test_cash_reserves_opening_fee_and_checks_ordered_funding():
    ms, opn, close, qvol, _ = _two_coins()
    close[29, 1] = 110.0
    r = 30
    # The long pays and the short receives at the same sampled instant.
    when = ms[r] + 123
    same_clock = [(np.array([when]), np.array([.06]), np.array([100.0])) for _ in (0, 1)]
    kw = dict(start=r, end=40, capital=600.0, fee_bps=35, min_n=2)
    grid = [("mom", 5, 0, 10, .5)]
    row = v.screen(ms, opn, close, qvol, same_clock, grid, **kw)[0]
    gross = 600 * .98 / 1.0035
    assert math.isclose(gross * 1.0035 + 12, 600)
    assert row["status"] == "COMPLETE" and math.isclose(row["net_usdt"], -gross * .0035 * 2)
    # One millisecond later, the short's credit cannot pay a prior debit.
    late_credit = [(np.array([when + 1]), *same_clock[0][1:]), same_clock[1]]
    row = v.screen(ms, opn, close, qvol, late_credit, grid, **kw)[0]
    assert row["status"] == "INCOMPLETE" and row["unknown_legs"] == 2
    assert not v.null_draws_cannot_be_unknown(ms, opn, close, qvol, late_credit, grid, **kw)


def test_short_mark_at_twice_entry_is_liquidated_even_if_the_exit_recovers():
    ms, opn, close, qvol, fund = _two_coins()
    close[29, 1] = 110.0
    fund[0] = (np.array([ms[31] + 3]), np.array([0.0]), np.array([202.15]))
    args = (ms, opn, close, qvol, fund, [("mom", 5, 0, 10, .5)])
    kw = dict(start=30, end=40, capital=600.0, fee_bps=35, min_n=2, verified_settlement_marks=True)
    row = v.screen(*args, **kw)[0]
    fee, w = .0035, 600 * .98 / 1.0035 / 2
    # the short loses its isolated margin and entry fee, though its exit open is back at 100; the flat long
    # pays both fees; zero funding: both ends of the bound are the same number
    assert row["status"] == "COMPLETE" and row["liquidated_legs"] == 1 and row["unknown_legs"] == 0
    assert math.isclose(row["net_usdt"], -w * (1 + 3 * fee), rel_tol=1e-12) and row["net_usdt_high"] == row["net_usdt"]
    assert not v.null_draws_cannot_be_unknown(*args, **kw)     # no early stop while a short can liquidate
    fund[0] = (np.array([ms[30]]), *fund[0][1:])  # Settlement precedes the new entry.
    assert v.screen(*args, **kw)[0]["status"] == "COMPLETE"


def test_duplicate_hypothesis_leaves_null_unchanged():
    data = v.synthetic(T=600, N=8, seed=7)
    grid = [("mom", 24, 0, 24, 0.25)]
    kw = dict(start=168, end=599, capital=600.0, fee_bps=5.0)
    x = v.family_max_null(*data, grid, draws=16, seed=123, **kw)
    y = v.family_max_null(*data, grid * 2, draws=16, seed=123, **kw)
    assert x == y


def test_planted_momentum_keeps_unverified_price_crosses_unknown():
    # The stronger synthetic drift crosses the price proxy. These arrays have no verified mark source.
    grid = [("mom", L, 0, 168, 0.2) for L in (168, 336)] + [("rev", 168, 0, 168, 0.2)]
    kw = dict(start=800, capital=600.0, fee_bps=5.0)
    for drift, expect in ((0.004, "UNKNOWN"), (0.002, "BEATS"), (0.0, "NOT")):
        data = v.synthetic(T=5000, N=40, seed=11, drift_signal=drift, gaps=False)
        rows = v.screen(*data, grid, end=4999, **kw)
        null = v.family_max_null(*data, grid, draws=40, seed=2, end=4999, **kw)
        assert v.family_verdict(rows, null)[0] == expect, drift
        assert not any(r.get("liquidated_legs") for r in rows)
        assert any(r["status"] == "INCOMPLETE" for r in rows) == (drift == 0.004)


def test_unknown_leg_stops_account_path_and_family_verdict():
    # GPT review 2026-11-28 21:59 on #840: an unpriced long must not free its capital
    ms = np.arange(80, dtype=np.int64) * H
    opn = np.full((80, 2), 100.0)
    close, qvol = opn.copy(), np.ones((80, 2))
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    close[29] = [90.0, 110.0]
    opn[40] = [80.0, np.nan]
    close[49] = [90.0, 110.0]
    opn[60] = [90.0, 110.0]
    grid = [("mom", 5, 0, 10, 0.5), ("mom", 5, 0, 20, 0.5)]
    rows = v.screen(ms, opn, close, qvol, [empty, empty], grid, start=30, end=61,
                    capital=600.0, fee_bps=0.0, min_n=2)
    assert rows[0]["status"] == "INCOMPLETE" and rows[0]["net_usdt"] is None
    assert math.isclose(rows[0]["known_net_usdt"], 58.8) and rows[0]["periods"] == 1
    assert v.family_verdict(rows, [0.0] * 20)[0] == "UNKNOWN"


def test_carry_ranks_by_cumulative_rate_across_settlement_clocks():
    # Main 6098002533: XLM 3 events mean -0.0000428 sum -0.0001285; WIF 6 events mean -0.0000355 sum -0.0002130
    ms, opn, close, qvol, _ = _two_coins()
    r = 40
    xlm = (ms[r] - np.array([24, 16, 8]) * H, np.array([-0.0000428367] * 3), np.full(3, 100.0))
    wif = (ms[r] - np.array([24, 20, 16, 12, 8, 4]) * H, np.full(6, -0.00021303 / 6), np.full(6, 100.0))
    s = v.signal("carry", 24, 0, ms, close, [xlm, wif])
    assert s[r, 1] > s[r, 0]            # WIF has the lower cumulative rate -> ranks as the long


def test_book_ties_follow_native_argmax_argmin():
    # GPT 7243004077 on #840: native QFHistoricalPanel uses argmax/argmin (first tie) and no target when all tie
    ok = np.ones(3, dtype=bool)
    for score, want in (([.1, .1, 0.], ([0], [2])), ([0., 0., 0.], None), ([.1, .2, .3], ([2], [0])),
                        ([.3, .1, .1], ([0], [1]))):
        got = v.book(np.array(score), ok, 1 / 3, 3)
        if want is None:
            assert got is None
        else:
            assert [list(x) for x in got] == [want[0], want[1]], (score, got)


def test_book_sides_disjoint_when_a_tie_group_straddles_both_edges():
    # GPT 6099364652 on #840: 10 coins, one big tie group, q=.2 and 1/3 put coin 1 (and 2) on both sides
    s, ok = np.array([0., 1, 1, 1, 1, 1, 1, 1, 1, 2]), np.ones(10, dtype=bool)
    for q, want in ((.2, ([9, 1], [0, 2])), (1 / 3, ([9, 1, 2], [0, 3, 4]))):
        longs, shorts = v.book(s, ok, q, 10)
        assert [list(longs), list(shorts)] == [want[0], want[1]], (q, longs, shorts)
        assert not set(longs) & set(shorts)
    assert v.book(s, ok, .6, 10) is None      # 2k > n: refuse rather than overlap


def test_book_disjoint_random_ties_match_literal_rule():
    rng = np.random.default_rng(7)
    for _ in range(500):
        n = int(rng.integers(2, 14))
        s = rng.integers(0, 3, n).astype(float)
        ok = rng.random(n) > .2
        for q in (.2, 1 / 3, .5):
            got = v.book(s, ok, q, 2)
            cand = [(s[j], j) for j in range(n) if ok[j]]
            if len(cand) < 2 or max(c[0] for c in cand) == min(c[0] for c in cand):
                assert got is None
                continue
            k = max(1, int(np.floor(len(cand) * q)))
            if 2 * k > len(cand):
                assert got is None
                continue
            longs = [j for _, j in sorted(cand, key=lambda z: (-z[0], z[1]))[:k]]
            shorts = [j for _, j in sorted((z for z in cand if z[1] not in longs), key=lambda z: (z[0], z[1]))[:k]]
            assert [list(got[0]), list(got[1])] == [longs, shorts]
            assert not set(got[0]) & set(got[1])


def test_family_verdict_uses_rank_p_value_with_ties_against_observation():
    rows = lambda b: [dict(net_usdt=b, status="COMPLETE")]
    null = [float(i) for i in range(20)]                       # B = 20
    assert v.family_verdict(rows(18.5), null) == ("NOT", 2 / 21)   # old cut=18 said BEATS
    assert v.family_verdict(rows(19.0), null) == ("NOT", 2 / 21)   # tie counts against
    assert v.family_verdict(rows(20.0), null) == ("BEATS", 1 / 21)
    assert v.family_verdict(rows(1.0), [0.0]) == ("NOT", 0.5)      # B=1 can never be significant
    assert v.family_verdict(rows(1e9), [0.0] * 18)[0] == "NOT"     # 1/19 > .05
    assert v.family_verdict(rows(1e9), [0.0] * 19)[0] == "BEATS"   # 1/20 == .05
    idle = [dict(net_usdt=0.0, status="NO_REBALANCE")]
    assert v.family_verdict(idle, [0.0] * 19) == ("UNKNOWN", None)  # zero rebalances are never ranked


def _scripted(monkeypatch, maxima, provable):
    """Each null draw returns the next scripted family max (None = UNKNOWN draw)."""
    it = iter(maxima)

    def fake_screen(*a, keys=None, **k):
        m = next(it)
        return [dict(net_usdt=m, status="COMPLETE")]
    monkeypatch.setattr(v, "screen", fake_screen)
    monkeypatch.setattr(v, "null_draws_cannot_be_unknown", lambda *a, **k: provable)
    obs = [dict(net_usdt=10.0, status="COMPLETE")]
    z = np.zeros((2, 1))
    return v.family_verdict_early_not(None, z, z, z, [], [], obs, draws=len(maxima), seed=1)


def test_early_not_keeps_full_null_decision_on_main_counterexamples(monkeypatch):
    # Main 7251455675: B=199, first three exceed -> full p=4/200=.02 BEATS; never decided early
    r = _scripted(monkeypatch, [11.0] * 3 + [0.0] * 196, provable=True)
    assert (r["verdict"], r["p"], r["draws_used"], r["early"]) == ("BEATS", 0.02, 199, False)
    # first exceedance at draw 20, then 12 more -> full p=14/200=.07 NOT; may stop once h=10
    r = _scripted(monkeypatch, [0.0] * 19 + [11.0] * 13 + [0.0] * 167, provable=True)
    assert r["verdict"] == "NOT" and r["early"] and r["draws_used"] == 29
    assert r["p_low"] <= 14 / 200 <= r["p_high"] and r["p_low"] > 0.05
    # fixed-B critical edge: h=9 -> p=10/200=.05 BEATS (not early); h=10 -> .055 NOT
    r = _scripted(monkeypatch, [10.0] * 9 + [0.0] * 190, provable=True)     # ties count against
    assert (r["verdict"], r["p"], r["early"]) == ("BEATS", 0.05, False)
    r = _scripted(monkeypatch, [10.0] * 10 + [0.0] * 189, provable=True)
    assert r["verdict"] == "NOT" and r["early"] and r["draws_used"] == 10


def test_early_not_never_hides_a_later_unknown_draw(monkeypatch):
    seq = [11.0] * 10 + [None] + [0.0] * 188
    r = _scripted(monkeypatch, seq, provable=False)        # cannot prove -> full path
    assert (r["verdict"], r["draws_used"], r["early"]) == ("UNKNOWN", 199, False)
    full = v.family_verdict([dict(net_usdt=10.0, status="COMPLETE")], seq)
    assert full == ("UNKNOWN", None)
    assert r["incomplete_null"] == dict(draws=199, unknown_draws=1, known_exceedances=10,
        p_lower=11 / 200, p_upper=12 / 200, alpha=0.05, excludes_promotion=True)


def test_unknown_null_at_the_cutoff_does_not_exclude_promotion(monkeypatch):
    r = _scripted(monkeypatch, [11.0] + [None] * 19 + [0.0] * 19, provable=False)
    assert (r["verdict"], r["p"], r["p_low"]) == ("UNKNOWN", None, None)
    assert r["incomplete_null"] == dict(draws=39, unknown_draws=19, known_exceedances=1,
        p_lower=0.05, p_upper=0.525, alpha=0.05, excludes_promotion=False)


@pytest.mark.parametrize("gaps", [False, True])
@pytest.mark.parametrize("drift", [0.0, 0.002])
def test_early_not_matches_full_null_on_synthetic_panels(gaps, drift):
    grid = [("mom", L, 0, 24, 0.2) for L in (24, 72)]
    data = v.synthetic(T=2500, N=24, drift_signal=drift, gaps=gaps)
    kw = dict(start=400, end=data[1].shape[0] - 1, capital=600, fee_bps=15)
    rows = v.screen(*data, grid, **kw)
    full = v.family_verdict(rows, v.family_max_null(*data, grid, draws=39, seed=1, **kw))
    r = v.family_verdict_early_not(*data, grid, rows, draws=39, seed=1, **kw)
    assert r["verdict"] == full[0]
    if not r["early"]:
        assert r["p"] == full[1]
    else:
        assert r["p_low"] <= full[1] <= r["p_high"]


def test_unpriced_exit_of_an_unbooked_eligible_coin_blocks_early_stop():
    grid = [("mom", 24, 0, 24, 0.2)]
    ms, opn, close, qvol, funding = v.synthetic(T=1500, N=24, gaps=False)
    kw = dict(start=400, end=opn.shape[0] - 1, capital=600, fee_bps=15)
    assert v.null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, **kw)
    rows = v.screen(ms, opn, close, qvol, funding, grid, **kw)
    sig = v.signal("mom", 24, 0, ms, close, funding)
    ok = v.eligible(opn, qvol)
    r0 = 400 + 24 * 10
    longs, shorts = v.book(sig[r0], ok[r0], 0.2, 6)
    idx = np.flatnonzero(ok[r0] & np.isfinite(sig[r0]))
    j = [c for c in idx if c not in set(longs) | set(shorts)][0]    # eligible, not booked by the observation
    opn = opn.copy()
    opn[r0 + 24, j] = np.nan
    assert not v.null_draws_cannot_be_unknown(ms, opn, close, qvol, funding, grid, **kw)
    rows = v.screen(ms, opn, close, qvol, funding, grid, **kw)
    full = v.family_verdict(rows, v.family_max_null(ms, opn, close, qvol, funding, grid, draws=39, seed=1, **kw))
    r = v.family_verdict_early_not(ms, opn, close, qvol, funding, grid, rows, draws=39, seed=1, **kw)
    assert not r["early"] and (r["verdict"], r["p"]) == full


# ---------------------------------------------------------------------------------------------------------
# Fee model: "full_rotation" (default, must not move) and "turnover" (fees on traded quantity only).

# Both pinned on origin/main e5bc694f, before the option existed.
GOLDEN_EXECUTION_MODEL = ('{"version": "isolated_1x_cash_reserve_v3", "cash_reserve_fraction": 0.02, '
                          '"risk_prices": "TRADE_OPEN_PROXY_AND_SETTLEMENT_MARK_SOURCES", '
                          '"funding_cash": "NET_AT_RAW_SETTLEMENT_MILLISECOND", '
                          '"liquidation": "VERIFIED_SETTLEMENT_MARK_2X_SIMULATED_BANKRUPTCY_BOUNDS"}')
GOLDEN_NULL = [52.85866240635835, 36.79370411761681, -70.40434752481804, 5.866534655268879, -65.51929515171003]
CELLS = [("mom", 24, 0, 24, 0.2), ("rev", 72, 0, 24, 1 / 3), ("mom", 168, 24, 168, 0.2), ("carry", 72, 0, 24, 0.2),
         ("rev", 24, 0, 48, 0.2)]


def test_default_fee_model_is_full_rotation_and_did_not_move():
    import json
    assert json.dumps(v.EXECUTION_MODEL) == GOLDEN_EXECUTION_MODEL      # other code hashes it
    grid = [("mom", 24, 0, 24, 0.2), ("mom", 168, 24, 168, 1 / 3)]
    kw = dict(start=400, end=1399, capital=600.0, fee_bps=15.0)
    for gaps in (True, False):
        data = v.synthetic(T=1400, N=22, seed=5, gaps=gaps)
        plain = v.screen(*data, CELLS, trace=True, **kw)
        assert plain == v.screen(*data, CELLS, trace=True, fees="full_rotation", **kw)       # bit for bit
        assert plain != v.screen(*data, CELLS, trace=True, fees="turnover", **kw)
    null = v.family_max_null(*data, grid, draws=5, seed=3, **kw)
    assert null == v.family_max_null(*data, grid, draws=5, seed=3, fees="full_rotation", **kw)
    assert len(null) == len(GOLDEN_NULL) and all(math.isclose(a, b, rel_tol=1e-9) for a, b in zip(null, GOLDEN_NULL))
    with pytest.raises(ValueError, match="panel_fee_model_unknown:rotation"):
        v.screen(*data, grid, fees="rotation", **kw)


def _books(data, cell, start, end, min_n=6):
    ms, opn, close, qvol, funding = data
    kind, L, skip, R, q = cell
    sig, ok = v.signal(kind, L, skip, ms, close, funding), v.eligible(opn, qvol)
    rows = range(start, end - R + 1, R)
    return rows, [v.book(sig[r], ok[r], q, min_n) for r in rows]


def _continued(books):
    """Entry legs that the period before held on the same side."""
    return sum(len(set(a[0]) & set(b[0])) + len(set(a[1]) & set(b[1]))
               for a, b in zip(books, books[1:]) if a is not None and b is not None)


def _ledger(ms, opn, funding, books, rows, R, capital, fee_bps):
    """Independent oracle for fees="turnover": a position ledger with no notion of a period's fee.

    It holds one signed quantity per coin and, for a short, the lowest rebalance open since the position was
    opened. At each rebalance open it closes what the new book does not keep on the same side, and also every
    kept short whose open is above that low (re-margin: it is reopened below as a new position). It then sizes
    every leg on the equity left after those closes (same 2% reserve and opening-fee allowance as the screen),
    trades only target - held, and pays the fee on the traded notional; between opens the held quantities earn
    the price move and pay funding. Everything is closed after the last period.
    Returns (net, fees paid, positions carried across a boundary).
    """
    fee = fee_bps / 1e4
    equity, held, low, fees, carried, x = float(capital), {}, {}, 0.0, 0, None

    def trade(j, target, price):
        nonlocal equity, fees
        cost = fee * price * abs(target - held.get(j, 0.0))
        equity -= cost
        fees += cost
        if target:
            held[j] = target
        else:
            held.pop(j, None)
            low.pop(j, None)

    for r, b in zip(rows, books):
        want = {} if b is None else {**{int(j): 1.0 for j in b[0]}, **{int(j): -1.0 for j in b[1]}}
        for j in list(held):
            if want.get(j) != math.copysign(1.0, held[j]) or (held[j] < 0 and opn[r, j] > low[j]):
                trade(j, 0.0, opn[r, j])
        if b is None:
            continue
        carried += len(held)
        notional = equity * .98 / (1 + fee) / 2 / len(b[0])
        # Independent cash ledger: debit each actual trade and see whether the
        # remaining cash covers 1x margin and the original funding reserve.
        def affordable(w):
            cost = sum(fee * abs(side * w - held.get(j, 0.0) * opn[r, j]) for j, side in want.items())
            return len(want) * w + cost <= .98 * equity

        if held and not affordable(notional):
            lo, hi = 0.0, notional
            for _ in range(60):
                mid = (lo + hi) / 2
                if affordable(mid):
                    lo = mid
                else:
                    hi = mid
            notional = lo
        for j, side in want.items():
            trade(j, side * notional / opn[r, j], opn[r, j])
            if side < 0:
                low[j] = min(low.get(j, math.inf), opn[r, j])
        x = r + R
        for j, qty in held.items():
            ev, rate, mark = funding[j]
            paid = sum(rt * mk for t, rt, mk in zip(ev, rate, mark) if ms[r] < t <= ms[x])
            equity += qty * (opn[x, j] - opn[r, j]) - qty * paid
    for j in list(held):
        trade(j, 0.0, opn[x, j])
    return equity - capital, fees, carried


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_turnover_equals_an_independent_position_ledger(seed):
    T = 1400
    data = v.synthetic(T=T, N=14 + 3 * seed, seed=seed, gaps=False)
    ms, opn, _, _, funding = data
    kept = same_side = 0
    for fee_bps in (5.0, 35.0):
        kw = dict(start=400, end=T - 1, capital=600.0, fee_bps=fee_bps)
        for cell, row in zip(CELLS, v.screen(*data, CELLS, fees="turnover", **kw)):
            rows, books = _books(data, cell, 400, T - 1)
            want, fees, carried = _ledger(ms, opn, funding, books, rows, cell[3], 600.0, fee_bps)
            assert row["status"] == "COMPLETE" and not row["ruined"], (cell, row)
            assert math.isclose(row["net_usdt"], want, rel_tol=1e-9), (cell, fee_bps, row["net_usdt"], want)
            stats = {}
            net = v.run(*data, **dict(zip(("kind", "L", "skip", "R", "q"), cell)), fees="turnover", stats=stats, **kw)
            assert net[0] == row["net_usdt"] and net[2] == row["legs"]
            assert math.isclose(stats["fees_usdt"], fees, rel_tol=1e-9)
            assert 0 < stats["continued_legs"] == carried <= _continued(books)
            kept, same_side = kept + carried, same_side + _continued(books)
    assert kept < .9 * same_side                               # a good part of the same-side shorts re-margined


def test_turnover_equals_full_rotation_when_no_leg_continues():
    ms, opn, close, _, funding = v.synthetic(T=900, N=12, seed=4, gaps=False)
    qvol = np.ones_like(opn)                                   # every coin eligible: all twelve are booked
    rows = range(400, 899 - 24 + 1, 24)
    sig = np.zeros(opn.shape)
    for i, r in enumerate(rows):
        sig[r] = np.arange(12.0) * (-1) ** i                   # every coin changes side at every rebalance
    kw = dict(kind=None, L=None, skip=None, R=24, q=.5, start=400, end=899, capital=600.0, fee_bps=35.0, sig=sig)
    paid, stats = {}, {}
    full = v.run(ms, opn, close, qvol, funding, stats=paid, **kw)
    turn = v.run(ms, opn, close, qvol, funding, fees="turnover", stats=stats, **kw)
    assert stats["continued_legs"] == 0 and turn[2:] == full[2:] == (12 * len(rows), len(rows), 0, False)
    assert math.isclose(turn[0], full[0], rel_tol=1e-12) and math.isclose(stats["fees_usdt"], paid["fees_usdt"])
    want, fees, carried = _ledger(ms, opn, funding, [v.book(sig[r], np.ones(12, bool), .5, 6) for r in rows], rows,
                                  24, 600.0, 35.0)
    assert math.isclose(turn[0], want, rel_tol=1e-9) and math.isclose(stats["fees_usdt"], fees, rel_tol=1e-9)
    assert carried == 0


def test_turnover_beats_full_rotation_on_ordinary_panels_and_ties_only_when_nothing_is_carried():
    grid = [c for c in v.default_grid() if c[1] <= 168]
    ties = 0
    for seed in (0, 1, 2):
        data = v.synthetic(T=1400, N=16, seed=seed, gaps=False)
        for fee_bps in (5.0, 35.0):
            kw = dict(start=400, end=1399, capital=600.0, fee_bps=fee_bps)
            risks = {}
            pairs = zip(grid, v.screen(*data, grid, _risk_cache=risks, **kw),
                        v.screen(*data, grid, fees="turnover", _risk_cache=risks, **kw))
            for cell, full, turn in pairs:
                assert full["status"] == turn["status"] == "COMPLETE", cell
                assert (turn["legs"], turn["periods"]) == (full["legs"], full["periods"])
                stats = {}
                v.run(*data, **dict(zip(("kind", "L", "skip", "R", "q"), cell)), fees="turnover", stats=stats,
                      risk=risks[cell[3]], **kw)
                if stats["continued_legs"]:                    # the ledger test ties this count to real positions
                    assert turn["net_usdt"] > full["net_usdt"], (seed, cell, fee_bps)
                else:
                    ties += 1
                    assert math.isclose(turn["net_usdt"], full["net_usdt"], rel_tol=1e-12), (seed, cell, fee_bps)
    assert ties < 20                                           # of 360 runs


def test_turnover_funds_resize_when_a_carried_leg_shrinks_before_a_crash():
    # Coin 0 rises tenfold, then the new book loses 90%. Reducing the oversized old
    # long costs more than a fresh entry. The revised target must still fit the cash ledger.
    T, N = 51, 12
    ms = np.arange(T, dtype=np.int64) * H
    opn, qvol, sig = np.full((T, N), 100.0), np.ones((T, N)), np.zeros((T, N))
    empty = (np.array([], dtype=np.int64), np.array([]), np.array([]))
    sig[30, [0, 1, 2]], sig[30, [3, 4, 5]] = 1.0, -1.0
    sig[40, [0, 6, 7]], sig[40, [8, 9, 10]] = 1.0, -1.0       # only coin 0 continues
    opn[40:, 0] = 1000.0
    opn[50, [0, 6, 7]], opn[50, [8, 9, 10]] = [100.0, 10.0, 10.0], 190.0
    kw = dict(kind=None, L=None, skip=None, R=10, q=.25, start=30, end=50, capital=600.0, fee_bps=35.0, min_n=12,
              sig=sig)
    paid, stats = {}, {}
    full = v.run(ms, opn, opn, qvol, [empty] * N, stats=paid, **kw)
    turn = v.run(ms, opn, opn, qvol, [empty] * N, fees="turnover", stats=stats, **kw)
    assert full[2:] == turn[2:] == (12, 2, 0, False) and stats["continued_legs"] == 1
    assert stats["fees_usdt"] < paid["fees_usdt"]
    books = [v.book(sig[r], np.ones(N, bool), .25, 12) for r in (30, 40)]
    assert math.isclose(turn[0], _ledger(ms, opn, [empty] * N, books, (30, 40), 10, 600.0, 35.0)[0], rel_tol=1e-9)


def test_rising_short_is_remargined_and_a_short_at_a_new_spell_low_is_carried():
    fee, capital = 35 / 1e4, 600.0
    share = .98 / (1 + fee) / 2                                # entry notional of each of the two legs, per equity
    kw = dict(kind=None, L=None, skip=None, R=10, q=.5, capital=capital, fee_bps=35.0, min_n=2)
    two = dict(kw, start=30, end=50, sig=np.tile([0.0, 1.0], (60, 1)))    # short coin 0, long coin 1 (flat)
    for move, short_carried in ((1.1, False), (.9, True), (1.0, True)):
        ms, opn, close, qvol, fund = _two_coins(T=60)
        opn[40:, 0] = 100.0 * move                             # the short's open at the one boundary
        w0 = capital * share
        # period 0: both legs enter; the long is carried out, the short pays its exit only when re-margined
        fees0 = fee * w0 * (2 + (0 if short_carried else move))
        equity = capital - w0 * (move - 1) - fees0
        w1 = equity * share
        # period 1: the long pays its resize; the short its resize when carried, else a full entry; both exit
        fees1 = fee * (abs(w1 - w0) + (abs(w1 - w0 * move) if short_carried else w1) + 2 * w1)
        stats = {}
        net, _, legs, periods, unknown, _ = v.run(ms, opn, close, qvol, fund, fees="turnover", stats=stats, **two)
        assert (legs, periods, unknown) == (4, 2, 0) and stats["continued_legs"] == 1 + short_carried
        assert math.isclose(net, equity - fees1 - capital, rel_tol=1e-12)
        assert math.isclose(stats["fees_usdt"], fees0 + fees1, rel_tol=1e-12)
        # full rotation: every leg pays both sides in both periods
        full = v.run(ms, opn, close, qvol, fund, **two)
        after = capital - w0 * (move - 1) - fee * w0 * (3 + move)
        assert math.isclose(full[0], after * (1 - 4 * fee * share) - capital, rel_tol=1e-12) and full[0] < net
    # "the lowest boundary open of the spell so far", and a re-margined short starts a new spell there
    three = dict(kw, start=30, end=60, sig=np.tile([0.0, 1.0], (70, 1)))
    books = [v.book(three["sig"][r], np.ones(2, bool), .5, 2) for r in (30, 40, 50)]
    for opens, short_carries in (((90.0, 95.0), 1), ((110.0, 105.0), 1), ((90.0, 90.0), 2), ((90.0, 80.0), 2),
                                 ((110.0, 120.0), 0)):
        ms, opn, close, qvol, fund = _two_coins(T=70)
        opn[40:, 0], opn[50:, 0] = opens
        stats = {}
        net, _, legs, periods, unknown, _ = v.run(ms, opn, close, qvol, fund, fees="turnover", stats=stats, **three)
        want, fees, carried = _ledger(ms, opn, fund, books, (30, 40, 50), 10, capital, 35.0)
        assert (legs, periods, unknown) == (6, 3, 0), opens
        assert stats["continued_legs"] == carried == 2 + short_carries, opens      # the flat long is carried twice
        assert math.isclose(net, want, rel_tol=1e-12) and math.isclose(stats["fees_usdt"], fees, rel_tol=1e-12)
    # the per-period check is the only short check in either model: x1.5 twice is complete, x2 in one period is not
    ms, opn, close, qvol, fund = _two_coins(T=60)
    opn[40:, 0], opn[50:, 0] = 150.0, 225.0
    assert [v.run(ms, opn, close, qvol, fund, fees=f, **two)[2:] for f in v.FEE_MODELS] == [(4, 2, 0, False)] * 2
    opn[50:, 0] = 300.0
    # The contract open at 2x leaves the book incomplete in both models.
    assert [v.run(ms, opn, close, qvol, fund, fees=f, **two)[2:] for f in v.FEE_MODELS] == [(3, 2, 1, False)] * 2


@pytest.mark.parametrize("gaps", [False, True])
def test_turnover_adds_no_unknown_outcome_to_full_rotation(gaps):
    data = v.synthetic(T=1500, N=18, seed=12, gaps=gaps)
    kw = dict(start=400, end=1499, capital=600.0, fee_bps=15.0)
    shape = lambda rows: [(r["status"], r["legs"], r["periods"], r["unknown_legs"], r["ruined"]) for r in rows]
    rng, seen = np.random.default_rng(9), set()
    for keys in [None] + [rng.random(data[1].shape) for _ in range(12)]:      # the real run and relabelled draws
        full = shape(v.screen(*data, CELLS, keys=keys, **kw))
        assert full == shape(v.screen(*data, CELLS, keys=keys, fees="turnover", **kw))
        assert not any(row[4] for row in full)                  # no ruin: the only thing that could separate them
        seen |= {row[0] for row in full}
    assert seen == ({"COMPLETE", "INCOMPLETE"} if gaps else {"COMPLETE"})
    full, turn = (v.family_max_null(*data, CELLS[2:3], draws=12, seed=4, fees=f, **kw) for f in v.FEE_MODELS)
    unknown = [m is None for m in full]
    assert unknown == [m is None for m in turn] and (0 < sum(unknown) < 12 if gaps else not any(unknown))
    assert all(a <= b for a, b in zip(full, turn) if a is not None) and full != turn
    can_stop = [v.null_draws_cannot_be_unknown(*data, CELLS, fees=f, **kw) for f in v.FEE_MODELS]
    assert can_stop == [not gaps] * 2                           # so the early NOT is available exactly as before


def test_null_draws_use_the_fee_model_of_the_observed_run(monkeypatch):
    data = v.synthetic(T=1500, N=16, seed=3, gaps=False)
    grid = [("rev", 72, 0, 24, 1 / 3), ("mom", 24, 0, 24, 0.2)]
    kw = dict(start=400, end=1499, capital=600.0, fee_bps=35.0)
    plain = v.family_max_null(*data, grid, draws=5, seed=2, **kw)
    real, seen = v.run, []

    def spy(*a, **k):
        seen.append((k.get("fees"), k["keys"] is not None))
        return real(*a, **k)
    monkeypatch.setattr(v, "run", spy)
    rows = v.screen(*data, grid, fees="turnover", **kw)
    null = v.family_max_null(*data, grid, draws=5, seed=2, fees="turnover", **kw)
    early = v.family_verdict_early_not(*data, grid, rows, draws=19, seed=2, fees="turnover", **kw)
    assert {model for model, _ in seen} == {"turnover"}
    assert sum(drawn for _, drawn in seen) == len(grid) * (5 + early["draws_used"]) > 0
    # the same relabelled books under the other fee model: the null distribution itself moves
    assert all(a > b for a, b in zip(null, plain))


@pytest.mark.parametrize("gaps", [False, True])
@pytest.mark.parametrize("drift", [0.0, 0.002])
def test_turnover_early_not_matches_full_null_on_synthetic_panels(gaps, drift):
    grid = [("mom", L, 0, 24, 0.2) for L in (24, 72)]
    data = v.synthetic(T=2500, N=24, drift_signal=drift, gaps=gaps)
    kw = dict(start=400, end=data[1].shape[0] - 1, capital=600, fee_bps=15, fees="turnover")
    rows = v.screen(*data, grid, **kw)
    full = v.family_verdict(rows, v.family_max_null(*data, grid, draws=39, seed=1, **kw))
    r = v.family_verdict_early_not(*data, grid, rows, draws=39, seed=1, **kw)
    assert r["verdict"] == full[0]
    if not r["early"]:
        assert r["p"] == full[1]
    else:
        assert r["p_low"] <= full[1] <= r["p_high"]


def test_liquidated_short_funding_is_bounded_by_its_running_sums():
    # the short received +2, paid -5 (running -3), then received +1 (running -2) per unit before an unsampled
    # liquidation: it kept between min(0, -3) and max(0, +2) of that, on top of losing margin and entry fee
    ms, opn, close, qvol, fund = _two_coins()
    close[29, 1] = 110.0                                       # long coin 1, short coin 0
    opn[35:40, 0] = 210.0                                      # sampled at 2.1x its entry, exit back at 100
    t = ms[31] + np.array([1, 2, 3])
    fund[0] = (np.r_[t, ms[36] + 1], np.array([.02, -.05, .01, 0.]), np.array([100., 100., 100., 210.]))
    kw = dict(start=30, end=40, capital=600.0, fee_bps=35, min_n=2, verified_settlement_marks=True)
    row = v.screen(ms, opn, close, qvol, fund, [("mom", 5, 0, 10, .5)], **kw)[0]
    fee, w = .0035, 600 * .98 / 1.0035 / 2
    qty = w / 100.0
    assert row["liquidated_legs"] == 1 and row["status"] == "COMPLETE"
    assert math.isclose(row["net_usdt"], -2 * fee * w - w * (1 + fee) + qty * -3.0, rel_tol=1e-12)
    assert math.isclose(row["net_usdt_high"], -2 * fee * w - w * (1 + fee) + qty * 2.0, rel_tol=1e-12)
    # a later period is sized from equity: the upper path compounds from its own equity, never below the lower
    kw["end"] = 50
    close[39, 1] = 110.0                                       # the same book again, from 100
    two = v.screen(ms, opn, close, qvol, fund, [("mom", 5, 0, 10, .5)], **kw)[0]
    assert two["periods"] == 2 and two["net_usdt"] < two["net_usdt_high"]
    # turnover keeps no average entry for a carried short: the same leg stays unknown there
    turn = v.screen(ms, opn, close, qvol, fund, [("mom", 5, 0, 10, .5)], fees="turnover", **kw)[0]
    assert turn["status"] == "INCOMPLETE" and "liquidated_legs" not in turn


def test_bounded_verdict_decides_only_where_both_ends_agree():
    best = (10.0, 12.0)
    # every draw below the lowest best: exact count, p = 1/20
    assert v.bounded_verdict(19, best, [(0.0, 1.0)] * 19, .05)["verdict"] == "BEATS"
    # one draw straddles: [h_low, h_high] = [0, 1]; the upper p 2/20 > .05 and the lower 1/20 <= .05
    out = v.bounded_verdict(19, best, [(0.0, 1.0)] * 18 + [(9.0, 10.5)], .05)
    assert out["verdict"] == "UNKNOWN" and out["incomplete_null"]["bounded_exceedances"] == 1
    assert (out["incomplete_null"]["p_lower"], out["incomplete_null"]["p_upper"]) == (1 / 20, 2 / 20)
    # with 39 draws the same straddle is BEATS by its upper bound, and p says so
    out = v.bounded_verdict(39, best, [(0.0, 1.0)] * 38 + [(9.0, 10.5)], .05)
    assert (out["verdict"], out["p"], out["p_upper_bound"]) == ("BEATS", 2 / 40, True)
    # NOT by its lower bound alone
    out = v.bounded_verdict(19, best, [(12.0, 13.0)] * 3 + [(5.0, 11.0)] * 16, .05)
    assert (out["verdict"], out["p"], out["p_low"], out["p_high"]) == ("NOT", None, 4 / 20, 1.0)
    # unknown draws that cannot lift p over alpha: BEATS provable (before: always UNKNOWN)
    out = v.bounded_verdict(99, best, [(0.0, 0.0)] * 97 + [None, None], .05)
    assert (out["verdict"], out["p"]) == ("BEATS", 3 / 100)
    # unknown draws that could: UNKNOWN, with the evidence the runner reads unchanged
    out = v.bounded_verdict(19, best, [(0.0, 0.0)] * 18 + [None], .05)
    assert out["verdict"] == "UNKNOWN" and out["incomplete_null"] == v.incomplete_null_evidence(19, 1, 0, .05)


def _liquidated_after(rate_short_after, rate_long_after):
    """Main 6118761280 on #959: 600 capital, 12 cash, 5 bp. The short's settlement mark reaches 205 at hour 32,
    so it was liquidated by then; five later settlements (40..72) are after its exit."""
    T = 100
    ms = np.arange(T, dtype=np.int64) * H
    opn = np.full((T, 2), 100.0)
    close = opn.copy()
    close[29, 1] = 110.0                                       # long coin 1, short coin 0
    qvol = np.ones((T, 2))
    later = ms[[40, 48, 56, 64, 72]] + 5
    fund = [(np.r_[ms[32] + 5, later], np.r_[0.0, [rate_short_after] * 5], np.r_[205.0, [100.0] * 5]),
            (later, np.array([rate_long_after] * 5), np.array([100.0] * 5))]
    return ms, opn, close, qvol, fund


def test_cash_check_ignores_settlements_after_the_latest_possible_liquidation():
    kw = dict(start=30, end=80, capital=600.0, fee_bps=5.0, min_n=2, verified_settlement_marks=True)
    grid = [("mom", 5, 0, 50, .5)]
    w = 600 * .98 / 1.0005 / 2
    # the surviving long pays 1% five times, 14.69 > 12 cash: the short's later +1% credits are not its any more
    data = _liquidated_after(0.01, 0.01)
    assert math.isclose(5 * .01 * w, 14.69265367, rel_tol=1e-8)
    row = v.screen(*data, grid, **kw)[0]
    assert row["status"] == "INCOMPLETE", row
    # reversed: only the exited short "pays" later; the account pays nothing after it, so the path is complete
    row = v.screen(*data[:4], _liquidated_after(-0.01, 0.0)[4], grid, **kw)[0]
    assert row["status"] == "COMPLETE" and row["liquidated_legs"] == 1
    assert row["net_usdt"] == row["net_usdt_high"]             # its only settlement before exit paid 0
    for fund in (data[4], _liquidated_after(-0.01, 0.0)[4]):
        risk = v.ExecutionRisk(data[0], data[1], fund, range(30, 31), 50, 5.0, verified_settlement_marks=True)
        assert risk.short_liq[0, 0] and tuple(risk.liq_funding[0, 0]) == (0.0, 0.0)


@pytest.mark.parametrize("third", [False, True])
def test_empty_settlement_period_preserves_next_cash_and_liquidation_rows(third):
    count = 51 if third else 45
    ms = np.arange(count, dtype=np.int64) * H
    opn = np.full((count, 2), 100.)
    close = opn.copy()
    close[[31, 37], 1] = 110.
    if third:
        opn[40, 0] = 205.
    volume = np.ones_like(close)
    hours = list(range(0, count, 8))
    trigger = hours.index(40)
    rates = np.zeros(len(hours))
    marks = np.full(len(hours), 100.)
    rates[trigger] = -.02 if third else .02
    marks[trigger] = 205. if third else 110.
    if third:
        rates[hours.index(48)] = .02
        marks[hours.index(48)] = 105.
    funding = [(ms[hours], rates, marks), (ms[hours], np.zeros(len(hours)), np.full(len(hours), 100.))]
    args = ms, opn, close, volume, funding
    grid = [("mom", 5, 0, 6, .5)]
    kw = dict(start=32, end=count-1, capital=600., fee_bps=5., min_n=2)
    scalar = v.screen(*args, grid, **kw)[0]
    from alpha_factory import Book
    book = Book(ms, opn, v.eligible(opn, volume), funding, None, R=6, q=.5, **kw)
    score = v.signal("mom", 5, 0, ms, close, funding)
    vector = book.run(score[book.rows])
    assert scalar["status"] == ("INCOMPLETE" if third else "COMPLETE")
    assert bool(vector["incomplete"][0]) is third
    assert len(book.risk.prefixes) == len(book.risk.liq_prefixes) == len(book.rows)
    if not third:
        assert scalar["net_usdt"] == pytest.approx(5.283598680419914)
        assert vector["net"][0] == pytest.approx(scalar["net_usdt"])


def test_all_null_paths_use_the_same_upper_bound_when_evidence_is_missing(monkeypatch):
    maxima = [(0., 0.)] * 97 + [None, None]
    rows = [dict(net_usdt=10., status="COMPLETE")]
    assert v.family_verdict(rows, maxima) == ("BEATS", .03)
    result = _scripted(monkeypatch, [0.] * 97 + [None, None], provable=False)
    assert (result["verdict"], result["p"], result["p_upper_bound"]) == ("BEATS", .03, True)


def test_proxy_open_or_proxy_settlement_cannot_confirm_bankruptcy():
    times = np.arange(6, dtype=np.int64) * H
    finite = np.full((6, 1), 100.)
    open_crossed = finite.copy()
    open_crossed[2, 0] = 220.
    marks = [(times[[3]], np.array([.01]), np.array([205.]))]
    either = v.ExecutionRisk(times, open_crossed, marks, [0], 5, 7.)
    assert either.short_bad[0, 0]
    assert not either.short_liq[0, 0]
    assert either.liq_until[0, 0] == np.iinfo(np.int64).max
    only_proxy_mark = v.ExecutionRisk(times, finite, marks, [0], 5, 7.)
    assert only_proxy_mark.short_bad[0, 0]
    assert not only_proxy_mark.short_liq[0, 0]


def test_confirmed_settlement_cutoff_ignores_earlier_trade_price_proxy():
    times = np.arange(6, dtype=np.int64) * H
    opn = np.full((6, 1), 100.)
    opn[1, 0] = 210.
    # Receive +1 before the actual mark evidence and pay 4 at it; an
    # additional +7 after the mark is outside the possible holding interval.
    funding = [(times[[2, 3, 4]], np.array([.01, -.02, .07]), np.array([100., 200., 100.]))]
    risk = v.ExecutionRisk(times, opn, funding, [0], 5, 7., verified_settlement_marks=True)
    assert risk.short_bad[0, 0] and risk.short_liq[0, 0]
    assert risk.liq_until[0, 0] == times[3]
    assert risk.liq_funding[0, 0].tolist() == pytest.approx([-3., 1.])
    assert risk.funding_per_unit[0, 0] == pytest.approx(4.)
    assert not v.ExecutionRisk(times, opn, [(times[[3]], np.array([.01]), np.array([100.]))],
                           [0], 5, 7., verified_settlement_marks=True).short_liq[0, 0]
