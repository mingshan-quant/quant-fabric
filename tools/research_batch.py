"""Batch coarse research over a PIT root: many window x pool families in one run, counted.

Research only, coarse tier; no qualification, no live effect. Each family is one frozen grid
(vec_panel_screen.default_grid) evaluated on one window and one declared coin pool, with its own
family-max null (fixed-B, early NOT only when no draw can be UNKNOWN). Across all families of a
run, survivors are chosen by Benjamini-Hochberg at --alpha, so adding families does not inflate
false discoveries.

Counting (for the daily capacity climb):
* every coordinate gets a question_id = sha256 of (family kind, grid cell, window, pool, fee,
  capital, min_n); a coordinate counts as an *effective test* only when its family produced a
  COMPLETE screen and a null verdict other than UNKNOWN;
* --seen FILE lists question_ids already counted (one per line); those are re-reported but not
  counted as net-new; --record FILE appends the net-new effective ids, so S8 net-new is
  "effective and not seen before" by construction;
* wall seconds and worker count are reported beside the counts (worker CPU is not summed here;
  read it from the host's cgroup as PIPELINE asks).
"""

import argparse
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]
import panel_from_pit as L  # noqa: E402
import vec_panel_screen as V  # noqa: E402

HOUR = 3_600_000
SCOPE = dict(scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")


def _iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def quarters(start, end):
    """Calendar-quarter windows [a, b) covering [start, end), clipped to it."""
    a = datetime.fromtimestamp(start / 1000, timezone.utc)
    q = datetime(a.year, 3 * ((a.month - 1) // 3) + 1, 1, tzinfo=timezone.utc)
    out = []
    while int(q.timestamp() * 1000) < end:
        m = q.month + 3
        nxt = datetime(q.year + (m > 12), (m - 1) % 12 + 1, 1, tzinfo=timezone.utc)
        lo, hi = max(int(q.timestamp() * 1000), start), min(int(nxt.timestamp() * 1000), end)
        if hi > lo:
            out.append((lo, hi))
        q = nxt
    return out


def question_id(kind, cell, window, pool, fee_bps, capital, min_n):
    body = json.dumps(dict(kind=kind, cell=list(cell), window=list(window), pool=sorted(pool),
                           fee_bps=fee_bps, capital=capital, min_n=min_n), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def bh(pvalues, alpha):
    """Benjamini-Hochberg: indices of rejected hypotheses (None p never rejected)."""
    ranked = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    m, cut = len(pvalues), -1
    for k, (p, _) in enumerate(ranked, 1):
        if p <= alpha * k / m:
            cut = k
    return {i for _, i in ranked[:cut]} if cut > 0 else set()


def run_family(root, window, pool, grid, *, warmup, reserved, draws, seed, fee_bps, capital, min_n, alpha):
    lo, hi = window
    ms, opn, close, qvol, funding, cost_known, report = L.load(
        root, start=_iso(lo - warmup * HOUR), end=_iso(hi), symbols=pool, reserved=reserved)
    fam = dict(kind="xs_panel", window=[_iso(lo), _iso(hi)], pool=sorted(pool), kept=report["kept"],
               missing=sorted(set(pool) - set(report["kept"])), coordinates=len(grid))
    if fam["missing"]:
        # a declared pool keeps its denominator: missing coins wait, never a subset family value
        return dict(fam, status="WAIT_SYMBOLS", verdict="UNKNOWN", p=None, rows=[])
    if opn.shape[0] < warmup + 2:
        return dict(fam, status="WAIT_WARMUP", verdict="UNKNOWN", p=None, rows=[])
    kw = dict(start=warmup, end=opn.shape[0] - 1, capital=capital, fee_bps=fee_bps, min_n=min_n,
              cost_known=cost_known)
    rows = V.screen(ms, opn, close, qvol, funding, grid, **kw)
    res = V.family_verdict_early_not(ms, opn, close, qvol, funding, grid, rows, draws=draws, seed=seed,
                                     alpha=alpha, **kw) if draws else dict(verdict="UNKNOWN", p=None,
                                                                         p_low=None, draws_used=0)
    p = res["p"] if res["p"] is not None else res.get("p_low")
    done = [r for r in rows if r["status"] == "COMPLETE"]
    return dict(fam, status="SCREENED", verdict=res["verdict"], p=p, p_exact=res["p"] is not None,
                draws_used=res["draws_used"], complete=len(done),
                incomplete=sum(r["net_usdt"] is None for r in rows),
                best=max(done, key=lambda r: r["net_usdt"]) if done else None, rows=rows)


def _one(args):
    root, w, pool, grid, kw = args
    return run_family(root, w, pool, grid, **kw)


def batch(root, *, windows, pools, reserved=None, grid=None, warmup=24 * 31, draws=199, seed=1,
          fee_bps=5.0, capital=600.0, min_n=30, alpha=0.05, seen=(), workers=1):
    grid = grid or V.default_grid()
    seen = set(seen)
    t0, c0 = time.perf_counter(), time.process_time()
    kw = dict(warmup=warmup, reserved=reserved, draws=draws, seed=seed, fee_bps=fee_bps, capital=capital,
              min_n=min_n, alpha=alpha)
    jobs = [(root, w, pool, grid, kw) for w in windows for pool in pools]
    if workers > 1:
        # families are independent; results keep job order, so ids and BH are worker-count invariant
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as ex:
            families = list(ex.map(_one, jobs))
    else:
        families = [_one(j) for j in jobs]
    survivors = bh([f["p"] for f in families], alpha)
    effective, new = [], []
    for i, f in enumerate(families):
        f["survives_bh"] = i in survivors
        counted = f["status"] == "SCREENED" and f["verdict"] != "UNKNOWN"
        for cell, row in zip(grid, f["rows"]):
            qid = question_id(f["kind"], cell, f["window"], f["pool"], fee_bps, capital, min_n)
            row["question_id"] = qid
            if counted and row["status"] == "COMPLETE":
                effective.append(qid)
                if qid not in seen:
                    new.append(qid)
    return dict(schema="QF_RESEARCH_BATCH_V1", **SCOPE, alpha=alpha, draws=draws, fee_bps=fee_bps,
                families=families,
                counts=dict(families=len(families), screened=sum(f["status"] == "SCREENED" for f in families),
                            coordinates=sum(len(f["rows"]) for f in families), effective_tests=len(effective),
                            net_new_effective=len(new), survivors_bh=len(survivors)),
                cost=dict(wall_seconds=round(time.perf_counter() - t0, 3), workers=workers,
                          cpu_seconds_parent=round(time.process_time() - c0, 3)),
                net_new_ids=new)


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    return x


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--runtime", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--pool", action="append", nargs="+", required=True,
                   help="a declared coin pool; repeat for several pools")
    p.add_argument("--draws", type=int, default=199)
    p.add_argument("--fee-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    p.add_argument("--warmup-hours", type=int, default=24 * 31)
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--seen")
    p.add_argument("--record")
    p.add_argument("--summary-only", action="store_true")
    a = p.parse_args(argv)
    from continuing_plan import node_research, research_reserved_windows
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:
        raise SystemExit("panel_runtime_without_research_configuration")
    seen = Path(a.seen).read_text().split() if a.seen and Path(a.seen).exists() else ()
    windows = quarters(L.P.clock(a.start), L.P.clock(a.end))
    out = batch(a.root, windows=windows, pools=a.pool, reserved=research_reserved_windows(a.runtime),
                warmup=a.warmup_hours, draws=a.draws, fee_bps=a.fee_bps, capital=a.capital, min_n=a.min_n,
                alpha=a.alpha, seen=seen, workers=a.workers)
    if a.record and out["net_new_ids"]:
        with open(a.record, "a") as fh:
            fh.write("".join(q + "\n" for q in out["net_new_ids"]))
    if a.summary_only:
        for f in out["families"]:
            f.pop("rows")
        out.pop("net_new_ids")
    print(json.dumps(_clean(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
