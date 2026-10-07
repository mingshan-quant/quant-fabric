#!/usr/bin/env python3
"""Bounded admitted-hypothesis compiler for research-only Freqtrade artifacts.

The contract is data, not Python.  This module deliberately supports a small
whitelist of lagged series transforms and boolean expressions; it never evals
model output or grants deployment/trading authority.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any


SCHEMA_VERSION = "deterministic_hypothesis_dsl_v1"
SCHEMA_VERSION_V2 = "deterministic_hypothesis_dsl_v2"
SCHEMA_VERSION_V3 = "deterministic_hypothesis_dsl_v3"
SUPPORTED_SCHEMA_VERSIONS = {SCHEMA_VERSION, SCHEMA_VERSION_V2, SCHEMA_VERSION_V3}
ARITHMETIC_TRANSFORMS = {"add", "subtract", "divide"}
ALLOWED_SOURCE_KINDS = {"candle", "informative", "sidecar", "feature"}
ALLOWED_TRANSFORMS = {
    "abs",
    "clip",
    "difference",
    "log",
    "multiply",
    "pct_change",
    "rolling_mean",
    "rolling_std",
    "rolling_z",
}
ALLOWED_EXPRESSION_OPS = {
    "all",
    "any",
    "eq",
    "fresh_true",
    "gt",
    "gte",
    "is_finite",
    "lt",
    "lte",
    "not",
}
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SHA_RE = re.compile(r"[0-9a-f]{64}")
MAX_FEATURES = 32
MAX_EXPRESSION_NODES = 96
MAX_EXPRESSION_DEPTH = 12
MAX_WINDOW = 4096


class ContractError(ValueError):
    """The executable contract is outside the bounded interpreter."""


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _require_name(value: Any, label: str) -> str:
    text = str(value or "")
    if not NAME_RE.fullmatch(text):
        raise ContractError(f"{label}_invalid")
    return text


def _bounded_int(
    value: Any,
    label: str,
    *,
    minimum: int = 1,
    maximum: int = MAX_WINDOW,
) -> int:
    if isinstance(value, bool):
        raise ContractError(f"{label}_invalid")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{label}_invalid") from exc
    if number < minimum or number > maximum:
        raise ContractError(f"{label}_out_of_range")
    return number


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ContractError(f"{label}_invalid")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"{label}_invalid") from exc
    if number != number or number in {float("inf"), float("-inf")}:
        raise ContractError(f"{label}_not_finite")
    return number


def _validate_transform(row: Any, feature_names: set[str], label: str,
                        schema_version: str = SCHEMA_VERSION) -> None:
    if not isinstance(row, dict):
        raise ContractError(f"{label}_not_object")
    op = str(row.get("op") or "")
    allowed = ALLOWED_TRANSFORMS | (ARITHMETIC_TRANSFORMS
              if schema_version == SCHEMA_VERSION_V3 else set())
    if op not in allowed:
        raise ContractError(f"{label}_op_not_allowed:{op}")
    if op in ARITHMETIC_TRANSFORMS:
        expected = {"op", "feature"} if "feature" in row else {"op", "value"}
        if op == "divide":
            expected.add("zero_denominator_policy")
            if row.get("zero_denominator_policy") != "propagate_missing_no_fill":
                raise ContractError(f"{label}.zero_denominator_policy_invalid")
        if set(row) != expected:
            raise ContractError(f"{label}.arithmetic_fields_invalid")
        if "feature" in row:
            other = _require_name(row["feature"], f"{label}.feature")
            if other not in feature_names:
                raise ContractError(f"{label}.feature_not_prior:{other}")
        else:
            if type(row["value"]) not in (int, float):
                raise ContractError(f"{label}.arithmetic_constant_invalid")
            try:
                scalar = _finite_number(row["value"], f"{label}.value")
            except OverflowError as exc:
                raise ContractError(f"{label}.arithmetic_constant_out_of_range") from exc
            if op == "divide" and scalar == 0:
                raise ContractError(f"{label}.zero_constant_denominator")
    if op in {"pct_change", "difference"}:
        _bounded_int(row.get("periods"), f"{label}.periods")
    elif op in {"rolling_mean", "rolling_std", "rolling_z"}:
        window = _bounded_int(row.get("window"), f"{label}.window")
        minimum = _bounded_int(
            row.get("min_periods", window),
            f"{label}.min_periods",
            maximum=window,
        )
        if minimum > window:
            raise ContractError(f"{label}.min_periods_gt_window")
        lag = _bounded_int(
            row.get("baseline_lag", 1 if op == "rolling_z" else 0),
            f"{label}.baseline_lag",
            minimum=0,
            maximum=MAX_WINDOW,
        )
        if op == "rolling_z" and lag < 1:
            raise ContractError(f"{label}.rolling_z_baseline_must_be_prior")
    elif op == "log":
        floor = _finite_number(row.get("floor", 1e-12), f"{label}.floor")
        if floor <= 0:
            raise ContractError(f"{label}.floor_must_be_positive")
    elif op == "clip":
        lower = row.get("lower")
        upper = row.get("upper")
        if lower is None and upper is None:
            raise ContractError(f"{label}.clip_bound_missing")
        if lower is not None:
            lower = _finite_number(lower, f"{label}.lower")
        if upper is not None:
            upper = _finite_number(upper, f"{label}.upper")
        if lower is not None and upper is not None and lower > upper:
            raise ContractError(f"{label}.clip_bounds_reversed")
    elif op == "multiply":
        if row.get("feature"):
            other = _require_name(row.get("feature"), f"{label}.feature")
            if other not in feature_names:
                raise ContractError(f"{label}.feature_not_prior:{other}")
        else:
            _finite_number(row.get("value"), f"{label}.value")


def _expression_feature_names(
    node: Any,
    *,
    depth: int = 0,
    count: list[int] | None = None,
) -> set[str]:
    if count is None:
        count = [0]
    count[0] += 1
    if count[0] > MAX_EXPRESSION_NODES:
        raise ContractError("expression_node_limit_exceeded")
    if depth > MAX_EXPRESSION_DEPTH:
        raise ContractError("expression_depth_limit_exceeded")
    if not isinstance(node, dict):
        raise ContractError("expression_not_object")
    op = str(node.get("op") or "")
    if op not in ALLOWED_EXPRESSION_OPS:
        raise ContractError(f"expression_op_not_allowed:{op}")
    if op in {"all", "any"}:
        args = node.get("args")
        if not isinstance(args, list) or not args:
            raise ContractError(f"expression_{op}_args_invalid")
        names: set[str] = set()
        for child in args:
            names.update(
                _expression_feature_names(child, depth=depth + 1, count=count)
            )
        return names
    if op in {"not", "fresh_true"}:
        return _expression_feature_names(
            node.get("arg"), depth=depth + 1, count=count
        )
    feature = _require_name(node.get("feature"), "expression.feature")
    if op != "is_finite":
        _finite_number(node.get("value"), "expression.value")
    return {feature}


def validate_execution_contract(contract: Any) -> dict[str, Any]:
    """Return a normalized deep copy or fail closed on unsupported semantics."""
    if not isinstance(contract, dict):
        raise ContractError("execution_contract_not_object")
    normalized = json.loads(
        json.dumps(contract, ensure_ascii=False, sort_keys=True)
    )
    schema_version = str(normalized.get("schema_version") or "")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ContractError("execution_contract_schema_invalid")
    if normalized.get("research_only") is not True:
        raise ContractError("research_only_must_be_true")
    for key in ("live_forbidden", "deploy_forbidden", "dry_run_forbidden"):
        if normalized.get(key) is not True:
            raise ContractError(f"{key}_must_be_true")
    if normalized.get("timeframe") != "1h":
        raise ContractError("timeframe_not_supported")
    _bounded_int(
        normalized.get("startup_candle_count", 240),
        "startup_candle_count",
        minimum=24,
    )
    features = normalized.get("features")
    if not isinstance(features, list) or not features or len(features) > MAX_FEATURES:
        raise ContractError("features_invalid")
    runtime_inputs = normalized.get("runtime_inputs")
    if not isinstance(runtime_inputs, dict):
        raise ContractError("runtime_inputs_missing")
    if schema_version in {SCHEMA_VERSION_V2, SCHEMA_VERSION_V3}:
        data_quality = runtime_inputs.get("data_quality")
        if not isinstance(data_quality, dict):
            raise ContractError("data_quality_contract_missing")
        if data_quality.get("schema_version") != "feature_sidecar_data_quality_v2":
            raise ContractError("data_quality_contract_schema_invalid")
        if data_quality.get("missing_value_policy") != "propagate_missing_no_fill":
            raise ContractError("data_quality_missing_value_policy_invalid")
        if data_quality.get("sidecar_payload_schema") != "quant_fabric_feature_sidecar_v2":
            raise ContractError("data_quality_sidecar_payload_schema_invalid")
    informative_columns = {
        _require_name(value, "informative_column")
        for value in runtime_inputs.get("informative_columns") or []
    }
    sidecar_fields = {
        _require_name(value, "sidecar_field")
        for value in runtime_inputs.get("sidecar_fields") or []
    }
    informative_pairs = runtime_inputs.get("informative_pairs") or []
    if not isinstance(informative_pairs, list):
        raise ContractError("informative_pairs_invalid")
    for index, row in enumerate(informative_pairs):
        if not isinstance(row, dict):
            raise ContractError(f"informative_pair_{index}_not_object")
        if row.get("timeframe") != "1h":
            raise ContractError(f"informative_pair_{index}_timeframe_invalid")
        if not str(row.get("candle_type") or ""):
            raise ContractError(f"informative_pair_{index}_candle_type_missing")
        _require_name(
            row.get("method_name") or f"populate_informative_{index}",
            f"informative_pair_{index}.method_name",
        )
        fmt = str(row.get("fmt") or "")
        if "{column}" not in fmt:
            raise ContractError(f"informative_pair_{index}_fmt_invalid")
    seen: set[str] = set()
    for index, row in enumerate(features):
        if not isinstance(row, dict):
            raise ContractError(f"feature_{index}_not_object")
        name = _require_name(row.get("name"), f"feature_{index}.name")
        if name in seen:
            raise ContractError(f"feature_duplicate:{name}")
        source = row.get("source")
        if not isinstance(source, dict):
            raise ContractError(f"feature_{name}.source_missing")
        kind = str(source.get("kind") or "")
        if kind not in ALLOWED_SOURCE_KINDS:
            raise ContractError(f"feature_{name}.source_kind_invalid:{kind}")
        if kind == "feature":
            parent = _require_name(source.get("feature"), f"feature_{name}.parent")
            if parent not in seen:
                raise ContractError(f"feature_{name}.parent_not_prior:{parent}")
        else:
            lag = _bounded_int(
                source.get("lag_buckets"),
                f"feature_{name}.lag_buckets",
                minimum=1,
            )
            if lag < 1:
                raise ContractError(f"feature_{name}.source_must_be_lagged")
            column = _require_name(
                source.get("field") if kind == "sidecar" else source.get("column"),
                f"feature_{name}.source_name",
            )
            if kind == "informative" and column not in informative_columns:
                raise ContractError(f"feature_{name}.informative_column_undeclared")
            if kind == "sidecar" and column not in sidecar_fields:
                raise ContractError(f"feature_{name}.sidecar_field_undeclared")
        transforms = row.get("transforms") or []
        if not isinstance(transforms, list):
            raise ContractError(f"feature_{name}.transforms_invalid")
        for transform_index, transform in enumerate(transforms):
            _validate_transform(
                transform,
                seen,
                f"feature_{name}.transform_{transform_index}",
                schema_version,
            )
        seen.add(name)
    signal_names: set[str] = set()
    signals = normalized.get("signals")
    if not isinstance(signals, dict):
        raise ContractError("signals_missing")
    for side in ("enter_long", "enter_short", "exit_long", "exit_short"):
        expression = signals.get(side)
        if expression is None:
            continue
        signal_names.update(_expression_feature_names(expression))
    unknown = signal_names - seen
    if unknown:
        raise ContractError("expression_feature_unknown:" + ",".join(sorted(unknown)))
    if signals.get("enter_long") is None and signals.get("enter_short") is None:
        raise ContractError("entry_signal_missing")
    risk = normalized.get("risk")
    if not isinstance(risk, dict):
        raise ContractError("risk_missing")
    stoploss = _finite_number(risk.get("stoploss"), "risk.stoploss")
    if not -1.0 < stoploss < 0.0:
        raise ContractError("risk.stoploss_out_of_range")
    roi = risk.get("minimal_roi")
    if not isinstance(roi, dict) or not roi:
        raise ContractError("risk.minimal_roi_invalid")
    for minute, value in roi.items():
        _bounded_int(minute, "risk.minimal_roi.minute", minimum=0, maximum=100000)
        _finite_number(value, "risk.minimal_roi.value")
    translation_sha = str(normalized.get("builder_translation_contract_sha256") or "")
    if translation_sha and not SHA_RE.fullmatch(translation_sha):
        raise ContractError("builder_translation_contract_sha256_invalid")
    return normalized


def _informative_methods(contract: dict[str, Any]) -> str:
    methods: list[str] = []
    pairs = (contract.get("runtime_inputs") or {}).get("informative_pairs") or []
    for index, row in enumerate(pairs):
        method = _require_name(
            row.get("method_name") or f"populate_informative_{index}",
            f"informative_pair_{index}.method_name",
        )
        args = [json.dumps(str(row["timeframe"]))]
        if row.get("pair"):
            args.append(json.dumps(str(row["pair"])))
        args.append(f"candle_type={json.dumps(str(row['candle_type']))}")
        args.append(f"fmt={json.dumps(str(row['fmt']))}")
        methods.append(
            f"    @informative({', '.join(args)})\n"
            f"    def {method}(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n"
            "        return dataframe\n"
        )
    return "\n".join(methods)


def render_strategy_source(class_name: str, contract: Any) -> str:
    """Render deterministic Python from a validated bounded contract."""
    class_name = _require_name(class_name, "strategy_class")
    normalized = validate_execution_contract(contract)
    payload = json.dumps(
        normalized,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    can_short = bool(normalized.get("can_short", True))
    startup = int(normalized.get("startup_candle_count", 240))
    risk = normalized["risk"]
    source = '''"""Generated from a bounded research-only hypothesis contract."""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from pandas import DataFrame
from freqtrade.strategy import IStrategy, informative


class __CLASS_NAME__(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = __CAN_SHORT__
    startup_candle_count = __STARTUP__
    process_only_new_candles = True
    minimal_roi = __MINIMAL_ROI__
    stoploss = __STOPLOSS__
    trailing_stop = False
    use_exit_signal = True
    DSL_CONTRACT = json.loads(__CONTRACT_JSON__)

__INFORMATIVE_METHODS__
    def _feature_sidecar_series(self, dataframe: DataFrame, field: str):
        sidecar_path = os.environ.get("QF_RESEARCH_FEATURE_SIDECAR", "")
        if not sidecar_path:
            raise ValueError("QF_RESEARCH_FEATURE_SIDECAR_missing")
        payload = json.loads(Path(sidecar_path).read_text(encoding="utf-8"))
        quality_contract = (
            self.DSL_CONTRACT.get("runtime_inputs", {}).get("data_quality")
            or {}
        )
        if quality_contract:
            if payload.get("schema_version") != quality_contract.get(
                "sidecar_payload_schema"
            ):
                raise ValueError("feature_sidecar_payload_schema_mismatch")
            observed_quality = payload.get("data_quality") or {}
            if observed_quality.get("missing_value_policy") != "not_materialized_no_fill":
                raise ValueError("feature_sidecar_missing_value_policy_mismatch")
        records = payload.get("records")
        if not isinstance(records, list) or not records:
            raise ValueError("feature_sidecar_records_missing")
        mapping = {
            int(row["timestamp_ms"]): float(row[field])
            for row in records
            if isinstance(row, dict)
            and row.get("timestamp_ms") is not None
            and row.get(field) is not None
        }
        timestamps = pd.to_datetime(dataframe["date"], utc=True).map(
            lambda value: int(pd.Timestamp(value).value // 1_000_000)
        )
        series = pd.Series(timestamps.map(mapping), index=dataframe.index, dtype="float64")
        if int(series.notna().sum()) == 0:
            frame_range = (
                f"{int(timestamps.min())}:{int(timestamps.max())}"
                if len(timestamps) else "empty"
            )
            sidecar_range = f"{min(mapping)}:{max(mapping)}" if mapping else "empty"
            raise ValueError(
                f"feature_sidecar_field_unmatched:{field}:"
                f"dataframe_ms={frame_range}:sidecar_ms={sidecar_range}"
            )
        return series

    def _source_series(self, dataframe: DataFrame, source: dict):
        kind = source["kind"]
        if kind == "feature":
            return dataframe[source["feature"]].astype(float)
        if kind == "sidecar":
            series = self._feature_sidecar_series(dataframe, source["field"])
        else:
            series = dataframe[source["column"]].astype(float)
        return series.shift(int(source["lag_buckets"]))

    def _transform(self, dataframe: DataFrame, series, transform: dict):
        op = transform["op"]
        if op == "abs":
            return series.abs()
        if op == "clip":
            return series.clip(lower=transform.get("lower"), upper=transform.get("upper"))
        if op == "difference":
            return series.diff(int(transform["periods"]))
        if op == "log":
            return np.log(series.clip(lower=float(transform.get("floor", 1e-12))))
        if op == "multiply":
            other = dataframe[transform["feature"]] if transform.get("feature") else float(transform["value"])
            return series * other
        if op == "pct_change":
            return series.pct_change(int(transform["periods"]), fill_method=__PCT_CHANGE_FILL_METHOD__)
        window = int(transform["window"])
        minimum = int(transform.get("min_periods", window))
        lag = int(transform.get("baseline_lag", 1 if op == "rolling_z" else 0))
        if op == "rolling_mean":
            return series.rolling(window, min_periods=minimum).mean().shift(lag)
        if op == "rolling_std":
            return series.rolling(window, min_periods=minimum).std().shift(lag)
        if op == "rolling_z":
            mean = series.rolling(window, min_periods=minimum).mean().shift(lag)
            scale = series.rolling(window, min_periods=minimum).std().shift(lag)
            return (series - mean) / scale.replace(0, float("nan"))
        raise ValueError(f"unsupported_transform:{op}")

    def _condition(self, dataframe: DataFrame, node: dict):
        op = node["op"]
        if op == "all":
            result = pd.Series(True, index=dataframe.index, dtype="bool")
            for child in node["args"]:
                result &= self._condition(dataframe, child)
            return result.fillna(False)
        if op == "any":
            result = pd.Series(False, index=dataframe.index, dtype="bool")
            for child in node["args"]:
                result |= self._condition(dataframe, child)
            return result.fillna(False)
        if op == "not":
            return (~self._condition(dataframe, node["arg"])).fillna(False)
        if op == "fresh_true":
            current = self._condition(dataframe, node["arg"]).fillna(False)
            return (current & ~current.shift(1, fill_value=False)).fillna(False)
        series = dataframe[node["feature"]]
        if op == "is_finite":
            return pd.Series(np.isfinite(series), index=dataframe.index).fillna(False)
        value = float(node["value"])
        return {
            "eq": series == value,
            "gt": series > value,
            "gte": series >= value,
            "lt": series < value,
            "lte": series <= value,
        }[op].fillna(False)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        for feature in self.DSL_CONTRACT["features"]:
            series = self._source_series(dataframe, feature["source"])
            for transform in feature.get("transforms", []):
                series = self._transform(dataframe, series, transform)
            dataframe[feature["name"]] = series
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["enter_long"] = 0
        dataframe["enter_short"] = 0
        signals = self.DSL_CONTRACT["signals"]
        if signals.get("enter_long") is not None:
            condition = self._condition(dataframe, signals["enter_long"])
            dataframe.loc[condition & (dataframe["volume"] > 0), ["enter_long", "enter_tag"]] = (1, "dsl_long")
        if signals.get("enter_short") is not None:
            condition = self._condition(dataframe, signals["enter_short"])
            dataframe.loc[condition & (dataframe["volume"] > 0), ["enter_short", "enter_tag"]] = (1, "dsl_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        signals = self.DSL_CONTRACT["signals"]
        if signals.get("exit_long") is not None:
            condition = self._condition(dataframe, signals["exit_long"])
            dataframe.loc[condition & (dataframe["volume"] > 0), ["exit_long", "exit_tag"]] = (1, "dsl_exit_long")
        if signals.get("exit_short") is not None:
            condition = self._condition(dataframe, signals["exit_short"])
            dataframe.loc[condition & (dataframe["volume"] > 0), ["exit_short", "exit_tag"]] = (1, "dsl_exit_short")
        return dataframe
'''
    replacements = {
        "__CLASS_NAME__": class_name,
        "__CAN_SHORT__": "True" if can_short else "False",
        "__STARTUP__": str(startup),
        "__MINIMAL_ROI__": repr({str(k): float(v) for k, v in risk["minimal_roi"].items()}),
        "__STOPLOSS__": repr(float(risk["stoploss"])),
        "__CONTRACT_JSON__": repr(payload),
        "__INFORMATIVE_METHODS__": _informative_methods(normalized),
        "__PCT_CHANGE_FILL_METHOD__": (
            "None"
            if normalized["schema_version"] in {SCHEMA_VERSION_V2, SCHEMA_VERSION_V3}
            else "\"pad\""
        ),
    }
    for key, value in replacements.items():
        source = source.replace(key, value)
    if normalized["schema_version"] == SCHEMA_VERSION_V3:
        # Only v3 generated bytes change; frozen v1/v2 sources stay identical.
        arithmetic = '''        if op in {"add", "subtract", "divide"}:
            left = series.where(np.isfinite(series), float("nan"))
            if "feature" in transform:
                other = dataframe[transform["feature"]].astype(float)
                other = other.where(np.isfinite(other), float("nan"))
            else:
                other = float(transform["value"])
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                if op == "add":
                    result = left + other
                elif op == "subtract":
                    result = left - other
                else:
                    denominator = other.mask(other == 0) if isinstance(other, pd.Series) else other
                    result = left / denominator
            return result.where(np.isfinite(result), float("nan"))
'''
        source = source.replace('        window = int(transform["window"])',
                                arithmetic + '        window = int(transform["window"])')
    return source.rstrip() + "\n"


__all__ = [
    "ContractError",
    "SCHEMA_VERSION",
    "render_strategy_source",
    "stable_hash",
    "validate_execution_contract",
]
