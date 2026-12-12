"""Closed-bar EMA development backtests only; no LIVE or ranking authority.

Freqtrade consumes these closed-bar signal rows on the next native bar.
The frozen stop is an exit rule, not a position-sizing or risk estimator.
"""
from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd


class QFHistoricalTrend(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "4h"
    startup_candle_count = 1500
    process_only_new_candles = True
    can_short = True
    minimal_roi = {}
    stoploss = -.10
    historical_scope = "DEVELOPMENT_BACKTEST_COST_SCENARIO_NOT_RANKING_OR_LIVE"

    def __init__(self, config):
        super().__init__(config)
        self._settings()
        self.timeframe = config["timeframe"]

    def _settings(self):
        if self.config.get("dry_run") is not True or self.config.get("runmode") is not RunMode.BACKTEST:
            raise ValueError("historical_trend_backtest_only")
        setting = self.config.get("qf_trend_history")
        if (self.config.get("timeframe") not in ("4h", "1d")
                or type(setting) is not dict or set(setting) != {"fast", "slow"}
                or any(type(setting[k]) is not int for k in ("fast", "slow"))
                or (setting["fast"], setting["slow"]) not in ((20, 80), (50, 200))):
            raise ValueError("historical_trend_configuration")
        return setting["fast"], setting["slow"]

    def populate_indicators(self, dataframe, metadata):
        fast, slow = self._settings()
        close = pd.to_numeric(dataframe["close"], errors="coerce")
        close = close.where(np.isfinite(close))
        for name, span in (("ema_fast", fast), ("ema_slow", slow)):
            ema = close.ewm(span=span, adjust=False, min_periods=span).mean()
            dataframe[name] = ema.where(close.notna() & np.isfinite(ema))
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        fast, slow = self._settings()
        dataframe["enter_long"] = dataframe["ema_fast"].gt(dataframe["ema_slow"]).astype(int)
        dataframe["enter_short"] = dataframe["ema_fast"].lt(dataframe["ema_slow"]).astype(int)
        dataframe["enter_tag"] = None
        dataframe.loc[(dataframe["enter_long"] + dataframe["enter_short"]).gt(0), "enter_tag"] = (
            f"historical_trend_{fast}_{slow}")
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        self._settings()
        dataframe["exit_long"] = dataframe["ema_fast"].lt(dataframe["ema_slow"]).astype(int)
        dataframe["exit_short"] = dataframe["ema_fast"].gt(dataframe["ema_slow"]).astype(int)
        return dataframe
