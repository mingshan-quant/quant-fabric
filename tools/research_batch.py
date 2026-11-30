"""Batch coarse research over a PIT root: many window x pool families in one run, counted.

Research only, coarse tier; no qualification, no live effect. Each family is one frozen grid
(vec_panel_screen.default_grid) evaluated on one window and one declared coin pool, with its own
family-max null (fixed-B, early NOT only when no draw can be UNKNOWN). Across all families of a
run, survivors are chosen at --alpha by Benjamini-Yekutieli (default; FDR<=alpha under any
dependence, which overlapping pools and shared prices need) or by Benjamini-Hochberg (--fdr bh,
only valid under independence/PRDS, which is NOT proven here; exploratory diagnostic only).
Survivors are coarse-screen diagnostics, never qualification.

Identity and denominators (Main 7255673645, GPT 7255744485 on #896):
* pools are canonicalised (sorted, de-duplicated) and repeated pools or windows are merged before
  dispatch, so one canonical family takes one statistical slot and one count;
* a pool smaller than min_n can never rebalance (vec_panel_screen.book needs min_n live coins), so
  it is reported WAIT_POOL_BELOW_MIN_N and never computed or counted;
* --exact-settlements passes the existing pinned settlement-page index to panel_from_pit.load;
  each family reports its settlement-mark coverage and counts are split EXACT / APPROXIMATE.

Counting (for the daily capacity climb):
* every coordinate gets a question_id = sha256 of (family kind, grid cell, window, pool, fee,
  capital, min_n), plus the fee model (--fees, vec_panel_screen "Fee models") when it is not the
  default; an *effective test* needs a COMPLETE row, a family null verdict other than
  UNKNOWN and requested warmup covering that coordinate's signal and liquidity lookbacks;
* by default the warmup covers the longest grid lookback, with a floor of 31 days;
  an explicit shorter warmup still runs its diagnostic and leaves incomplete IDs uncounted;
* windows are floored to whole hours before identity, as the reader loads them;
* --seen FILE lists question_ids already counted; --record FILE is the counter itself: the check
  against its contents and the append are one locked step (commit_new), and the reported net-new is
  what was actually appended. Without --record the count is reported as *_unrecorded;
* the FDR denominator m is the families actually screened; `fdr_power` distinguishes whether the
  smallest Monte-Carlo p 1/(draws+1) can pass any rank from the stricter first-rank condition.
  --draws-for-power retains the first-rank draw budget, from m planned before any data is read;
* wall seconds and worker count are reported beside the counts (worker CPU is not summed here;
  read it from the host's cgroup as PIPELINE asks).
"""

import argparse
import hashlib
import json
import math
import os
import re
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
_ID = re.compile(r"[0-9a-f]{64}")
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


def question_id(kind, cell, window, pool, fee_bps, capital, min_n, fees=V.FULL_ROTATION):
    body = dict(kind=kind, cell=list(cell), window=list(window), pool=sorted(pool),
                fee_bps=fee_bps, capital=capital, min_n=min_n)
    if V.fee_model(fees) != V.FULL_ROTATION:                  # the default keeps every id minted before the option
        body["fee_model"] = fees
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def bh(pvalues, alpha, dependence="by"):
    """Step-up FDR: indices rejected (None p never rejected, still counted in m).

    dependence="by": Benjamini-Yekutieli, divides alpha by H_m = sum 1/i; valid under arbitrary
    dependence. dependence="bh": plain BH, valid only under independence or PRDS.
    """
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


def fdr_power(m, draws, alpha, dependence="by"):
    """Monte-Carlo p-value resolution, not empirical statistical power.

    Step-up rejection may occur at a later rank even when the first rank cannot pass.
    min_draws_for_one retains the first-rank budget used by --draws-for-power.
    """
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


def commit_new(record, ids):
    """Append ids not yet in the record under an exclusive lock; return those actually appended.

    The check and the append are one critical section, so two writers on one file can never both
    report the same id as net-new (Main 7256110248 #2); a writer that cannot lock exits without writing.
    """
    import fcntl
    with open(record, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            fh.seek(0)
            text = fh.read()
            lines = text.split("\n")
            # every committed line is one 64-hex id and the file ends with a newline; anything else
            # (a torn last line, a merged 128-char line) refuses before writing (Main 7257863570)
            if (text and not text.endswith("\n")) or any(not _ID.fullmatch(x) for x in lines[:-1]):
                raise ValueError("batch_record_malformed:" + str(record))
            have = set(lines[:-1])
            fresh = []
            for q in ids:
                if not _ID.fullmatch(q):
                    raise ValueError("batch_record_bad_id")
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


WEEK = 7 * 86_400_000
MONDAY = 4 * 86_400_000          # 1970-01-01 was a Thursday; UTC weeks start Monday 00:00
MIN_WEEKS = 3                    # with two points every non-constant pair has |corr| = 1


def valid_cluster_rho(value):
    """The one check for the within-batch grouping threshold: a finite |corr| in [0, 1] (Main 7262735871 on
    #906: -1 merged everything and NaN silently split everything, both exiting 0)."""
    try:
        rho = float(value)
    except (TypeError, ValueError):
        raise ValueError("cluster_rho_not_a_number") from None
    if not math.isfinite(rho) or not 0.0 <= rho <= 1.0:
        raise ValueError("cluster_rho_outside_0_1")
    return rho


def _cluster_rho_arg(text):
    try:
        return valid_cluster_rho(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def clusters(paths, rho=0.7, window=None, observed=True):
    """Within-batch redundancy groups of realized weekly PnL (a description of this batch, not net-new
    research and not scientific independence; rerunning the same batch yields the same groups).

    paths: list of (net, key, [(exit_ms, net_period), ...]) in one window. Each period's net is booked in
    the UTC week (Monday start) of its exit. Paths whose weekly vectors are identical, or exact negations,
    always share a group. Otherwise, with at least MIN_WEEKS weeks, a path joins the first earlier
    representative with |corr| >= rho (a negated bet carries the same information); with fewer weeks
    correlation is undecidable and the path opens its own group. Representatives are visited by
    (-net, key), so the grouping does not depend on input order. Returns (labels, weeks, decidable).

    window: (lo_ms, hi_ms) of the frozen, fully observed screening window (hi exclusive). The week axis is
    then every UTC week the window touches, and a week with no exit counts as 0 for every path; an exit
    outside the window is refused. Without it the axis is only the weeks someone exited in, so the same
    realized path changes group depending on whether empty weeks are written down (GPT 7264334364 on #906:
    [1,2,3,0,0,0] vs [3,2,1,0,0,0] gave 1 group on exit weeks, 2 on the full window).

    observed=False: the caller could not prove every hour of the window was observed (Main 6105711582 on
    #917: a gap makes run() skip rebalances and the row can still be COMPLETE). A missing week is not a
    zero week, so correlation is undecidable: only identical or mirrored paths share a group.
    """
    rho = valid_cluster_rho(rho)
    exit_weeks = {(t - MONDAY) // WEEK for _, _, p in paths for t, _ in p}
    if window is None:
        weeks = sorted(exit_weeks)
    else:
        lo, hi = int(window[0]), int(window[1])
        if hi <= lo:
            raise ValueError("cluster_window_empty")
        weeks = list(range((lo - MONDAY) // WEEK, (hi - 1 - MONDAY) // WEEK + 1))
        if any(not lo <= t < hi for _, _, p in paths for t, _ in p):
            raise ValueError("cluster_exit_outside_window")
    pos = {w: i for i, w in enumerate(weeks)}
    vecs = []
    for _, _, p in paths:
        v = np.zeros(len(weeks))
        for t, x in p:
            v[pos[(t - MONDAY) // WEEK]] += x
        vecs.append(v)
    decidable = bool(observed) and len(weeks) >= MIN_WEEKS
    order = sorted(range(len(paths)), key=lambda i: (-paths[i][0], str(paths[i][1])))
    reps, label = [], [None] * len(paths)
    for i in order:
        v = vecs[i]
        hit = None
        for c, j in enumerate(reps):
            u = vecs[j]
            if np.array_equal(u, v) or np.array_equal(u, -v):
                hit = c
                break
        if hit is None and decidable and v.std() > 0:
            for c, j in enumerate(reps):
                u = vecs[j]
                if u.std() > 0 and abs(float(np.corrcoef(u, v)[0, 1])) >= rho:
                    hit = c
                    break
        if hit is None:
            reps.append(i)
            hit = len(reps) - 1
        label[i] = hit
    return label, len(weeks), decidable


def canonical_jobs(windows, pools, min_n):
    """Merge repeated windows/pools by canonical identity; flag pools that can never rebalance."""
    seen_w, ws = set(), []
    for w in windows:
        # the reader floors both ends to whole hours, so identity uses the hours it will load
        # (Main 7256110248 #1: +1 s at both ends must not mint a second id for the same grid)
        key = (int(w[0]) // HOUR * HOUR, int(w[1]) // HOUR * HOUR)
        if key[1] <= key[0]:
            raise ValueError("batch_window_empty_after_hour_floor")
        if key not in seen_w:
            seen_w.add(key)
            ws.append(key)
    seen_p, ps, merged = set(), [], 0
    for pool in pools:
        if len(pool) != len(set(pool)):
            raise ValueError("batch_duplicate_symbols_in_pool:" + ",".join(sorted(pool)))
        key = tuple(sorted(pool))
        if key in seen_p:
            merged += 1
            continue
        seen_p.add(key)
        ps.append(key)
    merged += len(windows) - len(ws)
    return ws, ps, merged


def cost_coverage(report):
    mark = report.get("settlement_mark", {})
    approx = mark.get("mark_candle", 0) + mark.get("contract_candle", 0)
    if mark.get("missing_cost_unknown", 0):
        return "COST_UNKNOWN_PRESENT"
    if approx:
        return "APPROXIMATE"
    return "EXACT" if mark.get("exact", 0) else "NO_SETTLEMENTS"


def run_family(root, window, pool, grid, *, warmup, reserved, draws, seed, fee_bps, capital, min_n, alpha,
               exact_settlements=None, fees=V.FULL_ROTATION):
    lo, hi = window
    base = dict(kind="xs_panel", window=[_iso(lo), _iso(hi)], pool=sorted(pool), coordinates=len(grid))
    if len(pool) < max(min_n, 2):
        # vec_panel_screen.book needs min_n live coins at once: this pool can never rebalance
        return dict(base, status="WAIT_POOL_BELOW_MIN_N", min_n=min_n, verdict="UNKNOWN", p=None, rows=[],
                    kept=[], missing=[], cost_coverage=None)
    opts = {"exact_settlements": exact_settlements} if exact_settlements is not None else {}
    ms, opn, close, qvol, funding, cost_known, report = L.load(
        root, start=_iso(lo - warmup * HOUR), end=_iso(hi), symbols=pool, reserved=reserved, **opts)
    fam = dict(base, kept=report["kept"], missing=sorted(set(pool) - set(report["kept"])),
               settlement_mark=report.get("settlement_mark"), cost_coverage=cost_coverage(report))
    if "exact_settlement_index_sha256" in report:
        fam["exact_settlement_index_sha256"] = report["exact_settlement_index_sha256"]
    if fam["missing"]:
        # a declared pool keeps its denominator: missing coins wait, never a subset family value
        return dict(fam, status="WAIT_SYMBOLS", verdict="UNKNOWN", p=None, rows=[])
    if opn.shape[0] < warmup + 2:
        return dict(fam, status="WAIT_WARMUP", verdict="UNKNOWN", p=None, rows=[])
    # the requested warmup must cover the longest feature lookback of this grid (Main 6105779941 on #917:
    # default 744 h vs the 745 h mom/720/24 needs; finite arrays cannot show an hour never requested).
    # Keep every planned row for diagnosis, even when its lookback is too short.
    needed, _ = L.full_grid_geometry(grid, warmup)
    fam["warmup_covers_grid"] = needed == warmup
    fam["window_fully_observed"] = fam["warmup_covers_grid"] and window_fully_observed(
        ms, opn, close, qvol, lo - warmup * HOUR, hi, cost_known=cost_known)
    kw = dict(start=warmup, end=opn.shape[0] - 1, capital=capital, fee_bps=fee_bps, min_n=min_n,
              cost_known=cost_known, fees=fees)               # one fee model for the observed run and the null
    risks = {}
    rows = V.screen(ms, opn, close, qvol, funding, grid, trace=True, _risk_cache=risks, **kw)
    tested_grid, tested_rows = [], []
    for cell, row in zip(grid, rows):
        covered = L.full_grid_geometry([cell], warmup)[0] == warmup
        row["warmup_covers_coordinate"] = covered
        if covered:
            tested_grid.append(cell)
            tested_rows.append(row)
    # The observed winner and every null draw must use the same covered cells.
    res = dict(verdict="UNKNOWN", p=None, p_low=None, draws_used=0)
    if draws and tested_grid:
        res = V.family_verdict_early_not(ms, opn, close, qvol, funding, tested_grid, tested_rows,
                                         draws=draws, seed=seed, alpha=alpha, _risk_cache=risks, **kw)
    if "incomplete_null" in res:
        fam["incomplete_null"] = res["incomplete_null"]
    p = res["p"] if res["p"] is not None else res.get("p_low")
    done = [r for r in tested_rows if r["status"] == "COMPLETE"]
    if res.get("p_upper_bound"):                               # BEATS by the upper end of its liquidation bounds
        fam["p_upper_bound"] = True
    return dict(fam, status="SCREENED", verdict=res["verdict"], p=p,
                p_exact=res["p"] is not None and not res.get("p_upper_bound"),
                draws_used=res["draws_used"], null_coordinates=len(tested_grid),
                complete=sum(r["status"] == "COMPLETE" for r in rows),
                incomplete=sum(r["net_usdt"] is None for r in rows),
                best=max(done, key=lambda r: r["net_usdt"]) if done else None, rows=rows)


def window_fully_observed(ms, opn, close, qvol, lo, hi, cost_known=None):
    """Every hour of [lo, hi) is on the grid and every declared coin has finite open, close and volume and,
    when given, proven funding there. Only then may a week with no exit count as a zero for clustering
    (Main 6105711582 on #917: a gap inside the window). run_family passes lo = window start - warmup, the
    whole read range every signal lookback and the 24h liquidity check draw from (Main 6105751555: a funding
    gap before the window dropped a carry decision while the window's own candles were complete)."""
    win = (ms >= lo) & (ms < hi)
    if int(win.sum()) != (int(hi) - int(lo)) // HOUR:
        return False
    if cost_known is not None and not np.asarray(cost_known)[win].all():
        return False
    return bool(np.isfinite(opn[win]).all() and np.isfinite(close[win]).all() and np.isfinite(qvol[win]).all())


def _one(args):
    root, w, pool, grid, kw = args
    return run_family(root, w, pool, grid, **kw)


def batch(root, *, windows, pools, reserved=None, grid=None, warmup=None, draws=199, seed=1,
          fee_bps=5.0, capital=600.0, min_n=30, alpha=0.05, seen=(), workers=1, fdr="by",
          exact_settlements=None, cluster_rho=0.7, fees=V.FULL_ROTATION):
    cluster_rho_value = valid_cluster_rho(cluster_rho)  # refuse before any data is read
    fees = V.fee_model(fees)
    grid = grid or V.default_grid()
    if warmup is None:
        warmup, _ = L.full_grid_geometry(grid, 24 * 31)
    seen = set(seen)
    t0, c0 = time.perf_counter(), time.process_time()
    kw = dict(warmup=warmup, reserved=reserved, draws=draws, seed=seed, fee_bps=fee_bps, capital=capital,
              min_n=min_n, alpha=alpha, exact_settlements=exact_settlements, fees=fees)
    windows, pools, merged = canonical_jobs(windows, pools, min_n)
    jobs = [(root, w, list(pool), grid, kw) for w in windows for pool in pools]
    active_workers = min(max(workers, 1), len(jobs))
    if active_workers > 1:
        # families are independent; results keep job order, so ids and BH are worker-count invariant
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=active_workers) as ex:
            families = list(ex.map(_one, jobs))
    else:
        families = [_one(j) for j in jobs]
    # m = families actually screened (pre-outcome: a pool below min_n or missing data never ran);
    # an UNKNOWN verdict stays in m with no p (Main 7256110248 #3)
    tested = [i for i, f in enumerate(families) if f["status"] == "SCREENED"]
    survivors = {tested[j] for j in bh([families[i]["p"] for i in tested], alpha, fdr)}
    power = fdr_power(len(tested), draws, alpha, fdr)
    effective, new, by_cost = [], [], {}
    for i, f in enumerate(families):
        f["survives_fdr"] = i in survivors
        counted = f["status"] == "SCREENED" and f["verdict"] != "UNKNOWN"
        for cell, row in zip(grid, f["rows"]):
            qid = question_id(f["kind"], cell, f["window"], f["pool"], fee_bps, capital, min_n, fees)
            row["question_id"] = qid
            if counted and row["status"] == "COMPLETE" and row["warmup_covers_coordinate"]:
                effective.append(qid)
                by_cost[f["cost_coverage"]] = by_cost.get(f["cost_coverage"], 0) + 1
                if qid not in seen:
                    seen.add(qid)   # a repeat inside one run is never new twice
                    new.append(qid)
    # Within-batch redundancy groups (isolated audit 7258231544 P0-2; Main 7258635671, GPT 7258752574 on
    # #906): counted coordinates of one window, across pools and grid cells, grouped on realized weekly PnL.
    # Windows are never merged. Descriptive only: not net-new, not added across batches.
    # The week axis is the whole frozen window, empty weeks 0 (GPT 7264334364 on #906); only COMPLETE rows
    # of fully loaded families get here, so every week on the axis was observed.
    # A window with any unobserved hour in any contributing family is not declared full (Main 6105711582):
    # it is grouped as undecidable, which never merges distinct paths.
    by_window, seen_obs, n_clusters, undecidable = {}, {}, 0, 0
    axis = {"FULL_WINDOW_EMPTY_WEEKS_ZERO": 0, "OBSERVATION_INCOMPLETE_UNDECIDABLE": 0}
    for (_, w, _, _, _), f in zip(jobs, families):
        if f["status"] == "SCREENED" and f["verdict"] != "UNKNOWN":
            for row in f["rows"]:
                if row["status"] == "COMPLETE" and row["warmup_covers_coordinate"]:
                    by_window.setdefault(tuple(w), []).append(row)
                    seen_obs[tuple(w)] = seen_obs.get(tuple(w), True) and f.get("window_fully_observed") is True
    for w, rows_w in by_window.items():
        full = seen_obs[w]
        label, _, decidable = clusters([(r["net_usdt"], r["question_id"], r.get("trace", [])) for r in rows_w],
                                       cluster_rho_value, window=w, observed=full)
        for r, c in zip(rows_w, label):
            r["cluster"] = c
        n_clusters += len(set(label))
        undecidable += 0 if decidable else 1
        axis["FULL_WINDOW_EMPTY_WEEKS_ZERO" if full else "OBSERVATION_INCOMPLETE_UNDECIDABLE"] += 1
    for f in families:
        for row in f["rows"]:
            row.pop("trace", None)
    return dict(schema="QF_RESEARCH_BATCH_V2", **SCOPE, alpha=alpha, fdr=fdr, draws=draws, fee_bps=fee_bps,
                execution_model=V.EXECUTION_MODEL, fee_model=fees,
                families=families,
                counts=dict(families=len(families), merged_duplicates=merged,
                            pool_below_min_n=sum(f["status"] == "WAIT_POOL_BELOW_MIN_N" for f in families),
                            screened=sum(f["status"] == "SCREENED" for f in families),
                            effective_by_cost_coverage=by_cost,
                            coordinates=sum(len(f["rows"]) for f in families), effective_tests=len(effective),
                            net_new_effective=len(new), survivors_fdr=len(survivors), recorded=False,
                            batch_window_clusters=n_clusters, cluster_rho=cluster_rho_value,
                            cluster_windows_undecidable=undecidable,
                            cluster_week_axis=axis),
                fdr_power=power,
                cost=dict(wall_seconds=round(time.perf_counter() - t0, 3), workers=workers, workers_used=active_workers,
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
    p.add_argument("--fees", choices=V.FEE_MODELS, default=V.FULL_ROTATION,
                   help="full_rotation: every leg pays both sides every period; turnover: only traded quantity")
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    p.add_argument("--warmup-hours", type=int,
                   help="override the default covering the full grid lookback (at least 31 days)")
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--cluster-rho", type=_cluster_rho_arg, default=0.7,
                   help="|corr| of realized weekly PnL at or above which two coordinates share a within-batch group")
    p.add_argument("--fdr", choices=("by", "bh"), default="by",
                   help="by: valid under any dependence (default); bh: needs independence/PRDS")
    p.add_argument("--exact-settlements",
                   help="JSON mapping symbols to pinned public funding pages, as panel_from_pit --exact-settlements")
    p.add_argument("--draws-for-power", action="store_true",
                   help="raise --draws so the minimum p can pass the first FDR rank at the planned m")
    p.add_argument("--seen")
    p.add_argument("--record")
    p.add_argument("--summary-only", action="store_true")
    a = p.parse_args(argv)
    from continuing_plan import node_research, research_reserved_windows
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:
        raise SystemExit("panel_runtime_without_research_configuration")
    seen = Path(a.seen).read_text().split() if a.seen and Path(a.seen).exists() else ()
    windows = quarters(L.P.clock(a.start), L.P.clock(a.end))
    draws = a.draws
    if a.draws_for_power:
        # planned m = windows x pools that can rebalance, frozen before any data is read
        ws, ps, _ = canonical_jobs(windows, a.pool, a.min_n)
        planned = len(ws) * sum(len(pool) >= max(a.min_n, 2) for pool in ps)
        need = fdr_power(planned, draws, a.alpha, a.fdr)["min_draws_for_one"]
        draws = max(draws, need or 0)
    out = batch(a.root, windows=windows, pools=a.pool, reserved=research_reserved_windows(a.runtime),
                warmup=a.warmup_hours, draws=draws, fee_bps=a.fee_bps, capital=a.capital, min_n=a.min_n,
                alpha=a.alpha, seen=seen, workers=a.workers, fdr=a.fdr, cluster_rho=a.cluster_rho,
                exact_settlements=a.exact_settlements, fees=a.fees)
    if a.record:
        fresh = commit_new(a.record, out["net_new_ids"])
        out["counts"].update(net_new_effective=len(fresh), recorded=True)
        out["net_new_ids"] = fresh
    else:
        out["counts"]["net_new_effective_unrecorded"] = out["counts"].pop("net_new_effective")
    if a.summary_only:
        for f in out["families"]:
            f.pop("rows")
        out.pop("net_new_ids")
    print(json.dumps(_clean(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
