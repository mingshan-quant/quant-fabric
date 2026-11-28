"""The vectorized screen must equal a literal bar loop of the native rules."""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vec_return_screen as v  # noqa: E402

H1 = pd.Timedelta(hours=1)


def native_indicator(kind, L, df):
    """Copied rule-for-rule from QFHistoricalReturn.populate_indicators."""
    close = df["close"]
    if kind == "volume_mean_ratio":
        volume = df["volume"].shift(1)
        mean = volume.rolling(L, min_periods=L).mean()
        valid = (np.isfinite(volume) & volume.ge(0)).astype(int).rolling(L).sum().eq(L)
        valid &= df["date"].diff().eq(H1).astype(int).rolling(L).sum().eq(L)
        valid &= np.isfinite(mean) & mean.gt(0)
        return (volume / mean.where(mean.gt(0))).where(valid)
    if kind == "near_high_ratio":
        high = df["high"].shift(1)
        peak = high.rolling(L, min_periods=L).max()
        valid = (np.isfinite(high) & high.gt(0)).astype(int).rolling(L).sum().eq(L)
        valid &= df["date"].diff().eq(H1).astype(int).rolling(L).sum().eq(L)
        recent = close.shift(1)
        valid &= np.isfinite(recent) & recent.gt(0)
        return (recent / peak).where(valid)
    recent, past = close.shift(1), close.shift(1 + L)
    c = df["date"]
    ok = (c - c.shift(1)).eq(H1) & (c.shift(1) - c.shift(1 + L)).eq(pd.Timedelta(hours=L))
    ok &= np.isfinite(recent) & np.isfinite(past) & recent.gt(0) & past.gt(0)
    return (recent / past - 1).where(ok)


def native_loop(kind, L, H, thr, df, start, end, fee, stake, fund):
    """Bar loop in backtest_loop order: entry (previous-row signal) then exit."""
    ind = native_indicator(kind, L, df)
    sig = ind.ge(thr) if kind == "near_high_ratio" else ind.gt(thr)
    known = df["date"] + pd.Timedelta(hours=1 + H) < end
    enter = (sig & known).astype(int).shift(1).fillna(0).to_numpy()
    dates, opn = df["date"].to_list(), df["open"].to_numpy()
    begin = next(i for i, d in enumerate(dates) if d >= start) + 1   # first trimmed row dropped
    trade, net, n, entries = None, 0.0, 0, []
    for j in range(begin, len(dates)):
        if trade is None and dates[j] != end and enter[j]:
            trade = (j, stake / opn[j])
            entries.append(int(dates[j].value // 10**6))
        if trade is not None and dates[j] >= dates[trade[0]] + pd.Timedelta(hours=H):
            e, amt = trade
            o_ms, c_ms = dates[e].value // 10**6, dates[j].value // 10**6
            f = sum(fpu for t, fpu in fund if o_ms < t <= c_ms)
            net += amt * (opn[j] - opn[e]) - fee * amt * (opn[e] + opn[j]) - f * amt
            n += 1
            trade = None
    assert trade is None
    return n, net, entries


def test_vector_equals_native_loop():
    ms, opn, high, low, close, vol, fund = v._synthetic(1200, seed=7)
    df = pd.DataFrame({"date": pd.to_datetime(ms, unit="ms", utc=True), "open": opn,
                       "high": high, "low": low, "close": close, "volume": vol})
    start, end = df["date"][180], df["date"][1199]
    grid = [("past_return", L, H, t) for L in (6, 24, 72) for H in (12, 48) for t in (0.0, 0.02, 0.05)]
    grid += [("near_high_ratio", L, H, t) for L in (24, 96) for H in (12, 24) for t in (0.95, 0.99, 1.0)]
    grid += [("volume_mean_ratio", L, H, t) for L in (12, 48) for H in (24,) for t in (1.0, 1.5)]
    fee = 10 / 1e4
    res = v.screen(ms, opn, high, close, vol, start_ms=int(start.value // 10**6),
                   end_ms=int(end.value // 10**6), grid=grid, commission_bps=5, slippage_bps=5,
                   stake=100.0, funding=fund)
    nonzero = 0
    for (kind, L, H, t), r in zip(grid, res):
        n, net, entries = native_loop(kind, L, H, t, df, start, end, fee, 100.0, fund)
        assert r["trades"] == n and r["entry_ms"] == entries, (kind, L, H, t)
        assert math.isclose(r["net_usdt"], net, rel_tol=1e-9, abs_tol=1e-9), (kind, L, H, t)
        nonzero += n > 0
    assert nonzero >= len(grid) // 2


def test_gap_is_unsupported(tmp_path):
    p = tmp_path / "c.json"
    p.write_text("[[0,1,1,1,1,1],[3600000,1,1,1,1,1],[10800000,1,1,1,1,1]]")
    try:
        v.load_candles(p)
    except ValueError as exc:
        assert "UNSUPPORTED" in str(exc)
    else:
        raise AssertionError("gap accepted")


def test_null_maxima_sorted():
    ms, opn, high, low, close, vol, fund = v._synthetic(3000, seed=1)
    grid = [("past_return", L, 24, 0.01) for L in (6, 24)]
    m = v.family_max_null(ms, opn, high, close, vol, shifts=5, seed=3, start_ms=int(ms[200]),
                          end_ms=int(ms[-1]), grid=grid, commission_bps=5, slippage_bps=5,
                          stake=100.0, funding=fund)
    assert len(m) == 5 and m == sorted(m)
