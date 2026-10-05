"""Offline preparation of reused, exposed mark/futures features; no research admission."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean, stdev

SAMPLE = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
ROLE = "REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION"
HOUR = 3600000
WINDOW = 90  # Inherited parent value, never fitted to this preview.
LEGACY_MINIMUM = 36  # Historical parent diagnostic only; not current DSL permission.


def require(condition, reason):
    if not condition:
        raise ValueError("basis_preparation:" + reason)


def normalized_numbers(value):
    """Projection's existing numeric canonicalization: integral floats become ints."""
    if isinstance(value, dict):
        return {k: normalized_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalized_numbers(v) for v in value]
    if type(value) is float:
        require(math.isfinite(value), "nonfinite_number")
        return int(value) if value.is_integer() else value
    return value


def row_hash(rows):
    raw = json.dumps(normalized_numbers(rows), sort_keys=True, ensure_ascii=True,
                     separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def validate_preview(preview):
    """Local input diagnostics only. This does not replace material-contract admission."""
    require(preview["status"] == "PREPARATION_ONLY", "status")
    require(preview["sample_class"] == SAMPLE and preview["material_role"] == ROLE,
            "exposure_class")
    m = preview["market"]
    require(m["exchange"] == "binanceusdm" and m["market_type"] == "futures"
            and m["pair"] == "BTC/USDT:USDT" and m["timeframe"] == "1h", "market")
    time = preview["time_semantics"]
    require(time["availability"] == "after_candle_close"
            and time["event_time"] == "candle_open_ms" and time["cadence_ms"] == HOUR
            and time["no_fill"] is True, "time_semantics")
    require(time["historical_as_of_revision_availability"] ==
            "NOT_PROVEN_BY_RETAINED_ARCHIVE", "historical_availability_claim")
    o = preview["ohlcv"]
    require(o["columns"] == ["timestamp_ms", "open", "high", "low", "close", "volume"],
            "ohlcv_columns")
    require(o["not_full_history"] is True, "preview_not_history")
    require(len(preview["feature_materials"]) == 1, "feature_count")
    f = preview["feature_materials"][0]
    require(f["columns"] == ["timestamp_ms", "mark_close"] and f["sample_class"] == SAMPLE
            and f["not_new_independent_source"] is True, "feature_binding")
    require(f["binding"] == {"kind": "informative", "component": "mark",
            "pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark",
            "fmt": "mark_{column}", "method_name": "populate_informative_0",
            "columns": ["close"]}, "mark_market_binding")
    require(f["time_semantics"] == {"availability": "after_candle_close",
            "cadence_ms": HOUR, "event_time": "candle_open_ms", "fill": "forbidden",
            "signal_lag_min_bars": 1}, "mark_time_semantics")
    for item, width in [(o, 6), (f, 2)]:
        rows = item["rows"]
        require(len(rows) == 48, "preview_rows_missing")
        require(all(type(r) is list and len(r) == width for r in rows), "row_shape")
        require(all(type(r[0]) is int for r in rows), "timestamp_type")
        require(all(b[0] - a[0] == HOUR for a, b in zip(rows, rows[1:])), "cadence_or_duplicate")
        require(all(type(v) in (int, float) and math.isfinite(v)
                    for r in rows for v in r[1:]), "nonfinite_or_missing")
        require(row_hash(rows) == item["rows_sha256"], "row_hash_drift")
    require([r[0] for r in o["rows"]] == [r[0] for r in f["rows"]], "timestamp_parity")
    require(o["first_ms"] == o["rows"][0][0]
            and o["end_exclusive_ms"] == o["rows"][-1][0] + HOUR, "bounds")
    require(all(0 < r[3] <= min(r[1], r[4]) <= max(r[1], r[4]) <= r[2]
                and r[5] >= 0 for r in o["rows"]), "ohlcv_geometry")
    require(all(r[1] > 0 for r in f["rows"]), "mark_nonpositive")
    require(preview["parent"]["lineage"] == "mechanism_c455219decb555dbfe27", "parent_lineage")
    return o["rows"], f["rows"]


def lagged_basis(closes, marks):
    require(len(closes) == len(marks), "series_lengths")
    out = [None] if closes else []
    for close, mark in zip(closes[:-1], marks[:-1]):
        if (type(close) not in (int, float) or type(mark) not in (int, float)
                or not math.isfinite(close) or not math.isfinite(mark) or mark == 0):
            out.append(None)
        else:
            value = close / mark - 1.0
            out.append(value if math.isfinite(value) else None)
    return out


def prior_z(values, minimum):
    """ddof=1 and baseline lag=1; no current value in mean/std, no filling."""
    out = []
    for i, current in enumerate(values):
        prior = [v for v in values[max(0, i - WINDOW):i] if v is not None]
        if current is None or len(prior) < minimum:
            out.append(None)
        else:
            scale = stdev(prior)
            value = (current - mean(prior)) / scale if scale > 0 else None
            out.append(value if value is not None and math.isfinite(value) else None)
    return out


def feature_fragment():
    return {
        "schema": "quant-fabric/research-feature-preparation/1",
        "status": "PREPARATION_ONLY", "consumer_schema": "deterministic_hypothesis_dsl_v3",
        "not_an_execution_contract": True, "trading_signals_provided": False,
        "mechanism_relation": "IMPLEMENTATION_PREPARATION_OF_EXISTING_BASIS_FAMILY",
        "parent_lineage": "mechanism_c455219decb555dbfe27",
        "runtime_inputs": {
            "informative_columns": ["mark_close"], "sidecar_fields": [],
            "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h",
                "candle_type": "mark", "fmt": "mark_{column}",
                "method_name": "populate_informative_0"}],
            "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                "missing_value_policy": "propagate_missing_no_fill",
                "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
        "features": [
            {"name": "futures_lag1", "source": {"kind": "candle", "column": "close", "lag_buckets": 1}, "transforms": []},
            {"name": "mark_lag1", "source": {"kind": "informative", "column": "mark_close", "lag_buckets": 1}, "transforms": []},
            {"name": "basis_value", "source": {"kind": "feature", "feature": "futures_lag1"},
             "transforms": [{"op": "divide", "feature": "mark_lag1", "zero_denominator_policy": "propagate_missing_no_fill"}, {"op": "subtract", "value": 1.0}]},
            {"name": "basis_z90_full_prior", "source": {"kind": "feature", "feature": "basis_value"},
             "transforms": [{"op": "rolling_z", "window": WINDOW, "min_periods": WINDOW, "baseline_lag": 1}]}
        ],
        "parameter_origin": "window90 from exact inherited parent, min_periods90 from current full-window contract; no tuning",
        "semantic_difference_from_parent": "Parent min_periods36 is kept only as a diagnostic, not silently translated as an identical admitted strategy",
        "feature_age_bars": {"futures_lag1": 1, "mark_lag1": 1, "basis_value": 1, "basis_z90_full_prior": 91},
        "first_finite_z_minimum_input_rows": 92,
        "formal_startup_candle_count": "UNSET_HERMES_ADMISSION_REQUIRED"
    }


def prepare(preview):
    o, f = validate_preview(preview)
    basis = lagged_basis([r[4] for r in o], [r[1] for r in f])
    full = prior_z(basis, WINDOW)
    legacy = prior_z(basis, LEGACY_MINIMUM)
    finite = [v for v in basis if v is not None]
    result = {
        "status": "PREPARATION_ONLY", "sample_class": SAMPLE, "material_role": ROLE,
        "rows_ohlcv": len(o), "rows_mark": len(f), "rows_preserved_without_fill": True,
        "timestamp_parity": True, "hourly_cadence": True, "ohlcv_geometry": True,
        "basis_formula": "close[t-1]/mark_close[t-1]-1", "finite_lagged_basis": len(finite),
        "basis_range_bps": [min(finite) * 10000, max(finite) * 10000],
        "exact_equal_close_and_mark_rows": sum(a[4] == b[1] for a, b in zip(o, f)),
        "finite_legacy_partial_z_diagnostic": sum(v is not None for v in legacy),
        "finite_current_full_window_z": sum(v is not None for v in full),
        "history_rows_missing_for_first_full_z": max(0, 92 - len(o)),
        "historical_240_bar_startup_shortfall_in_preview": max(0, 240 - len(o)),
        "formal_worker_readiness": "NOT_ESTABLISHED_PREVIEW_ONLY",
        "historical_as_of_availability": "NOT_PROVEN_BY_RETAINED_ARCHIVE",
        "new_mechanisms": 0, "new_independent_information": False,
        "economic_evidence": False, "net_profit": None, "funding_events": "NOT_SUPPLIED",
        "actual_fees_slippage_execution": "NOT_EVALUATED", "provider_calls": 0,
        "selection_or_parameter_search": "NOT_RUN",
        "interpretation": "Preview can check causal raw basis, but cannot estimate the current90-bar full prior statistic or prove profitability/family impossibility. Legacy partial values are not equivalent permission."
    }
    rows = [{"timestamp_ms": a[0], "basis_value": v,
             "basis_z90_full_prior": z, "legacy_z90_min36_diagnostic_only": l}
            for a, v, z, l in zip(o, basis, full, legacy)]
    return result, rows


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                   indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    preview = json.loads(args.preview.read_text())
    result, rows = prepare(preview)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "result.json", result)
    write_json(args.output / "prepared-features.json", {"status": "PREPARATION_ONLY", "rows": rows})
    write_json(args.output / "feature-fragment.json", feature_fragment())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
