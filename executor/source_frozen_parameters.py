"""Narrow P1-P5 source-frozen metadata validator; never imports package code.

Only the exact known EMA family AST is supported. This validates what the source
encodes, not safety, profitability, data provenance or economic qualification.
"""
from __future__ import annotations
import ast
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
import re

MODE = "SOURCE_FROZEN_METADATA"
KEYS = {"param_id", "strategy_class", "ema_fast", "ema_slow", "minimal_roi", "stoploss",
        "timeframe", "startup_candle_count", "can_short", "stage", "timerange"}


class FrozenMetadataError(ValueError):
    pass


def decimal(value):
    if type(value) is not str:
        raise FrozenMetadataError("decimal_string_required")
    try:
        d = Decimal(value)
    except InvalidOperation:
        raise FrozenMetadataError("decimal_invalid") from None
    if not d.is_finite():
        raise FrozenMetadataError("decimal_nonfinite")
    return d


def parse(raw):
    if not isinstance(raw, (str, bytes)) or len(raw) > 50_000:
        raise FrozenMetadataError("params_bound")
    def pairs(values):
        out = {}
        for k, v in values:
            if k in out:
                raise FrozenMetadataError("params_duplicate_key")
            out[k] = v
        return out
    try:
        return json.loads(raw, object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(FrozenMetadataError("params_nonfinite")))
    except (UnicodeError, json.JSONDecodeError):
        raise FrozenMetadataError("params_json") from None


def _shape(p, strategy_class):
    if type(p) is not dict or set(p) != KEYS:
        raise FrozenMetadataError("params_exact_fields_required")
    if (p["param_id"] not in ("P1", "P2", "P3", "P4", "P5")
            or p["strategy_class"] != "QFThin" + p["param_id"]
            or p["strategy_class"] != strategy_class):
        raise FrozenMetadataError("params_family_or_class")
    if (type(p["ema_fast"]) is not int or type(p["ema_slow"]) is not int
            or not 1 <= p["ema_fast"] < p["ema_slow"] <= 10_000
            or type(p["startup_candle_count"]) is not int
            or not 1 <= p["startup_candle_count"] <= 100_000
            or p["can_short"] is not False or p["timeframe"] not in ("1m", "5m", "15m", "30m", "1h", "4h", "1d")):
        raise FrozenMetadataError("params_literal_values")
    if not 0 < decimal(p["minimal_roi"]) < 1 or not -1 < decimal(p["stoploss"]) < 0:
        raise FrozenMetadataError("params_roi_stoploss")
    # IS is the only received stage verified in R36. Do not invent a new mode.
    if p["stage"] != "IS" or type(p["timerange"]) is not str or not re.fullmatch(r"\d{8}-\d{8}", p["timerange"]):
        raise FrozenMetadataError("params_provenance_fields")
    try:
        start, end = (datetime.strptime(v, "%Y%m%d") for v in p["timerange"].split("-"))
    except ValueError:
        raise FrozenMetadataError("params_timerange") from None
    if start >= end:
        raise FrozenMetadataError("params_timerange")


def _template(p):
    # Reconstruct only the already observed AST, using validated literals. All
    # metadata fields that affect the runtime are explicitly mapped here.
    return f'''
from freqtrade.strategy import IStrategy
from pandas import DataFrame
class {p["strategy_class"]}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = {p["timeframe"]!r}
    can_short = False
    minimal_roi = {{"0": {str(decimal(p["minimal_roi"]))}}}
    stoploss = {str(decimal(p["stoploss"]))}
    startup_candle_count = {p["startup_candle_count"]}
    process_only_new_candles = True
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = dataframe["close"].ewm(span={p["ema_fast"]}, adjust=False).mean()
        dataframe["ema_slow"] = dataframe["close"].ewm(span={p["ema_slow"]}, adjust=False).mean()
        return dataframe
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[(dataframe["ema_fast"] > dataframe["ema_slow"]) & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[(dataframe["ema_fast"] < dataframe["ema_slow"]) & (dataframe["volume"] > 0), "exit_long"] = 1
        return dataframe
'''


def _normal(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and type(node.body[0].value.value) is str):
                node.body = node.body[1:]
    return ast.dump(tree, annotate_fields=True, include_attributes=False)


def projection(raw, source, strategy_class):
    p = parse(raw)
    _shape(p, strategy_class)
    if not isinstance(source, (str, bytes)) or len(source) > 200_000:
        raise FrozenMetadataError("strategy_source_bound")
    try:
        actual, expected = ast.parse(source), ast.parse(_template(p))
    except (SyntaxError, UnicodeError, ValueError, RecursionError):
        raise FrozenMetadataError("strategy_source_ast") from None
    if _normal(actual) != _normal(expected):
        raise FrozenMetadataError("strategy_source_metadata_mismatch")
    # Provenance is retained in original metadata, not treated as an FT runtime
    # setting. Numeric strings remain exact; no official sidecar is invented.
    return {k: p[k] for k in ("param_id", "strategy_class", "ema_fast", "ema_slow", "minimal_roi",
                             "stoploss", "timeframe", "startup_candle_count", "can_short", "stage", "timerange")}


def check_loaded(strategy, metadata):
    if type(strategy).__name__ != metadata["strategy_class"]:
        raise FrozenMetadataError("loaded_class")
    for key in ("timeframe", "can_short", "startup_candle_count"):
        value = getattr(strategy, key, None)
        if type(value) is not type(metadata[key]) or value != metadata[key]:
            raise FrozenMetadataError("loaded_literal_mismatch")
    try:
        roi = getattr(strategy, "minimal_roi")
        if type(roi) is not dict or len(roi) != 1 or {str(k) for k in roi} != {"0"}:
            raise FrozenMetadataError("loaded_roi")
        if (Decimal(str(next(iter(roi.values())))) != decimal(metadata["minimal_roi"])
                or Decimal(str(getattr(strategy, "stoploss"))) != decimal(metadata["stoploss"])):
            raise FrozenMetadataError("loaded_roi_stoploss_mismatch")
    except (AttributeError, InvalidOperation, TypeError, ValueError):
        raise FrozenMetadataError("loaded_roi_stoploss_mismatch") from None
    if getattr(strategy, "_ft_params_from_file", {}) != {}:
        raise FrozenMetadataError("unexpected_official_sidecar_parameters")
    if getattr(strategy, "INTERFACE_VERSION", None) != 3 or getattr(strategy, "process_only_new_candles", None) is not True:
        raise FrozenMetadataError("loaded_runtime_constants")
