"""Historical Ridge cost scenarios, not venue fees or economic qualification.

The native FreqAI feature/target/prediction pipeline stays in the parent.
Training-label maturity still requires a separate frozen training validation;
the check here binds each usable prediction to a model known by candle close.
"""
from decimal import Decimal, InvalidOperation
import math

from freqtrade.enums import RunMode
from producer.freqai_multi_target_strategy import QFMinuteMultiTarget


class QFMinuteHistorical(QFMinuteMultiTarget):
    historical_scope = "BACKTEST_COST_SCENARIO_NOT_LIVE_OR_ECONOMIC_QUALIFICATION"

    def __init__(self, config):
        super().__init__(config)
        self._historical_settings()

    def _historical_settings(self):
        if self.config.get("dry_run") is not True or self.config.get("runmode") is not RunMode.BACKTEST:
            raise ValueError("historical_backtest_only")
        setting = self.config.get("qf_freqai_historical")
        if (type(setting) is not dict or set(setting) != {
                "horizon", "cost_floor_rate", "threshold_multiple", "holding_mode"}
                or type(setting["horizon"]) is not int or setting["horizon"] != 60
                or setting["holding_mode"] not in ("fixed", "opposite_or_time")
                or self.config.get("qf_freqai", {}).get("rule_baseline") is True):
            raise ValueError("historical_configuration")
        try:
            floor = Decimal(str(setting["cost_floor_rate"]))
            multiple = Decimal(str(setting["threshold_multiple"]))
            threshold = float(floor * multiple)
        except (InvalidOperation, ValueError, TypeError, OverflowError):
            raise ValueError("historical_cost_scenario") from None
        if (not floor.is_finite() or floor <= 0 or multiple not in (Decimal(1), Decimal(2))
                or not math.isfinite(threshold) or threshold <= 0):
            raise ValueError("historical_cost_scenario")
        return setting, threshold

    def _historical_forecasts(self, dataframe):
        """Validate every available row, including rows below the entry threshold."""
        import numpy as np
        import pandas as pd
        self._historical_settings()
        empty = pd.Series(float("nan"), index=dataframe.index)
        forecast = pd.to_numeric(dataframe.get("&-return_60m", empty), errors="coerce")
        available = dataframe.get("do_predict", empty).eq(1) & np.isfinite(forecast)
        if available.any():
            decision = pd.to_datetime(dataframe["date"], utc=True, errors="coerce") + pd.Timedelta(minutes=1)
            epoch = pd.to_numeric(dataframe.get("qf_trained_timestamp", empty), errors="coerce")
            trained = pd.to_datetime(epoch, unit="s", utc=True, errors="coerce")
            bound = dataframe.get("qf_model_version", empty).map(lambda v:
                isinstance(v, str) and bool(v.strip()) and v not in ("UNKNOWN", "UNTRAINED"))
            valid = bound & epoch.gt(0) & trained.notna() & decision.notna() & trained.le(decision)
            if (available & ~valid).any():
                raise ValueError("historical_prediction_model_time_binding")
        return forecast.where(available)

    def populate_indicators(self, dataframe, metadata):
        self._historical_settings()
        # The official SDK sets live during start(), after model construction.
        if getattr(self.freqai, 'live', False):
            raise ValueError("historical_backtest_only")
        return super().populate_indicators(dataframe, metadata)

    def populate_entry_trend(self, dataframe, metadata):
        _, threshold = self._historical_settings()
        forecast = self._historical_forecasts(dataframe)
        dataframe["enter_long"] = forecast.gt(threshold).astype(int)
        dataframe["enter_short"] = forecast.lt(-threshold).astype(int)
        dataframe["enter_tag"] = None
        dataframe.loc[(dataframe["enter_long"] + dataframe["enter_short"]).gt(0), "enter_tag"] = "freqai_60m"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        setting, _ = self._historical_settings()
        forecast = self._historical_forecasts(dataframe)
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        if setting["holding_mode"] == "opposite_or_time":
            dataframe["exit_long"] = forecast.lt(0).astype(int)
            dataframe["exit_short"] = forecast.gt(0).astype(int)
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        self._historical_settings()
        return super().custom_exit(pair, trade, current_time, current_rate, current_profit, **kwargs)
