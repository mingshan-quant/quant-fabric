#!/usr/bin/env python3
"""V8.1 outcome-blind hypothesis and deterministic fast-screen controller.

The module is intentionally standard-library only.  It does not schedule tasks
itself: observer_candidate_bridge remains the single task-generation owner.
"""

import argparse
import fcntl
import hashlib
import json
import math
import os
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jsonl_safe_reader import iter_jsonl_stream
from worker_dispatch_gate import evaluate_worker_dispatch

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
DATASET = LEDGERS / "usdm_microstructure_1h.jsonl"
STATE = LEDGERS / "v81_information_gain_state.json"
EVENTS = LEDGERS / "v81_information_gain_events.jsonl"
ESCROW_DIR = LEDGERS / "v81_validation_escrow"
LATEST_REPORT = REPORTS / "v81_information_gain_latest.json"
PROTOCOL = "v81_blind_hypothesis_v1"
CONTROLLER_VERSION = "v81_information_gain_controller_v10_operator_sign"
DATA_TIME_POLICY = "complete_aligned_utc_hours_no_fill_v1"
HOUR_MS = 3600000
PAIRS = ("BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT")
HORIZONS = (1, 4, 12)
ROLLING_WINDOW = 72
MIN_ROLLING = 36
REOPEN_HOURS = 168
FAMILYWISE_ALPHA = 0.10
MIN_ORTHOGONAL_EVENTS = 60
VISIBLE_EVENT_LIMIT = 96
EVENT_IDENTITY_SCHEMA = "v81_pre_registered_operator_event_v2"
OPERATOR_SIGN_CONTRACT = "v81_per_operator_event_sign_v1"
COUNT_BASIS_SCHEMA = "v81_historical_valid_event_count_basis_v1"
DATASET_READ_DIAGNOSTICS = {}

ALLOWED_OPERATORS = (
    {
        "operator_id": "cross_asset_basis_crowding",
        "economic_axis": "relative_perpetual_basis_crowding",
        "trigger": "abs(bnb_basis_z_minus_btc_eth_mean)>=1.25",
        "event_sign": "sign(bnb_basis_z_minus_btc_eth_mean)",
    },
    {
        "operator_id": "cross_asset_flow_crowding",
        "economic_axis": "relative_aggressive_flow_with_positioning",
        "trigger": "abs(bnb_taker_z_minus_btc_eth_mean)>=1.25 and same-sign relative_oi_z",
        "event_sign": "sign(bnb_taker_z_minus_btc_eth_mean)",
    },
    {
        "operator_id": "cross_asset_deleveraging",
        "economic_axis": "relative_position_unwind_after_price_shock",
        "trigger": "bnb_oi_z_minus_btc_eth_mean<=-1.25 and abs(lagged_relative_return_z)>=0.75",
        "event_sign": "sign(lagged_relative_return_z)",
    },
)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(value):
    return hashlib.sha256(canonical_json(value)).hexdigest()


def operator_ids():
    return [str(item["operator_id"]) for item in ALLOWED_OPERATORS]


def _valid_event_row(event):
    if not isinstance(event, dict):
        return False
    try:
        timestamp = int(event.get("timestamp_ms"))
        sign = int(event.get("event_sign"))
    except (TypeError, ValueError):
        return False
    if timestamp <= 0 or sign not in {-1, 1}:
        return False
    for name in (
        "relative_basis_z",
        "relative_taker_flow_z",
        "relative_oi_change_z",
        "lagged_relative_return_z",
    ):
        if as_float(event.get(name)) is None:
            return False
    candidates = event.get("operator_candidates")
    return isinstance(candidates, list) and any(
        str(candidate) in set(operator_ids()) for candidate in candidates
    )


def _event_row_identity(event):
    """Stable identity for one point-in-time observation, without outcomes.

    The same row may support more than one pre-registered operator.  Operator
    membership is deliberately excluded here so duplicate raw observations are
    removed before per-operator counts are derived.
    """
    return sha({
        "schema": EVENT_IDENTITY_SCHEMA,
        "timestamp_ms": int(event["timestamp_ms"]),
        "event_sign": int(event["event_sign"]),
        "relative_basis_z": round(float(event["relative_basis_z"]), 6),
        "relative_taker_flow_z": round(float(event["relative_taker_flow_z"]), 6),
        "relative_oi_change_z": round(float(event["relative_oi_change_z"]), 6),
        "lagged_relative_return_z": round(float(event["lagged_relative_return_z"]), 6),
    })


def operator_event_sign(operator_id, event):
    fields = {
        "cross_asset_basis_crowding": "relative_basis_z",
        "cross_asset_flow_crowding": "relative_taker_flow_z",
        "cross_asset_deleveraging": "lagged_relative_return_z",
    }
    value = as_float(event.get(fields.get(operator_id, "")))
    if value is None or value == 0:
        raise ValueError("operator_event_sign_feature_missing_or_zero")
    return 1 if value > 0 else -1


def _operator_event_identity(operator_id, event):
    return sha({
        "schema": EVENT_IDENTITY_SCHEMA,
        "operator_id": str(operator_id),
        "row_identity": _event_row_identity(event),
        "operator_event_sign": operator_event_sign(operator_id, event),
    })


def build_sample_count_basis(events, validation_cutoff_timestamp_ms, dataset_sha256):
    """Derive sample power from valid historical observations, not prompt size.

    `VISIBLE_EVENT_LIMIT` remains a Windows/DeepSeek input-size guard.  It is
    intentionally retained as a diagnostic only and cannot determine trial
    eligibility.  Historical rows are deduplicated by their point-in-time
    observation identity before an operator-specific identity is counted.
    """
    allowed = set(operator_ids())
    invalid_rows = 0
    duplicate_rows = 0
    seen_rows = set()
    retained = []
    for event in events:
        if not _valid_event_row(event):
            invalid_rows += 1
            continue
        timestamp = int(event["timestamp_ms"])
        if timestamp > int(validation_cutoff_timestamp_ms):
            invalid_rows += 1
            continue
        row_identity = _event_row_identity(event)
        if row_identity in seen_rows:
            duplicate_rows += 1
            continue
        seen_rows.add(row_identity)
        retained.append(dict(event, event_row_identity=row_identity))

    retained.sort(key=lambda event: (int(event["timestamp_ms"]), event["event_row_identity"]))
    operator_event_ids = {operator_id: [] for operator_id in allowed}
    operator_rows = {operator_id: [] for operator_id in allowed}
    for event in retained:
        for operator_id in sorted({str(item) for item in event["operator_candidates"]} & allowed):
            operator_event_ids[operator_id].append(_operator_event_identity(operator_id, event))
            operator_rows[operator_id].append(event)

    prompt_rows = retained[-VISIBLE_EVENT_LIMIT:]
    prompt_counts = {
        operator_id: sum(operator_id in event["operator_candidates"] for event in prompt_rows)
        for operator_id in operator_ids()
    }
    reachability = {}
    for operator_id in operator_ids():
        windows = []
        if len(retained) < VISIBLE_EVENT_LIMIT:
            windows.append(sum(operator_id in event["operator_candidates"] for event in retained))
        else:
            for start in range(0, len(retained) - VISIBLE_EVENT_LIMIT + 1):
                window = retained[start:start + VISIBLE_EVENT_LIMIT]
                windows.append(sum(operator_id in event["operator_candidates"] for event in window))
        reachability[operator_id] = {
            "window_size": VISIBLE_EVENT_LIMIT,
            "windows_evaluated": len(windows),
            "current_prompt_window_count": prompt_counts[operator_id],
            "maximum_prompt_window_count": max(windows) if windows else 0,
            "windows_at_or_above_required_count": sum(
                value >= MIN_ORTHOGONAL_EVENTS for value in windows
            ),
            "diagnostic_only_not_eligibility_denominator": True,
        }

    effective_counts = {
        operator_id: len(operator_event_ids[operator_id])
        for operator_id in operator_ids()
    }
    history_start = retained[0]["timestamp_ms"] if retained else None
    history_end = retained[-1]["timestamp_ms"] if retained else None
    contract = {
        "schema_version": COUNT_BASIS_SCHEMA,
        "event_identity_schema": EVENT_IDENTITY_SCHEMA,
        "protocol": PROTOCOL,
        "operators": ALLOWED_OPERATORS,
        "rolling_window_hours": ROLLING_WINDOW,
        "horizons_hours": HORIZONS,
        "minimum_operator_events": MIN_ORTHOGONAL_EVENTS,
    }
    return {
        "schema_version": COUNT_BASIS_SCHEMA,
        "count_source": "deduplicated_valid_pre_registered_historical_operator_events",
        "eligibility_denominator": "all valid rows at or before validation_cutoff_timestamp_ms",
        "prompt_window_is_not_eligibility_denominator": True,
        "pre_registration_contract_sha256": sha(contract),
        "event_identity_schema": EVENT_IDENTITY_SCHEMA,
        "dataset_sha256": str(dataset_sha256),
        "validation_cutoff_timestamp_ms": int(validation_cutoff_timestamp_ms),
        "history_scope": {
            "first_timestamp_ms": history_start,
            "last_timestamp_ms": history_end,
            "valid_unique_rows": len(retained),
            "raw_candidate_rows": len(events),
            "invalid_or_out_of_scope_rows": invalid_rows,
            "duplicate_rows_removed": duplicate_rows,
        },
        "required_count": MIN_ORTHOGONAL_EVENTS,
        "effective_observed_counts": effective_counts,
        "eligibility": {
            operator_id: effective_counts[operator_id] >= MIN_ORTHOGONAL_EVENTS
            for operator_id in operator_ids()
        },
        "operator_event_identities": operator_event_ids,
        "visible_prompt_event_counts": prompt_counts,
        "prompt_window_reachability_diagnostic": reachability,
    }


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def write_json(path, value, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, mode)
    temporary.replace(path)


def append_event(value):
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


def as_float(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def load_panel():
    global DATASET_READ_DIAGNOSTICS
    raw = {pair: {} for pair in PAIRS}
    parse_errors = []
    structural_warnings = []
    records_read = 0
    source_sha256 = hashlib.sha256(DATASET.read_bytes()).hexdigest()
    observation_values = {}
    duplicate_rows = 0
    unclosed_hours = set()
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    for row in iter_jsonl_stream(
        DATASET,
        errors=parse_errors,
        structural_warnings=structural_warnings,
    ):
        records_read += 1
        pair = row.get("pair")
        metric = row.get("metric")
        timestamp = row.get("timestamp_ms")
        if pair not in raw or metric not in {"basis", "open_interest", "taker_buy_sell"}:
            continue
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, str)):
            raise RuntimeError("dataset_invalid_timestamp_identity")
        try:
            timestamp = int(timestamp)
        except (TypeError, ValueError):
            raise RuntimeError("dataset_invalid_timestamp_identity")
        values = row.get("values") if isinstance(row.get("values"), dict) else {}
        if timestamp <= 0 or timestamp % HOUR_MS:
            raise RuntimeError("dataset_timestamp_not_utc_hour")
        if timestamp > now_ms:
            raise RuntimeError("dataset_future_hour")
        if timestamp + HOUR_MS > now_ms:
            unclosed_hours.add(timestamp)
            continue
        identity = (pair, metric, timestamp)
        value_sha = sha(values)
        if identity in observation_values:
            if observation_values[identity] != value_sha:
                raise RuntimeError("dataset_conflicting_observation_identity")
            duplicate_rows += 1
            continue
        observation_values[identity] = value_sha
        bucket = raw[pair].setdefault(timestamp, {})
        if metric == "basis":
            bucket.update({
                "price": as_float(values.get("futuresPrice")),
                "basis_rate": as_float(values.get("basisRate")),
            })
        elif metric == "open_interest":
            bucket["open_interest"] = as_float(values.get("sumOpenInterest"))
        else:
            bucket["taker_ratio"] = as_float(values.get("buySellRatio"))

    DATASET_READ_DIAGNOSTICS = {
        "reader": "jsonl_safe_reader.iter_jsonl_stream",
        "records_read": records_read,
        "parse_errors": len(parse_errors),
        "structural_warnings": structural_warnings,
        "duplicate_rows_removed": duplicate_rows,
        "source_sha256": source_sha256,
        "data_time_policy": DATA_TIME_POLICY,
    }
    if hashlib.sha256(DATASET.read_bytes()).hexdigest() != source_sha256:
        raise RuntimeError("dataset_changed_during_snapshot")
    if parse_errors:
        raise RuntimeError(f"dataset_parse_errors:{len(parse_errors)}")

    common = sorted(set.union(*(set(raw[pair]) for pair in PAIRS)))
    panel = []
    previous = {}
    previous_timestamp = None
    excluded = [{"timestamp_ms": timestamp, "reason": "unclosed_hour_excluded"}
                for timestamp in sorted(unclosed_hours)]
    for timestamp in common:
        row = {"timestamp_ms": timestamp, "assets": {}}
        complete = all(
            all(
                value is not None and (value > 0 if index in {0, 2, 3} else True)
                for index, value in enumerate(
                    raw[pair].get(timestamp, {}).get(name)
                    for name in ("price", "basis_rate", "open_interest", "taker_ratio")
                )
            ) for pair in PAIRS
        )
        if not complete:
            excluded.append({"timestamp_ms": timestamp, "reason": "incomplete_aligned_hour"})
            previous = {}
            previous_timestamp = None
            continue
        if previous_timestamp is not None and timestamp != previous_timestamp + HOUR_MS:
            excluded.append({"timestamp_ms": timestamp, "reason": "nonconsecutive_prior_hour"})
            previous = {}
        for pair in PAIRS:
            values = raw[pair][timestamp]
            prior = previous.get(pair)
            if prior:
                price_return = math.log(values["price"] / prior["price"])
                oi_change = math.log(values["open_interest"] / prior["open_interest"])
            else:
                price_return = None
                oi_change = None
            row["assets"][pair] = {
                "price": values["price"],
                "basis_rate": values["basis_rate"],
                "open_interest": values["open_interest"],
                "taker_log_ratio": math.log(values["taker_ratio"]),
                "price_return": price_return,
                "oi_change": oi_change,
            }
            previous[pair] = {
                "price": values["price"],
                "open_interest": values["open_interest"],
            }
        previous_timestamp = timestamp
        if complete and all(row["assets"][pair]["price_return"] is not None for pair in PAIRS):
            panel.append(row)
    DATASET_READ_DIAGNOSTICS["excluded_hours"] = excluded
    return panel


def mean(values):
    return sum(values) / float(len(values))


def zscore(values, current):
    if len(values) < MIN_ROLLING:
        return None
    average = mean(values)
    stdev = statistics.pstdev(values)
    return 0.0 if stdev <= 1e-12 else (current - average) / stdev


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def compact_visible_summary(events):
    """Bound model input without changing the pre-registered event window.

    DeepSeek Harness rc.2 accepts the task as a positional CLI argument.  A
    row-by-row packet crosses the Windows command-wrapper limit before a model
    call is made.  These deterministic sufficient statistics preserve the
    contemporaneous feature shape while future returns remain only in escrow.
    """
    feature_names = (
        "relative_basis_z",
        "relative_taker_flow_z",
        "relative_oi_change_z",
        "lagged_relative_return_z",
    )
    operators = {}
    for contract in ALLOWED_OPERATORS:
        operator_id = contract["operator_id"]
        selected = [row for row in events if operator_id in row["operator_candidates"]]
        if not selected:
            continue
        feature_summary = {}
        for name in feature_names:
            values = [float(row[name]) for row in selected]
            feature_summary[name] = {
                "mean": round(mean(values), 6),
                "p10": round(percentile(values, 0.10), 6),
                "p50": round(percentile(values, 0.50), 6),
                "p90": round(percentile(values, 0.90), 6),
            }
        operators[operator_id] = {
            "event_count": len(selected),
            "positive_sign_count": sum(operator_event_sign(operator_id, row) > 0 for row in selected),
            "negative_sign_count": sum(operator_event_sign(operator_id, row) < 0 for row in selected),
            "first_timestamp_ms": selected[0]["timestamp_ms"],
            "last_timestamp_ms": selected[-1]["timestamp_ms"],
            "feature_summary": feature_summary,
        }
    cooccurrence = {}
    for left in sorted(operators):
        for right in sorted(operators):
            if left >= right:
                continue
            cooccurrence[left + "+" + right] = sum(
                left in row["operator_candidates"] and right in row["operator_candidates"]
                for row in events
            )
    return {
        "window_event_count": len(events),
        "operators": operators,
        "operator_cooccurrence": cooccurrence,
        "summary_contract": "deterministic p10/p50/p90/mean over the pre-committed visible window; no future outcome fields",
    }


def build_precommit():
    panel = load_panel()
    if len(panel) < ROLLING_WINDOW + max(HORIZONS) + 24:
        raise RuntimeError(f"insufficient_aligned_panel:{len(panel)}")
    events = []
    hidden = []
    excluded_windows = []
    for index in range(ROLLING_WINDOW, len(panel) - max(HORIZONS)):
        row = panel[index]
        window = panel[index - ROLLING_WINDOW:index + max(HORIZONS) + 1]
        if any(right["timestamp_ms"] - left["timestamp_ms"] != HOUR_MS
               for left, right in zip(window, window[1:])):
            excluded_windows.append(row["timestamp_ms"])
            continue
        feature_z = {}
        for pair in PAIRS:
            feature_z[pair] = {}
            for name in ("basis_rate", "taker_log_ratio", "oi_change", "price_return"):
                history = [
                    panel[pos]["assets"][pair][name]
                    for pos in range(index - ROLLING_WINDOW, index)
                    if panel[pos]["assets"][pair][name] is not None
                ]
                current = row["assets"][pair][name]
                score = zscore(history, current)
                if score is None:
                    break
                feature_z[pair][name] = score
        if any(len(feature_z[pair]) != 4 for pair in PAIRS):
            continue
        residual = {
            name: feature_z[PAIRS[0]][name] - mean([feature_z[pair][name] for pair in PAIRS[1:]])
            for name in ("basis_rate", "taker_log_ratio", "oi_change", "price_return")
        }
        operators = []
        if abs(residual["basis_rate"]) >= 1.25:
            operators.append("cross_asset_basis_crowding")
        if abs(residual["taker_log_ratio"]) >= 1.25 and residual["taker_log_ratio"] * residual["oi_change"] > 0:
            operators.append("cross_asset_flow_crowding")
        if residual["oi_change"] <= -1.25 and abs(residual["price_return"]) >= 0.75:
            operators.append("cross_asset_deleveraging")
        if not operators:
            continue
        event_sign = 1 if (
            residual["price_return"] if "cross_asset_deleveraging" in operators
            else residual["taker_log_ratio"] if "cross_asset_flow_crowding" in operators
            else residual["basis_rate"]
        ) >= 0 else -1
        visible = {
            "timestamp_ms": row["timestamp_ms"],
            "operator_candidates": operators,
            "event_sign": event_sign,
            "relative_basis_z": round(residual["basis_rate"], 6),
            "relative_taker_flow_z": round(residual["taker_log_ratio"], 6),
            "relative_oi_change_z": round(residual["oi_change"], 6),
            "lagged_relative_return_z": round(residual["price_return"], 6),
        }
        visible["operator_event_signs"] = {op: operator_event_sign(op, visible) for op in operators}
        outcomes = {}
        for horizon in HORIZONS:
            future = panel[index + horizon]
            bnb_return = math.log(future["assets"][PAIRS[0]]["price"] / row["assets"][PAIRS[0]]["price"])
            market_return = mean([
                math.log(future["assets"][pair]["price"] / row["assets"][pair]["price"])
                for pair in PAIRS[1:]
            ])
            outcomes[str(horizon)] = round(bnb_return - market_return, 10)
        events.append(visible)
        hidden.append({"timestamp_ms": row["timestamp_ms"], "operator_candidates": operators, "event_sign": event_sign, "operator_event_signs": visible["operator_event_signs"], "relative_returns": outcomes})

    if not events:
        raise RuntimeError("no_pre_registered_events")
    latest_timestamp = panel[-1]["timestamp_ms"]
    cutoff_timestamp = panel[-1 - max(HORIZONS)]["timestamp_ms"]
    visible_events = events[-VISIBLE_EVENT_LIMIT:]
    # The hidden validation escrow is not a Windows command-line payload.  It
    # must retain the same valid historical scope used by the sample-power
    # gate, otherwise an operator could be eligible at admission but silently
    # lose most of its observations during deterministic validation.
    hidden_records = hidden
    dataset_sha256 = DATASET_READ_DIAGNOSTICS["source_sha256"]
    sample_count_basis = build_sample_count_basis(
        events,
        validation_cutoff_timestamp_ms=cutoff_timestamp,
        dataset_sha256=dataset_sha256,
    )
    visible_counts = sample_count_basis["visible_prompt_event_counts"]
    historical_counts = sample_count_basis["effective_observed_counts"]
    visible_summary = compact_visible_summary(visible_events)
    visible_artifact = {
        "schema_version": "v81_outcome_blind_market_packet_v2",
        "observed_at_utc": datetime.fromtimestamp(latest_timestamp / 1000, tz=timezone.utc).isoformat(),
        "knowledge_namespace": "v81_independent_discovery_20260822",
        "market_type": "Binance USDT-M Futures perpetual historical research input",
        "asset": "BNB/USDT:USDT relative to BTC/USDT:USDT and ETH/USDT:USDT",
        "assets": list(PAIRS),
        "feature_semantics": "deterministic summary of point-in-time contemporaneous and lagged rolling z-scores only",
        "rolling_window_hours": ROLLING_WINDOW,
        "validation_cutoff_timestamp_ms": cutoff_timestamp,
        "visible_prompt_event_counts": visible_counts,
        "event_counts_semantics": "visible prompt summary only; never a sample-power denominator",
        "visible_summary": visible_summary,
        "old_candidate_seals_unchanged": True,
        "discovery_only_not_trading_evidence": True,
        "worker_schema_contract": "v81_full_probe_envelope_decode_visible_summary_v2",
        "event_sign_contract": OPERATOR_SIGN_CONTRACT,
        "legacy_event_sign_role": "precedence_diagnostic_not_operator_direction",
        "data_time_policy": DATA_TIME_POLICY,
        "data_quality_provenance_sha256": sha({
            "source_sha256": dataset_sha256,
            "excluded_hours": DATASET_READ_DIAGNOSTICS["excluded_hours"],
            "excluded_window_timestamps_ms": excluded_windows,
        }),
    }
    visible_artifact["source_artifact_sha256"] = sha(visible_artifact)
    escrow = {
        "schema_version": "v81_hidden_validation_escrow_v2",
        "event_sign_contract": OPERATOR_SIGN_CONTRACT,
        "source_artifact_sha256": visible_artifact["source_artifact_sha256"],
        "validation_cutoff_timestamp_ms": cutoff_timestamp,
        "horizons_hours": list(HORIZONS),
        "records": hidden_records,
        "cost_contract": {
            "round_trip_fee_rate": 0.0008,
            "round_trip_slippage_rate": 0.0006,
            "funding_rate_per_8h_proxy": 0.0001,
            "stress_extra_slippage_rate": 0.0016,
        },
        "scope": "fast discovery falsification only; never OOS or trading evidence",
        "data_time_policy": DATA_TIME_POLICY,
    }
    metadata = {
        "aligned_rows": len(panel),
        "visible_events": len(visible_events),
        "validation_escrow_events": len(hidden_records),
        "model_visible_packet_bytes": len(canonical_json(visible_artifact)),
        "total_events_before_bounded_tail": len(events),
        "event_counts": historical_counts,
        "event_counts_semantics": "deduplicated valid pre-registered historical operator events",
        "visible_prompt_event_counts": visible_counts,
        "sample_count_basis": sample_count_basis,
        "all_event_counts_before_bounded_tail": historical_counts,
        "latest_timestamp_ms": latest_timestamp,
        "validation_cutoff_timestamp_ms": cutoff_timestamp,
        "dataset_sha256": dataset_sha256,
        "dataset_reader": DATASET_READ_DIAGNOSTICS["reader"],
        "dataset_records_read": DATASET_READ_DIAGNOSTICS["records_read"],
        "dataset_parse_errors": DATASET_READ_DIAGNOSTICS["parse_errors"],
        "dataset_structural_warnings": DATASET_READ_DIAGNOSTICS[
            "structural_warnings"
        ],
        "data_time_policy": DATA_TIME_POLICY,
        "excluded_hours": DATASET_READ_DIAGNOSTICS["excluded_hours"],
        "excluded_window_timestamps_ms": excluded_windows,
        "duplicate_rows_removed": DATASET_READ_DIAGNOSTICS["duplicate_rows_removed"],
    }
    return visible_artifact, escrow, metadata


def find_evidence(task_id):
    for path in sorted(INBOX.glob("*deepseek_harness_blind_hypothesis*.json"), reverse=True):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if value.get("task_id") == task_id:
            return value, str(path)
    return None, ""


def combination(n, k):
    k = min(k, n - k)
    result = 1
    for value in range(1, k + 1):
        result = result * (n - value + 1) // value
    return result


def sign_test_pvalue(wins, total):
    if total <= 0:
        return 1.0
    tail = sum(combination(total, index) for index in range(0, min(wins, total - wins) + 1)) / float(2 ** total)
    return min(1.0, 2 * tail)


def fast_screen(model, escrow, trial_index=1):
    schema = escrow.get("schema_version")
    if schema not in {"v81_hidden_validation_escrow_v1", "v81_hidden_validation_escrow_v2"}:
        raise ValueError("validation_escrow_schema_unsupported")
    if schema == "v81_hidden_validation_escrow_v2" and escrow.get("event_sign_contract") != OPERATOR_SIGN_CONTRACT:
        raise ValueError("operator_event_sign_contract_mismatch")
    operator = str(model.get("operator_id") or "")
    response = str(model.get("response") or "")
    horizon = int(model.get("horizon_hours") or 0)
    selected = [row for row in escrow.get("records", []) if operator in (row.get("operator_candidates") or [])]
    fee = float(escrow["cost_contract"]["round_trip_fee_rate"])
    slippage = float(escrow["cost_contract"]["round_trip_slippage_rate"])
    funding = float(escrow["cost_contract"]["funding_rate_per_8h_proxy"]) * math.ceil(max(1, horizon) / 8)
    stress_extra = float(escrow["cost_contract"]["stress_extra_slippage_rate"])
    gross = []
    net = []
    stress = []
    for row in selected:
        if schema == "v81_hidden_validation_escrow_v2":
            direction = (row.get("operator_event_signs") or {}).get(operator)
            if type(direction) is not int or direction not in (-1, 1):
                raise ValueError("operator_event_sign_missing_or_invalid")
        else:
            # Legacy sealed escrows retain their original measurement semantics.
            direction = int(row.get("event_sign") or 0)
        if response == "reversal":
            direction *= -1
        value = as_float((row.get("relative_returns") or {}).get(str(horizon)))
        if value is None or not direction:
            continue
        signed = direction * value
        gross.append(signed)
        net.append(signed - fee - slippage - funding)
        stress.append(signed - fee - slippage - funding - stress_extra)
    wins = sum(value > 0 for value in net)
    losses = [-value for value in net if value < 0]
    gains = [value for value in net if value > 0]
    profit_factor = sum(gains) / sum(losses) if losses else (999.0 if gains else 0.0)
    minimum = max(20, int(model.get("minimum_events") or 0))
    planned_hypotheses = len(ALLOWED_OPERATORS)
    adjusted_alpha = FAMILYWISE_ALPHA / planned_hypotheses
    metrics = {
        "events": len(net),
        "minimum_events": minimum,
        "gross_mean": mean(gross) if gross else None,
        "net_mean": mean(net) if net else None,
        "stress_net_mean": mean(stress) if stress else None,
        "win_rate": wins / len(net) if net else None,
        "profit_factor": profit_factor,
        "sign_test_pvalue": sign_test_pvalue(wins, len(net)),
        "fee_rate": fee,
        "slippage_rate": slippage,
        "funding_proxy": funding,
        "stress_extra_slippage": stress_extra,
        "family_trial_index": trial_index,
        "planned_hypotheses": planned_hypotheses,
        "familywise_alpha": FAMILYWISE_ALPHA,
        "adjusted_alpha": adjusted_alpha,
    }
    passed = bool(
        len(net) >= minimum
        and metrics["net_mean"] is not None and metrics["net_mean"] > 0
        and metrics["stress_net_mean"] is not None and metrics["stress_net_mean"] > 0
        and profit_factor >= 1.10
        and metrics["sign_test_pvalue"] <= adjusted_alpha
    )
    return {
        "status": "FAST_SCREEN_ELIGIBLE_FOR_FREQTRADE" if passed else "FAST_SCREEN_REJECT",
        "passed": passed,
        "operator_id": operator,
        "response": response,
        "horizon_hours": horizon,
        "metrics": metrics,
        "semantics": "discovery-only fast falsification; cannot promote a trading gate",
        "multiplicity_contract": "Bonferroni across the three pre-registered orthogonal operator families",
    }


def terminal_reopen_at():
    return (datetime.now(timezone.utc) + timedelta(hours=REOPEN_HOURS)).isoformat()


def worker_ready():
    compact_capability = "deepseek_harness_compact_blind_packet_handler_v1123_77"
    batch_safe_capability = "deepseek_harness_batch_safe_blind_prompt_v1123_78"
    capture_capability = "deepseek_harness_full_stdout_json_capture_v1123_79"
    envelope_capability = "deepseek_harness_full_probe_envelope_capture_v1123_81"
    gate = evaluate_worker_dispatch(
        "local-01", root=ROOT, required_version="1.1.23.81", require_idle=True,
        required_capabilities=[compact_capability, batch_safe_capability,
                               capture_capability, envelope_capability],
        task_risk_class="RESEARCH_EXECUTION",
        task_type="deepseek_harness_blind_hypothesis",
    )
    return gate.get("dispatch_eligible") is True, {
        "version": (gate.get("canonical_identity") or {}).get("worker_version"),
        "capability_present": not any(str(item).startswith("missing_capabilities:")
                                      for item in gate.get("blockers") or []),
        "decision": gate.get("decision"),
        "blockers": gate.get("blockers") or [],
        "dispatch_gate": gate,
    }


def canonical_accept_hub_evidence(path, payload, evidence_type):
    from v8_canonical_kernel import submit_command

    content = Path(path).read_bytes()
    content_sha256 = hashlib.sha256(content).hexdigest()
    task_id = str(payload.get("task_id") or "")
    discovery_identity = {
        "identity_version": "v81_outcome_blind_discovery_identity_v1",
        "candidate_id": str(payload.get("candidate_id") or ""),
        "task_id": task_id,
        "source_artifact_sha256": str(payload.get("source_artifact_sha256") or ""),
        "source_worker_evidence_sha256": str(payload.get("source_worker_evidence_sha256") or ""),
        "validation_escrow_sha256": str(payload.get("validation_escrow_sha256") or ""),
        "hypothesis_contract_sha256": str(payload.get("hypothesis_contract_sha256") or ""),
        "research_only": payload.get("research_only") is True,
        "trading_forbidden": payload.get("trading_forbidden") is True,
    }
    timestamp = str(payload.get("created_at") or "") or datetime.fromtimestamp(
        Path(path).stat().st_mtime, tz=timezone.utc
    ).isoformat()
    record = {
        "event": "evidence_upload",
        "node_id": "cloud-hub-01",
        "task_id": task_id,
        "evidence_type": evidence_type,
        "filename": Path(path).name,
        "stored_as": Path(path).name,
        "size_bytes": len(content),
        "content_sha256": content_sha256,
        "timestamp": timestamp,
        "contract_pair": "BNB/USDT:USDT",
        "contract_market_type": "futures",
        "contract_identity_status": "V81_OUTCOME_BLIND_DISCOVERY_CONTRACT",
        "contract_identity_mismatches": [],
        "v81_discovery_identity": discovery_identity,
        "source": CONTROLLER_VERSION,
    }
    command_id = "evidence_acceptance:" + hashlib.sha256(
        json.dumps(
            {
                "node_id": record["node_id"],
                "task_id": task_id,
                "evidence_type": evidence_type,
                "filename": record["filename"],
                "content_sha256": content_sha256,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    receipt = submit_command(
        command_id,
        "evidence_acceptance",
        [(LEDGERS / "evidence_index.jsonl", record)],
        root=ROOT,
        metadata={
            "task_id": task_id,
            "node_id": record["node_id"],
            "content_sha256": content_sha256,
            "producer": CONTROLLER_VERSION,
        },
    )
    return {
        "content_sha256": content_sha256,
        "command_id": receipt["command_id"],
        "commit_seq": receipt["commit_seq"],
        "commit_sha256": receipt["commit_sha256"],
        "idempotent": receipt["idempotent"],
        "projection": receipt["projection"],
    }


def emit_fast_screen_evidence(state, evidence, screen, evidence_path):
    payload = {
        "event": "v81_blind_hypothesis_fast_screen_v1",
        "created_at": now_iso(),
        "candidate_id": state["candidate_id"],
        "task_id": state["task_id"],
        "source_worker_evidence_path": evidence_path,
        "source_worker_evidence_sha256": hashlib.sha256(Path(evidence_path).read_bytes()).hexdigest(),
        "source_artifact_sha256": state["source_artifact_sha256"],
        "validation_escrow_sha256": state["validation_escrow_sha256"],
        "hypothesis_contract_sha256": evidence.get("hypothesis_contract_sha256"),
        "model_response": evidence.get("model_response"),
        "usage": evidence.get("usage"),
        "fast_screen": screen,
        "verified_positive_change": 0,
        "forward_candidate_change": 0,
        "live_small_change": "NONE",
        "research_only": True,
        "trading_forbidden": True,
    }
    digest = sha(payload)
    path = INBOX / f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%S')}_cloud-hub-01_{digest[:12]}_v81_blind_fast_screen.json"
    write_json(path, payload)
    receipt = canonical_accept_hub_evidence(path, payload, "v81_blind_hypothesis_fast_screen")
    return str(path), receipt


def family_trial(state, evidence, screen, evidence_path):
    usage = evidence.get("usage") if isinstance(evidence.get("usage"), dict) else {}
    return {
        "trial_index": int(state.get("family_trial_index") or len(state.get("family_trials") or []) + 1),
        "candidate_id": state.get("candidate_id"),
        "economic_candidate_id": state.get("economic_candidate_id"),
        "task_id": state.get("task_id"),
        "operator_id": screen.get("operator_id"),
        "response": screen.get("response"),
        "horizon_hours": screen.get("horizon_hours"),
        "hypothesis_contract_sha256": evidence.get("hypothesis_contract_sha256"),
        "worker_evidence_path": evidence_path,
        "worker_evidence_sha256": hashlib.sha256(Path(evidence_path).read_bytes()).hexdigest(),
        "fast_screen": screen,
        "model_total_tokens": int(usage.get("total_tokens") or 0),
        "decision": "REJECT" if screen.get("passed") is not True else "ELIGIBLE_FOR_FREQTRADE",
        "recorded_at": now_iso(),
    }


def dedup_family_trials(trials):
    result = []
    seen = set()
    for item in trials or []:
        if not isinstance(item, dict):
            continue
        key = (str(item.get("task_id") or ""), str(item.get("hypothesis_contract_sha256") or ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def remaining_operator_ids(state):
    attempted = {
        str(item.get("operator_id") or "")
        for item in state.get("family_trials") or []
        if isinstance(item, dict)
    }
    return [operator_id for operator_id in operator_ids() if operator_id not in attempted]


def exhausted_frontier_observation(state):
    """Observe the reviewed scope only; a changed vocabulary is not admission."""
    fields = {"operator_id", "economic_axis", "trigger", "event_sign"}
    if not isinstance(ALLOWED_OPERATORS, (tuple, list)) or not 1 <= len(ALLOWED_OPERATORS) <= 128:
        raise ValueError("reviewed_operator_count_invalid")
    definitions = []
    seen = set()
    for item in ALLOWED_OPERATORS:
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("reviewed_operator_fields_invalid")
        if any(not isinstance(item[key], str) or not item[key].strip()
               or len(item[key]) > 4096 for key in fields):
            raise ValueError("reviewed_operator_value_invalid")
        identity = item["operator_id"]
        if identity != identity.strip() or identity in seen:
            raise ValueError("reviewed_operator_identity_invalid")
        seen.add(identity)
        definitions.append(dict(item))
    if not isinstance(PROTOCOL, str) or not PROTOCOL.strip() or len(PROTOCOL) > 4096:
        raise ValueError("reviewed_protocol_invalid")
    if (not isinstance(HORIZONS, (tuple, list)) or not 1 <= len(HORIZONS) <= 128
            or any(type(value) is not int or value <= 0 for value in HORIZONS)
            or len(set(HORIZONS)) != len(HORIZONS)):
        raise ValueError("reviewed_horizons_invalid")
    trials = state.get("family_trials")
    if not isinstance(trials, list) or len(trials) > 10000:
        raise ValueError("frontier_trial_history_invalid")
    attempted = set()
    for trial in trials:
        identity = trial.get("operator_id") if isinstance(trial, dict) else None
        if (not isinstance(identity, str) or not identity.strip()
                or identity != identity.strip() or len(identity) > 4096):
            raise ValueError("frontier_trial_identity_invalid")
        attempted.add(identity)
    scope = {
        "operators": sorted(definitions, key=lambda item: item["operator_id"]),
        "protocol": PROTOCOL,
        "horizons_hours": sorted(HORIZONS),
    }
    remaining = sorted(seen - attempted)
    observation = {
        "schema_version": "v81_exhausted_frontier_observation_v1",
        "reviewed_scope": scope,
        "reviewed_scope_sha256": sha(scope),
        "attempted_operator_ids": sorted(attempted),
        "remaining_operator_ids": remaining,
        "status": ("REVIEWED_FRONTIER_CHANGE_REQUIRES_GOVERNANCE" if remaining
                   else "ORTHOGONAL_FRONTIER_EXHAUSTED"),
        "scope_semantics": "current reviewed definitions only; not global market exhaustion",
        "remaining_semantics": "unattempted IDs, not proven independent or executable mechanisms",
        "governance_consumer": "cloud-hub-01 / Hermes Agent",
        "publication_surface": str(LATEST_REPORT),
        "admission_authorized": False,
        "independent_information_gain_increment": 0,
        "automatic_reopen": False,
    }
    # Exclude wall-clock/report timestamps so replay and observation churn are stable.
    observation["observation_sha256"] = sha(observation)
    return observation


def sample_wait_snapshot(state, metadata=None):
    metadata = metadata if isinstance(metadata, dict) else state.get("metadata") or {}
    basis = metadata.get("sample_count_basis") if isinstance(metadata.get("sample_count_basis"), dict) else {}
    basis_valid = basis.get("schema_version") == COUNT_BASIS_SCHEMA
    counts = basis.get("effective_observed_counts") if basis_valid else {}
    counts = counts if isinstance(counts, dict) else {}
    count_source = str(basis.get("count_source") or "") if basis_valid else "legacy_or_missing_count_basis_not_eligible"
    remaining = remaining_operator_ids(state)
    ready = [operator_id for operator_id in remaining if int(counts.get(operator_id) or 0) >= MIN_ORTHOGONAL_EVENTS]
    return {
        "remaining_operator_ids": remaining,
        "remaining_operator_event_counts": {operator_id: int(counts.get(operator_id) or 0) for operator_id in remaining},
        "ready_operator_ids": ready,
        "minimum_operator_events": MIN_ORTHOGONAL_EVENTS,
        "sample_count_basis": COUNT_BASIS_SCHEMA if basis_valid else "UNAVAILABLE",
        "count_source": count_source,
        "validity_window": basis.get("history_scope") if basis_valid else {},
        "visible_prompt_event_counts": basis.get("visible_prompt_event_counts") if basis_valid else {},
        "eligibility": {
            operator_id: {
                "effective_observed_count": int(counts.get(operator_id) or 0),
                "required_count": MIN_ORTHOGONAL_EVENTS,
                "trial_eligible": operator_id in ready,
            }
            for operator_id in remaining
        },
        "status": "TRIAL_ELIGIBLE" if ready else (
            "INSUFFICIENT_VALID_HISTORY" if basis_valid else "COUNT_BASIS_UNAVAILABLE"
        ),
        "reopen_condition": "an untested operator reaches the pre-registered minimum valid historical event count under a changed point-in-time data identity",
    }


def advance_after_fast_reject(state, evidence, evidence_path):
    screen = state.get("fast_screen") if isinstance(state.get("fast_screen"), dict) else {}
    trials = dedup_family_trials(list(state.get("family_trials") or []) + [family_trial(state, evidence, screen, evidence_path)])
    state["family_trials"] = trials
    state.setdefault(
        "family_id",
        "v81-family-" + sha({
            "source_artifact_sha256": state.get("source_artifact_sha256"),
            "validation_escrow_sha256": state.get("validation_escrow_sha256"),
            "protocol": PROTOCOL,
        })[:20],
    )
    state["planned_hypotheses"] = len(ALLOWED_OPERATORS)
    state["familywise_alpha"] = FAMILYWISE_ALPHA
    wait = sample_wait_snapshot(state)
    state["orthogonal_frontier"] = wait
    if not wait["remaining_operator_ids"]:
        state.update({
            "phase": "ORTHOGONAL_FRONTIER_EXHAUSTED",
            "next_reopen_at": terminal_reopen_at(),
            "updated_at": now_iso(),
        })
    elif wait["ready_operator_ids"]:
        state.update({
            "phase": "ORTHOGONAL_REFORMULATION",
            "phase_started_at": now_iso(),
            "next_reopen_at": "",
            "updated_at": now_iso(),
        })
    else:
        state.update({
            "phase": "ORTHOGONAL_SAMPLE_WAIT",
            "phase_started_at": now_iso(),
            "next_reopen_at": "DATA_DRIVEN",
            "updated_at": now_iso(),
        })
    append_event({
        "event": "v81_fast_screen_reject_absorbed_into_orthogonal_frontier",
        "created_at": now_iso(),
        "family_trials": trials,
        "orthogonal_frontier": wait,
        "resulting_phase": state["phase"],
    })
    write_json(STATE, state)
    return state


def pending_handoff(state):
    """Replay the sealed proposal, never rebuild it while awaiting receipt."""
    candidate = state.get("pending_candidate")
    if not isinstance(candidate, dict) or sha(candidate) != state.get("pending_candidate_sha256"):
        return {"status": "PENDING_HANDOFF_IDENTITY_RECHECK_REQUIRED", "candidate": None}
    if candidate.get("task_id") != state.get("task_id"):
        return {"status": "PENDING_HANDOFF_IDENTITY_RECHECK_REQUIRED", "candidate": None}
    errors = []
    latest = None
    for row in iter_jsonl_stream(LEDGERS / "tasks.jsonl", errors=errors):
        if row.get("task_id") == state.get("task_id"):
            latest = row
    if errors:
        return {"status": "PENDING_TASK_LEDGER_INVALID", "candidate": None}
    if latest is not None:
        return {"status": "HYPOTHESIS_PENDING", "candidate": None,
                "task_receipt": {key: latest.get(key) for key in
                                 ("task_id", "event", "status", "timestamp")}}
    ready, worker = worker_ready()
    return {"status": "CANDIDATE_READY" if ready else "WAIT_WORKER_V81_CAPABILITY",
            "candidate": candidate if ready else None, "worker": worker,
            "replayed_sealed_proposal": True}


def refresh():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with STATE.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        return _refresh_locked()


def _refresh_locked():
    # A lost/corrupt persisted state is not a new research family. Preserve the
    # evidence and fail closed instead of accidentally repeating prior trials.
    try:
        if STATE.exists():
            state = json.loads(STATE.read_text(encoding="utf-8"))
            phases = {"HYPOTHESIS_PENDING", "HYPOTHESIS_FAILED", "ABSTAIN_DATA_REQUIREMENT",
                      "FAST_SCREEN_REJECT", "FAST_SCREEN_ELIGIBLE_FOR_FREQTRADE", "ESCROW_INTEGRITY_FAILURE",
                      "ORTHOGONAL_FRONTIER_EXHAUSTED", "ORTHOGONAL_SAMPLE_WAIT", "ORTHOGONAL_REFORMULATION",
                      "HYPOTHESIS_TRANSPORT_REFORMULATION", "HYPOTHESIS_WORKER_SCHEMA_REFORMULATION",
                      "HYPOTHESIS_BATCH_TRANSPORT_REFORMULATION", "HYPOTHESIS_OUTPUT_CAPTURE_REFORMULATION",
                      "HYPOTHESIS_OUTER_ENVELOPE_REFORMULATION"}
            if not isinstance(state, dict) or not state or state.get("phase") not in phases:
                raise ValueError("invalid_controller_state_shape")
        else:
            raise ValueError("controller_state_missing_recovery_required")
    except (OSError, ValueError, TypeError) as exc:
        report = {"controller": CONTROLLER_VERSION,
                  "status": "ERROR_CONTROLLER_STATE_INTEGRITY", "candidate": None,
                  "failure_class": type(exc).__name__,
                  "recovery": "restore hash-verified controller state from valid recovery evidence; never reset trial history",
                  "updated_at": now_iso()}
        write_json(LATEST_REPORT, report)
        return report
    if state.get("phase") == "HYPOTHESIS_PENDING":
        evidence, evidence_path = find_evidence(str(state.get("task_id") or ""))
        if evidence is None:
            report = {"controller": CONTROLLER_VERSION, **pending_handoff(state),
                      "state": state, "updated_at": now_iso()}
            write_json(LATEST_REPORT, report)
            return report
        if evidence is not None:
            if evidence.get("status_ok") is not True:
                state.update({"phase": "HYPOTHESIS_FAILED", "failure_reason": evidence.get("failure_reason") or "worker_evidence_failed", "worker_evidence_path": evidence_path, "next_reopen_at": terminal_reopen_at(), "updated_at": now_iso()})
            else:
                model = evidence.get("model_response") if isinstance(evidence.get("model_response"), dict) else {}
                if model.get("abstain") is True:
                    state.update({"phase": "ABSTAIN_DATA_REQUIREMENT", "worker_evidence_path": evidence_path, "hypothesis_contract_sha256": evidence.get("hypothesis_contract_sha256"), "data_requirements": model.get("data_requirements"), "falsifiers": model.get("falsifiers"), "next_reopen_at": terminal_reopen_at(), "updated_at": now_iso()})
                else:
                    escrow_path = Path(str(state.get("validation_escrow_path") or ""))
                    escrow = read_json(escrow_path, {})
                    if sha(escrow) != state.get("validation_escrow_sha256"):
                        state.update({"phase": "ESCROW_INTEGRITY_FAILURE", "failure_reason": "validation_escrow_hash_mismatch", "updated_at": now_iso()})
                    else:
                        screen = fast_screen(model, escrow, int(state.get("family_trial_index") or 1))
                        fast_path, fast_receipt = emit_fast_screen_evidence(state, evidence, screen, evidence_path)
                        state.update({"phase": screen["status"], "worker_evidence_path": evidence_path, "hypothesis_contract_sha256": evidence.get("hypothesis_contract_sha256"), "fast_screen": screen, "fast_screen_evidence_path": fast_path, "fast_screen_canonical_receipt": fast_receipt, "next_reopen_at": terminal_reopen_at() if not screen["passed"] else "", "updated_at": now_iso()})
            write_json(STATE, state)
            append_event({"event": "v81_hypothesis_resolved", "created_at": now_iso(), "state": state})

    # Migrate v4 terminal rejects and all future rejects into one bounded,
    # multiplicity-aware orthogonal frontier. This is append-only learning: the
    # rejected hypothesis remains immutable and no failed operator is retried.
    if state.get("phase") == "FAST_SCREEN_REJECT":
        evidence_path = str(state.get("worker_evidence_path") or "")
        evidence = read_json(Path(evidence_path), {})
        state = advance_after_fast_reject(state, evidence, evidence_path)

    # Waiting is data-driven rather than a blind seven-day timer.  The bounded
    # visible packet is recomputed on each observer cycle, while eligibility is
    # derived only from the full valid historical count basis.  A one-time
    # counting-basis migration may reopen an already-qualified untested
    # operator; it never changes a completed trial or an economic hard gate.
    if state.get("phase") == "ORTHOGONAL_SAMPLE_WAIT":
        visible, _escrow, metadata = build_precommit()
        wait = sample_wait_snapshot(state, metadata)
        previous_dataset = str((state.get("metadata") or {}).get("dataset_sha256") or "")
        current_dataset = str(metadata.get("dataset_sha256") or "")
        previous_basis = (state.get("metadata") or {}).get("sample_count_basis") or {}
        basis_migration = previous_basis.get("schema_version") != COUNT_BASIS_SCHEMA
        state.update({
            "metadata": metadata,
            "orthogonal_frontier": wait,
            "phase_started_at": state.get("phase_started_at") or state.get("updated_at") or now_iso(),
            "counting_basis_migration": {
                "previous_schema_version": previous_basis.get("schema_version") or "LEGACY_AMBIGUOUS",
                "current_schema_version": COUNT_BASIS_SCHEMA,
                "eligible_on_historical_basis": wait["ready_operator_ids"],
                "completed_trial_outcomes_recomputed": False,
            },
        })
        reopen_reason = "COUNTING_BASIS_CORRECTION" if basis_migration else "CHANGED_DATA_IDENTITY"
        if wait["ready_operator_ids"] and (basis_migration or current_dataset != previous_dataset):
            state.update({
                "phase": "ORTHOGONAL_REFORMULATION",
                "phase_started_at": now_iso(),
                "next_reopen_at": "",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_orthogonal_frontier_reopened",
                "created_at": now_iso(),
                "previous_dataset_sha256": previous_dataset,
                "current_dataset_sha256": current_dataset,
                "ready_operator_ids": wait["ready_operator_ids"],
                "reopen_reason": reopen_reason,
                "sample_count_basis": COUNT_BASIS_SCHEMA,
                "completed_trial_outcomes_recomputed": False,
            })
        else:
            state["updated_at"] = now_iso()
            write_json(STATE, state)
            report = {
                "controller": CONTROLLER_VERSION,
                "status": "ORTHOGONAL_SAMPLE_WAIT",
                "candidate": None,
                "state": state,
                "wake": wait,
                "dataset_changed": current_dataset != previous_dataset,
                "counting_basis_migration": basis_migration,
                "updated_at": now_iso(),
            }
            write_json(LATEST_REPORT, report)
            return report

    # One bounded reformulation is permitted when the old row packet failed
    # before any model call.  The failed task/evidence remains terminal and the
    # replacement receives a new artifact, candidate, and task identity.
    if state.get("phase") == "HYPOTHESIS_FAILED":
        failed = read_json(Path(str(state.get("worker_evidence_path") or "")), {})
        artifact = failed.get("input_artifact") if isinstance(failed, dict) else {}
        research = (failed.get("research_artifact") or {}) if isinstance(failed, dict) else {}
        run = (research.get("run") or {}) if isinstance(research, dict) else {}
        usage = failed.get("usage") if isinstance(failed, dict) and isinstance(failed.get("usage"), dict) else {}
        old_rows = artifact.get("observations") if isinstance(artifact, dict) else None
        transport_failure = bool(
            isinstance(old_rows, list)
            and len(old_rows) >= 64
            and int(usage.get("total_tokens") or 0) == 0
            and int(run.get("duration_ms") or 0) < 1000
            and int(run.get("returncode") or 0) != 0
        )
        if transport_failure and not state.get("transport_reformulation_consumed"):
            prior = dict(state)
            state.update({
                "phase": "HYPOTHESIS_TRANSPORT_REFORMULATION",
                "transport_reformulation_consumed": True,
                "transport_failure_semantics": "row packet exceeded practical Windows headless positional transport; zero model tokens",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_hypothesis_transport_reformulation",
                "created_at": now_iso(),
                "superseded_candidate_id": prior.get("candidate_id"),
                "superseded_task_id": prior.get("task_id"),
                "source_failure_evidence": prior.get("worker_evidence_path"),
                "replacement_contract": "compact_visible_summary_v1",
            })

    if state.get("phase") == "HYPOTHESIS_FAILED":
        failed = read_json(Path(str(state.get("worker_evidence_path") or "")), {})
        artifact = failed.get("input_artifact") if isinstance(failed, dict) else {}
        missing = failed.get("missing") if isinstance(failed, dict) else []
        compact_packet_proven = bool(
            isinstance(artifact, dict)
            and artifact.get("schema_version") == "v81_outcome_blind_market_packet_v2"
        ) or bool(
            int((state.get("metadata") or {}).get("model_visible_packet_bytes") or 0) > 0
            and int((state.get("metadata") or {}).get("model_visible_packet_bytes") or 0) <= 4096
        )
        schema_failure = bool(
            compact_packet_proven
            and "input_artifact.observations" in (missing or [])
        )
        if schema_failure and not state.get("worker_schema_reformulation_consumed"):
            prior = dict(state)
            state.update({
                "phase": "HYPOTHESIS_WORKER_SCHEMA_REFORMULATION",
                "worker_schema_reformulation_consumed": True,
                "worker_schema_failure_semantics": "v74 outer handler required v1 observations before invoking the v2-capable helper",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_hypothesis_worker_schema_reformulation",
                "created_at": now_iso(),
                "superseded_candidate_id": prior.get("candidate_id"),
                "superseded_task_id": prior.get("task_id"),
                "source_failure_evidence": prior.get("worker_evidence_path"),
                "replacement_contract": "v77_blind_handler_visible_summary_or_v1_observations",
            })

    # One final bounded transport reformulation is allowed when the compact
    # packet reached the correct handler but cmd.exe rejected comparison
    # operators before Node/model startup. The failed task remains terminal.
    if state.get("phase") == "HYPOTHESIS_FAILED":
        failed = read_json(Path(str(state.get("worker_evidence_path") or "")), {})
        artifact = failed.get("input_artifact") if isinstance(failed, dict) else {}
        research = (failed.get("research_artifact") or {}) if isinstance(failed, dict) else {}
        run = (research.get("run") or {}) if isinstance(research, dict) else {}
        usage = failed.get("usage") if isinstance(failed, dict) and isinstance(failed.get("usage"), dict) else {}
        batch_transport_failure = bool(
            isinstance(artifact, dict)
            and artifact.get("schema_version") == "v81_outcome_blind_market_packet_v2"
            and int(usage.get("total_tokens") or 0) == 0
            and int(run.get("duration_ms") or 0) < 1000
            and int(run.get("returncode") or 0) != 0
            and int(run.get("stdout_chars") or 0) == 0
            and int(run.get("stderr_chars") or 0) > 0
        )
        if batch_transport_failure and not state.get("batch_transport_reformulation_consumed"):
            prior = dict(state)
            state.update({
                "phase": "HYPOTHESIS_BATCH_TRANSPORT_REFORMULATION",
                "batch_transport_reformulation_consumed": True,
                "batch_transport_failure_semantics": "cmd batch shim rejected comparison metacharacters before Node/model startup; zero model tokens",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_hypothesis_batch_transport_reformulation",
                "created_at": now_iso(),
                "superseded_candidate_id": prior.get("candidate_id"),
                "superseded_task_id": prior.get("task_id"),
                "source_failure_evidence": prior.get("worker_evidence_path"),
                "replacement_contract": "v78_cmd_batch_metachar_word_encoding_v1",
            })

    # A model response larger than the retained evidence tail may be valid even
    # though the old helper could not parse it. Retry exactly once after the
    # Worker gains full-stdout structured decoding; the raw output is not added
    # to evidence, only the decoded contract, hash, usage, and bounded tail.
    if state.get("phase") == "HYPOTHESIS_FAILED":
        failed = read_json(Path(str(state.get("worker_evidence_path") or "")), {})
        artifact = failed.get("input_artifact") if isinstance(failed, dict) else {}
        research = (failed.get("research_artifact") or {}) if isinstance(failed, dict) else {}
        run = (research.get("run") or {}) if isinstance(research, dict) else {}
        usage = failed.get("usage") if isinstance(failed, dict) and isinstance(failed.get("usage"), dict) else {}
        output_capture_failure = bool(
            isinstance(artifact, dict)
            and artifact.get("schema_version") == "v81_outcome_blind_market_packet_v2"
            and int(usage.get("usage_records") or 0) > 0
            and run.get("returncode") == 0
            and int(run.get("stdout_chars") or 0) > 5000
            and not research.get("parsed_response")
            and failed.get("response_schema_valid") is False
        )
        if output_capture_failure and not state.get("output_capture_reformulation_consumed"):
            prior = dict(state)
            state.update({
                "phase": "HYPOTHESIS_OUTPUT_CAPTURE_REFORMULATION",
                "output_capture_reformulation_consumed": True,
                "output_capture_failure_semantics": "model completed with usage and a response larger than the retained 5000-character evidence tail; decoded response was empty",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_hypothesis_output_capture_reformulation",
                "created_at": now_iso(),
                "superseded_candidate_id": prior.get("candidate_id"),
                "superseded_task_id": prior.get("task_id"),
                "source_failure_evidence": prior.get("worker_evidence_path"),
                "replacement_contract": "v79_full_stdout_structured_decode_hash_and_tail_evidence_v1",
            })

    # The helper may succeed while the outer Worker process wrapper truncates
    # its JSON envelope. Permit one final execution-contract reformulation;
    # private full stdout is parsed in-memory and never uploaded as evidence.
    if state.get("phase") == "HYPOTHESIS_FAILED":
        failed = read_json(Path(str(state.get("worker_evidence_path") or "")), {})
        artifact = failed.get("input_artifact") if isinstance(failed, dict) else {}
        probe = failed.get("probe") if isinstance(failed, dict) else {}
        probe_stdout = str(probe.get("stdout") or "") if isinstance(probe, dict) else ""
        outer_envelope_failure = bool(
            isinstance(artifact, dict)
            and artifact.get("schema_version") == "v81_outcome_blind_market_packet_v2"
            and probe.get("returncode") == 0
            and len(probe_stdout) >= 12000
            and '"response_schema_valid": true' in probe_stdout
            and '"result_status": "success"' in probe_stdout
            and not failed.get("research_artifact")
            and not failed.get("model_response")
        )
        if outer_envelope_failure and not state.get("outer_envelope_reformulation_consumed"):
            prior = dict(state)
            state.update({
                "phase": "HYPOTHESIS_OUTER_ENVELOPE_REFORMULATION",
                "outer_envelope_reformulation_consumed": True,
                "outer_envelope_failure_semantics": "helper succeeded but the generic Worker process wrapper retained only the final 12000 characters of its JSON envelope",
                "updated_at": now_iso(),
            })
            write_json(STATE, state)
            append_event({
                "event": "v81_hypothesis_outer_envelope_reformulation",
                "created_at": now_iso(),
                "superseded_candidate_id": prior.get("candidate_id"),
                "superseded_task_id": prior.get("task_id"),
                "source_failure_evidence": prior.get("worker_evidence_path"),
                "replacement_contract": "v81_full_private_probe_stdout_bounded_public_tail_v1",
            })

    terminal = {"HYPOTHESIS_FAILED", "ABSTAIN_DATA_REQUIREMENT", "FAST_SCREEN_REJECT", "FAST_SCREEN_ELIGIBLE_FOR_FREQTRADE", "ESCROW_INTEGRITY_FAILURE", "ORTHOGONAL_FRONTIER_EXHAUSTED"}
    if state.get("phase") in terminal:
        report = {"controller": CONTROLLER_VERSION, "status": state.get("phase"), "candidate": None, "state": state, "updated_at": now_iso()}
        if state.get("phase") == "ORTHOGONAL_FRONTIER_EXHAUSTED":
            try:
                observation = exhausted_frontier_observation(state)
            except ValueError as exc:
                observation = {
                    "schema_version": "v81_exhausted_frontier_observation_v1",
                    "status": "ERROR_REVIEWED_FRONTIER_CONTRACT",
                    "reason": str(exc),
                    "governance_consumer": "cloud-hub-01 / Hermes Agent",
                    "admission_authorized": False,
                    "automatic_reopen": False,
                }
            report["frontier_observation"] = observation
            report["status"] = observation["status"]
        write_json(LATEST_REPORT, report)
        return report

    ready, worker = worker_ready()
    if not ready:
        report = {"controller": CONTROLLER_VERSION, "status": "WAIT_WORKER_V81_CAPABILITY", "candidate": None, "worker": worker, "updated_at": now_iso()}
        write_json(LATEST_REPORT, report)
        return report

    prior_state = dict(state)
    visible, escrow, metadata = build_precommit()
    escrow_sha = sha(escrow)
    family_trials = dedup_family_trials(prior_state.get("family_trials") or [])
    family_id = str(prior_state.get("family_id") or "") or "v81-family-" + sha({"artifact": visible["source_artifact_sha256"], "escrow": escrow_sha, "protocol": PROTOCOL})[:20]
    frontier = sample_wait_snapshot(prior_state, metadata)
    remaining_ids = frontier["remaining_operator_ids"]
    active_ids = frontier["ready_operator_ids"]
    active_operators = [item for item in ALLOWED_OPERATORS if item["operator_id"] in active_ids]
    if not active_operators:
        phase = "ORTHOGONAL_SAMPLE_WAIT" if remaining_ids else "ORTHOGONAL_FRONTIER_EXHAUSTED"
        prior_state.update({"phase": phase, "metadata": metadata,
                            "orthogonal_frontier": frontier,
                            "next_reopen_at": "DATA_DRIVEN" if remaining_ids else terminal_reopen_at(),
                            "updated_at": now_iso()})
        write_json(STATE, prior_state)
        report = {"controller": CONTROLLER_VERSION, "status": prior_state["phase"], "candidate": None, "state": prior_state, "updated_at": now_iso()}
        write_json(LATEST_REPORT, report)
        return report
    trial_index = len(family_trials) + 1
    economic_candidate_id = "v81-blind-" + sha({
        "family_id": family_id,
        "artifact": visible["source_artifact_sha256"],
        "escrow": escrow_sha,
        "protocol": PROTOCOL,
        "trial_index": trial_index,
        "active_operator_ids": active_ids,
    })[:20]
    reformulation_phases = {"HYPOTHESIS_TRANSPORT_REFORMULATION", "HYPOTHESIS_WORKER_SCHEMA_REFORMULATION", "HYPOTHESIS_BATCH_TRANSPORT_REFORMULATION", "HYPOTHESIS_OUTPUT_CAPTURE_REFORMULATION", "HYPOTHESIS_OUTER_ENVELOPE_REFORMULATION", "ORTHOGONAL_REFORMULATION"}
    if state.get("phase") == "HYPOTHESIS_OUTPUT_CAPTURE_REFORMULATION":
        attempt_contract = "v79-full-output-capture"
    elif state.get("phase") == "HYPOTHESIS_OUTER_ENVELOPE_REFORMULATION":
        attempt_contract = "v81-full-probe-envelope-capture"
    elif state.get("phase") == "ORTHOGONAL_REFORMULATION":
        attempt_contract = f"v81-orthogonal-family-trial-{trial_index}"
    else:
        attempt_contract = "initial"
    candidate_id = economic_candidate_id if attempt_contract == "initial" else economic_candidate_id + "-" + sha({"attempt": attempt_contract})[:8]
    task_id = f"observer-v81-blind-{candidate_id[-12:]}"
    escrow_path = ESCROW_DIR / f"{candidate_id}.json"
    write_json(escrow_path, escrow, mode=0o600)
    superseded_candidate_id = state.get("candidate_id") if state.get("phase") in reformulation_phases else ""
    superseded_task_id = state.get("task_id") if state.get("phase") in reformulation_phases else ""
    state = {
        "schema_version": "v81_information_gain_state_v1",
        "phase": "HYPOTHESIS_PENDING",
        "candidate_id": candidate_id,
        "economic_candidate_id": economic_candidate_id,
        "family_id": family_id,
        "family_trial_index": trial_index,
        "family_trials": family_trials,
        "planned_hypotheses": len(ALLOWED_OPERATORS),
        "familywise_alpha": FAMILYWISE_ALPHA,
        "active_operator_ids": active_ids,
        "execution_attempt_contract": attempt_contract,
        "task_id": task_id,
        "protocol": PROTOCOL,
        "source_artifact_sha256": visible["source_artifact_sha256"],
        "validation_escrow_sha256": escrow_sha,
        "validation_escrow_path": str(escrow_path),
        "metadata": metadata,
        "supersedes_candidate_id": superseded_candidate_id,
        "supersedes_task_id": superseded_task_id,
        "transport_reformulation_consumed": bool(prior_state.get("transport_reformulation_consumed")),
        "worker_schema_reformulation_consumed": bool(prior_state.get("worker_schema_reformulation_consumed")),
        "batch_transport_reformulation_consumed": bool(prior_state.get("batch_transport_reformulation_consumed")),
        "output_capture_reformulation_consumed": bool(prior_state.get("output_capture_reformulation_consumed")),
        "outer_envelope_reformulation_consumed": bool(prior_state.get("outer_envelope_reformulation_consumed")),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    candidate = {
        "candidate": "v81_blind_hypothesis",
        "candidate_id": candidate_id,
        "economic_candidate_id": economic_candidate_id,
        "dedup_key": candidate_id,
        "target_node": "local-01",
        "task_id": task_id,
        "priority": 99,
        "task_params": {
            "protocol": PROTOCOL,
            "research_request": "Select one untested orthogonal BNB-relative economic mechanism from the bounded operator set, state falsifiers and independent test requirements, or abstain. Outcomes are intentionally hidden; previously rejected operators are unavailable.",
            "input_artifact": visible,
            "allowed_operators": active_operators,
            "allowed_responses": ["continuation", "reversal"],
            "allowed_horizons_hours": list(HORIZONS),
            "validation_escrow_sha256": escrow_sha,
            "family_id": family_id,
            "family_trial_index": trial_index,
            "planned_hypotheses": len(ALLOWED_OPERATORS),
            "familywise_alpha": FAMILYWISE_ALPHA,
            "adjusted_alpha": FAMILYWISE_ALPHA / len(ALLOWED_OPERATORS),
            "challenge_nonce": sha({"candidate_id": candidate_id, "escrow": escrow_sha})[:32],
            "expected_release_tag": "NOT_PINNED_BY_RESEARCH_CONTRACT",
            "research_only": True,
            "trading_forbidden": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
        },
    }
    state["pending_candidate"] = candidate
    state["pending_candidate_sha256"] = sha(candidate)
    from blind_hypothesis_admission import request_errors
    errors = request_errors(candidate["task_params"])
    if errors:
        raise RuntimeError("blind_precommit_consumer_contract_invalid:" + ",".join(errors))
    write_json(STATE, state)
    append_event({"event": "v81_blind_precommit_created", "created_at": now_iso(), "state": state})
    report = {"controller": CONTROLLER_VERSION, "status": "CANDIDATE_READY", "candidate": candidate, "state": state, "worker": worker, "updated_at": now_iso()}
    write_json(LATEST_REPORT, report)
    return report


def observer_candidate():
    report = refresh()
    candidate = report.get("candidate")
    return candidate if isinstance(candidate, dict) else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--build-precommit", action="store_true")
    args = parser.parse_args()
    if args.build_precommit:
        visible, escrow, metadata = build_precommit()
        print(json.dumps({"visible": visible, "validation_escrow_sha256": sha(escrow), "metadata": metadata}, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(refresh(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
