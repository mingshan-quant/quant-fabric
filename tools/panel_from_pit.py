"""Read a producer/pit_history acquisition root into the panel-screen arrays.

Research only, coarse tier. It never writes to the acquisition root, never
downloads, and never grants eligibility or an economic result.

* Every discovered USD-M symbol stays in the denominator. Coverage is per
  archive task, never per coin: any klines/mark/funding task inside the window
  that is not ACQUIRED (PENDING, MISSING, RETRYABLE_ERROR, ...) is listed in
  `uncovered` with its own range and state, and only those hours lose data.
  MISSING is not read as proof of a listing gap: its hours have no price, so
  no position opens or prices there (an exit there is INCOMPLETE), and its
  funding cost is unknown, not zero (review 6101232750 and 7249909715, #875).
* Hours a symbol has no candle for stay NaN; the screen then treats an exit
  there as UNKNOWN (INCOMPLETE), never as a fill at an earlier price.
* `cost_known[t, j]` is False for every hour whose funding is not proven: a
  non-ACQUIRED funding task, or a settlement with neither a mark nor a
  contract candle open. A leg held across such an hour is INCOMPLETE and a
  carry signal whose lookback touches one is NaN, so an unproven settlement is
  never charged as zero.
* The monthly funding archive carries settlement time and rate only. The mark
  per settlement is the mark-price candle open of the settlement hour, else the
  contract candle open of that hour, counted in `settlement_mark` so the coarse
  approximation is disclosed; the exact-mark consumer stays the native path
  (research_funding_clock / register_native).
* The window may not touch a reserved (frozen validation) interval declared by
  the research runtime; the CLI requires --runtime and refuses an overlap.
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
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]
from producer import pit_history as P  # noqa: E402

HOUR = 3_600_000


def _rows(task):
    return P.archive_rows(task) if task["state"] == "ACQUIRED" else None


def _span(task, lo, hi):
    return max(task["start_ms"], lo), min(task["end_ms"], hi)


def load(root, *, start=None, end=None, symbols=None, reserved=None):
    state = P.load_manifest(root)
    cfg = state["config"]
    lo = P.clock(start or cfg["start"]) // HOUR * HOUR
    hi = P.clock(end or cfg["end"]) // HOUR * HOUR
    if hi <= lo:
        raise ValueError("panel_window")
    if reserved:
        from datetime import datetime, timezone
        from continuing_plan import research_reserved_overlap
        span = tuple(datetime.fromtimestamp(x / 1000, timezone.utc) for x in (lo, hi))
        hit = research_reserved_overlap(reserved, [span])
        if hit is not None:
            raise ValueError("panel_reserved_window:" + hit)
    universe = sorted(symbols or state["symbols"])
    by = {}
    for task in state["tasks"].values():
        if task["symbol"] in universe and task["start_ms"] < hi and task["end_ms"] > lo:
            by.setdefault((task["symbol"], task["kind"]), []).append(task)
    ms = np.arange(lo, hi, HOUR, dtype=np.int64)
    T = ms.size
    report = dict(schema="QF_PIT_PANEL_LOAD_V1", window=[int(lo), int(hi)], hours=int(T),
                  discovered=len(universe), uncovered=[], no_candles=[], kept=[],
                  settlement_mark=dict(mark_candle=0, contract_candle=0, missing_cost_unknown=0),
                  reserved_checked=reserved is not None,
                  scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")
    cols = []
    for sym in universe:
        for kind in ("klines", "markPriceKlines", "fundingRate"):
            for task in sorted(by.get((sym, kind), []), key=lambda t: t["start_ms"]):
                if task["state"] != "ACQUIRED":
                    a, b = _span(task, lo, hi)
                    report["uncovered"].append(dict(symbol=sym, kind=kind, state=task["state"],
                                                    start_ms=int(a), end_ms=int(b)))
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
    cost_known = np.ones((T, N), dtype=bool)
    for j, (sym, grid) in enumerate(cols):
        for stamp, (o, _h, _l, c, vol) in grid["klines"].items():
            i = (stamp - lo) // HOUR
            if 0 <= i < T:
                opn[i, j], close[i, j], qvol[i, j] = o, c, vol * c
        ev, rate, mark = [], [], []
        events = {}
        for task in by.get((sym, "fundingRate"), []):
            if task["state"] != "ACQUIRED":
                a, b = _span(task, lo, hi)
                cost_known[(a - lo) // HOUR:-(-(b - lo) // HOUR), j] = False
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
                report["settlement_mark"]["missing_cost_unknown"] += 1
                cost_known[(hour - lo) // HOUR, j] = False
                continue
            report["settlement_mark"][key] += 1
            ev.append(stamp), rate.append(events[stamp]), mark.append(price)
        funding.append((np.asarray(ev, dtype=np.int64), np.asarray(rate), np.asarray(mark)))
        report["kept"].append(sym)
    return ms, opn, close, qvol, funding, cost_known, report


def main(argv=None):
    import vec_panel_screen as V
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--runtime", required=True,
                   help="research runtime whose reserved (frozen validation) windows the panel must not touch")
    p.add_argument("--warmup-hours", type=int, default=24 * 31)
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--fee-bps", type=float, default=15.0)
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    a = p.parse_args(argv)
    from continuing_plan import research_reserved_windows
    ms, opn, close, qvol, funding, cost_known, report = load(
        a.root, start=a.start, end=a.end, symbols=a.symbols, reserved=research_reserved_windows(a.runtime))
    out = dict(load=report)
    if opn.shape[1] and opn.shape[0] > a.warmup_hours + 1:
        kw = dict(start=a.warmup_hours, end=opn.shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps,
                  min_n=a.min_n, cost_known=cost_known)
        grid = V.default_grid()
        rows = V.screen(ms, opn, close, qvol, funding, grid, **kw)
        out["coordinates"] = len(rows)
        out["incomplete"] = sum(r["net_usdt"] is None for r in rows)
        out["no_rebalance"] = sum(r["status"] == "NO_REBALANCE" for r in rows)
        # a coordinate that never rebalanced is reported, never ranked (Main 7249909715 on #875)
        done = [r for r in rows if r["status"] == "COMPLETE"]
        out["best"] = max(done, key=lambda r: r["net_usdt"]) if done else None
        if a.draws:
            null = V.family_max_null(ms, opn, close, qvol, funding, grid, draws=a.draws, seed=1, **kw)
            out["verdict"], out["null_rank_p"] = V.family_verdict(rows, null)
        out["rows"] = rows
    print(json.dumps(out, default=lambda x: None if isinstance(x, float) and not math.isfinite(x) else float(x)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
