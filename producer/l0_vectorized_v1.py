"""Bounded L0 signal prefilter; no execution, files, network or qualification.

New, separately frozen development grid: integer densification inside the
existing three-family min/max endpoints. It does not replace the 82-candidate
continuing plan. Signal operators mirror supply_core's templates: EMA above /
below (not a crossover), RSI14 with close-price BB20 lower band, and previous
Donchian high/low. NumPy kernels have scalar-reference tests; Freqtrade/TA-Lib
engine parity and complete costs must still be verified downstream.
"""
from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib
import json
import math

VERSION = "R41-L0-dense-development-v1"
SOURCE_COMMIT = "3e24563e2249b0027dd6cf2db8460a5cb7230a04"
MECHANISM_SOURCE_SHA256 = "735ebc4afc4e4119072eccf054e2b43cdd9b889d4a6fc89635012e2ffb0f2ee0"
PAIRS = ("BTC/USDT:USDT", "ETH/USDT:USDT", "BNB/USDT:USDT")
FAMILIES = ("trend", "mean_reversion", "breakout")
DOMAINS = {"trend": ((5, 32), (24, 96)), "mean_reversion": ((20, 40), (50, 70)),
           "breakout": ((12, 96), (6, 36))}
MODES = ("SYNTHETIC_CAPACITY", "REAL_HISTORY_FIXTURE", "PRODUCTION_HISTORY")
MAX_CANDIDATES = 20_000
MAX_BARS = 10_000
MAX_RAW_BYTES = 8 * 1024**2
MAX_BLOCK = 64
DEFAULT_WORKSPACE = 64 * 1024**2
HOUR_MS = 3_600_000


@dataclass(frozen=True)
class _Input:
    pair: str
    source_kind: str
    source_ref: str
    raw_sha256: str
    raw_bytes: int
    timestamps: tuple
    values: tuple


def _raw(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _hash(value):
    return hashlib.sha256(value if type(value) is bytes else _raw(value)).hexdigest()


def _ms(value):
    if type(value) is not str:
        raise ValueError("l0_utc_timestamp")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0 or dt.minute or dt.second or dt.microsecond:
        raise ValueError("l0_closed_hour_boundary")
    return int(dt.timestamp()) * 1000


IS_START = _ms("2025-06-01T00:00:00Z")
IS_END = _ms("2026-02-28T00:00:00Z")
OLD_OOS_START = _ms("2026-03-01T00:00:00Z")
OLD_OOS_END = _ms("2026-07-31T00:00:00Z")


def _coordinates(family):
    a, b = DOMAINS[family]
    for first in range(a[0], a[1] + 1):
        for second in range(b[0], b[1] + 1):
            if (first > second) if family == "breakout" else (first < second):
                yield first, second


def candidate_identity(candidate):
    """Only executable coordinates count; labels/aliases/warmup do not add IDs."""
    family, pair = candidate.get("family"), candidate.get("pair")
    first, second = candidate.get("first"), candidate.get("second")
    if (family not in FAMILIES or pair not in PAIRS or candidate.get("timeframe") != "1h"
            or type(first) is not int or type(second) is not int):
        raise ValueError("l0_candidate_scope")
    a, b = DOMAINS[family]
    if (not a[0] <= first <= a[1] or not b[0] <= second <= b[1]
            or (first <= second if family == "breakout" else first >= second)):
        raise ValueError("l0_candidate_coordinates")
    roi, stop = ("0.020", "-0.035") if family == "breakout" else ("0.015", "-0.030")
    semantics = {"version": VERSION, "mechanism_source_sha256": MECHANISM_SOURCE_SHA256,
                 "family": family, "pair": pair, "timeframe": "1h", "first": first,
                 "second": second, "roi": roi, "stoploss": stop}
    return _hash(semantics)


def freeze_plan(*, limit=10_000, mode="SYNTHETIC_CAPACITY",
                start_at="2025-06-01T00:00:00Z", end_at="2026-02-28T00:00:00Z"):
    """Small immutable-plan value, not a multi-MB candidate list/control file."""
    available = sum(sum(1 for _ in _coordinates(f)) for f in FAMILIES) * len(PAIRS)
    if type(limit) is not int or not 1 <= limit <= min(MAX_CANDIDATES, available) or mode not in MODES:
        raise ValueError("l0_finite_plan")
    start, end = _ms(start_at), _ms(end_at)
    if start >= end or start < OLD_OOS_END and end > OLD_OOS_START:
        raise ValueError("l0_old_final_oos_forbidden")
    if mode != "REAL_HISTORY_FIXTURE" and (start, end) != (IS_START, IS_END):
        raise ValueError("l0_production_is_scope")
    if end - start > MAX_BARS * HOUR_MS:
        raise ValueError("l0_window_bound")
    body = {"version": VERSION, "source_commit": SOURCE_COMMIT,
            "mechanism_source_sha256": MECHANISM_SOURCE_SHA256, "mode": mode,
            "pairs": list(PAIRS), "families": list(FAMILIES), "timeframe": "1h",
            "domains": DOMAINS, "candidate_limit": limit, "available_semantic_candidates": available,
            "start_ms": start, "end_ms": end, "warmup_bars": 96 if mode == "REAL_HISTORY_FIXTURE" else 240,
            "enumeration": "EQUAL_PAIR_QUOTAS_THEN_FAMILY_ROUND_ROBIN_LEXICOGRAPHIC",
            "research_purpose": "DEVELOPMENT_ONLY",
            "candidate_identity_scope": "L0_OPERATOR_AND_PAIR_NOT_NATIVE_STRATEGY_AST_HASH",
            "qualification": "L0_ONLY_NATIVE_BACKTEST_AND_FULL_COSTS_REQUIRED",
            "old_final_oos_excluded": [OLD_OOS_START, OLD_OOS_END],
            "current_continuing_plan_changed": False}
    # Round-trip tuples to JSON arrays so serialization/readback is identical.
    body = json.loads(_raw(body))
    return {"plan_sha256": _hash(body), "plan": body}


def _plan(value):
    if type(value) is not dict or set(value) != {"plan_sha256", "plan"} or _hash(value["plan"]) != value["plan_sha256"]:
        raise ValueError("l0_plan_identity")
    body = value["plan"]
    expected = freeze_plan(limit=body["candidate_limit"], mode=body["mode"],
        start_at=datetime.fromtimestamp(body["start_ms"] / 1000, timezone.utc).isoformat(),
        end_at=datetime.fromtimestamp(body["end_ms"] / 1000, timezone.utc).isoformat())
    if expected != value:
        raise ValueError("l0_plan_rule_changed")
    return body


def candidates(plan):
    body = _plan(plan)
    limit = body["candidate_limit"]
    for index, pair in enumerate(PAIRS):
        quota = limit // len(PAIRS) + (index < limit % len(PAIRS))
        pools = {family: iter(_coordinates(family)) for family in FAMILIES}
        emitted = 0
        while emitted < quota:
            added = False
            for family in FAMILIES:
                coordinate = next(pools[family], None)
                if coordinate is None:
                    continue
                first, second = coordinate
                item = {"pair": pair, "timeframe": "1h", "family": family,
                        "first": first, "second": second}
                item["candidate_id"] = candidate_identity(item)
                yield item
                emitted += 1
                added = True
                if emitted == quota:
                    break
            if not added:
                raise ValueError("l0_grid_exhausted_before_declared_count")


def input_rows(raw, *, pair, source_kind, source_ref, as_of_ms):
    """Read explicit raw bytes, never discover/open a caller's filesystem path.

    Source classification is caller-supplied, not independently authenticated.
    Six-column Freqtrade JSON and twelve-column Binance public rows are allowed.
    Raw bytes/hash remain separate from the numeric working representation.
    """
    if (type(raw) is not bytes or not 0 < len(raw) <= MAX_RAW_BYTES or pair not in PAIRS
            or source_kind not in MODES or type(source_ref) is not str or not 1 <= len(source_ref) <= 1024
            or type(as_of_ms) is not int):
        raise ValueError("l0_input_identity_or_bound")
    rows = json.loads(raw)
    if type(rows) is not list or not 2 <= len(rows) <= MAX_BARS:
        raise ValueError("l0_input_rows_bound")
    values, stamps, previous = [], [], None
    for row in rows:
        if type(row) is not list or len(row) not in (6, 12) or type(row[0]) is not int:
            raise ValueError("l0_ohlcv_schema")
        stamp = row[0]
        if (stamp % HOUR_MS or stamp + HOUR_MS > as_of_ms
                or previous is not None and stamp - previous != HOUR_MS):
            raise ValueError("l0_unclosed_gap_or_duplicate_bar")
        if any(type(v) not in (str, int, float) or type(v) is bool or len(str(v)) > 80 for v in row[1:6]):
            raise ValueError("l0_numeric_schema")
        numbers = [float(v) for v in row[1:6]]
        op, hi, lo, cl, vol = numbers
        if (any(not math.isfinite(v) for v in numbers) or min(op, hi, lo, cl) <= 0
                or lo > min(op, cl) or hi < max(op, cl) or vol < 0):
            raise ValueError("l0_invalid_ohlcv")
        stamps.append(stamp); values.append(numbers); previous = stamp
    return _Input(pair, source_kind, source_ref, _hash(raw), len(raw),
                  tuple(stamps), tuple(tuple(row) for row in values))


def _ema(np, close, period):
    # Same pandas ewm(span=period, adjust=False) recurrence as the frozen trend.
    result = np.empty(close.size, dtype=np.float64); result[0] = close[0]
    alpha = 2.0 / (period + 1)
    for i in range(1, close.size):
        result[i] = alpha * close[i] + (1 - alpha) * result[i-1]
    return result


def _rsi(np, close):
    result = np.full(close.size, np.nan)
    if close.size <= 14:
        return result
    changes = np.diff(close); gain = np.maximum(changes, 0); loss = np.maximum(-changes, 0)
    up, down = float(gain[:14].mean()), float(loss[:14].mean())
    for i in range(14, close.size):
        if i > 14:
            up = (up * 13 + gain[i-1]) / 14; down = (down * 13 + loss[i-1]) / 14
        result[i] = 100 * up / (up + down) if up + down else 0
    return result


def _rolling(np, values, period, operation):
    result = np.full(values.size, np.nan)
    if values.size >= period:
        view = np.lib.stride_tricks.sliding_window_view(values, period)
        result[period-1:] = getattr(view, operation)(axis=1)
    return result


def _features(np, values):
    op, high, low, close, volume = values.T
    features = {"close": close, "volume": volume, "rsi": _rsi(np, close)}
    middle = _rolling(np, close, 20, "mean")
    # The frozen MR calls TA-Lib BBANDS(close, 20, 2, 2): population variance.
    deviation = np.full(close.size, np.nan)
    if close.size >= 20:
        deviation[19:] = np.lib.stride_tricks.sliding_window_view(close, 20).std(axis=1, ddof=0)
    features["bb_lower"] = middle - 2 * deviation
    for period in range(5, 97):
        features["ema", period] = _ema(np, close, period)
    for period in range(12, 97):
        features["high", period] = np.roll(_rolling(np, high, period, "max"), 1)
        features["high", period][0] = np.nan
    for period in range(6, 37):
        features["low", period] = np.roll(_rolling(np, low, period, "min"), 1)
        features["low", period][0] = np.nan
    return features


def scan_blocks(plan, inputs, *, block_size=MAX_BLOCK, workspace_bytes=DEFAULT_WORKSPACE, admit=None):
    """Yield bounded batches; caller owns existing queues/guard/checkpoint.

    Production requires the existing resource guard callback at each block.
    Workspace cap is a conservative NumPy-array estimate, NOT total process RSS.
    No emitted count is a Freqtrade run, completed trade, or economic acceptance.
    """
    body = _plan(plan)
    if (type(block_size) is not int or not 1 <= block_size <= MAX_BLOCK
            or type(workspace_bytes) is not int or not 1_048_576 <= workspace_bytes <= DEFAULT_WORKSPACE):
        raise ValueError("l0_workspace_or_block_bound")
    if body["mode"] == "PRODUCTION_HISTORY" and not callable(admit):
        raise ValueError("l0_existing_resource_guard_required")
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("l0_numpy_missing_no_install") from exc
    if type(inputs) is not dict or set(inputs) != set(PAIRS):
        raise ValueError("l0_three_pair_input_binding")
    processed = 0
    for pair in PAIRS:
        source = inputs[pair]
        if type(source) is not _Input or source.pair != pair or source.source_kind != body["mode"]:
            raise ValueError("l0_source_classification")
        stamps = np.asarray(source.timestamps, dtype=np.int64)
        n = stamps.size
        # 212 cached float vectors + input/scratch and bounded bool/float blocks.
        estimate = n * (240 * 8 + block_size * 24) + 1_048_576
        if estimate > workspace_bytes:
            raise ValueError("l0_workspace_budget_before_allocation")
        left = body["start_ms"] - body["warmup_bars"] * HOUR_MS
        if (n > MAX_BARS or n <= body["warmup_bars"] or stamps[0] > left
                or stamps[-1] + HOUR_MS < body["end_ms"]
                or np.any((stamps >= OLD_OOS_START) & (stamps < OLD_OOS_END))):
            raise ValueError("l0_window_or_preheat_or_old_oos")
        if body["mode"] == "PRODUCTION_HISTORY" and (stamps[0] < left or stamps[-1] >= body["end_ms"]):
            raise ValueError("l0_production_exact_frozen_window")
        if admit is not None and admit() is not True:
            yield {"state": "WAIT_EXISTING_RESOURCE_GUARD", "processed_before_block": processed,
                   "plan_sha256": plan["plan_sha256"], "source_kind": body["mode"], "results": []}
            return
        values = np.asarray(source.values, dtype=np.float64)
        if values.shape != (n, 5) or not np.all(np.isfinite(values)):
            raise ValueError("l0_input_working_shape")
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                features = _features(np, values)
        except FloatingPointError as exc:
            raise ValueError("l0_derived_numeric_overflow") from exc
        mask = (stamps >= body["start_ms"]) & (stamps < body["end_ms"])
        pending = []
        stream = (c for c in candidates(plan) if c["pair"] == pair)
        for first in stream:
            pending.append(first)
            if len(pending) < block_size:
                continue
            yield from _block(np, plan, body, source, features, mask, pending, processed, estimate, admit)
            if admit is not None and not pending:
                return
            processed += len(pending); pending = []
        if pending:
            yield from _block(np, plan, body, source, features, mask, pending, processed, estimate, admit)
            if admit is not None and not pending:
                return
            processed += len(pending)
        # Do not build the next pair's complete cache while retaining this one.
        del features, values, stamps, mask


def _block(np, plan, body, source, f, mask, chunk, processed, estimate, admit):
    if admit is not None and admit() is not True:
        chunk.clear()
        yield {"state": "WAIT_EXISTING_RESOURCE_GUARD", "processed_before_block": processed,
               "plan_sha256": plan["plan_sha256"], "source_kind": body["mode"], "results": []}
        return
    entry = np.empty((len(chunk), mask.size), dtype=np.bool_)
    exit_ = np.empty_like(entry)
    for i, candidate in enumerate(chunk):
        a, b, family = candidate["first"], candidate["second"], candidate["family"]
        if family == "trend":
            entry[i] = (f["ema", a] > f["ema", b]) & (f["volume"] > 0)
            exit_[i] = (f["ema", a] < f["ema", b]) & (f["volume"] > 0)
        elif family == "mean_reversion":
            entry[i] = (f["rsi"] < a) & (f["close"] < f["bb_lower"])
            exit_[i] = f["rsi"] > b
        else:
            entry[i] = f["close"] > f["high", a]
            exit_[i] = f["close"] < f["low", b]
    entries = np.count_nonzero(entry & mask, axis=1)
    exits = np.count_nonzero(exit_ & mask, axis=1)
    rows = [{**candidate, "entry_signal_bars": int(entries[i]), "exit_signal_bars": int(exits[i]),
             "classification": "ZERO_ENTRY_SIGNAL" if entries[i] == 0 else "L0_SIGNAL_CANDIDATE",
             "native_research_runs": 0, "costs": "NOT_MODELLED_IN_L0", "qualification": "NOT_GRANTED"}
            for i, candidate in enumerate(chunk)]
    yield {"state": "L0_BLOCK_CALCULATED", "plan_sha256": plan["plan_sha256"],
           "source_kind": body["mode"], "raw_source_sha256": source.raw_sha256,
           "source_ref": source.source_ref, "evaluation_bars": int(np.count_nonzero(mask)),
           "processed_before_block": processed, "numpy_workspace_estimate_bytes": estimate,
           "total_process_rss": "MEASURE_SEPARATELY", "native_engine_parity": "NOT_YET_VERIFIED",
           "results": rows}
