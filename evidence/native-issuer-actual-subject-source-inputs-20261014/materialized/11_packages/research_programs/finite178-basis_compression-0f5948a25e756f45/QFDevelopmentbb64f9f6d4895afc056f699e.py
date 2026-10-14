"""Generated from a bounded research-only hypothesis contract."""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from pandas import DataFrame
from freqtrade.strategy import IStrategy, informative


class QFDevelopmentbb64f9f6d4895afc056f699e(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {'0': 0.05}
    stoploss = -0.05
    trailing_stop = False
    use_exit_signal = True
    DSL_CONTRACT = json.loads('{"can_short":true,"deploy_forbidden":true,"dry_run_forbidden":true,"features":[{"name":"futures_lag1","source":{"column":"close","kind":"candle","lag_buckets":1},"transforms":[]},{"name":"mark_lag1","source":{"column":"mark_close","kind":"informative","lag_buckets":1},"transforms":[]},{"name":"basis_value","source":{"feature":"futures_lag1","kind":"feature"},"transforms":[{"feature":"mark_lag1","op":"divide","zero_denominator_policy":"propagate_missing_no_fill"},{"op":"subtract","value":1}]},{"name":"basis_compression","source":{"feature":"basis_value","kind":"feature"},"transforms":[{"op":"difference","periods":1}]},{"name":"futures_direction","source":{"feature":"futures_lag1","kind":"feature"},"transforms":[{"op":"pct_change","periods":1}]}],"live_forbidden":true,"research_only":true,"risk":{"minimal_roi":{"0":0.05},"stoploss":-0.05},"runtime_inputs":{"data_quality":{"missing_value_policy":"propagate_missing_no_fill","schema_version":"feature_sidecar_data_quality_v2","sidecar_payload_schema":"quant_fabric_feature_sidecar_v2"},"informative_columns":["mark_close"],"informative_pairs":[{"candle_type":"mark","fmt":"mark_{column}","method_name":"populate_informative_0","pair":"BTC/USDT:USDT","timeframe":"1h"}],"sidecar_fields":[]},"schema_version":"deterministic_hypothesis_dsl_v3","signals":{"enter_long":{"arg":{"args":[{"feature":"basis_value","op":"lt","value":0},{"feature":"basis_compression","op":"gt","value":0},{"feature":"futures_direction","op":"gt","value":0}],"op":"all"},"op":"fresh_true"},"enter_short":{"arg":{"args":[{"feature":"basis_value","op":"gt","value":0},{"feature":"basis_compression","op":"lt","value":0},{"feature":"futures_direction","op":"lt","value":0}],"op":"all"},"op":"fresh_true"},"exit_long":{"args":[{"feature":"basis_value","op":"gte","value":0},{"feature":"futures_direction","op":"lt","value":0}],"op":"any"},"exit_short":{"args":[{"feature":"basis_value","op":"lte","value":0},{"feature":"futures_direction","op":"gt","value":0}],"op":"any"}},"startup_candle_count":240,"timeframe":"1h"}')

    @informative("1h", "BTC/USDT:USDT", candle_type="mark", fmt="mark_{column}")
    def populate_informative_0(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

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
            return series.pct_change(int(transform["periods"]), fill_method=None)
        if op in {"add", "subtract", "divide"}:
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
