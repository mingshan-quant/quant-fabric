"""Read a producer/pit_history acquisition root into the panel-screen arrays.

Research only, coarse tier. It never writes to the acquisition root, never
downloads, and never grants eligibility or an economic result.

* Every discovered USD-M symbol stays in the denominator; one that has no
  acquired candle inside the window is listed under `no_candles`, and one with
  any non-ACQUIRED candle archive inside the window under `pending`
  (dropped unless `allow_pending`, so a half-downloaded month is never read as
  a listing gap or a delisting).
* Hours a symbol has no candle for stay NaN; the screen then treats an exit
  there as UNKNOWN (INCOMPLETE), never as a fill at an earlier price.
* The monthly funding archive carries settlement time and rate only. The mark
  per settlement is the mark-price candle open of the settlement hour, else the
  contract candle open of that hour, counted in `settlement_mark` so the coarse
  approximation is disclosed; the exact-mark consumer stays the native path
  (research_funding_clock / register_native).
* Reads a manifest written by atomic rename and verifies every original by
  size and SHA-256, so it takes no acquisition lock and never blocks a
  running collector.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from producer import pit_history as P  # noqa: E402

HOUR = 3_600_000


def _rows(task):
    return P.archive_rows(task) if task["state"] == "ACQUIRED" else None


def load(root, *, start=None, end=None, symbols=None, allow_pending=False):
    state = P.load_manifest(root)
    cfg = state["config"]
    lo = P.clock(start or cfg["start"]) // HOUR * HOUR
    hi = P.clock(end or cfg["end"]) // HOUR * HOUR
    if hi <= lo:
        raise ValueError("panel_window")
    universe = sorted(symbols or state["symbols"])
    by = {}
    for task in state["tasks"].values():
        if task["symbol"] in universe and task["start_ms"] < hi and task["end_ms"] > lo:
            by.setdefault((task["symbol"], task["kind"]), []).append(task)
    ms = np.arange(lo, hi, HOUR, dtype=np.int64)
    T = ms.size
    report = dict(schema="QF_PIT_PANEL_LOAD_V1", window=[int(lo), int(hi)], hours=int(T),
                  discovered=len(universe), pending=[], no_candles=[], kept=[],
                  settlement_mark=dict(mark_candle=0, contract_candle=0, missing_dropped=0),
                  scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")
    cols = []
    for sym in universe:
        tasks = by.get((sym, "klines"), [])
        if any(t["state"] != "ACQUIRED" for t in tasks):
            report["pending"].append(sym)
            if not allow_pending:
                continue
        grid = {}
        for kind in ("klines", "markPriceKlines"):
            hours = {}
            for task in by.get((sym, kind), []):
                for row in _rows(task) or ():
                    stamp = int(row[0])
                    vals = tuple(float(x) for x in row[1:6])
                    if stamp in hours and hours[stamp] != vals:
                        raise ValueError("panel_overlap_conflict:" + sym + ":" + kind)
                    hours[stamp] = vals
            grid[kind] = hours
        if not grid["klines"]:
            report["no_candles"].append(sym)
            continue
        cols.append((sym, grid))
    N = len(cols)
    opn = np.full((T, N), np.nan)
    close = np.full((T, N), np.nan)
    qvol = np.full((T, N), np.nan)
    funding = []
    for j, (sym, grid) in enumerate(cols):
        for stamp, (o, _h, _l, c, vol) in grid["klines"].items():
            i = (stamp - lo) // HOUR
            if 0 <= i < T:
                opn[i, j], close[i, j], qvol[i, j] = o, c, vol * c
        ev, rate, mark = [], [], []
        events = {}
        for task in by.get((sym, "fundingRate"), []):
            for row in _rows(task) or ():
                stamp = int(row[0])
                if lo <= stamp < hi:
                    events[stamp] = float(row[2])
        for stamp in sorted(events):
            hour = stamp // HOUR * HOUR
            m = grid["markPriceKlines"].get(hour)
            if m is not None:
                price, key = m[0], "mark_candle"
            elif hour in grid["klines"]:
                price, key = grid["klines"][hour][0], "contract_candle"
            else:
                report["settlement_mark"]["missing_dropped"] += 1
                continue
            report["settlement_mark"][key] += 1
            ev.append(stamp), rate.append(events[stamp]), mark.append(price)
        funding.append((np.asarray(ev, dtype=np.int64), np.asarray(rate), np.asarray(mark)))
        report["kept"].append(sym)
    return ms, opn, close, qvol, funding, report


def main(argv=None):
    import vec_panel_screen as V
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--allow-pending", action="store_true")
    p.add_argument("--warmup-hours", type=int, default=24 * 31)
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--fee-bps", type=float, default=15.0)
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    a = p.parse_args(argv)
    ms, opn, close, qvol, funding, report = load(a.root, start=a.start, end=a.end, symbols=a.symbols,
                                                 allow_pending=a.allow_pending)
    out = dict(load=report)
    if opn.shape[1] and opn.shape[0] > a.warmup_hours + 1:
        kw = dict(start=a.warmup_hours, end=opn.shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps,
                  min_n=a.min_n)
        grid = V.default_grid()
        rows = V.screen(ms, opn, close, qvol, funding, grid, **kw)
        out["coordinates"] = len(rows)
        out["incomplete"] = sum(r["net_usdt"] is None for r in rows)
        done = [r for r in rows if r["net_usdt"] is not None]
        out["best"] = max(done, key=lambda r: r["net_usdt"]) if done else None
        if a.draws:
            null = V.family_max_null(ms, opn, close, qvol, funding, grid, draws=a.draws, seed=1, **kw)
            out["verdict"], out["null_rank_p"] = V.family_verdict(rows, null)
        out["rows"] = rows
    print(json.dumps(out, default=lambda x: None if isinstance(x, float) and not math.isfinite(x) else float(x)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
