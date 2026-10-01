"""Research-only BNB futures strategy-family candidate.

Novelty: Donchian channel breakout with volume confirmation and 4h trend
agreement.  Enters when price breaks above the 20-period Donchian high on
above-average volume while the 4h trend is bullish (EMA alignment + ADX).
This is a fundamentally different entry mechanism from the rejected
trend_regime_parent (ema_rsi_adx_4h) and volatility_squeeze_breakout
(BB squeeze) families.

This artifact is a falsifiable hypothesis, not a live-ready strategy.
"""

from pandas import DataFrame
import talib.abstract as ta

from freqtrade.strategy import IStrategy, informative


class DonchianBreakoutBNBV1(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1h"
    can_short = False
    process_only_new_candles = True
    startup_candle_count = 240

    # Exit rules: protect capital, let winners run
    minimal_roi = {
        "0": 0.040,
        "720": 0.020,
        "2160": 0.010,
        "4320": 0.0,
    }
    stoploss = -0.05
    trailing_stop = True
    trailing_stop_positive = 0.020
    trailing_stop_positive_offset = 0.025
    trailing_only_offset_is_reached = True

    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    # ── informative 4h ──────────────────────────────────────────
    @informative("4h")
    def populate_indicators_4h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        return dataframe

    # ── 1h indicators ───────────────────────────────────────────
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Donchian channels
        dataframe["dc_high"] = dataframe["high"].rolling(20).max().shift(1)
        dataframe["dc_low"] = dataframe["low"].rolling(20).min().shift(1)
        dataframe["dc_mid"] = (dataframe["dc_high"] + dataframe["dc_low"]) / 2

        # Trend (1h)
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)

        # Volume
        dataframe["volume_ma_20"] = dataframe["volume"].rolling(20).mean().shift(1)
        dataframe["volume_ratio"] = (
            dataframe["volume"] / dataframe["volume_ma_20"].replace(0, float("nan"))
        )

        # ATR for risk sizing
        dataframe["atr_14"] = ta.ATR(dataframe, timeperiod=14)

        return dataframe

    # ── entry signals ───────────────────────────────────────────
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Donchian breakout: close > prior 20-period high
        breakout_up = dataframe["close"] > dataframe["dc_high"]

        # Volume confirmation: above average
        volume_ok = dataframe["volume_ratio"] > 1.2

        # 1h trend: EMA aligned + ADX confirming
        trend_1h = (
            (dataframe["ema_20"] > dataframe["ema_50"])
            & (dataframe["adx"] > 22)
        )

        # 4h trend confirmation
        trend_4h = (
            (dataframe["ema_20_4h"] > dataframe["ema_50_4h"])
            & (dataframe["adx_4h"] > 18)
        )

        dataframe.loc[
            breakout_up
            & volume_ok
            & trend_1h
            & trend_4h
            & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "donchian_breakout_vol_1h_4h")

        return dataframe

    # ── exit signals ────────────────────────────────────────────
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Exit when price falls below Donchian mid (breakout failed)
        breakdown = dataframe["close"] < dataframe["dc_mid"]

        # Exit when 1h trend reverses
        trend_lost = (
            (dataframe["ema_20"] < dataframe["ema_50"])
            & (dataframe["adx"] < 18)
        )

        dataframe.loc[
            breakdown & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "donchian_breakdown")

        dataframe.loc[
            trend_lost & ~breakdown & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "trend_failure_1h")

        return dataframe
