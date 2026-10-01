#!/usr/bin/env python3
"""Deterministic strategy-family research frontend for the V7 asset universe.

The frontend turns a bounded recipe catalog into one hash-pinned, research-only
artifact at a time.  It never generates arbitrary Python from model output and
never dispatches, deploys, dry-runs, or trades.  Existing real hash drift is
quarantined; only the explicit legacy placeholder may be bound once after the
artifact passes static and Freqtrade load checks.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import strategy_family_candidate_engine as candidate_engine
import strategy_family_proposer as hypothesis_governor
from canonical_research_evidence_projector import refresh as refresh_canonical_evidence
from deterministic_validator_metadata_artifact_producer import (
    run as publish_validator_metadata_contracts,
)
from deterministic_hypothesis_dsl import (
    render_strategy_source,
    validate_execution_contract,
)
from research_opportunity_compiler import (
    TYPED_DAG_GRAMMAR_VERSIONS,
    normalize_typed_mechanism_dag,
    refresh as refresh_opportunity_compiler,
    typed_execution_experiment_sha256,
)
from research_data_time_contract import data_time_requirements


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
CANDIDATES = ROOT / "11_packages" / "strategy_family_candidates"
CATALOG = CANDIDATES / "strategy_family_recipe_catalog.json"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
STATE = LEDGERS / "strategy_research_frontend_state.json"
PROPOSALS = LEDGERS / "strategy_family_proposals.jsonl"
RECEIPTS = LEDGERS / "strategy_artifact_materialization_receipts.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
REPORT = REPORTS / "strategy_research_frontend_latest.json"
LOCK = LEDGERS / ".strategy_research_frontend.lock"
FREQTRADE = ROOT / "06_services" / "freqtrade" / "venv" / "bin" / "freqtrade"
HOT_ASSET = "BNB/USDT:USDT"
PLACEHOLDER_HASHES = {"PLACEHOLDER_WILL_BE_REPLACED"}
TERMINAL_PREFIXES = ("COLD_ARCHIVE_",)
PARKED_WAIT_STAGES = hypothesis_governor.PARKED_WAIT_STAGES


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def data_quality_only_execution_revision(
    old_spec: dict[str, Any], new_spec: dict[str, Any]
) -> bool:
    """Allow one explicit v1->v2 no-fill transition without changing a hypothesis.

    The mechanism, feature transforms, thresholds, and signal graph must be
    byte-for-byte equivalent after removing the versioned data-quality clause.
    This is deliberately narrower than a generic executable-contract upgrade.
    """
    try:
        old_contract = validate_execution_contract(
            old_spec.get("execution_contract") or {}
        )
        new_contract = validate_execution_contract(
            new_spec.get("execution_contract") or {}
        )
    except Exception:
        return False
    if (
        old_contract.get("schema_version") != "deterministic_hypothesis_dsl_v1"
        or new_contract.get("schema_version") != "deterministic_hypothesis_dsl_v2"
    ):
        return False
    old_core = json.loads(json.dumps(old_contract, sort_keys=True))
    new_core = json.loads(json.dumps(new_contract, sort_keys=True))
    old_core["schema_version"] = new_core["schema_version"]
    old_core["runtime_inputs"] = dict(old_core.get("runtime_inputs") or {})
    new_core["runtime_inputs"] = dict(new_core.get("runtime_inputs") or {})
    new_core["runtime_inputs"].pop("data_quality", None)
    return old_core == new_core


def is_no_fill_data_quality_v2(spec: dict[str, Any]) -> bool:
    """Identify the versioned, outcome-blind sidecar quality contract."""
    try:
        execution = validate_execution_contract(
            spec.get("execution_contract") or {}
        )
    except Exception:
        return False
    quality = (execution.get("runtime_inputs") or {}).get("data_quality")
    return bool(
        execution.get("schema_version") == "deterministic_hypothesis_dsl_v2"
        and isinstance(quality, dict)
        and quality.get("schema_version") == "feature_sidecar_data_quality_v2"
        and quality.get("missing_value_policy") == "propagate_missing_no_fill"
        and quality.get("sidecar_payload_schema")
        == "quant_fabric_feature_sidecar_v2"
    )


def time_requirements_for_recipe(
    recipe: dict[str, Any],
    discovery_window: str,
    oos_window: str,
    informative_timeframes: list[str],
) -> dict[str, Any]:
    """Project one explicit time contract for compiler-originated research.

    Strategy timeranges are half-open UTC windows.  The public Vision archive
    downloader consumes inclusive calendar dates, so the latter must end one
    day before the timerange boundary.  Legacy recipes preserve their prior
    representation until they are explicitly migrated.
    """
    if recipe.get("generated_by") == "research_opportunity_compiler_v1":
        return data_time_requirements(
            knowledge_cutoff=recipe.get("knowledge_cutoff"),
            discovery_timerange=discovery_window,
            oos_timerange=oos_window,
            informative_timeframes=informative_timeframes,
        )
    historical_ranges = {
        "1h": {
            "start_date": "2025-05-15",
            "end_date": discovery_window.split("-", 1)[-1],
        },
    }
    oos_historical_ranges = {
        "1h": {
            "start_date": "2025-05-15",
            "end_date": oos_window.split("-", 1)[-1],
        },
    }
    if "4h" in informative_timeframes:
        historical_ranges["4h"] = {
            "start_date": "2025-04-15",
            "end_date": discovery_window.split("-", 1)[-1],
        }
        oos_historical_ranges["4h"] = {
            "start_date": "2025-04-15",
            "end_date": oos_window.split("-", 1)[-1],
        }
    return {
        "historical_ranges": historical_ranges,
        "oos_historical_ranges": oos_historical_ranges,
    }


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_bytes(path: Path, payload: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n"
    atomic_bytes(path, data)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    candidate_engine.append_jsonl(path, payload)


def canonical_source(text: str) -> bytes:
    return (text.rstrip() + "\n").encode("utf-8")


def validation_plan(oos_window: str | None = None) -> dict[str, Any]:
    folds = [
        {"fold_id": "wf_202512", "timerange": "20251201-20260101"},
        {"fold_id": "wf_202601", "timerange": "20260101-20260201"},
        {"fold_id": "wf_202602", "timerange": "20260201-20260301"},
    ]
    minimum_folds = 2
    if oos_window and re.fullmatch(r"20\d{6}-20\d{6}", oos_window):
        left, right = oos_window.split("-", 1)
        start = datetime.strptime(left, "%Y%m%d")
        end = datetime.strptime(right, "%Y%m%d")
        if (end - start).days >= 31:
            offsets = ((0, 7), (8, 15), (16, 23), (24, 31))
            folds = [
                {
                    "fold_id": f"wf_{index + 1}",
                    "timerange": (
                        f"{(start + timedelta(days=begin)).strftime('%Y%m%d')}-"
                        f"{(start + timedelta(days=finish)).strftime('%Y%m%d')}"
                    ),
                }
                for index, (begin, finish) in enumerate(offsets)
            ]
            minimum_folds = 3
    return {
        "discovery_cannot_promote": True,
        "oos_window_is_disjoint": True,
        "oos_cannot_open_forward_gate": True,
        "lookahead_analysis_required_after_oos_pass": True,
        "lookahead_minimum_trade_amount": 8,
        "lookahead_targeted_trade_amount": 20,
        "recursive_analysis_required_after_oos_pass": True,
        "recursive_startup_candles": [120, 240, 480, 960],
        "recursive_max_indicator_variance_pct": 1.0,
        "walk_forward_required_after_bias_checks": True,
        "walk_forward_semantics": "frozen_parameter_rolling_oos_diagnostic",
        "walk_forward_folds": folds,
        "walk_forward_min_passing_folds": minimum_folds,
        "walk_forward_aggregate_net_positive": True,
        "walk_forward_cannot_open_forward_gate": True,
        "walk_forward_is_subdivision_of_oos_not_independent_evidence": True,
    }


def render_trend_pullback_atr_v1() -> str:
    return '''"""Research-only BNB trend-pullback hypothesis; never live authorized."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBTrendPullbackATRV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.045, "720": 0.022, "2160": 0.008, "4320": 0.0}
    stoploss = -0.055
    trailing_stop = True
    trailing_stop_positive = 0.015
    trailing_stop_positive_offset = 0.025
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean().shift(1)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        prior_pullback = (
            (dataframe["low"].shift(1) <= dataframe["ema_20"].shift(1))
            & (dataframe["close"].shift(1) >= dataframe["ema_50"].shift(1))
        )
        reclaim = (dataframe["close"] > dataframe["ema_20"]) & (dataframe["close"].shift(1) <= dataframe["ema_20"].shift(1))
        dataframe.loc[
            prior_pullback & reclaim
            & (dataframe["ema_20"] > dataframe["ema_50"])
            & (dataframe["ema_50"] > dataframe["ema_200"])
            & (dataframe["adx"] > 18)
            & dataframe["atr_pct"].between(0.004, 0.04)
            & (dataframe["close_4h"] > dataframe["ema_50_4h"])
            & (dataframe["ema_50_4h"] > dataframe["ema_200_4h"])
            & (dataframe["adx_4h"] > 16)
            & (dataframe["volume"] > dataframe["volume_mean"])
            & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "ema_pullback_reclaim_atr_4h")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["close"] < dataframe["ema_50"])
            & (dataframe["ema_20"] < dataframe["ema_50"])
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "pullback_trend_failure")
        return dataframe
'''


def render_range_fade_adx_v1() -> str:
    return '''"""Research-only BNB low-ADX range-fade hypothesis; never live authorized."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBRangeFadeADXV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.028, "360": 0.014, "900": 0.0}
    stoploss = -0.035
    trailing_stop = False
    use_exit_signal = True

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        bands = ta.BBANDS(dataframe, timeperiod=20, nbdevup=2.0, nbdevdn=2.0)
        dataframe["bb_lower"] = bands["lowerband"]
        dataframe["bb_middle"] = bands["middleband"]
        dataframe["bb_upper"] = bands["upperband"]
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean().shift(1)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        boundary_reentry = (dataframe["close"] > dataframe["bb_lower"]) & (dataframe["close"].shift(1) <= dataframe["bb_lower"].shift(1))
        crash_veto = (dataframe["ema_20_4h"] > dataframe["ema_50_4h"] * 0.96) | (dataframe["adx_4h"] < 24)
        dataframe.loc[
            boundary_reentry & (dataframe["adx"] < 22) & (dataframe["rsi"] < 40)
            & crash_veto & (dataframe["volume"] > dataframe["volume_mean"])
            & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "low_adx_range_reentry")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            ((dataframe["close"] >= dataframe["bb_middle"]) | (dataframe["rsi"] > 62))
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "range_mean_target")
        return dataframe
'''


def render_dual_direction_efficiency_momentum_v1() -> str:
    return '''"""Research-only BNB dual-direction efficiency/momentum hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBDualDirectionEfficiencyMomentumV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.05, "720": 0.025, "2160": 0.008, "4320": 0.0}
    stoploss = -0.05
    trailing_stop = True
    trailing_stop_positive = 0.018
    trailing_stop_positive_offset = 0.03
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    @staticmethod
    def _features(dataframe: DataFrame) -> DataFrame:
        dataframe["roc_10"] = ta.ROC(dataframe, timeperiod=10)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        displacement = dataframe["close"].diff(10).abs()
        path = dataframe["close"].diff().abs().rolling(10).sum()
        dataframe["efficiency_10"] = displacement / path.replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean().shift(1)
        return dataframe

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        long_event = (dataframe["roc_10"] > 0.8) & (dataframe["roc_10"].shift(1) <= 0.8)
        short_event = (dataframe["roc_10"] < -0.8) & (dataframe["roc_10"].shift(1) >= -0.8)
        common = (
            (dataframe["efficiency_10"] > 0.32)
            & dataframe["atr_pct"].between(0.004, 0.045)
            & (dataframe["volume"] > dataframe["volume_mean"])
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[
            common & long_event & (dataframe["roc_10_4h"] > 0)
            & (dataframe["efficiency_10_4h"] > 0.22),
            ["enter_long", "enter_tag"],
        ] = (1, "efficiency_roc_long")
        dataframe.loc[
            common & short_event & (dataframe["roc_10_4h"] < 0)
            & (dataframe["efficiency_10_4h"] > 0.22),
            ["enter_short", "enter_tag"],
        ] = (1, "efficiency_roc_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["roc_10"] < 0) & (dataframe["roc_10"].shift(1) >= 0)
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "momentum_zero_cross_long")
        dataframe.loc[
            (dataframe["roc_10"] > 0) & (dataframe["roc_10"].shift(1) <= 0)
            & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "momentum_zero_cross_short")
        return dataframe
'''


def render_aroon_volatility_transition_v1() -> str:
    return '''"""Research-only BNB Aroon/volatility-transition hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBAroonVolatilityTransitionV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.045, "720": 0.02, "2160": 0.006, "4320": 0.0}
    stoploss = -0.05
    trailing_stop = True
    trailing_stop_positive = 0.016
    trailing_stop_positive_offset = 0.028
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    @staticmethod
    def _features(dataframe: DataFrame) -> DataFrame:
        aroon = ta.AROON(dataframe, timeperiod=25)
        dataframe["aroon_down"] = aroon["aroondown"]
        dataframe["aroon_up"] = aroon["aroonup"]
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["atr_baseline"] = dataframe["atr_pct"].rolling(30).median().shift(1)
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean().shift(1)
        return dataframe

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        expanding = dataframe["atr_pct"] > dataframe["atr_baseline"] * 1.08
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        long_event = (dataframe["aroon_up"] > 70) & (dataframe["aroon_up"].shift(1) <= 70)
        short_event = (dataframe["aroon_down"] > 70) & (dataframe["aroon_down"].shift(1) <= 70)
        dataframe.loc[
            long_event & (dataframe["aroon_down"] < 35) & expanding & liquid
            & (dataframe["aroon_up_4h"] > dataframe["aroon_down_4h"]),
            ["enter_long", "enter_tag"],
        ] = (1, "aroon_transition_long")
        dataframe.loc[
            short_event & (dataframe["aroon_up"] < 35) & expanding & liquid
            & (dataframe["aroon_down_4h"] > dataframe["aroon_up_4h"]),
            ["enter_short", "enter_tag"],
        ] = (1, "aroon_transition_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["aroon_down"] > dataframe["aroon_up"])
            & (dataframe["aroon_down"].shift(1) <= dataframe["aroon_up"].shift(1))
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "aroon_control_flip_long")
        dataframe.loc[
            (dataframe["aroon_up"] > dataframe["aroon_down"])
            & (dataframe["aroon_up"].shift(1) <= dataframe["aroon_down"].shift(1))
            & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "aroon_control_flip_short")
        return dataframe
'''


def render_volume_flow_reversal_v1() -> str:
    return '''"""Research-only BNB volume-flow reversal hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBVolumeFlowReversalV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.038, "480": 0.018, "1440": 0.006, "2880": 0.0}
    stoploss = -0.04
    trailing_stop = False
    use_exit_signal = True

    @staticmethod
    def _features(dataframe: DataFrame) -> DataFrame:
        dataframe["mfi"] = ta.MFI(dataframe, timeperiod=14)
        dataframe["obv"] = ta.OBV(dataframe)
        dataframe["obv_slope_5"] = dataframe["obv"].diff(5)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean().shift(1)
        return dataframe

    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return self._features(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        long_event = (dataframe["mfi"] > 25) & (dataframe["mfi"].shift(1) <= 25)
        short_event = (dataframe["mfi"] < 75) & (dataframe["mfi"].shift(1) >= 75)
        dataframe.loc[
            long_event & (dataframe["obv_slope_5"] > 0) & liquid
            & dataframe["atr_pct"].between(0.003, 0.05)
            & (dataframe["mfi_4h"] > 35) & (dataframe["obv_slope_5_4h"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "volume_flow_recovery_long")
        dataframe.loc[
            short_event & (dataframe["obv_slope_5"] < 0) & liquid
            & dataframe["atr_pct"].between(0.003, 0.05)
            & (dataframe["mfi_4h"] < 65) & (dataframe["obv_slope_5_4h"] < 0),
            ["enter_short", "enter_tag"],
        ] = (1, "volume_flow_recovery_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["mfi"] > 62) & (dataframe["mfi"].shift(1) <= 62)
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "money_flow_target_long")
        dataframe.loc[
            (dataframe["mfi"] < 38) & (dataframe["mfi"].shift(1) >= 38)
            & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "money_flow_target_short")
        return dataframe
'''


def render_cross_asset_residual_momentum_v1() -> str:
    return '''"""Research-only BNB residual-momentum hypothesis; never live authorized."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBCrossAssetResidualMomentumV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.04, "720": 0.02, "2160": 0.006, "4320": 0.0}
    stoploss = -0.045
    trailing_stop = True
    trailing_stop_positive = 0.015
    trailing_stop_positive_offset = 0.026
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    @informative("1h", "BTC/USDT:USDT", fmt="btc_{column}")
    def populate_indicators_btc_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    @informative("1h", "ETH/USDT:USDT", fmt="eth_{column}")
    def populate_indicators_eth_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["bnb_ret_12"] = dataframe["close"].pct_change(12)
        dataframe["market_ret_12"] = (
            dataframe["btc_close"].pct_change(12)
            + dataframe["eth_close"].pct_change(12)
        ) / 2.0
        dataframe["residual_ret_12"] = dataframe["bnb_ret_12"] - dataframe["market_ret_12"]
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(24).mean().shift(1)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        bounded_volatility = dataframe["atr_pct"].between(0.003, 0.05)
        long_event = (
            (dataframe["residual_ret_12"] > 0.012)
            & (dataframe["residual_ret_12"].shift(1) <= 0.012)
        )
        short_event = (
            (dataframe["residual_ret_12"] < -0.012)
            & (dataframe["residual_ret_12"].shift(1) >= -0.012)
        )
        dataframe.loc[
            liquid & bounded_volatility & long_event & (dataframe["market_ret_12"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "bnb_positive_residual_long")
        dataframe.loc[
            liquid & bounded_volatility & short_event & (dataframe["market_ret_12"] < 0),
            ["enter_short", "enter_tag"],
        ] = (1, "bnb_negative_residual_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["residual_ret_12"] < 0)
            & (dataframe["residual_ret_12"].shift(1) >= 0)
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "residual_mean_cross_long")
        dataframe.loc[
            (dataframe["residual_ret_12"] > 0)
            & (dataframe["residual_ret_12"].shift(1) <= 0)
            & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "residual_mean_cross_short")
        return dataframe
'''


def render_conditional_beta_break_continuation_v1() -> str:
    return '''"""Research-only conditional beta-state continuation hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BNBConditionalBetaBreakContinuationV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 360
    process_only_new_candles = True
    minimal_roi = {"0": 0.05, "720": 0.025, "2160": 0.008, "4320": 0.0}
    stoploss = -0.05
    trailing_stop = True
    trailing_stop_positive = 0.018
    trailing_stop_positive_offset = 0.03
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    @informative("1h", "BTC/USDT:USDT", fmt="btc_{column}")
    def populate_indicators_btc_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    @informative("1h", "ETH/USDT:USDT", fmt="eth_{column}")
    def populate_indicators_eth_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["asset_ret_1"] = dataframe["close"].pct_change()
        dataframe["asset_ret_6"] = dataframe["close"].pct_change(6)
        dataframe["btc_ret_6"] = dataframe["btc_close"].pct_change(6)
        dataframe["eth_ret_6"] = dataframe["eth_close"].pct_change(6)
        dataframe["market_ret_1"] = (
            dataframe["btc_close"].pct_change()
            + dataframe["eth_close"].pct_change()
        ) / 2.0
        dataframe["market_ret_6"] = (
            dataframe["btc_ret_6"] + dataframe["eth_ret_6"]
        ) / 2.0
        market_var_fast = dataframe["market_ret_1"].rolling(24).var()
        market_var_slow = dataframe["market_ret_1"].rolling(120).var()
        dataframe["beta_fast"] = (
            dataframe["asset_ret_1"].rolling(24).cov(dataframe["market_ret_1"])
            / market_var_fast.replace(0, float("nan"))
        )
        dataframe["beta_slow"] = (
            dataframe["asset_ret_1"].rolling(120).cov(dataframe["market_ret_1"])
            / market_var_slow.replace(0, float("nan"))
        ).shift(1)
        dataframe["beta_shift"] = dataframe["beta_fast"] - dataframe["beta_slow"]
        beta_shift_mean = dataframe["beta_shift"].rolling(120).mean().shift(1)
        beta_shift_std = dataframe["beta_shift"].rolling(120).std().shift(1)
        dataframe["beta_shift_z"] = (
            dataframe["beta_shift"] - beta_shift_mean
        ) / beta_shift_std.replace(0, float("nan"))
        dataframe["residual_ret_6"] = (
            dataframe["asset_ret_6"]
            - dataframe["beta_slow"] * dataframe["market_ret_6"]
        )
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(24).mean().shift(1)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        bounded = dataframe["atr_pct"].between(0.003, 0.05)
        aligned_long = (dataframe["btc_ret_6"] > 0.004) & (dataframe["eth_ret_6"] > 0.004)
        aligned_short = (dataframe["btc_ret_6"] < -0.004) & (dataframe["eth_ret_6"] < -0.004)
        positive_beta_event = (
            (dataframe["beta_shift_z"] > 1.6)
            & (dataframe["beta_shift_z"].shift(1) <= 1.6)
        )
        negative_beta_event = (
            (dataframe["beta_shift_z"] < -1.6)
            & (dataframe["beta_shift_z"].shift(1) >= -1.6)
        )
        dataframe.loc[
            liquid & bounded & aligned_long & positive_beta_event
            & (dataframe["residual_ret_6"] > 0.003),
            ["enter_long", "enter_tag"],
        ] = (1, "conditional_beta_break_long")
        dataframe.loc[
            liquid & bounded & aligned_short & negative_beta_event
            & (dataframe["residual_ret_6"] < -0.003),
            ["enter_short", "enter_tag"],
        ] = (1, "conditional_beta_break_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        beta_normalized = dataframe["beta_shift_z"].abs() < 0.35
        dataframe.loc[
            (beta_normalized | (dataframe["residual_ret_6"] < 0))
            & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "beta_normalization_long")
        dataframe.loc[
            (beta_normalized | (dataframe["residual_ret_6"] > 0))
            & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "beta_normalization_short")
        return dataframe
'''


def render_realized_volatility_persistence_v1() -> str:
    return '''"""Research-only BNB realized-volatility persistence hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy


class BNBRealizedVolatilityPersistenceV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.04, "720": 0.018, "2160": 0.005, "4320": 0.0}
    stoploss = -0.045
    trailing_stop = True
    trailing_stop_positive = 0.015
    trailing_stop_positive_offset = 0.026
    trailing_only_offset_is_reached = True
    use_exit_signal = True

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ret_1"] = dataframe["close"].pct_change()
        dataframe["ret_6"] = dataframe["close"].pct_change(6)
        dataframe["rv_fast"] = dataframe["ret_1"].rolling(12).std()
        dataframe["rv_slow"] = dataframe["ret_1"].rolling(72).std().shift(1)
        dataframe["rv_ratio"] = dataframe["rv_fast"] / dataframe["rv_slow"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(24).mean().shift(1)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        expansion_event = (dataframe["rv_ratio"] > 1.35) & (dataframe["rv_ratio"].shift(1) <= 1.35)
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        bounded = dataframe["atr_pct"].between(0.003, 0.05)
        dataframe.loc[
            expansion_event & liquid & bounded & (dataframe["ret_6"] > 0.012),
            ["enter_long", "enter_tag"],
        ] = (1, "rv_expansion_persistence_long")
        dataframe.loc[
            expansion_event & liquid & bounded & (dataframe["ret_6"] < -0.012),
            ["enter_short", "enter_tag"],
        ] = (1, "rv_expansion_persistence_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            ((dataframe["ret_6"] < 0) | (dataframe["rv_ratio"] < 0.9)) & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "rv_persistence_failed_long")
        dataframe.loc[
            ((dataframe["ret_6"] > 0) | (dataframe["rv_ratio"] < 0.9)) & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "rv_persistence_failed_short")
        return dataframe
'''


def render_candle_pressure_reversal_v1() -> str:
    return '''"""Research-only BNB failed-auction reversal hypothesis."""
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy


class BNBCandlePressureReversalV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.03, "480": 0.014, "1440": 0.004, "2880": 0.0}
    stoploss = -0.035
    trailing_stop = False
    use_exit_signal = True

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        body = (dataframe["close"] - dataframe["open"]).abs()
        candle_range = (dataframe["high"] - dataframe["low"]).replace(0, float("nan"))
        dataframe["upper_wick_ratio"] = (dataframe["high"] - dataframe[["open", "close"]].max(axis=1)) / candle_range
        dataframe["lower_wick_ratio"] = (dataframe[["open", "close"]].min(axis=1) - dataframe["low"]) / candle_range
        dataframe["body_ratio"] = body / candle_range
        dataframe["volume_baseline"] = dataframe["volume"].rolling(48).median().shift(1)
        dataframe["ema_48"] = ta.EMA(dataframe, timeperiod=48)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        volume_shock = dataframe["volume"] > dataframe["volume_baseline"] * 1.8
        bounded = dataframe["atr_pct"].between(0.004, 0.06)
        long_event = (
            (dataframe["lower_wick_ratio"] > 0.55)
            & (dataframe["body_ratio"] < 0.35)
            & (dataframe["close"] > dataframe["low"].shift(1))
        )
        short_event = (
            (dataframe["upper_wick_ratio"] > 0.55)
            & (dataframe["body_ratio"] < 0.35)
            & (dataframe["close"] < dataframe["high"].shift(1))
        )
        dataframe.loc[
            volume_shock & bounded & long_event & (dataframe["close"] < dataframe["ema_48"]),
            ["enter_long", "enter_tag"],
        ] = (1, "failed_auction_reversal_long")
        dataframe.loc[
            volume_shock & bounded & short_event & (dataframe["close"] > dataframe["ema_48"]),
            ["enter_short", "enter_tag"],
        ] = (1, "failed_auction_reversal_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["close"] >= dataframe["ema_48"]) & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "failed_auction_mean_target_long")
        dataframe.loc[
            (dataframe["close"] <= dataframe["ema_48"]) & (dataframe["volume"] > 0),
            ["exit_short", "exit_tag"],
        ] = (1, "failed_auction_mean_target_short")
        return dataframe
'''


def render_mechanism_composition_v3(recipe: dict[str, Any]) -> str:
    """Render one reviewed primitive composition through a fixed code path."""
    generated_by = str(recipe.get("generated_by") or "")
    if generated_by not in {
        "strategy_family_proposer_v3",
        "research_opportunity_compiler_v1",
    }:
        raise ValueError("untrusted_compositional_mechanism_generator")
    class_name = str(recipe.get("strategy_class") or "")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", class_name):
        raise ValueError("invalid_strategy_class")
    spec = recipe.get("mechanism_spec")
    if not isinstance(spec, dict) or not spec:
        raise ValueError("mechanism_spec_missing")
    if stable_hash(spec) != str(recipe.get("mechanism_spec_sha256") or ""):
        raise ValueError("mechanism_spec_sha256_mismatch")
    composition_id = str(spec.get("mechanism_id") or "")
    rule = None
    if generated_by == "strategy_family_proposer_v3":
        rule = next(
            (
                row for row in hypothesis_governor.MECHANISM_COMPOSITIONS_V3
                if row.get("composition_id") == composition_id
            ),
            None,
        )
    else:
        opportunity_state = read_json(
            LEDGERS / "research_opportunity_compiler_state.json", {}
        )
        rule = next(
            (
                row for row in opportunity_state.get("cards") or []
                if row.get("mechanism_id") == composition_id
                and row.get("candidate_id") == recipe.get("candidate_id")
                and row.get("eligible") is True
            ),
            None,
        )
    if not rule:
        raise ValueError(f"unreviewed_mechanism_composition:{composition_id}")
    if recipe.get("template_id") != composition_id:
        raise ValueError("mechanism_id_template_mismatch")
    if rule.get("strategy_class") != class_name:
        raise ValueError("mechanism_template_strategy_class_mismatch")
    dimensions = spec.get("dimensions")
    expected_dimensions = (
        {
            key: str(rule[key])
            for key in ("alpha", "response", "regime", "exit")
        }
        if generated_by == "strategy_family_proposer_v3"
        else {
            key: str(((rule.get("mechanism_spec") or {}).get("dimensions") or {}).get(key) or "")
            for key in ("alpha", "response", "regime", "exit")
        }
    )
    if dimensions != expected_dimensions:
        raise ValueError("mechanism_dimensions_mismatch")
    expected_thresholds = (
        rule.get("thresholds") or {}
        if generated_by == "strategy_family_proposer_v3"
        else (rule.get("mechanism_spec") or {}).get("thresholds") or {}
    )
    if spec.get("thresholds") != expected_thresholds:
        raise ValueError("mechanism_thresholds_mismatch")
    typed_dag = spec.get("typed_mechanism_dag") or {}
    if typed_dag:
        normalized_dag = normalize_typed_mechanism_dag(typed_dag)
        dag_sha = stable_hash(normalized_dag)
        if dag_sha != str(spec.get("typed_mechanism_dag_sha256") or ""):
            raise ValueError("typed_mechanism_dag_sha256_mismatch")
        family_sha = hypothesis_governor.mechanism_family_lineage_sha256(
            expected_dimensions, normalized_dag
        )
        semantic_sha = stable_hash({
            "mechanism_family_lineage_sha256": family_sha,
            "execution_asset": str(recipe.get("execution_asset") or HOT_ASSET),
        })
    else:
        semantic_sha = hypothesis_governor.semantic_lineage_sha256(
            expected_dimensions, list(spec.get("data_pairs") or [])
        )
        family_sha = hypothesis_governor.mechanism_family_lineage_sha256(
            expected_dimensions
        )
    if semantic_sha != str(spec.get("semantic_lineage_sha256") or ""):
        raise ValueError("semantic_lineage_sha256_mismatch")
    if semantic_sha != str(recipe.get("semantic_lineage_sha256") or ""):
        raise ValueError("recipe_semantic_lineage_sha256_mismatch")
    if family_sha != str(recipe.get("mechanism_family_lineage_sha256") or ""):
        raise ValueError("mechanism_family_lineage_sha256_mismatch")
    if sorted(recipe.get("feature_tags") or []) != sorted(spec.get("feature_tags") or []):
        raise ValueError("mechanism_feature_tags_mismatch")
    grammar_version = str(spec.get("grammar_version") or "")
    if grammar_version in TYPED_DAG_GRAMMAR_VERSIONS:
        expected_execution_sha = typed_execution_experiment_sha256(
            asset_instance_sha256=recipe.get("asset_instance_sha256")
            or recipe.get("semantic_lineage_sha256"),
            compiler_experiment_sha256=spec.get("mechanism_experiment_sha256"),
            mechanism_spec_sha256=recipe.get("mechanism_spec_sha256"),
            development_window=recipe.get("development_window"),
            cost_model=recipe.get("cost_model") or {},
        )
        if expected_execution_sha != str(
            recipe.get("mechanism_experiment_sha256") or ""
        ):
            raise ValueError("typed_execution_experiment_sha256_mismatch")
    if grammar_version in {
        "typed_opportunity_compiler_v2",
        "typed_opportunity_compiler_v3",
    }:
        if not spec.get("parent_candidate_ids"):
            raise ValueError("derived_mechanism_parent_candidates_missing")
        if spec.get("experiment_type") != "MECHANISM":
            raise ValueError("derived_mechanism_experiment_type_invalid")
        if spec.get("selection_protocol") != "pre_registered_one_shot_no_parameter_search":
            raise ValueError("derived_mechanism_selection_protocol_invalid")
        if not spec.get("failure_conditioned_operator"):
            raise ValueError("failure_conditioned_operator_missing")
    score = float(recipe.get("orthogonality_score") or 0.0)
    if score < hypothesis_governor.MIN_ORTHOGONALITY:
        raise ValueError("orthogonality_gate_failed")

    execution_contract = spec.get("execution_contract") or {}
    if execution_contract:
        if grammar_version not in {
            "deterministic_hypothesis_dsl_v1",
            "deterministic_hypothesis_dsl_v2",
        }:
            raise ValueError("execution_contract_grammar_mismatch")
        normalized_contract = validate_execution_contract(execution_contract)
        execution_sha = stable_hash(normalized_contract)
        if execution_sha != str(spec.get("execution_contract_sha256") or ""):
            raise ValueError("execution_contract_sha256_mismatch")
        if execution_sha != str(recipe.get("execution_contract_sha256") or ""):
            raise ValueError("recipe_execution_contract_sha256_mismatch")
        if str(spec.get("admission_id") or "") != str(
            recipe.get("admission_id") or ""
        ):
            raise ValueError("admission_identity_mismatch")
        if stable_hash(spec.get("admission_contract") or {}) != str(
            spec.get("admission_contract_sha256") or ""
        ):
            raise ValueError("admission_contract_sha256_mismatch")
        for key in (
            "admission_contract_sha256",
            "builder_translation_contract_sha256",
        ):
            value = str(spec.get(key) or "")
            if not re.fullmatch(r"[0-9a-f]{64}", value):
                raise ValueError(f"{key}_invalid")
            if value != str(recipe.get(key) or ""):
                raise ValueError(f"recipe_{key}_mismatch")
        if stable_hash(spec.get("builder_translation_contract") or {}) != str(
            spec.get("builder_translation_contract_sha256") or ""
        ):
            raise ValueError("builder_translation_contract_sha256_mismatch")
        if sorted(recipe.get("informative_pairs") or [], key=stable_hash) != sorted(
            (normalized_contract.get("runtime_inputs") or {}).get(
                "informative_pairs"
            ) or [],
            key=stable_hash,
        ):
            raise ValueError("execution_contract_informative_pairs_mismatch")
        declared_sidecar_fields = {
            str(field)
            for row in recipe.get("feature_sidecars") or []
            if isinstance(row, dict)
            for field in row.get("fields") or []
        }
        if set(
            (normalized_contract.get("runtime_inputs") or {}).get(
                "sidecar_fields"
            ) or []
        ) - declared_sidecar_fields:
            raise ValueError("execution_contract_sidecar_field_undeclared")
        return render_strategy_source(class_name, normalized_contract)

    cross_asset = expected_dimensions["alpha"].startswith("cross_asset_")
    funding_alpha = expected_dimensions["alpha"] == "funding_pressure"
    basis_alpha = expected_dimensions["alpha"] == "basis_dislocation"
    informative_methods = '''
    @informative("1h", "BTC/USDT:USDT", fmt="btc_{column}")
    def populate_indicators_btc_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    @informative("1h", "ETH/USDT:USDT", fmt="eth_{column}")
    def populate_indicators_eth_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
''' if cross_asset else '''
    @informative("1h", candle_type="funding_rate", fmt="funding_{column}")
    def populate_indicators_funding_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
''' if funding_alpha else '''
    @informative("1h", candle_type="mark", fmt="mark_{column}")
    def populate_indicators_mark_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
''' if basis_alpha else ""
    source = '''"""Deterministic research-only mechanism composition; never live authorized."""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class __CLASS_NAME__(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.05, "1440": 0.02, "4320": 0.0}
    stoploss = -0.045
    trailing_stop = False
    use_exit_signal = True
    ALPHA_PROFILE = __ALPHA_PROFILE__
    RESPONSE_PROFILE = __RESPONSE_PROFILE__
    REGIME_PROFILE = __REGIME_PROFILE__
    EXIT_PROFILE = __EXIT_PROFILE__
    THRESHOLDS = __THRESHOLDS__
__INFORMATIVE_METHODS__
    def _feature_sidecar_series(self, dataframe: DataFrame, field: str):
        sidecar_path = os.environ.get("QF_RESEARCH_FEATURE_SIDECAR", "")
        if not sidecar_path:
            raise ValueError("QF_RESEARCH_FEATURE_SIDECAR_missing")
        payload = json.loads(Path(sidecar_path).read_text(encoding="utf-8"))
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
        parsed_dates = pd.to_datetime(dataframe["date"], utc=True)
        # Timestamp.value is always epoch nanoseconds, independent of the
        # DatetimeArray storage resolution selected by the installed pandas.
        timestamp_ms = parsed_dates.map(
            lambda value: int(pd.Timestamp(value).value // 1_000_000)
        )
        values = timestamp_ms.map(mapping)
        series = pd.Series(values, index=dataframe.index, dtype="float64")
        if int(series.notna().sum()) == 0:
            dataframe_range = (
                f"{int(timestamp_ms.min())}:{int(timestamp_ms.max())}"
                if len(timestamp_ms)
                else "empty"
            )
            sidecar_range = f"{min(mapping)}:{max(mapping)}"
            raise ValueError(
                f"feature_sidecar_field_unmatched:{field}:"
                f"dataframe_ms={dataframe_range}:sidecar_ms={sidecar_range}"
            )
        return series

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ret_1"] = dataframe["close"].pct_change()
        dataframe["ret_6"] = dataframe["close"].pct_change(6)
        dataframe["ret_12"] = dataframe["close"].pct_change(12)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"].replace(0, float("nan"))
        dataframe["volume_mean"] = dataframe["volume"].rolling(24).mean().shift(1)
        dataframe["rv_fast"] = dataframe["ret_1"].rolling(12).std()
        dataframe["rv_slow"] = dataframe["ret_1"].rolling(72).std().shift(1)
        dataframe["rv_ratio"] = dataframe["rv_fast"] / dataframe["rv_slow"].replace(0, float("nan"))
        if self.ALPHA_PROFILE in {"cross_asset_residual", "cross_asset_lead_lag"}:
            dataframe["btc_ret_6"] = dataframe["btc_close"].pct_change(6)
            dataframe["eth_ret_6"] = dataframe["eth_close"].pct_change(6)
            dataframe["market_ret_6"] = (dataframe["btc_ret_6"] + dataframe["eth_ret_6"]) / 2.0
            dataframe["market_ret_12"] = (
                dataframe["btc_close"].pct_change(12)
                + dataframe["eth_close"].pct_change(12)
            ) / 2.0
            dataframe["market_aligned"] = dataframe["btc_ret_6"] * dataframe["eth_ret_6"] > 0
        if self.ALPHA_PROFILE == "cross_asset_residual":
            residual = dataframe["ret_12"] - dataframe["market_ret_12"]
            baseline = residual.rolling(72).mean().shift(1)
            scale = residual.rolling(72).std().shift(1)
            dataframe["alpha_value"] = (residual - baseline) / scale.replace(0, float("nan"))
        elif self.ALPHA_PROFILE == "cross_asset_lead_lag":
            gap = dataframe["market_ret_6"] - dataframe["ret_6"]
            gap_scale = gap.rolling(72).std().shift(1)
            dataframe["alpha_value"] = gap / gap_scale.replace(0, float("nan"))
        elif self.ALPHA_PROFILE == "funding_pressure":
            # Only a completed prior funding bucket may inform this candle.
            funding = dataframe["funding_open"].astype(float).shift(1)
            funding_mean = funding.rolling(90, min_periods=24).mean().shift(1)
            funding_scale = funding.rolling(90, min_periods=24).std().shift(1)
            dataframe["funding_value"] = funding
            dataframe["alpha_value"] = (
                (funding - funding_mean)
                / funding_scale.replace(0, float("nan"))
            )
        elif self.ALPHA_PROFILE == "basis_dislocation":
            # Completed prior futures/mark candles only; no current-candle lookahead.
            futures_close = dataframe["close"].astype(float).shift(1)
            mark_close = dataframe["mark_close"].astype(float).shift(1)
            basis = futures_close / mark_close.replace(0, float("nan")) - 1.0
            basis_mean = basis.rolling(90, min_periods=36).mean().shift(1)
            basis_scale = basis.rolling(90, min_periods=36).std().shift(1)
            dataframe["basis_value"] = basis
            dataframe["alpha_value"] = (
                (basis - basis_mean) / basis_scale.replace(0, float("nan"))
            )
        elif self.ALPHA_PROFILE == "taker_flow_imbalance":
            # The worker aggregates a complete 5m hour; this additional shift
            # makes the completed prior hour the earliest usable signal input.
            ratio = self._feature_sidecar_series(
                dataframe, "sum_taker_long_short_vol_ratio"
            ).clip(lower=0.01)
            flow = np.log(ratio).shift(1)
            flow_mean = flow.rolling(120, min_periods=48).mean().shift(1)
            flow_scale = flow.rolling(120, min_periods=48).std().shift(1)
            dataframe["flow_value"] = flow
            dataframe["alpha_value"] = (
                (flow - flow_mean) / flow_scale.replace(0, float("nan"))
            )
        elif self.ALPHA_PROFILE == "taker_flow_variance_compression":
            # A completed prior sidecar bucket is the first usable input.  The
            # variance and its baseline are both shifted, so neither the
            # current candle nor a future outcome can affect this signal.
            ratio = self._feature_sidecar_series(
                dataframe, "sum_taker_long_short_vol_ratio"
            ).clip(lower=0.01)
            flow = np.log(ratio).shift(1)
            flow_variance = (
                flow.rolling(24, min_periods=24).var(ddof=0).shift(1)
            )
            variance_mean = flow_variance.rolling(120, min_periods=48).mean().shift(1)
            variance_scale = flow_variance.rolling(120, min_periods=48).std(
                ddof=0
            ).shift(1)
            flow_mean = flow.rolling(120, min_periods=48).mean().shift(1)
            flow_scale = flow.rolling(120, min_periods=48).std(
                ddof=0
            ).shift(1)
            dataframe["flow_value"] = flow
            dataframe["flow_z"] = (
                (flow - flow_mean) / flow_scale.replace(0, float("nan"))
            )
            dataframe["flow_variance"] = flow_variance
            dataframe["alpha_value"] = (
                (flow_variance - variance_mean)
                / variance_scale.replace(0, float("nan"))
            )
        elif self.ALPHA_PROFILE == "open_interest_impulse":
            open_interest = self._feature_sidecar_series(
                dataframe, "sum_open_interest_value"
            )
            oi_change = open_interest.pct_change(12).shift(1)
            oi_mean = oi_change.rolling(120, min_periods=48).mean().shift(1)
            oi_scale = oi_change.rolling(120, min_periods=48).std().shift(1)
            dataframe["oi_change"] = oi_change
            dataframe["alpha_value"] = (
                (oi_change - oi_mean) / oi_scale.replace(0, float("nan"))
            )
        elif self.ALPHA_PROFILE in {
            "positioning_flow_confirmation",
            "flow_oi_deleveraging",
            "taker_flow_oi_divergence",
        }:
            ratio = self._feature_sidecar_series(
                dataframe, "sum_taker_long_short_vol_ratio"
            ).clip(lower=0.01)
            flow = np.log(ratio).shift(1)
            flow_mean = flow.rolling(120, min_periods=48).mean().shift(1)
            flow_scale = flow.rolling(120, min_periods=48).std().shift(1)
            open_interest = self._feature_sidecar_series(
                dataframe, "sum_open_interest_value"
            )
            oi_change = open_interest.pct_change(12).shift(1)
            oi_mean = oi_change.rolling(120, min_periods=48).mean().shift(1)
            oi_scale = oi_change.rolling(120, min_periods=48).std().shift(1)
            dataframe["flow_value"] = flow
            dataframe["flow_z"] = (
                (flow - flow_mean) / flow_scale.replace(0, float("nan"))
            )
            dataframe["oi_change"] = oi_change
            dataframe["oi_z"] = (
                (oi_change - oi_mean) / oi_scale.replace(0, float("nan"))
            )
            dataframe["alpha_value"] = dataframe["flow_z"]
        else:
            downside = dataframe["ret_1"].clip(upper=0).pow(2).rolling(24).mean()
            upside = dataframe["ret_1"].clip(lower=0).pow(2).rolling(24).mean()
            dataframe["downside_ratio"] = downside / upside.replace(0, float("nan"))
            dataframe["upside_ratio"] = upside / downside.replace(0, float("nan"))
            dataframe["alpha_value"] = (upside - downside) / (upside + downside).replace(0, float("nan"))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        liquid = (dataframe["volume"] > dataframe["volume_mean"]) & (dataframe["volume"] > 0)
        bounded = dataframe["atr_pct"].between(0.003, 0.06)
        if self.ALPHA_PROFILE == "cross_asset_residual":
            threshold = float(self.THRESHOLDS["residual_z"])
            market_cap = float(self.THRESHOLDS["market_return_cap"])
            neutral = dataframe["market_ret_12"].abs() < market_cap
            long_event = (dataframe["alpha_value"] < -threshold) & (dataframe["alpha_value"].shift(1) >= -threshold)
            short_event = (dataframe["alpha_value"] > threshold) & (dataframe["alpha_value"].shift(1) <= threshold)
        elif self.ALPHA_PROFILE == "cross_asset_lead_lag":
            threshold = float(self.THRESHOLDS["lead_gap_z"])
            minimum_market_return = float(self.THRESHOLDS["minimum_market_return"])
            neutral = dataframe["market_aligned"] & (dataframe["market_ret_6"].abs() >= minimum_market_return)
            long_event = (dataframe["alpha_value"] > threshold) & (dataframe["alpha_value"].shift(1) <= threshold) & (dataframe["market_ret_6"] > 0)
            short_event = (dataframe["alpha_value"] < -threshold) & (dataframe["alpha_value"].shift(1) >= -threshold) & (dataframe["market_ret_6"] < 0)
        elif self.ALPHA_PROFILE == "funding_pressure":
            threshold = float(self.THRESHOLDS["funding_z"])
            minimum_abs_funding = float(self.THRESHOLDS["minimum_abs_funding"])
            neutral = dataframe["funding_value"].abs() >= minimum_abs_funding
            long_event = (dataframe["alpha_value"] < -threshold) & (dataframe["alpha_value"].shift(1) >= -threshold)
            short_event = (dataframe["alpha_value"] > threshold) & (dataframe["alpha_value"].shift(1) <= threshold)
        elif self.ALPHA_PROFILE == "basis_dislocation":
            threshold = float(self.THRESHOLDS["basis_z"])
            minimum_abs_basis_rate = float(self.THRESHOLDS["minimum_abs_basis_rate"])
            neutral = dataframe["basis_value"].abs() >= minimum_abs_basis_rate
            long_event = (dataframe["alpha_value"] < -threshold) & (dataframe["alpha_value"].shift(1) >= -threshold)
            short_event = (dataframe["alpha_value"] > threshold) & (dataframe["alpha_value"].shift(1) <= threshold)
        elif self.ALPHA_PROFILE == "taker_flow_imbalance":
            threshold = float(self.THRESHOLDS["flow_z"])
            minimum_abs_flow = float(self.THRESHOLDS["minimum_abs_log_ratio"])
            neutral = dataframe["flow_value"].abs() >= minimum_abs_flow
            long_event = (dataframe["alpha_value"] > threshold) & (dataframe["alpha_value"].shift(1) <= threshold)
            short_event = (dataframe["alpha_value"] < -threshold) & (dataframe["alpha_value"].shift(1) >= -threshold)
        elif self.ALPHA_PROFILE == "taker_flow_variance_compression":
            compression_z = float(self.THRESHOLDS["variance_compression_z"])
            flow_threshold = float(self.THRESHOLDS["flow_z"])
            minimum_abs_flow = float(self.THRESHOLDS["minimum_abs_log_ratio"])
            neutral = dataframe["flow_value"].abs() >= minimum_abs_flow
            compressed = (
                (dataframe["alpha_value"] <= compression_z)
                & (dataframe["alpha_value"].shift(1) > compression_z)
            )
            long_event = compressed & (dataframe["flow_z"] >= flow_threshold)
            short_event = compressed & (dataframe["flow_z"] <= -flow_threshold)
        elif self.ALPHA_PROFILE == "open_interest_impulse":
            threshold = float(self.THRESHOLDS["oi_z"])
            minimum_abs_change = float(self.THRESHOLDS["minimum_abs_oi_change"])
            neutral = dataframe["oi_change"].abs() >= minimum_abs_change
            long_event = (
                (dataframe["alpha_value"].abs() > threshold)
                & (dataframe["alpha_value"].abs().shift(1) <= threshold)
                & (dataframe["ret_6"].shift(1) > 0)
            )
            short_event = (
                (dataframe["alpha_value"].abs() > threshold)
                & (dataframe["alpha_value"].abs().shift(1) <= threshold)
                & (dataframe["ret_6"].shift(1) < 0)
            )
        elif self.ALPHA_PROFILE == "positioning_flow_confirmation":
            flow_threshold = float(self.THRESHOLDS["flow_z"])
            oi_threshold = float(self.THRESHOLDS["oi_z"])
            minimum_abs_flow = float(self.THRESHOLDS["minimum_abs_log_ratio"])
            minimum_abs_oi_change = float(self.THRESHOLDS["minimum_abs_oi_change"])
            neutral = (
                dataframe["flow_value"].abs() >= minimum_abs_flow
            ) & (
                dataframe["oi_change"].abs() >= minimum_abs_oi_change
            )
            aligned_long = (
                (dataframe["flow_z"] > flow_threshold)
                & (dataframe["oi_z"] > oi_threshold)
                & (dataframe["ret_6"].shift(1) > 0)
            )
            aligned_short = (
                (dataframe["flow_z"] < -flow_threshold)
                & (dataframe["oi_z"] > oi_threshold)
                & (dataframe["ret_6"].shift(1) < 0)
            )
            long_event = aligned_long & ~aligned_long.shift(1).fillna(False)
            short_event = aligned_short & ~aligned_short.shift(1).fillna(False)
        elif self.ALPHA_PROFILE == "flow_oi_deleveraging":
            flow_threshold = float(self.THRESHOLDS["flow_z"])
            oi_threshold = float(self.THRESHOLDS["oi_contraction_z"])
            minimum_abs_flow = float(self.THRESHOLDS["minimum_abs_log_ratio"])
            minimum_abs_oi_change = float(self.THRESHOLDS["minimum_abs_oi_change"])
            neutral = (
                dataframe["flow_value"].abs() >= minimum_abs_flow
            ) & (
                dataframe["oi_change"].abs() >= minimum_abs_oi_change
            )
            closing_flow = (
                dataframe["flow_z"].abs() >= flow_threshold
            ) & (
                dataframe["oi_z"] <= -oi_threshold
            )
            fresh_closing_flow = closing_flow & ~closing_flow.shift(1).fillna(False)
            # Aggressive sells with falling OI imply long liquidation; aggressive
            # buys with falling OI imply short covering.  The one-shot reversal
            # deliberately takes the opposite side of the closing-flow sign.
            long_event = fresh_closing_flow & (dataframe["flow_z"] < 0)
            short_event = fresh_closing_flow & (dataframe["flow_z"] > 0)
        elif self.ALPHA_PROFILE == "taker_flow_oi_divergence":
            flow_threshold = float(self.THRESHOLDS["flow_z"])
            oi_threshold = float(self.THRESHOLDS["oi_z"])
            minimum_abs_flow = float(self.THRESHOLDS["minimum_abs_log_ratio"])
            minimum_abs_oi_change = float(self.THRESHOLDS["minimum_abs_oi_change"])
            neutral = (
                dataframe["flow_value"].abs() >= minimum_abs_flow
            ) & (
                dataframe["oi_change"].abs() >= minimum_abs_oi_change
            )
            # A lagged price move against the flow is the pre-registered
            # failed-acceptance condition; all inputs are prior observations.
            disagreement = (
                (dataframe["flow_z"].abs() >= flow_threshold)
                & (dataframe["oi_z"] >= oi_threshold)
                & (dataframe["flow_z"] * dataframe["ret_6"].shift(1) <= 0)
            )
            fresh_disagreement = disagreement & ~disagreement.shift(1).fillna(False)
            long_event = fresh_disagreement & (dataframe["flow_z"] < 0)
            short_event = fresh_disagreement & (dataframe["flow_z"] > 0)
        else:
            threshold = float(self.THRESHOLDS["semivariance_ratio"])
            rv_threshold = float(self.THRESHOLDS["rv_ratio"])
            neutral = dataframe["rv_ratio"] > rv_threshold
            long_event = (dataframe["downside_ratio"] > threshold) & (dataframe["downside_ratio"].shift(1) <= threshold)
            short_event = (dataframe["upside_ratio"] > threshold) & (dataframe["upside_ratio"].shift(1) <= threshold)
        dataframe.loc[liquid & bounded & neutral & long_event, ["enter_long", "enter_tag"]] = (1, "composed_alpha_long")
        dataframe.loc[liquid & bounded & neutral & short_event, ["enter_short", "enter_tag"]] = (1, "composed_alpha_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        if self.EXIT_PROFILE == "alpha_zero_cross":
            exit_long = (dataframe["alpha_value"] >= 0) & (dataframe["alpha_value"].shift(1) < 0)
            exit_short = (dataframe["alpha_value"] <= 0) & (dataframe["alpha_value"].shift(1) > 0)
        elif self.EXIT_PROFILE == "relative_gap_decay":
            exit_long = (dataframe["alpha_value"] < 0.25) & (dataframe["alpha_value"].shift(1) >= 0.25)
            exit_short = (dataframe["alpha_value"] > -0.25) & (dataframe["alpha_value"].shift(1) <= -0.25)
        elif self.EXIT_PROFILE == "funding_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            exit_long = (dataframe["alpha_value"] >= -exit_z) & (dataframe["alpha_value"].shift(1) < -exit_z)
            exit_short = (dataframe["alpha_value"] <= exit_z) & (dataframe["alpha_value"].shift(1) > exit_z)
        elif self.EXIT_PROFILE == "basis_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            exit_long = (dataframe["alpha_value"] >= -exit_z) & (dataframe["alpha_value"].shift(1) < -exit_z)
            exit_short = (dataframe["alpha_value"] <= exit_z) & (dataframe["alpha_value"].shift(1) > exit_z)
        elif self.EXIT_PROFILE in {"flow_normalization", "oi_normalization"}:
            exit_z = float(self.THRESHOLDS["exit_z"])
            exit_long = (dataframe["alpha_value"] <= exit_z) & (dataframe["alpha_value"].shift(1) > exit_z)
            exit_short = (dataframe["alpha_value"] >= -exit_z) & (dataframe["alpha_value"].shift(1) < -exit_z)
        elif self.EXIT_PROFILE == "variance_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            normalized = dataframe["alpha_value"] >= exit_z
            exit_long = normalized
            exit_short = normalized
        elif self.EXIT_PROFILE == "positioning_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            exit_long = (dataframe["flow_z"] <= exit_z) | (dataframe["oi_z"] <= exit_z)
            exit_short = (dataframe["flow_z"] >= -exit_z) | (dataframe["oi_z"] <= exit_z)
        elif self.EXIT_PROFILE == "flow_oi_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            normalized = (
                dataframe["flow_z"].abs() <= exit_z
            ) | (
                dataframe["oi_z"] >= -exit_z
            )
            exit_long = normalized
            exit_short = normalized
        elif self.EXIT_PROFILE == "divergence_normalization":
            exit_z = float(self.THRESHOLDS["exit_z"])
            normalized = (
                (dataframe["flow_z"].abs() <= exit_z)
                | (dataframe["oi_z"] <= exit_z)
            )
            exit_long = normalized
            exit_short = normalized
        else:
            exit_long = dataframe["downside_ratio"] < 1.1
            exit_short = dataframe["upside_ratio"] < 1.1
        dataframe.loc[exit_long & (dataframe["volume"] > 0), ["exit_long", "exit_tag"]] = (1, "composed_state_exit_long")
        dataframe.loc[exit_short & (dataframe["volume"] > 0), ["exit_short", "exit_tag"]] = (1, "composed_state_exit_short")
        return dataframe
'''
    replacements = {
        "__CLASS_NAME__": class_name,
        "__ALPHA_PROFILE__": repr(expected_dimensions["alpha"]),
        "__RESPONSE_PROFILE__": repr(expected_dimensions["response"]),
        "__REGIME_PROFILE__": repr(expected_dimensions["regime"]),
        "__EXIT_PROFILE__": repr(expected_dimensions["exit"]),
        "__THRESHOLDS__": repr(dict(spec.get("thresholds") or {})),
        "__INFORMATIVE_METHODS__": informative_methods.rstrip(),
    }
    for key, value in replacements.items():
        source = source.replace(key, value)
    return source


ORTHOGONAL_TEMPLATES = {
    "dual_direction_efficiency_momentum_v1": (
        "BNBDualDirectionEfficiencyMomentumV1", render_dual_direction_efficiency_momentum_v1
    ),
    "aroon_volatility_transition_v1": (
        "BNBAroonVolatilityTransitionV1", render_aroon_volatility_transition_v1
    ),
    "volume_flow_reversal_v1": (
        "BNBVolumeFlowReversalV1", render_volume_flow_reversal_v1
    ),
}

MECHANISM_TEMPLATES = {
    "cross_asset_residual_momentum_v1": (
        "BNBCrossAssetResidualMomentumV1", render_cross_asset_residual_momentum_v1
    ),
    "realized_volatility_persistence_v1": (
        "BNBRealizedVolatilityPersistenceV1", render_realized_volatility_persistence_v1
    ),
    "candle_pressure_reversal_v1": (
        "BNBCandlePressureReversalV1", render_candle_pressure_reversal_v1
    ),
    "conditional_beta_break_continuation_v1": (
        "BNBConditionalBetaBreakContinuationV1",
        render_conditional_beta_break_continuation_v1,
    ),
}


def render_orthogonal_spec_v1(recipe: dict[str, Any]) -> str:
    template_id = str(recipe.get("template_id") or "")
    expected = ORTHOGONAL_TEMPLATES.get(template_id)
    if not expected:
        raise ValueError(f"unreviewed_template:{template_id}")
    expected_class, renderer = expected
    if recipe.get("strategy_class") != expected_class:
        raise ValueError("template_strategy_class_mismatch")
    if recipe.get("generated_by") != "strategy_family_proposer_v1":
        raise ValueError("untrusted_recipe_generator")
    score = float(recipe.get("orthogonality_score") or 0.0)
    if score < hypothesis_governor.MIN_ORTHOGONALITY:
        raise ValueError("orthogonality_gate_failed")
    return renderer()


def render_mechanism_spec_v2(recipe: dict[str, Any]) -> str:
    template_id = str(recipe.get("template_id") or "")
    expected = MECHANISM_TEMPLATES.get(template_id)
    if not expected:
        raise ValueError(f"unreviewed_mechanism_template:{template_id}")
    expected_class, renderer = expected
    execution_asset = str(recipe.get("execution_asset") or HOT_ASSET)
    target_class = hypothesis_governor.strategy_class_for_asset(
        expected_class, execution_asset
    )
    if recipe.get("strategy_class") != target_class:
        raise ValueError("mechanism_template_strategy_class_mismatch")
    if recipe.get("generated_by") != "strategy_family_proposer_v2":
        raise ValueError("untrusted_mechanism_recipe_generator")
    mechanism_spec = recipe.get("mechanism_spec")
    if not isinstance(mechanism_spec, dict) or not mechanism_spec:
        raise ValueError("mechanism_spec_missing")
    if stable_hash(mechanism_spec) != str(recipe.get("mechanism_spec_sha256") or ""):
        raise ValueError("mechanism_spec_sha256_mismatch")
    if mechanism_spec.get("mechanism_id") != template_id:
        raise ValueError("mechanism_id_template_mismatch")
    if str(mechanism_spec.get("execution_asset") or HOT_ASSET) != execution_asset:
        raise ValueError("mechanism_execution_asset_mismatch")
    score = float(recipe.get("orthogonality_score") or 0.0)
    if score < hypothesis_governor.MIN_ORTHOGONALITY:
        raise ValueError("orthogonality_gate_failed")
    source = renderer()
    if target_class != expected_class:
        source = source.replace(
            f"class {expected_class}(", f"class {target_class}(", 1
        )
    return source


RENDERERS = {
    "trend_pullback_atr_v1": render_trend_pullback_atr_v1,
    "range_fade_adx_v1": render_range_fade_adx_v1,
    "orthogonal_spec_v1": render_orthogonal_spec_v1,
    "mechanism_spec_v2": render_mechanism_spec_v2,
    "mechanism_composition_v3": render_mechanism_composition_v3,
    "mechanism_composition_v4": render_mechanism_composition_v3,
}


def load_check(path: Path, class_name: str, *, timeout_seconds: int = 90) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    try:
        compile(source, str(path), "exec")
    except (SyntaxError, UnicodeError) as exc:
        return {"passed": False, "classification": "PYTHON_COMPILE_FAILED", "error": str(exc)}
    ast_ok, ast_errors = candidate_engine.artifact_ast_checks(path, class_name)
    result: dict[str, Any] = {
        "python_compile": True,
        "ast_safe": ast_ok,
        "ast_errors": ast_errors,
        "freqtrade_load_checked": False,
    }
    if not ast_ok:
        result.update({"passed": False, "classification": "AST_SAFETY_FAILED"})
        return result
    if not FREQTRADE.is_file():
        result.update({"passed": False, "classification": "HUB_FREQTRADE_MISSING"})
        return result
    with tempfile.TemporaryDirectory(prefix="qf-strategy-load-") as raw_tmp:
        userdir = Path(raw_tmp) / "user_data"
        strategies = userdir / "strategies"
        strategies.mkdir(parents=True)
        target = strategies / path.name
        target.write_bytes(path.read_bytes())
        command = [
            str(FREQTRADE), "list-strategies", "--no-color",
            "--one-column",
            # Freqtrade already scans <userdir>/strategies. Passing that same
            # directory again through --strategy-path loads the class twice and
            # reports DUPLICATE NAME while still returning zero.
            "--userdir", str(userdir),
        ]
        completed = subprocess.run(
            command, text=True, capture_output=True, timeout=timeout_seconds, check=False
        )
    combined = (completed.stdout or "") + "\n" + (completed.stderr or "")
    strategy_names = {
        line.strip()
        for line in (completed.stdout or "").splitlines()
        if line.strip()
    }
    detected = class_name in strategy_names
    duplicate = "DUPLICATE NAME" in combined
    passed = completed.returncode == 0 and detected and not duplicate
    result.update({
        "freqtrade_load_checked": True,
        "freqtrade_returncode": completed.returncode,
        "freqtrade_class_detected": detected,
        "freqtrade_detection_source": "list_strategies_one_column",
        "freqtrade_duplicate_name": duplicate,
        "stdout_tail": (completed.stdout or "")[-1200:],
        "stderr_tail": (completed.stderr or "")[-1200:],
        "passed": passed,
        "classification": "LOADABLE" if passed else "FREQTRADE_LOAD_FAILED",
    })
    return result


def normalize_contract(contract: dict[str, Any], actual_hash: str) -> dict[str, Any]:
    normalized = dict(contract)
    plan = validation_plan((contract.get("windows") or {}).get("oos_validation"))
    plan.update(contract.get("validation_plan") or {})
    normalized["validation_plan"] = plan
    normalized["artifact_lifecycle"] = {
        "state": "VALIDATED",
        "hash_policy": "immutable_after_materialization",
        "artifact_sha256": actual_hash,
        "validated_at": now_iso(),
        "validator": "strategy_research_frontend_v1",
    }
    return normalized


def repair_legacy_placeholders(*, dry_run: bool) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for contract_path in sorted(CANDIDATES.glob("*.contract.json")):
        contract = read_json(contract_path, {})
        artifact = contract_path.parent / str(contract.get("artifact_file") or "")
        expected = str(contract.get("artifact_sha256") or "")
        if not artifact.is_file():
            continue
        actual = sha256_file(artifact)
        is_placeholder = expected in PLACEHOLDER_HASHES
        is_real_hash = bool(re.fullmatch(r"[0-9a-f]{64}", expected))
        if is_real_hash and expected != actual:
            actions.append({
                "action": "QUARANTINE_REAL_HASH_DRIFT",
                "candidate_id": contract.get("candidate_id"),
                "expected_sha256": expected,
                "actual_sha256": actual,
            })
            continue
        needs_normalization = "artifact_lifecycle" not in contract or not (
            (contract.get("validation_plan") or {}).get("walk_forward_folds")
        )
        if not is_placeholder and not needs_normalization:
            continue
        validation = load_check(artifact, str(contract.get("strategy_class") or ""))
        if not validation.get("passed"):
            actions.append({
                "action": "PLACEHOLDER_REPAIR_BLOCKED" if is_placeholder else "CONTRACT_NORMALIZATION_BLOCKED",
                "candidate_id": contract.get("candidate_id"),
                "validation": validation,
            })
            continue
        updated = normalize_contract(contract, actual)
        if is_placeholder:
            updated["artifact_sha256"] = actual
            updated["artifact_lifecycle"]["migrated_from"] = expected
        action = {
            "action": "BIND_LEGACY_PLACEHOLDER" if is_placeholder else "NORMALIZE_VALIDATION_PLAN",
            "candidate_id": contract.get("candidate_id"),
            "artifact_sha256": actual,
            "contract_path": str(contract_path),
            "validation": validation,
            "dry_run": dry_run,
        }
        if not dry_run:
            atomic_json(contract_path, updated)
            action["contract_sha256"] = sha256_file(contract_path)
            append_jsonl(RECEIPTS, {
                "event": "strategy_artifact_materialization_receipt",
                "timestamp": now_iso(),
                **action,
                "live_forbidden": True,
            })
        actions.append(action)
    return actions


def contract_for(recipe: dict[str, Any], artifact_sha256: str) -> dict[str, Any]:
    if recipe.get("execution_scope") == "DEVELOPMENT_ONLY":
        from autonomous_development import contract_for as development_contract
        return development_contract(ROOT, recipe, artifact_sha256)
    execution_asset = str(recipe.get("execution_asset") or HOT_ASSET)
    if execution_asset not in hypothesis_governor.ASSET_UNIVERSE:
        raise ValueError("execution_asset_outside_v7_universe")
    discovery_window = str(recipe.get("development_window") or "20250601-20251201")
    oos_window = str(recipe.get("sealed_oos_window") or "20251201-20260301")
    data_pairs = list(dict.fromkeys(recipe.get("data_pairs") or [execution_asset]))
    if execution_asset not in data_pairs:
        data_pairs.insert(0, execution_asset)
    informative_pairs = [
        row for row in (recipe.get("informative_pairs") or [])
        if isinstance(row, dict) and row.get("pair") and row.get("timeframe")
    ]
    informative_timeframes = list(dict.fromkeys(
        str(row["timeframe"]) for row in informative_pairs
    ))
    if not informative_timeframes and recipe.get("generated_by") not in {
        "strategy_family_proposer_v2", "strategy_family_proposer_v3",
        "research_opportunity_compiler_v1",
    }:
        informative_timeframes = ["4h"]
    time_requirements = time_requirements_for_recipe(
        recipe,
        discovery_window,
        oos_window,
        informative_timeframes,
    )
    contract = {
        "schema_version": "strategy_family_candidate_contract_v2",
        "candidate_id": recipe["candidate_id"],
        "strategy_class": recipe["strategy_class"],
        "artifact_file": recipe["artifact_file"],
        "artifact_sha256": artifact_sha256,
        "hot_asset": execution_asset,
        "execution_asset": execution_asset,
        "market_type": "futures",
        "timeframe": "1h",
        "informative_timeframes": informative_timeframes,
        "hypothesis": recipe["hypothesis"],
        "declared_novelty": recipe["declared_novelty"],
        "family_axis": recipe["family_axis"],
        "parent_failure_cluster": "AUTONOMOUS_FRONTEND_FROM_TERMINAL_FAILURE_MEMORY",
        "source_recipe_id": recipe["recipe_id"],
        "information_gain_score": int(recipe.get("information_gain_score") or 0),
        "source_failure_clusters": recipe.get("addresses_failure_clusters") or [],
        "research_only": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "dry_run_forbidden": True,
        "artifact_deploy_scope": "ephemeral_research_only",
        "stake_amount": 100,
        "max_open_trades": 1,
        "fee": 0.0005,
        "slippage_assumption": 0.0005,
        "windows": {"discovery": discovery_window, "oos_validation": oos_window},
        "data_requirements": {
            "data_pairs": data_pairs,
            "informative_pairs": informative_pairs,
            "feature_sidecars": recipe.get("feature_sidecars") or [],
            "required_worker_capabilities": recipe.get(
                "required_worker_capabilities"
            ) or [],
            "required_worker_version": recipe.get("required_worker_version"),
            "execution_pairs": [execution_asset],
            **time_requirements,
            "startup_candle_count_1h": 240,
            "startup_candle_count_4h": 200 if "4h" in informative_timeframes else 0,
            "coverage_must_contain_requested_window": True,
        },
        "gates": {
            "discovery": {
                "minimum_trades": 20, "minimum_profit_factor": 1.05,
                "minimum_net_pnl": 0.0, "minimum_slippage_stress_net": 0.0,
                "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05,
            },
            "oos_validation": {
                "minimum_trades": 8, "minimum_profit_factor": 1.05,
                "minimum_net_pnl": 0.0, "minimum_slippage_stress_net": 0.0,
                "maximum_drawdown": 0.15, "maximum_unknown_exit_ratio": 0.05,
            },
        },
        "validation_plan": validation_plan(oos_window),
        "artifact_lifecycle": {
            "state": "VALIDATED", "hash_policy": "immutable_after_materialization",
            "artifact_sha256": artifact_sha256, "validated_at": now_iso(),
            "validator": "strategy_research_frontend_v2",
        },
    }
    if recipe.get("generated_by") in {
        "strategy_family_proposer_v1", "strategy_family_proposer_v2",
        "strategy_family_proposer_v3", "research_opportunity_compiler_v1",
    }:
        contract.update({
            "generated_by": recipe["generated_by"],
            "hypothesis_id": recipe["hypothesis_id"],
            "single_innovation": recipe["single_innovation"],
            "economic_mechanism": recipe["economic_mechanism"],
            "expected_regime": recipe["expected_regime"],
            "baseline_lineage_sha256": recipe["baseline_lineage_sha256"],
            "feature_tags": recipe["feature_tags"],
            "orthogonality_score": recipe["orthogonality_score"],
            "source_gaps": recipe["source_gaps"],
            "source_cluster_ids": recipe["source_cluster_ids"],
            "parent_failure_memory_fingerprint": recipe["parent_failure_memory_fingerprint"],
            "knowledge_cutoff": recipe["knowledge_cutoff"],
            "explicit_falsifier": recipe["explicit_falsifier"],
            "trial_budget": recipe["trial_budget"],
            "resource_budget": recipe["resource_budget"],
            "sealed_oos_id": recipe["sealed_oos_id"],
            "cost_model": recipe["cost_model"],
            "mechanism_grammar_version": recipe.get("mechanism_grammar_version"),
            "admission_id": recipe.get("admission_id"),
            "admission_contract_sha256": recipe.get(
                "admission_contract_sha256"
            ),
            "execution_contract_sha256": recipe.get(
                "execution_contract_sha256"
            ),
            "builder_translation_contract": recipe.get(
                "builder_translation_contract"
            ) or {},
            "builder_translation_contract_sha256": recipe.get(
                "builder_translation_contract_sha256"
            ),
            "semantic_lineage_sha256": recipe.get("semantic_lineage_sha256"),
            "mechanism_lineage_id": recipe.get("mechanism_lineage_id"),
            "mechanism_experiment_sha256": recipe.get("mechanism_experiment_sha256"),
            "mechanism_family_lineage_sha256": recipe.get(
                "mechanism_family_lineage_sha256"
            ),
            "evidence_independence_class": recipe.get(
                "evidence_independence_class"
            ),
            "replication_of_candidate_id": recipe.get(
                "replication_of_candidate_id"
            ),
            "experiment_type": recipe.get("experiment_type") or "MECHANISM",
            "parent_candidate_ids": recipe.get("parent_candidate_ids") or [],
            "parent_failure_proof": recipe.get("parent_failure_proof") or [],
            "selection_protocol": recipe.get("selection_protocol"),
            "multiplicity_family_id": recipe.get("multiplicity_family_id"),
            "family_trial_count": int(recipe.get("family_trial_count") or 0),
            "family_trial_budget": int(recipe.get("family_trial_budget") or 1),
            "oos_seal": {
                "state": "SEALED_UNOBSERVED",
                "knowledge_cutoff": recipe["knowledge_cutoff"],
                "window": oos_window,
                "not_before": recipe["oos_not_before"],
                "gap_days": recipe["oos_gap_days"],
                "one_shot": True,
                "reuse_for_future_hypotheses_forbidden": True,
            },
        })
        if recipe.get("generated_by") in {
            "strategy_family_proposer_v2", "strategy_family_proposer_v3",
            "research_opportunity_compiler_v1",
        }:
            contract.update({
                "mechanism_spec": recipe.get("mechanism_spec") or {},
                "mechanism_spec_sha256": recipe.get("mechanism_spec_sha256"),
                "required_market_inputs": recipe.get("required_market_inputs") or [],
                "feature_sidecars": recipe.get("feature_sidecars") or [],
                "required_worker_capabilities": recipe.get(
                    "required_worker_capabilities"
                ) or [],
                "required_worker_version": recipe.get(
                    "required_worker_version"
                ),
            })
    return contract


def choose_recipe(state: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any] | None:
    def research_asset(row: dict[str, Any]) -> str:
        return str(
            row.get("execution_asset")
            or row.get("hot_asset")
            or row.get("asset")
            or HOT_ASSET
        )

    existing_ids = {
        str(row.get("candidate_id") or "") for row in state.get("candidates") or []
    }
    existing_novelty = {
        (research_asset(row), str(row.get("declared_novelty") or ""))
        for row in state.get("candidates") or []
        if row.get("declared_novelty")
    }
    existing_semantic = {
        str(row.get("semantic_lineage_sha256") or "")
        for row in state.get("candidates") or []
        if row.get("semantic_lineage_sha256")
    }
    recipes = [
        row for row in catalog.get("recipes") or []
        if row.get("candidate_id") not in existing_ids
        and (
            not row.get("declared_novelty")
            or (
                research_asset(row),
                str(row.get("declared_novelty") or ""),
            )
            not in existing_novelty
        )
        and (
            not row.get("semantic_lineage_sha256")
            or row.get("semantic_lineage_sha256") not in existing_semantic
        )
        and row.get("renderer") in RENDERERS
    ]
    recipes.sort(key=lambda row: (-int(row.get("information_gain_score") or 0), str(row.get("recipe_id") or "")))
    return recipes[0] if recipes else None


def open_candidate(state: dict[str, Any]) -> dict[str, Any] | None:
    row = state.get("active_candidate")
    if not isinstance(row, dict) or not row.get("loadable_contract"):
        return None
    # A cross-asset replication may remain dispatchable, but it must not reserve
    # the sole research-family slot while an unobserved independent recipe is
    # available to the governor.  The observer can still route the replication
    # when no independent recipe is admitted.
    if str(row.get("evidence_independence_class") or "").startswith(
        "ASSET_TRANSFER_REPLICATION"
    ):
        return None
    stage = str(row.get("stage") or "")
    if (
        stage.startswith(TERMINAL_PREFIXES)
        or stage == "RESEARCH_VALIDATED_AWAITING_HUB_REVIEW"
        or stage in PARKED_WAIT_STAGES
    ):
        return None
    return row


def parked_candidates(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row for row in state.get("candidates") or []
        if isinstance(row, dict)
        and row.get("loadable_contract")
        and str(row.get("stage") or "") in PARKED_WAIT_STAGES
    ]


def reconcile_active_topology_worker_targets(
    catalog: dict[str, Any],
    *,
    dry_run: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Migrate active legacy contracts off retired workers.

    This changes only execution ownership. Artifact, semantic lineage, windows,
    costs and OOS seal remain byte-for-byte represented; the old contract SHA
    is retained as an explicit superseded identity for audit matching.
    """
    active_worker = str(hypothesis_governor.active_research_worker())
    prior_state = read_json(candidate_engine.STATE, {})
    active_ids = {
        str(row.get("candidate_id") or "")
        for row in prior_state.get("candidates") or []
        if isinstance(row, dict)
        and row.get("candidate_id")
        and not str(row.get("stage") or "").startswith(TERMINAL_PREFIXES)
    }
    recipes = list(catalog.get("recipes") or [])
    actions: list[dict[str, Any]] = []
    changed = False
    for index, original in enumerate(recipes):
        if not isinstance(original, dict):
            continue
        candidate_id = str(original.get("candidate_id") or "")
        resource = original.get("resource_budget")
        if candidate_id not in active_ids or not isinstance(resource, dict):
            continue
        old_worker = str(resource.get("worker") or "")
        if not old_worker or old_worker == active_worker:
            continue
        contract_path = CANDIDATES / f"{candidate_id}.contract.json"
        contract = read_json(contract_path, {})
        artifact_path = CANDIDATES / str(contract.get("artifact_file") or "")
        if (
            not contract
            or not artifact_path.is_file()
            or sha256_file(artifact_path) != str(contract.get("artifact_sha256") or "")
        ):
            actions.append({
                "action": "MIGRATE_ACTIVE_WORKER_TARGET",
                "candidate_id": candidate_id,
                "status": "BLOCKED_ARTIFACT_OR_CONTRACT_HASH",
                "from_worker": old_worker,
                "to_worker": active_worker,
                "dry_run": dry_run,
            })
            continue
        old_contract_sha = sha256_file(contract_path)
        revision = int(original.get("execution_contract_revision") or 1) + 1
        updated_resource = {**resource, "worker": active_worker}
        updated_recipe = {
            **original,
            "resource_budget": updated_resource,
            "execution_contract_revision": revision,
            "execution_contract_revision_reason": (
                "active_topology_retired_worker_migration"
            ),
        }
        updated_contract = {
            **contract,
            "resource_budget": updated_resource,
            "execution_contract_revision": revision,
            "supersedes_contract_sha256": old_contract_sha,
            "execution_contract_revision_reason": (
                "active_topology_retired_worker_migration"
            ),
        }
        action = {
            "action": "MIGRATE_ACTIVE_WORKER_TARGET",
            "candidate_id": candidate_id,
            "contract_path": str(contract_path),
            "from_worker": old_worker,
            "to_worker": active_worker,
            "execution_contract_revision": revision,
            "supersedes_contract_sha256": old_contract_sha,
            "dry_run": dry_run,
        }
        if not dry_run:
            atomic_json(contract_path, updated_contract)
            recipes[index] = updated_recipe
            append_jsonl(RECEIPTS, {
                "event": "strategy_execution_contract_revision",
                "timestamp": now_iso(),
                **action,
                "research_only": True,
                "live_forbidden": True,
            })
        action.update({
            "status": "DRY_RUN_READY" if dry_run else "REVISED",
            "contract_sha256": (
                stable_hash(updated_contract)
                if dry_run else sha256_file(contract_path)
            ),
        })
        actions.append(action)
        changed = True
    if changed and not dry_run:
        updated_catalog = dict(catalog)
        updated_catalog["recipes"] = recipes
        atomic_json(CATALOG, updated_catalog)
        return updated_catalog, actions
    return (dict(catalog, recipes=recipes) if changed else catalog), actions


def reconcile_typed_execution_contracts(
    catalog: dict[str, Any],
    opportunity_state: dict[str, Any],
    *,
    dry_run: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Revise only worker/data dependencies for an unchanged typed mechanism.

    Economic identity and the strategy artifact stay immutable.  The new
    contract SHA intentionally creates a fresh executable experiment identity,
    while the semantic lineage remains unchanged.
    """
    cards = {
        str(row.get("candidate_id") or ""): row
        for row in opportunity_state.get("cards") or []
        if isinstance(row, dict) and row.get("candidate_id")
    }
    recipes = list(catalog.get("recipes") or [])
    actions: list[dict[str, Any]] = []
    changed = False
    for index, original in enumerate(recipes):
        if not isinstance(original, dict):
            continue
        candidate_id = str(original.get("candidate_id") or "")
        card = cards.get(candidate_id)
        if (
            not card
            or original.get("generated_by")
            != "research_opportunity_compiler_v1"
            or str(original.get("semantic_lineage_sha256") or "")
            != str(card.get("semantic_lineage_sha256") or "")
        ):
            continue
        desired = {
            "feature_sidecars": card.get("feature_sidecars") or [],
            "required_worker_capabilities": card.get(
                "required_worker_capabilities"
            )
            or [],
            "required_worker_version": card.get("required_worker_version"),
            "mechanism_spec": card.get("mechanism_spec") or {},
            "mechanism_spec_sha256": card.get("mechanism_spec_sha256"),
            "mechanism_grammar_version": str(
                (card.get("mechanism_spec") or {}).get("grammar_version") or ""
            ),
            "information_gain_score": int(card.get("information_gain_score") or 0),
            "experiment_type": card.get("experiment_type") or "MECHANISM",
            "evidence_independence_class": card.get(
                "evidence_independence_class"
            ),
            "replication_of_candidate_id": card.get(
                "replication_of_candidate_id"
            ),
        }
        if card.get("admission_contract_sha256"):
            desired.update({
                "admission_id": card.get("admission_id"),
                "admission_contract_sha256": card.get(
                    "admission_contract_sha256"
                ),
            })
        if card.get("builder_translation_contract_sha256"):
            desired.update({
                "builder_translation_contract": card.get(
                    "builder_translation_contract"
                ) or {},
                "builder_translation_contract_sha256": card.get(
                    "builder_translation_contract_sha256"
                ),
            })
        if card.get("execution_contract_sha256"):
            desired["execution_contract_sha256"] = card.get(
                "execution_contract_sha256"
            )
        # Typed DAG candidates are governed by their normalized mechanism and
        # experiment identities.  Only the deterministic hypothesis DSL has
        # an embedded execution contract that must carry this hash.
        requires_execution_contract = str(
            desired.get("mechanism_grammar_version") or ""
        ) not in TYPED_DAG_GRAMMAR_VERSIONS
        if requires_execution_contract and not desired.get(
            "execution_contract_sha256"
        ):
            actions.append({
                "action": "REVISE_TYPED_EXECUTION_CONTRACT",
                "candidate_id": candidate_id,
                "status": "BLOCKED_EXECUTION_CONTRACT_HASH_MISSING",
                "dry_run": dry_run,
            })
            continue
        selected_node = (
            (card.get("worker_capability_gate") or {}).get("selected_node_id")
        )
        if selected_node:
            desired["resource_budget"] = {
                **(
                    original.get("resource_budget")
                    if isinstance(original.get("resource_budget"), dict)
                    else {}
                ),
                "worker": str(selected_node),
            }
        informative_timeframes = list(dict.fromkeys(
            str(row.get("timeframe") or "")
            for row in (original.get("informative_pairs") or [])
            if isinstance(row, dict) and row.get("timeframe")
        ))
        expected_time_requirements = time_requirements_for_recipe(
            original,
            str(original.get("development_window") or ""),
            str(original.get("sealed_oos_window") or ""),
            informative_timeframes,
        )
        old_spec = original.get("mechanism_spec")
        old_spec = old_spec if isinstance(old_spec, dict) else {}
        new_spec = desired["mechanism_spec"]
        data_quality_transition = data_quality_only_execution_revision(
            old_spec, new_spec
        )
        current = {key: original.get(key) for key in desired}
        contract_path = CANDIDATES / f"{candidate_id}.contract.json"
        existing_contract = read_json(contract_path, {})
        existing_requirements = existing_contract.get("data_requirements")
        existing_requirements = (
            existing_requirements if isinstance(existing_requirements, dict) else {}
        )
        time_boundary_transition = any(
            existing_requirements.get(key) != value
            for key, value in expected_time_requirements.items()
        )
        identity_projection_transition = any(
            original.get(key) != desired.get(key)
            for key in (
                "experiment_type",
                "evidence_independence_class",
                "replication_of_candidate_id",
            )
        )
        revision_reason = (
            "asset_replication_identity_alignment_v1"
            if identity_projection_transition
            else "outcome_blind_time_boundary_contract_correction_v1"
            if time_boundary_transition
            else "outcome_blind_sidecar_data_quality_contract_upgrade_v2"
            if data_quality_transition or is_no_fill_data_quality_v2(new_spec)
            else "worker_sidecar_source_quality_contract_upgrade"
        )
        contract_projection = {
            key: desired[key]
            for key in (
                "feature_sidecars",
                "required_worker_capabilities",
                "required_worker_version",
                "mechanism_spec",
                "mechanism_spec_sha256",
                "mechanism_grammar_version",
                "execution_contract_sha256",
                "information_gain_score",
                "admission_id",
                "admission_contract_sha256",
                "builder_translation_contract_sha256",
                "experiment_type",
                "evidence_independence_class",
                "replication_of_candidate_id",
            )
            if key in desired
        }
        contract_projection["execution_contract_revision_reason"] = revision_reason
        contract_only_repair = (
            current == desired
            and not time_boundary_transition
            and any(
                existing_contract.get(key) != value
                for key, value in contract_projection.items()
            )
        )
        if (
            current == desired
            and not contract_only_repair
            and not time_boundary_transition
        ):
            continue
        if old_spec.get("dimensions") != new_spec.get("dimensions"):
            actions.append({
                "action": "REVISE_TYPED_EXECUTION_CONTRACT",
                "candidate_id": candidate_id,
                "status": "BLOCKED_ECONOMIC_SEMANTICS_DRIFT",
            })
            continue
        if (
            original.get("mechanism_grammar_version")
            in {
                "deterministic_hypothesis_dsl_v1",
                "deterministic_hypothesis_dsl_v2",
            }
            and str(original.get("execution_contract_sha256") or "")
            != str(desired.get("execution_contract_sha256") or "")
            and not data_quality_transition
        ):
            actions.append({
                "action": "REVISE_TYPED_EXECUTION_CONTRACT",
                "candidate_id": candidate_id,
                "status": "BLOCKED_EXECUTABLE_ECONOMIC_SEMANTICS_DRIFT",
            })
            continue
        updated_recipe = {**original, **desired}
        if (
            updated_recipe.get("mechanism_grammar_version")
            in TYPED_DAG_GRAMMAR_VERSIONS
        ):
            updated_recipe["mechanism_experiment_sha256"] = (
                typed_execution_experiment_sha256(
                    asset_instance_sha256=updated_recipe.get(
                        "asset_instance_sha256"
                    )
                    or updated_recipe.get("semantic_lineage_sha256"),
                    compiler_experiment_sha256=(
                        updated_recipe.get("mechanism_spec") or {}
                    ).get("mechanism_experiment_sha256"),
                    mechanism_spec_sha256=updated_recipe.get(
                        "mechanism_spec_sha256"
                    ),
                    development_window=updated_recipe.get("development_window"),
                    cost_model=updated_recipe.get("cost_model") or {},
                )
            )
        else:
            updated_recipe["mechanism_experiment_sha256"] = stable_hash({
                "semantic_lineage_sha256": updated_recipe.get(
                    "semantic_lineage_sha256"
                ),
                "mechanism_spec_sha256": updated_recipe.get(
                    "mechanism_spec_sha256"
                ),
                "development_window": updated_recipe.get("development_window"),
                "cost_model": updated_recipe.get("cost_model") or {},
            })
        revision = int(original.get("execution_contract_revision") or 1) + (
            0 if contract_only_repair else 1
        )
        updated_recipe["execution_contract_revision"] = revision
        updated_recipe["execution_contract_revision_reason"] = revision_reason
        recipes[index] = updated_recipe

        contract = existing_contract
        action = {
            "action": (
                "REPAIR_TYPED_EXECUTION_CONTRACT_PROJECTION"
                if contract_only_repair
                else "REVISE_TYPED_EXECUTION_CONTRACT"
            ),
            "candidate_id": candidate_id,
            "contract_path": str(contract_path),
            "execution_contract_revision": revision,
            "dry_run": dry_run,
        }
        if not contract:
            action["status"] = "BLOCKED_CONTRACT_MISSING"
            actions.append(action)
            continue
        if (
            str(contract.get("semantic_lineage_sha256") or "")
            != str(updated_recipe.get("semantic_lineage_sha256") or "")
        ):
            action["status"] = "BLOCKED_CONTRACT_SEMANTIC_DRIFT"
            actions.append(action)
            continue
        artifact_path = CANDIDATES / str(contract.get("artifact_file") or "")
        if (
            not artifact_path.is_file()
            or sha256_file(artifact_path)
            != str(contract.get("artifact_sha256") or "")
        ):
            action["status"] = "BLOCKED_ARTIFACT_HASH_DRIFT"
            actions.append(action)
            continue
        old_contract_sha = sha256_file(contract_path)
        data_requirements = contract.get("data_requirements")
        data_requirements = (
            dict(data_requirements)
            if isinstance(data_requirements, dict)
            else {}
        )
        data_requirements.update({
            "feature_sidecars": desired["feature_sidecars"],
            "required_worker_capabilities": desired[
                "required_worker_capabilities"
            ],
            "required_worker_version": desired["required_worker_version"],
            **expected_time_requirements,
        })
        updated_contract = {
            **contract,
            "feature_sidecars": desired["feature_sidecars"],
            "required_worker_capabilities": desired[
                "required_worker_capabilities"
            ],
            "required_worker_version": desired["required_worker_version"],
            "mechanism_spec": desired["mechanism_spec"],
            "mechanism_spec_sha256": desired["mechanism_spec_sha256"],
            "mechanism_grammar_version": desired["mechanism_grammar_version"],
            "information_gain_score": desired["information_gain_score"],
            "experiment_type": desired["experiment_type"],
            "evidence_independence_class": desired[
                "evidence_independence_class"
            ],
            "replication_of_candidate_id": desired[
                "replication_of_candidate_id"
            ],
            "mechanism_experiment_sha256": updated_recipe[
                "mechanism_experiment_sha256"
            ],
            "data_requirements": data_requirements,
            "resource_budget": updated_recipe.get("resource_budget")
            or contract.get("resource_budget")
            or {},
            "execution_contract_revision": revision,
            "execution_contract_revision_reason": revision_reason,
        }
        if "execution_contract_sha256" in desired:
            updated_contract["execution_contract_sha256"] = desired[
                "execution_contract_sha256"
            ]
        if contract_only_repair:
            updated_contract.update({
                "corrects_contract_sha256": old_contract_sha,
                "execution_contract_correction_reason": (
                    "repair_missing_top_level_execution_contract_sha256"
                ),
            })
        else:
            updated_contract["supersedes_contract_sha256"] = old_contract_sha
        if not dry_run:
            atomic_json(contract_path, updated_contract)
        action.update({
            "status": "DRY_RUN_READY" if dry_run else "REVISED",
            "supersedes_contract_sha256": (
                contract.get("supersedes_contract_sha256")
                if contract_only_repair
                else old_contract_sha
            ),
            "corrects_contract_sha256": old_contract_sha if contract_only_repair else None,
            "contract_sha256": (
                stable_hash(updated_contract)
                if dry_run
                else sha256_file(contract_path)
            ),
            "required_worker_version": desired["required_worker_version"],
            "required_worker_capabilities": desired[
                "required_worker_capabilities"
            ],
            "execution_contract_revision_reason": revision_reason,
        })
        actions.append(action)
        changed = True
        if not dry_run:
            append_jsonl(RECEIPTS, {
                "event": "strategy_execution_contract_revision",
                "timestamp": now_iso(),
                **action,
                "research_only": True,
                "live_forbidden": True,
            })
    if changed:
        updated_catalog = dict(catalog)
        updated_catalog["recipes"] = recipes
        if not dry_run:
            atomic_json(CATALOG, updated_catalog)
        return updated_catalog, actions
    return catalog, actions


def materialize(recipe: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    if recipe.get("execution_scope") == "DEVELOPMENT_ONLY":
        import sys
        from autonomous_development import materialize as development_materialize
        return development_materialize(ROOT, recipe, sys.modules[__name__], dry_run=dry_run)
    renderer = RENDERERS[str(recipe["renderer"])]
    source_text = (
        renderer(recipe)
        if recipe["renderer"] in {
            "orthogonal_spec_v1", "mechanism_spec_v2", "mechanism_composition_v3",
            "mechanism_composition_v4",
        }
        else renderer()
    )
    source_bytes = canonical_source(source_text)
    artifact_sha = sha256_bytes(source_bytes)
    with tempfile.TemporaryDirectory(prefix="qf-recipe-build-") as raw_tmp:
        staged = Path(raw_tmp) / str(recipe["artifact_file"])
        staged.write_bytes(source_bytes)
        validation = load_check(staged, str(recipe["strategy_class"]))
    action = {
        "action": "MATERIALIZE_RECIPE",
        "recipe_id": recipe["recipe_id"],
        "candidate_id": recipe["candidate_id"],
        "artifact_sha256": artifact_sha,
        "validation": validation,
        "dry_run": dry_run,
    }
    if not validation.get("passed"):
        action["status"] = "BLOCKED_VALIDATION"
        return action
    contract = contract_for(recipe, artifact_sha)
    artifact_path = CANDIDATES / str(recipe["artifact_file"])
    contract_path = CANDIDATES / f"{recipe['candidate_id']}.contract.json"
    action.update({"artifact_path": str(artifact_path), "contract_path": str(contract_path)})
    if not dry_run:
        if artifact_path.exists() or contract_path.exists():
            action["status"] = "BLOCKED_PATH_EXISTS"
            return action
        atomic_bytes(artifact_path, source_bytes)
        atomic_json(contract_path, contract)
        action["contract_sha256"] = sha256_file(contract_path)
        action["status"] = "MATERIALIZED"
        receipt = {
            "event": "strategy_artifact_materialization_receipt",
            "timestamp": now_iso(),
            **action,
            "live_forbidden": True,
        }
        append_jsonl(RECEIPTS, receipt)
        append_jsonl(PROPOSALS, {
            "event": "strategy_family_proposal",
            "timestamp": now_iso(),
            "proposal_status": "MATERIALIZED",
            "candidate_id": recipe["candidate_id"],
            "recipe_id": recipe["recipe_id"],
            "execution_asset": recipe.get("execution_asset") or HOT_ASSET,
            "family_axis": recipe["family_axis"],
            "declared_novelty": recipe["declared_novelty"],
            "information_gain_score": recipe.get("information_gain_score"),
            "generated_by": recipe.get("generated_by"),
            "hypothesis_id": recipe.get("hypothesis_id"),
            "feature_tags": recipe.get("feature_tags") or [],
            "orthogonality_score": recipe.get("orthogonality_score"),
            "source_gaps": recipe.get("source_gaps") or [],
            "source_cluster_ids": recipe.get("source_cluster_ids") or [],
            "parent_failure_memory_fingerprint": recipe.get("parent_failure_memory_fingerprint"),
            "mechanism_grammar_version": recipe.get("mechanism_grammar_version"),
            "admission_id": recipe.get("admission_id"),
            "admission_contract_sha256": recipe.get(
                "admission_contract_sha256"
            ),
            "execution_contract_sha256": recipe.get(
                "execution_contract_sha256"
            ),
            "builder_translation_contract_sha256": recipe.get(
                "builder_translation_contract_sha256"
            ),
            "semantic_lineage_sha256": recipe.get("semantic_lineage_sha256"),
            "mechanism_lineage_id": recipe.get("mechanism_lineage_id"),
            "mechanism_experiment_sha256": recipe.get("mechanism_experiment_sha256"),
            "mechanism_family_lineage_sha256": recipe.get(
                "mechanism_family_lineage_sha256"
            ),
            "evidence_independence_class": recipe.get(
                "evidence_independence_class"
            ),
            "replication_of_candidate_id": recipe.get(
                "replication_of_candidate_id"
            ),
            "experiment_type": recipe.get("experiment_type") or "MECHANISM",
            "parent_candidate_ids": recipe.get("parent_candidate_ids") or [],
            "selection_protocol": recipe.get("selection_protocol"),
            "multiplicity_family_id": recipe.get("multiplicity_family_id"),
            "family_trial_count": int(recipe.get("family_trial_count") or 0),
            "family_trial_budget": int(recipe.get("family_trial_budget") or 1),
            "knowledge_cutoff": recipe.get("knowledge_cutoff"),
            "sealed_oos_window": recipe.get("sealed_oos_window"),
            "artifact_sha256": artifact_sha,
            "contract_sha256": action["contract_sha256"],
            "research_only": True,
            "live_forbidden": True,
        })
    else:
        action["status"] = "DRY_RUN_READY"
    return action


def refresh(*, dry_run: bool = False) -> dict[str, Any]:
    import sys
    import autonomous_development as autonomous
    if autonomous.active(ROOT):
        return autonomous.frontend_refresh(ROOT, sys.modules[__name__], dry_run=dry_run)
    catalog = read_json(CATALOG, {})
    previous = read_json(STATE, {})
    canonical_evidence = refresh_canonical_evidence(write=not dry_run)
    opportunity_compiler = refresh_opportunity_compiler(write=not dry_run)
    catalog = read_json(CATALOG, {})
    catalog, execution_contract_actions = reconcile_typed_execution_contracts(
        catalog, opportunity_compiler, dry_run=dry_run
    )
    catalog, topology_contract_actions = reconcile_active_topology_worker_targets(
        catalog, dry_run=dry_run
    )
    execution_contract_actions.extend(topology_contract_actions)
    repair_actions = repair_legacy_placeholders(dry_run=dry_run)
    candidate_state = candidate_engine.refresh_state(write=not dry_run, audit=not dry_run)
    # The existing frontend is the only materialization control path.  Supply
    # an immutable offline metadata contract before an eligible futures
    # candidate can reach observer admission; no new scheduler or task writer
    # is introduced here.
    try:
        metadata_supply = publish_validator_metadata_contracts(
            candidate_rows=candidate_state.get("candidates") or [],
            write=not dry_run,
        )
    except Exception as exc:
        metadata_supply = {
            "status": "FAIL_CLOSED",
            "reason": f"metadata_supply_unhandled:{type(exc).__name__}:{str(exc)[:160]}",
        }
    if not dry_run:
        candidate_state = candidate_engine.refresh_state(write=True, audit=True)
    active = open_candidate(candidate_state)
    parked = parked_candidates(candidate_state)
    selected = None
    materialization = None
    governor_state = None
    if active:
        governor_state = hypothesis_governor.propose(
            candidate_state, catalog, dry_run=dry_run
        )
    else:
        selected = choose_recipe(candidate_state, catalog)
        if not selected:
            governor_state = hypothesis_governor.propose(
                candidate_state, catalog, dry_run=dry_run
            )
            if dry_run:
                selected = governor_state.get("selected_recipe")
            elif governor_state.get("status") == "PROPOSAL_READY":
                catalog = read_json(CATALOG, {})
                selected = choose_recipe(candidate_state, catalog)
        if selected:
            materialization = materialize(selected, dry_run=dry_run)
            if not dry_run and materialization.get("status") == "MATERIALIZED":
                candidate_state = candidate_engine.refresh_state(write=True, audit=True)
                try:
                    metadata_supply = publish_validator_metadata_contracts(
                        candidate_rows=candidate_state.get("candidates") or [],
                        write=True,
                    )
                except Exception as exc:
                    metadata_supply = {
                        "status": "FAIL_CLOSED",
                        "reason": f"metadata_supply_unhandled:{type(exc).__name__}:{str(exc)[:160]}",
                    }
                candidate_state = candidate_engine.refresh_state(write=True, audit=True)
                active = open_candidate(candidate_state)
                parked = parked_candidates(candidate_state)
    status = (
        "ACTIVE_CANDIDATE"
        if active
        else "NEXT_RECIPE_READY"
        if selected
        else "WAIT_WITH_REASON"
    )
    core = {
        "event": "strategy_research_frontend_state",
        "schema_version": "v1",
        "generated_at": now_iso(),
        "canonical_evidence_projection": {
            "state_fingerprint": canonical_evidence.get("state_fingerprint"),
            "current_control_plane_count": canonical_evidence.get(
                "current_control_plane_count"
            ),
            "cross_execution_superseded_count": canonical_evidence.get(
                "cross_execution_superseded_count"
            ),
        },
        "opportunity_compiler": {
            "status": opportunity_compiler.get("status"),
            "reason": opportunity_compiler.get("reason"),
            "selected_opportunity_ids": opportunity_compiler.get(
                "selected_opportunity_ids"
            )
            or [],
            "state_fingerprint": opportunity_compiler.get(
                "state_fingerprint"
            ),
        },
        "asset": (
            (active or {}).get("hot_asset")
            or (selected or {}).get("execution_asset")
            or HOT_ASSET
        ),
        "asset_scope": list(hypothesis_governor.ASSET_UNIVERSE),
        "status": status,
        "active_candidate_id": (active or {}).get("candidate_id"),
        "active_candidate_stage": (active or {}).get("stage"),
        "parked_candidate_count": len(parked),
        "parked_candidates": [
            {
                "candidate_id": row.get("candidate_id"),
                "asset": row.get("hot_asset"),
                "stage": row.get("stage"),
                "sealed_oos_window": row.get("sealed_oos_window"),
                "semantic_lineage_sha256": row.get("semantic_lineage_sha256"),
            }
            for row in parked
        ],
        "next_recipe_id": (selected or {}).get("recipe_id"),
        "wait_reason": None if selected or active else (governor_state or {}).get("reason"),
        "repair_actions": repair_actions,
        "execution_contract_actions": execution_contract_actions,
        "deterministic_validator_metadata_supply": metadata_supply,
        "materialization": materialization,
        "hypothesis_governor": governor_state,
        "candidate_contract_count": candidate_state.get("contract_count", 0),
        "loadable_contract_count": candidate_state.get("loadable_contract_count", 0),
        "catalog_recipe_count": len(catalog.get("recipes") or []),
        "policy": catalog.get("policy") or {},
        "hard_gates": candidate_state.get("hard_gates") or {},
        "source_paths": [
            str(CATALOG), str(candidate_engine.STATE), str(candidate_engine.STRUCTURED),
            str(hypothesis_governor.FAILURE_MEMORY), str(hypothesis_governor.TRIAL_STATE),
        ],
    }
    fingerprint_source = dict(core)
    fingerprint_source.pop("generated_at", None)
    core["state_fingerprint"] = stable_hash(fingerprint_source)
    if not dry_run:
        atomic_json(STATE, core)
        atomic_json(REPORT, core)
        if previous.get("state_fingerprint") != core["state_fingerprint"]:
            append_jsonl(SELF_AUDIT, {
                "event": "self_audit_action",
                "timestamp": core["generated_at"],
                "action_id": f"strategy-research-frontend-{core['state_fingerprint'][:16]}",
                "action_type": "strategy_research_frontend_refresh",
                "status": status,
                "active_candidate_id": core["active_candidate_id"],
                "next_recipe_id": core["next_recipe_id"],
                "output_path": str(STATE),
                "live_forbidden": True,
            })
        for action in repair_actions:
            if action.get("action") == "QUARANTINE_REAL_HASH_DRIFT":
                append_jsonl(FAILURES, {
                    "event": "failure_pattern_observed",
                    "timestamp": core["generated_at"],
                    "pattern_id": "strategy_artifact_real_hash_drift_quarantined",
                    **action,
                    "immunity_rule": "Only the literal legacy placeholder can be bound automatically; a pinned SHA mismatch is never auto-repaired.",
                })
        for action in execution_contract_actions:
            if action.get("status") == "REVISED":
                append_jsonl(SELF_AUDIT, {
                    "event": "self_audit_action",
                    "timestamp": core["generated_at"],
                    "action_id": (
                        "typed-execution-contract-"
                        f"{action['contract_sha256'][:16]}"
                    ),
                    "action_type": "typed_execution_contract_revision",
                    "status": "APPLIED",
                    "candidate_id": action.get("candidate_id"),
                    "supersedes_contract_sha256": action.get(
                        "supersedes_contract_sha256"
                    ),
                    "contract_sha256": action.get("contract_sha256"),
                    "live_forbidden": True,
                })
    return core


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        state = refresh(dry_run=args.dry_run)
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if state["status"] != "RESEARCH_SPACE_EXHAUSTED" else 3


if __name__ == "__main__":
    raise SystemExit(main())
