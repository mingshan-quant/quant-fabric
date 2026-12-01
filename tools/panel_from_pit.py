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
* `cost_known[t, j]` is True only for hours whose funding is proven by the
  settlement clock itself (`_proven`): only between consecutive observed
  settlements at most min(both declared intervals) apart. Before the first and
  after the last observed settlement, across a month edge with a missing
  settlement, a truncated archive, a non-ACQUIRED or empty funding task, or a
  settlement with neither a mark nor a contract candle open, hours stay unknown.
  Exact REST settlement pages (research_funding_clock) remain the native path. A leg held across such an hour is INCOMPLETE and a
  carry signal whose lookback touches one is NaN, so an unproven settlement is
  never charged as zero.
* The monthly funding archive carries settlement time and rate only. By
  default, settlement marks use hour opens, counted in `settlement_mark`.
  With --exact-settlements, use the pinned public funding pages and require
  one-to-one time and rate agreement before using their settlement marks.
  Missing, additional or unsupported events never fall back to hour opens.
* The window may not touch a reserved (frozen validation) interval declared by
  the research runtime; the CLI requires --runtime holding an actual research
  configuration and refuses an overlap.
* With --closed-days, use the periodic collector's immutable UTC day receipts
  for the entire declared cohort and window. Funding uses the original page's
  exact marks, including distinct events at the same timestamp. An absent
  symbol-day stays uncovered and stops this cohort from being ranked.
* Reads a manifest written by atomic rename and verifies every original by
  size and SHA-256, so it takes no acquisition lock and never blocks a
  running collector.
* `extras=True` (load, load_closed_days) appends one dict of (hours, symbols)
  arrays to the returned tuple: the kline columns the panel does not use
  (EXTRAS: high, low, the bar's own quote volume, number of trades, taker-buy
  quote volume), on the row of the bar's open time exactly like close and
  qvol; an hour with no candle stays NaN. load reads the three flow columns
  from the same checksummed archive the selected rows were cut from. Without
  the option nothing more is read and the returned tuple is what it was.
  Both loaders refuse (panel_extras_contract:<rule>:<symbol>) a symbol whose
  extras break extras_problem: taker-buy above the bar's quote volume, low
  above high, a fractional trade count, a non-positive price. Never clipped.
"""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import io
import json
import math
import sys
from pathlib import Path
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "core" / "producer")]
from producer import pit_history as P  # noqa: E402

HOUR = 3_600_000
EXTRAS = ("high", "low", "quote_volume", "count", "taker_quote")       # kline columns 2, 3, 7, 8, 10
RANGE_COLUMNS, ACTIVITY_COLUMNS = EXTRAS[:2], EXTRAS[:4]


def extras_problem(high=None, low=None, quote_volume=None, count=None, taker_quote=None):
    """The first rule of the kline extras contract that the given arrays break, or None.

    NaN is a bar not known and passes; every known value is finite, prices are positive, low <= high,
    the number of trades is a whole number >= 0, and taker-buy quote volume lies in [0, quote volume].
    A value that breaks it is refused, never clipped into range.
    """
    given = dict(high=high, low=low, quote_volume=quote_volume, count=count, taker_quote=taker_quote)
    arr = {k: np.asarray(v, float) for k, v in given.items() if v is not None}
    for name, a in arr.items():
        if np.isinf(a).any() or (a < 0).any():
            return "negative_or_infinite:" + name
    for name in ("high", "low"):
        if name in arr and (arr[name] == 0).any():
            return "nonpositive_price:" + name
    if {"high", "low"} <= arr.keys() and (arr["low"] > arr["high"]).any():
        return "low_above_high"
    if "count" in arr:
        n = arr["count"][np.isfinite(arr["count"])]
        if (n != np.floor(n)).any():
            return "count_not_integer"
    if {"quote_volume", "taker_quote"} <= arr.keys() and (arr["taker_quote"] > arr["quote_volume"]).any():
        return "taker_above_quote_volume"
    if "count" in arr:                   # no trade, no volume: (4, 4, 0) would read as the strongest buying (GPT 6118869886)
        none = arr["count"] == 0
        for name in ("quote_volume", "taker_quote"):
            if name in arr and (none & (arr[name] > 0)).any():
                return "volume_without_trades"
    return None


def _contract(more, symbol, rows=slice(None), col=slice(None)):
    problem = extras_problem(**{name: array[rows, col] for name, array in more.items()})
    if problem:
        raise ValueError("panel_extras_contract:" + problem + ":" + symbol)


def _rows(task):
    return P.archive_rows(task) if task["state"] == "ACQUIRED" else None


def exact_extras(symbol, high, low, quote_volume, count, taker_quote):
    """The five kline extras of one source row, checked on their original decimal text, then as floats.

    The contract of extras_problem, applied before any rounding: 1.00000000000000001 trades or a taker-buy
    volume one unit in the 17th digit above the bar's quote volume are refused, though float would make
    them look whole or equal (Main 6118828762). An exact tie and a whole count pass.
    """
    return _exact_columns(symbol, (high, low, quote_volume, count, taker_quote))


def _exact_columns(symbol, raw):
    """Check the original decimal values for the selected price, activity or full flow columns."""
    try:
        values = tuple(Decimal(str(v)) for v in raw)
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("panel_extras_values:" + symbol) from error
    if not all(v.is_finite() and v >= 0 for v in values):
        raise ValueError("panel_extras_values:" + symbol)
    high, low = values[:2]
    problem = ("nonpositive_price:high" if high == 0 else "nonpositive_price:low" if low == 0
               else "low_above_high" if low > high else None)
    if not problem and len(values) >= 4:
        quote, count = values[2:4]
        problem = ("count_not_integer" if count != count.to_integral_value()
                   else "taker_above_quote_volume" if len(values) == 5 and values[4] > quote
                   else "volume_without_trades" if count == 0 and quote > 0 else None)
    if problem:
        raise ValueError("panel_extras_contract:" + problem + ":" + symbol)
    return tuple(float(v) for v in values)


def _flow(symbol, tasks, lo, hi, extra_columns):
    """Per open time in [lo, hi): (quote volume, trades, taker-buy quote volume), the columns the selected
    rows drop, from the pinned archive each ACQUIRED task was decoded from, over the rows that task selects.

    Only rows that enter the requested window are read for values (Main 6118828762: a bad row after the
    window must not change the window's result); the archive itself is still pinned whole by its checksum.
    """
    out = {}
    indices = (2, 3, 7, 8, 10)[:len(extra_columns)]
    for task in tasks:
        if task["state"] != "ACQUIRED":
            continue
        with zipfile.ZipFile(io.BytesIO(P.pinned(task["originals"]["archive"]))) as archive:
            (member,) = archive.namelist()
            body = archive.read(member).decode("utf-8-sig")
        for columns in csv.reader(io.StringIO(body)):
            if not columns or columns[0] == "open_time":
                continue
            stamp = int(columns[0])
            if not (task["start_ms"] <= stamp < task["end_ms"] and lo <= stamp < hi):
                continue
            values = _exact_columns(symbol, (columns[i] for i in indices))[2:]
            if out.setdefault(stamp, values) != values:
                raise ValueError("panel_overlap_conflict:" + symbol + ":klines")
    return out


def _span(task, lo, hi):
    return max(task["start_ms"], lo), min(task["end_ms"], hi)


TOLERANCE_MS = 60_000


def _proven(acquired, clock):
    """Intervals in which no settlement can be missing, from observed settlements only.

    ACQUIRED proves the archive bytes, not the settlement range (Main 7250262473).
    Between two consecutive observed settlements a and b no third one is missing
    only when b - a <= min(interval_a, interval_b) + tolerance: a missed settlement
    m makes b - a exceed b - m (the period ending at b) and m - a (the period after a),
    whichever of the two the archive's declared interval describes, so a change of
    clock (GPT 6101399556) or a month edge (Main 7250549024) cannot hide one.
    Nothing is proven before the first or after the last observed settlement, and
    no task edge extends a proof. `acquired` is kept for the call signature.
    """
    stamps = sorted(clock)
    out = []
    for a, b in zip(stamps, stamps[1:]):
        if b - a <= min(clock[a], clock[b]) + TOLERANCE_MS:
            if out and out[-1][1] == a:
                out[-1][1] = b
            else:
                out.append([a, b])
    return out


def _window(start, end, reserved):
    lo = P.clock(start) // HOUR * HOUR
    hi = P.clock(end) // HOUR * HOUR
    if hi <= lo:
        raise ValueError("panel_window")
    if reserved:
        from continuing_plan import research_reserved_overlap
        span = tuple(datetime.fromtimestamp(x / 1000, timezone.utc) for x in (lo, hi))
        hit = research_reserved_overlap(reserved, [span])
        if hit is not None:
            raise ValueError("panel_reserved_window:" + hit)
    return lo, hi


def _report(lo, hi, symbols, reserved):
    return dict(schema="QF_PIT_PANEL_LOAD_V1", window=[lo, hi], hours=(hi - lo) // HOUR,
                discovered=len(symbols), uncovered=[], no_candles=[], kept=[],
                settlement_mark=dict(mark_candle=0, contract_candle=0, missing_cost_unknown=0),
                reserved_checked=reserved is not None,
                scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED")


def settlement_marks_verified(report):
    """Only marks of events actually returned by this successful load are covered.

    The index and daily receipts are checked by the loaders. This report must
    accompany their same returned arrays. Uncovered cells still use cost_known.
    """
    def sha256_pin(value):
        return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)

    counts = report.get("settlement_mark")
    if (not isinstance(counts, dict) or type(counts.get("exact")) is not int or counts["exact"] <= 0
            or any(counts.get(key) != 0 for key in ("mark_candle", "contract_candle", "missing_cost_unknown"))):
        return False
    if report.get("source") == "PUBLISHED_CLOSED_UTC_DAYS":
        receipts = report.get("closed_day_receipts")
        return isinstance(receipts, list) and bool(receipts) and all(
            isinstance(row, dict) and sha256_pin(row.get("sha256")) for row in receipts)
    return sha256_pin(report.get("exact_settlement_index_sha256"))


def load_closed_days(root, *, start, end, symbols, reserved=None, extras=False):
    """Load the published half-open UTC window without contacting the exchange."""
    if not symbols or len(set(symbols)) != len(symbols):
        raise ValueError("panel_closed_day_cohort")
    universe = sorted(symbols)
    lo, hi = _window(start, end, reserved)
    day_ms = 24 * HOUR
    now = datetime.now(timezone.utc)
    if (P.clock(start) != lo or P.clock(end) != hi or lo % day_ms or hi % day_ms
            or hi > int(now.timestamp() * 1000) // day_ms * day_ms):
        raise ValueError("panel_closed_day_window")
    ms = np.arange(lo, hi, HOUR, dtype=np.int64)
    shape = (ms.size, len(universe))
    opn, close, qvol = (np.full(shape, np.nan) for _ in range(3))
    known = np.zeros(shape, dtype=bool)
    more = {name: np.full(shape, np.nan) for name in EXTRAS} if extras else None
    report = _report(lo, hi, universe, reserved)
    report["source"] = "PUBLISHED_CLOSED_UTC_DAYS"
    report["closed_day_receipts"] = []
    report["settlement_mark"]["exact"] = 0
    funding = []
    for col, sym in enumerate(universe):
        times, rates, marks = [], [], []
        seen = False
        for left in range(lo, hi, day_ms):
            day = datetime.fromtimestamp(left / 1000, timezone.utc).date().isoformat()
            original = P.read_closed_day(root, day, sym, now=now)
            if original is None:
                report["uncovered"].append(dict(symbol=sym, state="NOT_PUBLISHED",
                                                start_ms=left, end_ms=left + day_ms))
                continue
            pages, receipt_sha = original
            offset = (left - lo) // HOUR
            candles = np.asarray([(r[1], r[4], r[7]) for r in pages["klines"]], dtype=float)
            events = pages["fundingRate"]
            cost_values = np.asarray([(r["fundingRate"], r["markPrice"]) for r in events], dtype=float)
            if (not np.isfinite(candles).all() or (candles[:, :2] <= 0).any() or (candles[:, 2] < 0).any()
                    or not np.isfinite(cost_values).all() or (cost_values[:, 1] <= 0).any()):
                raise ValueError("panel_closed_day_numeric_values")
            opn[offset:offset + 24, col], close[offset:offset + 24, col], qvol[offset:offset + 24, col] = candles.T
            if more is not None:
                rest = np.asarray([exact_extras(sym, r[2], r[3], r[7], r[8], r[10]) for r in pages["klines"]],
                                  dtype=float)
                for name, column in zip(EXTRAS, rest.T):
                    more[name][offset:offset + 24, col] = column
                _contract(more, sym, slice(offset, offset + 24), col)
            known[offset:offset + 24, col] = True
            times.extend(r["fundingTime"] for r in events)
            rates.extend(cost_values[:, 0])
            marks.extend(cost_values[:, 1])
            report["settlement_mark"]["exact"] += len(events)
            report["closed_day_receipts"].append(dict(day=day, symbol=sym, sha256=receipt_sha))
            seen = True
        report["kept" if seen else "no_candles"].append(sym)
        funding.append((np.asarray(times, dtype=np.int64), np.asarray(rates), np.asarray(marks)))
    out = ms, opn, close, qvol, funding, known, report
    return out + (more,) if extras else out


def _exact_marks(pages, symbol, lo, hi, archived_rates):
    pins = pages.get(symbol)
    if not isinstance(pins, list) or not pins:
        raise ValueError("panel_exact_pages_missing:" + symbol)
    marks = {}
    for pin in pins:
        rows = json.loads(P.pinned(pin))
        if not isinstance(rows, list):
            raise ValueError("panel_exact_page_shape:" + symbol)
        for row in rows:
            if not isinstance(row, dict) or not {"symbol", "fundingTime", "fundingRate", "markPrice"} <= row.keys():
                raise ValueError("panel_exact_event_identity:" + symbol)
            stamp = row["fundingTime"]
            if row["symbol"] != symbol or type(stamp) is not int:
                raise ValueError("panel_exact_event_identity:" + symbol)
            if not lo <= stamp < hi:
                continue
            if stamp in marks or row.get("rateType", "Regular") != "Regular":
                raise ValueError("panel_exact_event_identity:" + symbol)
            try:
                rate = Decimal(str(row["fundingRate"]))
                mark = float(row["markPrice"])
            except (InvalidOperation, TypeError, ValueError, OverflowError) as error:
                raise ValueError("panel_exact_event_numeric:" + symbol) from error
            if (isinstance(row["markPrice"], bool) or not rate.is_finite()
                    or not math.isfinite(mark) or mark <= 0):
                raise ValueError("panel_exact_event_numeric:" + symbol)
            if archived_rates.get(stamp) != rate:
                raise ValueError("panel_exact_archive_mismatch:" + symbol)
            marks[stamp] = mark
    if marks.keys() != archived_rates.keys():
        raise ValueError("panel_exact_archive_mismatch:" + symbol)
    return marks


def load(root, *, start=None, end=None, symbols=None, reserved=None, exact_settlements=None, extras=False,
         extra_columns=()):
    """Append only the requested kline columns, or all five with the original extras=True."""
    if extra_columns not in ((), RANGE_COLUMNS, ACTIVITY_COLUMNS) or extras and extra_columns:
        raise ValueError("panel_extras_conflicting_selection")
    columns = EXTRAS if extras else extra_columns
    state = P.load_manifest(root)
    cfg = state["config"]
    lo, hi = _window(start or cfg["start"], end or cfg["end"], reserved)
    universe = sorted(symbols or state["symbols"])
    if len(universe) != len(set(universe)):
        raise ValueError("panel_duplicate_symbols")
    by = {}
    for task in state["tasks"].values():
        # funding tasks just outside the window still prove the settlement clock at its edges
        pad = 2 * 86_400_000 if task["kind"] == "fundingRate" else 0
        if task["symbol"] in universe and task["start_ms"] < hi + pad and task["end_ms"] > lo - pad:
            by.setdefault((task["symbol"], task["kind"]), []).append(task)
    ms = np.arange(lo, hi, HOUR, dtype=np.int64)
    T = ms.size
    report = _report(lo, hi, universe, reserved)
    exact_pages = None
    if exact_settlements is not None:
        source = exact_settlements if isinstance(exact_settlements, bytes) else Path(exact_settlements).read_bytes()
        exact_pages = json.loads(source)
        if not isinstance(exact_pages, dict) or not exact_pages:
            raise ValueError("panel_exact_index_shape")
        report["exact_settlement_index_sha256"] = P.digest(source)
        report["settlement_mark"]["exact"] = 0
    cols = []
    for sym in universe:
        for kind in ("klines", "markPriceKlines", "fundingRate"):
            for task in sorted(by.get((sym, kind), []), key=lambda t: t["start_ms"]):
                a, b = _span(task, lo, hi)
                if task["state"] != "ACQUIRED" and a < b:
                    report["uncovered"].append(dict(symbol=sym, kind=kind, state=task["state"],
                                                    start_ms=int(a), end_ms=int(b)))
        grid = {}
        for kind in ("klines", "markPriceKlines"):
            hours = {}
            for task in by.get((sym, kind), []):
                for row in _rows(task) or ():
                    stamp = int(row[0])
                    if columns == RANGE_COLUMNS and kind == "klines" and lo <= stamp < hi:
                        _exact_columns(sym, row[2:4])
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
    cost_known = np.zeros((T, N), dtype=bool)
    more = {name: np.full((T, N), np.nan) for name in columns}
    for j, (sym, grid) in enumerate(cols):
        flow = _flow(sym, by.get((sym, "klines"), []), lo, hi, columns) if len(columns) > 2 else None
        for stamp, (o, high, low, c, vol) in grid["klines"].items():
            i = (stamp - lo) // HOUR
            if 0 <= i < T:
                opn[i, j], close[i, j], qvol[i, j] = o, c, vol * c
                if more:
                    more["high"][i, j], more["low"][i, j] = high, low
                if flow is not None:
                    if stamp not in flow:
                        raise ValueError("panel_extras_missing:" + sym)
                    for name, value in zip(columns[2:], flow[stamp]):
                        more[name][i, j] = value
        if more:
            _contract(more, sym, col=j)
        ev, rate, mark = [], [], []
        events, clock = {}, {}
        acquired = [t for t in by.get((sym, "fundingRate"), []) if t["state"] == "ACQUIRED"]
        for task in acquired:
            for row in _rows(task):
                stamp = int(row[0])
                clock[stamp] = float(row[1]) * HOUR
                if lo <= stamp < hi:
                    if exact_pages is not None and stamp in events:
                        raise ValueError("panel_exact_archive_duplicate:" + sym)
                    events[stamp] = row[2]
        exact_marks = (
            _exact_marks(exact_pages, sym, lo, hi, {t: Decimal(str(r)) for t, r in events.items()})
            if exact_pages is not None else None
        )
        for a, b in _proven(acquired, clock):
            first, last = -(-(a - lo) // HOUR), (b - lo) // HOUR       # hours wholly inside [a, b]
            cost_known[max(first, 0):max(min(last, T), 0), j] = True
        for stamp in sorted(events):
            hour = stamp // HOUR * HOUR
            m = grid["markPriceKlines"].get(hour)
            if exact_marks is not None:
                price, key = exact_marks[stamp], "exact"
            elif m is not None:
                price, key = m[0], "mark_candle"
            elif hour in grid["klines"]:
                price, key = grid["klines"][hour][0], "contract_candle"
            else:
                report["settlement_mark"]["missing_cost_unknown"] += 1
                cost_known[(hour - lo) // HOUR, j] = False
                continue
            report["settlement_mark"][key] += 1
            ev.append(stamp), rate.append(float(events[stamp])), mark.append(price)
        funding.append((np.asarray(ev, dtype=np.int64), np.asarray(rate), np.asarray(mark)))
        report["kept"].append(sym)
    out = ms, opn, close, qvol, funding, cost_known, report
    return out + (more,) if more else out


def load_price_feature_closes(root, *, start, end, symbols, reserved=None):
    """At each decision hour expose only closes of the immediately preceding bar.

    Gaps remain NaN. An absent file or a missing predecessor must not become
    a neutral premium or be filled with the next bar's close.
    """
    lo, hi = _window(start, end, reserved)
    if lo != P.clock(start) or hi != P.clock(end):
        raise ValueError("panel_feature_hour_alignment")
    symbols = tuple(symbols)
    if not symbols or len(symbols) != len(set(symbols)):
        raise ValueError("panel_feature_symbol_scope")
    state = P.load_manifest(root)
    if any(symbol not in state["symbols"] for symbol in symbols):
        raise ValueError("panel_feature_unknown_symbol")
    if reserved is not None:
        predecessor = datetime.fromtimestamp((lo - HOUR) / 1000, timezone.utc).isoformat()
        _window(predecessor, end, reserved)
    grid = np.arange(lo, hi, HOUR, dtype=np.int64)
    columns = {symbol: j for j, symbol in enumerate(symbols)}
    closes = {kind: np.full((len(grid), len(columns)), np.nan) for kind in P.PRICE_FEATURE_KINDS}
    for task in state["tasks"].values():
        kind, symbol = task["kind"], task["symbol"]
        if (kind not in closes or symbol not in columns or task["state"] != "ACQUIRED"
                or task["start_ms"] >= hi - HOUR or task["end_ms"] <= lo - HOUR):
            continue
        for row in P.archive_rows(task):
            i, remainder = divmod(row[0] + HOUR - lo, HOUR)
            if remainder:
                raise ValueError("panel_feature_clock")
            if not 0 <= i < len(grid):
                continue
            value = float(row[4])
            prior = closes[kind][i, columns[symbol]]
            if not math.isfinite(value) or (math.isfinite(prior) and prior != value):
                raise ValueError("panel_feature_overlap_or_invalid")
            closes[kind][i, columns[symbol]] = value
    return grid, closes


def full_grid_geometry(grid, configured_warmup):
    """Hours in a common window that can price even the longest first exit."""
    feature_warmup = max(L + gap + (kind != "carry") for kind, L, gap, _, _ in grid)
    warmup = max(configured_warmup, feature_warmup, 24)
    horizon = max(rebalance for _, _, _, rebalance, _ in grid)
    return warmup, warmup + horizon + 1


def main(argv=None):
    import vec_panel_screen as V
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--symbols", nargs="+")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--closed-days", action="store_true",
                        help="read existing UTC day receipts for a declared window and cohort")
    source.add_argument("--exact-settlements",
                        help="JSON mapping symbols to pinned public funding pages (path, bytes, sha256)")
    p.add_argument("--runtime", required=True,
                   help="research runtime whose reserved (frozen validation) windows the panel must not touch")
    p.add_argument("--warmup-hours", type=int, default=24 * 31)
    p.add_argument("--full-grid", action="store_true",
                   help="wait for a common window that includes the longest exit")
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--null-early-not", action="store_true",
                   help="fixed-B early NOT: stop once (1+h)/(B+1) > alpha, only when no draw can be UNKNOWN")
    p.add_argument("--fee-bps", type=float, default=15.0)
    p.add_argument("--capital", type=float, default=600.0)
    p.add_argument("--min-n", type=int, default=30)
    a = p.parse_args(argv)
    from continuing_plan import node_research, research_reserved_windows
    # "checked" needs an actual research configuration, not just a path (Main 7250262473 on #875)
    if not Path(a.runtime).is_dir() or node_research(a.runtime) is None:
        raise SystemExit("panel_runtime_without_research_configuration")
    if a.closed_days and not (a.start and a.end and a.symbols):
        p.error("--closed-days requires --start, --end and --symbols")
    reader = load_closed_days if a.closed_days else load
    source_options = {"exact_settlements": a.exact_settlements} if a.exact_settlements is not None else {}
    ms, opn, close, qvol, funding, cost_known, report = reader(
        a.root, start=a.start, end=a.end, symbols=a.symbols, reserved=research_reserved_windows(a.runtime),
        **source_options)
    grid = V.default_grid()
    warmup = a.warmup_hours
    required = warmup + 2
    out = dict(load=report, execution_model=V.EXECUTION_MODEL)
    if a.full_grid:
        warmup, required = full_grid_geometry(grid, warmup)
        out["evaluation_window"] = {"warmup_hours": warmup, "required_hours": required,
                                    "available_hours": opn.shape[0]}
    if a.closed_days and report["uncovered"]:
        out.update(best=None, status="WAIT_CLOSED_DAY_COHORT")
    elif opn.shape[0] < required and (a.closed_days or a.full_grid):
        reason = "WAIT_WARMUP" if opn.shape[0] <= warmup + 1 else "WAIT_COMMON_EVALUATION_WINDOW"
        out.update(best=None, status=reason)
    elif opn.shape[1] and opn.shape[0] >= required:
        kw = dict(start=warmup, end=opn.shape[0] - 1, capital=a.capital, fee_bps=a.fee_bps,
                  min_n=a.min_n, cost_known=cost_known, verified_settlement_marks=settlement_marks_verified(report))
        rows = V.screen(ms, opn, close, qvol, funding, grid, **kw)
        out["coordinates"] = len(rows)
        out["incomplete"] = sum(r["net_usdt"] is None for r in rows)
        out["no_rebalance"] = sum(r["status"] == "NO_REBALANCE" for r in rows)
        # a coordinate that never rebalanced is reported, never ranked (Main 7249909715 on #875)
        done = [r for r in rows if r["status"] == "COMPLETE"]
        out["best"] = max(done, key=lambda r: r["net_usdt"]) if done else None
        if a.draws:
            if a.null_early_not:
                res = V.family_verdict_early_not(ms, opn, close, qvol, funding, grid, rows, draws=a.draws, seed=1, **kw)
            else:
                null = V.family_max_null(ms, opn, close, qvol, funding, grid, draws=a.draws, seed=1, **kw)
                res = V.family_verdict_details(rows, null)
            out["verdict"], out["null_rank_p"], out["null_draws_used"] = res["verdict"], res["p"], res["draws_used"]
            out["null_rank_p_bounds"], out["null_early"] = [res["p_low"], res["p_high"]], res["early"]
            out["null_rank_p_kind"] = ("UPPER_BOUND" if res.get("p_upper_bound") else
                                       "EXACT" if res["p"] is not None else "UNKNOWN")
            if "incomplete_null" in res:
                out["incomplete_null"] = res["incomplete_null"]
        out["rows"] = rows
    print(json.dumps(out, default=lambda x: None if isinstance(x, float) and not math.isfinite(x) else float(x)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
