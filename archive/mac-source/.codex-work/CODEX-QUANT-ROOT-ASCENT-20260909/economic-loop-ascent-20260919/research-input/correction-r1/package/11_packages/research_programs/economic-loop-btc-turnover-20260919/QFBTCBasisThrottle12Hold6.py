"""Deterministic research-only mechanism composition; never live authorized."""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from pandas import DataFrame
import talib.abstract as ta
from freqtrade.strategy import IStrategy, informative


class BTCBasisDislocationRelativeValueReversionV1(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    process_only_new_candles = True
    minimal_roi = {"0": 0.05, "1440": 0.02, "4320": 0.0}
    stoploss = -0.045
    trailing_stop = False
    use_exit_signal = True
    ALPHA_PROFILE = 'basis_dislocation'
    RESPONSE_PROFILE = 'relative_value_reversion'
    REGIME_PROFILE = 'basis_extreme_with_liquid_price'
    EXIT_PROFILE = 'basis_normalization'
    THRESHOLDS = {'basis_z': 1.5, 'exit_z': 0.25, 'minimum_abs_basis_rate': 0.0001}

    @informative("1h", candle_type="mark", fmt="mark_{column}")
    def populate_indicators_mark_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe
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


def qf_entry_throttle_ms(timestamps, eligible, minimum_hours=12):
    """Greedy causal spacing of accepted signals, independent of trade outcomes."""
    minimum_ms = minimum_hours * 3600000
    last = None
    prior = None
    accepted = []
    for timestamp, signal in zip(timestamps, eligible):
        timestamp = int(timestamp)
        if prior is not None and timestamp <= prior:
            raise ValueError("qf_signal_timestamps_not_strictly_ordered")
        prior = timestamp
        keep = bool(signal) and (last is None or timestamp - last >= minimum_ms)
        accepted.append(keep)
        if keep:
            last = timestamp
    return accepted


class QFBTCBasisThrottle12(BTCBasisDislocationRelativeValueReversionV1):
    """Exposed development only; unchanged parent risk, cost and feature rules."""
    ENTRY_GAP_HOURS = 12

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = super().populate_entry_trend(dataframe, metadata)
        timestamps = pd.to_datetime(dataframe["date"], utc=True).map(
            lambda value: int(pd.Timestamp(value).value // 1000000)
        )
        eligible = (dataframe["enter_long"].fillna(0).eq(1)
                    | dataframe["enter_short"].fillna(0).eq(1))
        # Warmup bars remain inputs, but cannot consume a development signal slot.
        eligible &= timestamps.ge(1748736000000) & timestamps.lt(1783814400000)
        keep = pd.Series(qf_entry_throttle_ms(timestamps, eligible, self.ENTRY_GAP_HOURS),
                         index=dataframe.index)
        dataframe.loc[~keep, ["enter_long", "enter_short"]] = 0
        dataframe.loc[~keep, "enter_tag"] = None
        return dataframe


class QFBTCBasisThrottle12Hold6(QFBTCBasisThrottle12):
    """Only the normalization exit waits six hours; stoploss and ROI remain active."""

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        dataframe["exit_tag"] = None
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        age_hours = (current_time - trade.open_date_utc).total_seconds() / 3600
        if age_hours < 6:
            return None
        dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if dataframe.empty:
            return None
        alpha = dataframe.iloc[-1]["alpha_value"]
        if not np.isfinite(alpha):
            return None
        exit_z = float(self.THRESHOLDS["exit_z"])
        normalized = alpha <= exit_z if trade.is_short else alpha >= -exit_z
        return "basis_normalized_after_6h" if normalized else None
