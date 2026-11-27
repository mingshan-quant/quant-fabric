"""Offline paired null-method diagnostic; never produces TEST/LIVE eligibility.

Both methods consume exactly the same fixed, causal entry masks and net potential
trade payoffs. The peer circular shift is a reconstruction of the specification
in #729 comment 7216151739, not the peer's unavailable implementation. It tests
signal/outcome alignment. The centered common time-block bootstrap tests a
positive net mean. These null hypotheses need not agree.

Unmodified real data has no known alpha labels. Error/power measurements below
come ONLY from explicitly transformed real-data-derived calibration panels with
known conditional means; they are not historical market false-positive rates.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import time

import numpy as np


HOUR_MS = 3_600_000


def utc_ms(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def funding_between(prefix, entry, exit_):
    """Prefix has leading zero; include settlements strictly after entry to exit."""
    return prefix[np.asarray(exit_) + 1] - prefix[np.asarray(entry) + 1]


def funding_prefix(stamps, event_stamps, event_values):
    """Keep exact event milliseconds; +1ms after entry belongs to this holding."""
    positions = np.searchsorted(stamps, event_stamps, side="left")
    if np.any(positions >= len(stamps)) or np.any(np.asarray(event_stamps) < stamps[0]):
        raise ValueError("funding event outside supplied price support")
    events = np.zeros(len(stamps))
    np.add.at(events, positions, event_values)
    return np.r_[0.0, events.cumsum()]


def load_public_payload(path, symbol, protocol):
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != protocol["source_sha256"][symbol]:
        raise ValueError("source bytes differ from frozen protocol")
    payload = json.loads(raw)
    bars, events = [], []
    if payload["symbol"] != symbol:
        raise ValueError("symbol mismatch")
    for request in payload["requests"]:
        if "klines" in request["name"]:
            bars.extend(request["result"])
        elif "funding" in request["name"]:
            events.extend(request["result"])
    bars.sort(key=lambda x: x[0])
    stamps = np.asarray([x[0] for x in bars], dtype=np.int64)
    expected = np.arange(utc_ms(protocol["prewarm_start_utc"]),
                         utc_ms(protocol["end_exclusive_utc"]), HOUR_MS)
    if not np.array_equal(stamps, expected):
        raise ValueError("missing, duplicate, or out-of-window hourly bars")
    opn = np.asarray([float(x[1]) for x in bars])
    close = np.asarray([float(x[4]) for x in bars])
    if not np.isfinite(opn).all() or not np.isfinite(close).all() or np.any(opn <= 0) or np.any(close <= 0):
        raise ValueError("invalid price")
    seen = set()
    event_stamps, event_values = [], []
    for event in events:
        stamp = int(event["fundingTime"])
        if stamp in seen or event["symbol"] != symbol:
            raise ValueError("duplicate funding event or wrong symbol")
        seen.add(stamp)
        rate, mark = float(event["fundingRate"]), float(event["markPrice"])
        if not np.isfinite([rate, mark]).all() or mark <= 0:
            raise ValueError("missing historical funding rate/mark")
        event_stamps.append(stamp)
        event_values.append(rate * mark)
    # Absent declared settlement periods are unknown, not zero-rate events.
    interval = protocol["funding_interval_hours"]
    expected_events = set(map(int, stamps[::interval] // (interval * HOUR_MS)))
    if {stamp // (interval * HOUR_MS) for stamp in seen} != expected_events or len(seen) != len(expected_events):
        raise ValueError("incomplete declared funding coverage")
    prefix = funding_prefix(stamps, event_stamps, event_values)
    return opn, close, prefix, dict(
        path=str(Path(path)), sha256=digest, bytes=len(raw),
        symbol=symbol, bars=len(stamps), funding_events=len(events),
        funding_events_off_exact_hour=sum(stamp % HOUR_MS != 0 for stamp in seen),
        start_ms=int(stamps[0]), end_ms=int(stamps[-1]),
        source="canonical Binance public read-only MCP payload, not HTTP wire bytes")


def nonoverlap_entries(signal, hold):
    if type(hold) is not int or hold < 1:
        raise ValueError("holding period must be a positive integer")
    available = np.flatnonzero(signal)
    chosen = []
    cursor = 0
    while cursor < len(available):
        entry = int(available[cursor])
        chosen.append(entry)
        cursor = int(np.searchsorted(available, entry + hold))
    result = np.zeros(len(signal), dtype=bool)
    result[chosen] = True
    return result


def validate_protocol(protocol):
    # daily_exit_pnl labels complete UTC natural days, not rolling 24-hour buckets.
    # Reject before integer division can silently move a frozen boundary.
    stamps = {}
    for field in ("prewarm_start_utc", "development_start_utc", "end_exclusive_utc"):
        stamp = datetime.fromisoformat(protocol[field].replace("Z", "+00:00"))
        if stamp.utcoffset() != timedelta(0):
            raise ValueError(f"{field} must be explicitly UTC")
        if stamp.minute or stamp.second or stamp.microsecond:
            raise ValueError(f"{field} must align to a UTC hour")
        if field != "prewarm_start_utc" and stamp.hour:
            raise ValueError(f"{field} must align to UTC midnight")
        stamps[field] = stamp
    if not stamps["prewarm_start_utc"] < stamps["development_start_utc"] < stamps["end_exclusive_utc"]:
        raise ValueError("prewarm, development start and exclusive end must be strictly ordered")
    # These coordinates determine iteration progress and which bars are known.
    # Zero holding can loop forever; negative lookbacks/delays can read the future.
    for field in ("lookbacks_hours", "holds_hours"):
        values = protocol[field]
        if type(values) is not list or not values or any(type(v) is not int or v < 1 for v in values):
            raise ValueError(f"{field} must contain positive integers")
    if type(protocol["entry_lag_bars"]) is not int or protocol["entry_lag_bars"] < 1:
        raise ValueError("entry_lag_bars must be a positive integer")
    directions = protocol["directions"]
    if type(directions) is not list or not directions or any(type(v) is not int or v not in (-1, 1) for v in directions):
        raise ValueError("directions must contain only +1 or -1")
    interval = protocol["funding_interval_hours"]
    if type(interval) is not int or interval < 1:
        raise ValueError("funding_interval_hours must be a positive integer")
    if utc_ms(protocol["prewarm_start_utc"]) % (interval * HOUR_MS):
        raise ValueError("prewarm must align to the declared UTC funding grid")
    if (stamps["end_exclusive_utc"] - stamps["development_start_utc"]).total_seconds() <= max(protocol["holds_hours"]) * 3600:
        raise ValueError("development window lacks complete trade exit support")


def build_panel(raw_dir, protocol):
    """Candidates/window/costs come from the explicit frozen data protocol."""
    validate_protocol(protocol)
    commission_bps = protocol["fees_bps_per_side"]
    slippage_bps = protocol["slippage_bps_per_side"]
    if commission_bps < 0 or slippage_bps < 0:
        raise ValueError("negative execution cost")
    fee = (commission_bps + slippage_bps) / 10000
    start = (utc_ms(protocol["development_start_utc"]) - utc_ms(protocol["prewarm_start_utc"])) // HOUR_MS
    total_hours = (utc_ms(protocol["end_exclusive_utc"]) - utc_ms(protocol["development_start_utc"])) // HOUR_MS
    if start < max(protocol["lookbacks_hours"]) + protocol["entry_lag_bars"]:
        raise ValueError("insufficient causal prewarm")
    local_entries = np.arange(total_hours - max(protocol["holds_hours"]), dtype=int)
    entries = local_entries + start
    masks, payoffs, metadata, sources = [], [], [], []
    for symbol in protocol["symbols"]:
        opn, close, prefix, source = load_public_payload(Path(raw_dir) / f"{symbol}_raw.json", symbol, protocol)
        sources.append(source)
        for lookback in protocol["lookbacks_hours"]:
            decision = entries - protocol["entry_lag_bars"]
            signal_return = close[decision] / close[decision - lookback] - 1
            for hold in protocol["holds_hours"]:
                exits = entries + hold
                ratio = opn[exits] / opn[entries]
                costs = fee * (1 + ratio)
                funding = funding_between(prefix, entries, exits) / opn[entries]
                for threshold in protocol["thresholds"]:
                    for direction in protocol["directions"]:
                        mask = nonoverlap_entries(direction * signal_return > threshold, hold)
                        gross = direction * (ratio - 1)
                        signed_funding = -direction * funding
                        net = gross - costs + signed_funding
                        masks.append(mask)
                        payoffs.append(net)
                        metadata.append(dict(
                            id=f"{symbol}_L{lookback}_H{hold}_q{threshold:g}_d{direction:+d}",
                            symbol=symbol, lookback_hours=lookback, hold_hours=hold,
                            threshold=threshold, direction=direction, trades=int(mask.sum()),
                            gross=float(gross[mask].sum()), execution_cost=float(costs[mask].sum()),
                            signed_funding=float(signed_funding[mask].sum()),
                            net=float(net[mask].sum())))
    return np.array(masks).T, np.array(payoffs).T, metadata, sources, int(total_hours)


def daily_exit_pnl(masks, payoffs, holds, total_hours):
    if masks.shape != payoffs.shape or not np.isfinite(payoffs).all():
        raise ValueError("unpaired or non-finite panel")
    if total_hours % 24 or len(masks) + max(holds) > total_hours:
        raise ValueError("incomplete UTC day or trade exit support")
    weighted = masks * payoffs
    result = np.zeros((total_hours // 24, masks.shape[1]))
    for hold in sorted(set(map(int, holds))):
        cols = np.flatnonzero(holds == hold)
        hourly = np.zeros((total_hours, len(cols)))
        hourly[hold:hold + len(masks)] = weighted[:, cols]
        result[:, cols] = hourly.reshape(-1, 24, len(cols)).sum(axis=1)
    return result


def t_statistic(values, axis=0):
    count = values.shape[axis]
    mean = values.mean(axis=axis)
    if count < 2:
        return np.full_like(mean, np.nan, dtype=float)
    sd = values.std(axis=axis, ddof=1)
    result = np.full_like(mean, np.nan, dtype=float)
    np.divide(np.sqrt(count) * mean, sd, out=result, where=sd > 1e-14)
    return result


def adjusted_p(observed, maxima):
    """Finite simulation +1 correction; invalid/constant columns stay UNKNOWN."""
    maxima = np.asarray(maxima)
    if len(maxima) < 1 or not np.isfinite(maxima).all():
        raise ValueError("null family maximum is not finite")
    result = np.full_like(observed, np.nan, dtype=float)
    valid = np.isfinite(observed)
    result[valid] = (1 + (maxima[:, None] >= observed[valid]).sum(axis=0)) / (len(maxima) + 1)
    return result


def family_max(values):
    valid = np.isfinite(values)
    if not valid.any():
        return 0.0
    return float(values[valid].max())


def common_block_indices(rng, days, samples, block_days):
    if not 1 <= block_days <= days:
        raise ValueError("invalid block length")
    starts = rng.integers(days, size=(samples, (days + block_days - 1) // block_days))
    return ((starts[:, :, None] + np.arange(block_days)) % days).reshape(samples, -1)[:, :days]


def compare(masks, payoffs, holds, total_hours, seed=0, samples=40,
            separation_hours=108, block_days=7, alpha=0.05):
    if samples < 1 or not 0 < alpha < 1:
        raise ValueError("invalid resampling configuration")
    rng = np.random.default_rng(seed)
    daily = daily_exit_pnl(masks, payoffs, holds, total_hours)
    observed = t_statistic(daily)
    # Common circular offset across ALL symbols/candidates retains contemporaneous
    # joint outcome structure. Circular distance in either direction must be large.
    allowed = np.arange(separation_hours + 1, len(masks) - separation_hours)
    if len(allowed) < 1:
        raise ValueError("window too short for separated circular shifts")
    shifts = rng.choice(allowed, size=samples, replace=True)
    started = time.perf_counter()
    shift_maxima = np.array([family_max(t_statistic(daily_exit_pnl(
        masks, np.roll(payoffs, int(offset), axis=0), holds, total_hours))) for offset in shifts])
    shift_seconds = time.perf_counter() - started
    centered = daily - daily.mean(axis=0)
    indices = common_block_indices(rng, len(daily), samples, block_days)
    started = time.perf_counter()
    bootstrap_t = t_statistic(centered[indices], axis=1)
    bootstrap_maxima = np.array([family_max(row) for row in bootstrap_t])
    bootstrap_seconds = time.perf_counter() - started
    result = {}
    for name, maxima, duration in (
        ("peer_circular_shift_family_max_reconstructed", shift_maxima, shift_seconds),
        ("centered_common_time_block_family_max", bootstrap_maxima, bootstrap_seconds)):
        p = adjusted_p(observed, maxima)
        result[name] = dict(adjusted_p=p, selected=np.isfinite(p) & (p <= alpha) & (observed > 0),
                            null_maxima=maxima, seconds=duration)
    return observed, daily, result


def wilson(hits, count):
    if not count:
        return None
    z = 1.959963984540054
    p = hits / count
    denominator = 1 + z * z / count
    center = (p + z * z / (2 * count)) / denominator
    radius = z * np.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / denominator
    return [float(center - radius), float(center + radius)]


def calibration(masks, payoffs, holds, total_hours, *, replications, samples,
                seed, sign_block_hours, planted, injection_sd,
                separation_hours, block_days, alpha):
    """Known conditional means ONLY under the engineered Rademacher experiment.

    Shared random signs multiply whole real-payoff time blocks. Conditional on
    the fixed public panel/masks, every null candidate has exactly zero expected
    net PnL across sign draws. This changes the economics; it is not replayed
    market history. Injected columns get a fixed timing-aligned effect relative
    to their unconditional entry fraction. No outcome-driven column selection.
    """
    rng = np.random.default_rng(seed)
    truth = np.zeros(masks.shape[1], dtype=bool)
    truth[list(planted)] = True
    amounts = injection_sd * payoffs.std(axis=0, ddof=1)
    injection = np.zeros_like(payoffs)
    injection[:, truth] = amounts[truth] * (masks[:, truth] - masks[:, truth].mean(axis=0))
    stats = {}
    records = []
    started = time.perf_counter()
    for repetition in range(replications):
        signs = rng.choice((-1.0, 1.0), size=(len(masks) + sign_block_hours - 1) // sign_block_hours)
        null = payoffs * np.repeat(signs, sign_block_hours)[:len(masks), None]
        paired_seed = seed + repetition + 1
        for case, panel, true_columns in (
            ("known_zero_conditional_mean", null, np.zeros_like(truth)),
            ("known_timing_effects", null + injection, truth)):
            _, _, methods = compare(masks, panel, holds, total_hours, seed=paired_seed, samples=samples,
                                    separation_hours=separation_hours, block_days=block_days, alpha=alpha)
            record = dict(repetition=repetition, seed=paired_seed, case=case, methods={})
            for method, item in methods.items():
                key = (case, method)
                row = stats.setdefault(key, dict(false_discoveries=0, families_with_false_discovery=0,
                    true_discoveries=0, true_total=0, seconds=0.0))
                false_count = int((item["selected"] & ~true_columns).sum())
                row["false_discoveries"] += false_count
                row["families_with_false_discovery"] += bool(false_count)
                row["true_discoveries"] += int((item["selected"] & true_columns).sum())
                row["true_total"] += int(true_columns.sum())
                row["seconds"] += item["seconds"]
                record["methods"][method] = dict(
                    false_columns=np.flatnonzero(item["selected"] & ~true_columns).tolist(),
                    detected_columns=np.flatnonzero(item["selected"] & true_columns).tolist())
            records.append(record)
    rows = []
    for (case, method), row in stats.items():
        hits = row["families_with_false_discovery"]
        row.update(case=case, method=method, families=replications,
                   family_error=hits / replications, family_error_wilson95=wilson(hits, replications),
                   detection_rate=row["true_discoveries"] / row["true_total"] if row["true_total"] else None)
        rows.append(row)
    return dict(kind="REAL_DATA_DERIVED_ENGINEERED_CALIBRATION_NOT_MARKET_ALPHA",
                sign_block_hours=sign_block_hours, planted_columns=list(planted),
                injection_sd=injection_sd, injection_per_selected_trade=[float(amounts[c] *
                    (1 - masks[:, c].mean())) for c in planted], rows=rows, per_replication=records,
                wall_seconds=time.perf_counter() - started)


def finite_or_none(value):
    return float(value) if np.isfinite(value) else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists; use a new result path to preserve prior evidence")
    protocol_raw = args.protocol.read_bytes()
    protocol = json.loads(protocol_raw)
    if args.output.resolve() == args.protocol.resolve() or any(
            args.output.resolve() == (args.raw_dir / f"{s}_raw.json").resolve() for s in protocol["symbols"]):
        parser.error("output must not replace any input")
    if protocol["calibration_replications"] < 1 or protocol["funding_interval_hours"] < 1:
        parser.error("calibrations and funding interval must be positive")
    options = dict(seed=protocol["seed"], samples=protocol["resamples_per_method"],
        separation_hours=protocol["shift_separation_hours"], block_days=protocol["bootstrap_block_days"],
        alpha=protocol["alpha"])
    started = time.perf_counter()
    masks, payoffs, candidates, sources, total_hours = build_panel(args.raw_dir, protocol)
    holds = np.array([x["hold_hours"] for x in candidates])
    observed, daily, methods = compare(masks, payoffs, holds, total_hours, **options)
    original = {}
    for name, row in methods.items():
        original[name] = dict(selected_ids=[candidates[i]["id"] for i in np.flatnonzero(row["selected"])],
            adjusted_p=[finite_or_none(x) for x in row["adjusted_p"]],
            null_maxima=row["null_maxima"].tolist(), seconds=row["seconds"],
            historical_false_positive_rate="UNKNOWN", historical_power="UNKNOWN")
    result = dict(kind="PUBLIC_DEVELOPMENT_DIAGNOSTIC_NOT_QUALIFICATION", sources=sources,
        protocol=dict(path=str(args.protocol), sha256=hashlib.sha256(protocol_raw).hexdigest(),
                      bytes=len(protocol_raw), value=protocol),
        source_code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        candidate_count=len(candidates), total_hours=total_hours, entry_grid_hours=len(masks),
        utc_day_buckets=len(daily), samples=options["samples"], minimum_attainable_p=1 / (options["samples"] + 1),
        development_start=protocol["development_start_utc"], development_end_exclusive=protocol["end_exclusive_utc"],
        prewarm_start=protocol["prewarm_start_utc"],
        commission_bps_per_side=protocol["fees_bps_per_side"],
        estimated_slippage_bps_per_side=protocol["slippage_bps_per_side"],
        funding_event_interval="(entry, exit]", decision_close=f"entry_index - {protocol['entry_lag_bars']}",
        common_nonoverlap=True, daily_pnl="whole trade PnL at exit, not mark-to-market equity",
        candidates=[dict(c, observed_t=finite_or_none(observed[i])) for i, c in enumerate(candidates)],
        original_unmodified_real_panel=original,
        calibration=calibration(masks, payoffs, holds, total_hours, **options,
            replications=protocol["calibration_replications"], sign_block_hours=protocol["calibration_sign_block_hours"],
            planted=protocol["calibration_planted_columns"], injection_sd=protocol["calibration_injection_sd"]),
        limitations=["new public development batch, not Main's 337 original trials",
          "peer circular shift code unavailable: specification reconstruction",
          "different null hypotheses: timing alignment versus positive net mean",
          "daily buckets and 7-day bootstrap are frozen diagnostics, not proven universal dependence models",
          "calibration sign transformation is not a coherent traded market; known truth applies only to that DGP",
          "single frozen batch; no adaptive repeated-look guarantee; no production or TEST consumer"])
    result["total_wall_seconds"] = time.perf_counter() - started
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(dict(output=str(args.output), candidate_count=len(candidates),
        real_selected={name: len(row["selected_ids"]) for name, row in original.items()},
        calibration=result["calibration"]["rows"], total_wall_seconds=result["total_wall_seconds"]), indent=2))


if __name__ == "__main__":
    main()
