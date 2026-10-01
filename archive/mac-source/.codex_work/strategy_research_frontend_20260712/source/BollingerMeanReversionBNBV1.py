"""Research-only BNB futures strategy-family candidate.

Novelty: Bollinger Band mean reversion with RSI oversold confirmation and
4h trend filter.  Enters when price touches below the lower Bollinger Band
on 1h while RSI < 35 (oversold) and the 4h trend is NOT strongly bearish
(preventing knife-catching).  This provides a fundamentally different entry
mechanism from the trend-following families (Donchian breakout / QFMatrix)
and the volatility-compression family (squeeze breakout).

This artifact is a falsifiable hypothesis, not a live-ready strategy.
"""

from pandas import DataFrame
import talib.abstract as ta

from freqtrade.strategy import IStrategy, informative


class BollingerMeanReversionBNBV1(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "1h"
    can_short = False
    process_only_new_candles = True
    startup_candle_count = 240

    # Tighter exits for mean reversion (capture snap-backs)
    minimal_roi = {
        "0": 0.030,
        "360": 0.015,
        "720": 0.0,
    }
    stoploss = -0.04
    trailing_stop = True
    trailing_stop_positive = 0.010
    trailing_stop_positive_offset = 0.015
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
        # Bollinger Bands
        bands = ta.BBANDS(dataframe, timeperiod=20, nbdevup=2.0, nbdevdn=2.0)
        dataframe["bb_lower"] = bands["lowerband"]
        dataframe["bb_middle"] = bands["middleband"]
        dataframe["bb_upper"] = bands["upperband"]

        # RSI for oversold/overbought
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)

        # Trend (1h)
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)

        # Volume (avoid low-liquidity entries)
        dataframe["volume_ma_20"] = dataframe["volume"].rolling(20).mean().shift(1)

        # BB width percentile (avoid entering during extreme compression)
        dataframe["bb_width"] = (
            (dataframe["bb_upper"] - dataframe["bb_lower"])
            / dataframe["bb_middle"].replace(0, float("nan"))
        )
        dataframe["bb_width_median"] = (
            dataframe["bb_width"].rolling(100, min_periods=50).median().shift(1)
        )

        return dataframe

    # ── entry signals ───────────────────────────────────────────
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Price at/below lower BB (mean reversion trigger)
        at_lower_band = dataframe["close"] <= dataframe["bb_lower"] * 1.005

        # RSI oversold
        rsi_oversold = dataframe["rsi"] < 35

        # 4h trend: NOT strongly bearish (avoid catching falling knives)
        # Allow: neutral, mildly bearish, or bullish
        trend_4h_not_crashing = (
            (dataframe["ema_20_4h"] > dataframe["ema_50_4h"] * 0.97)
            | (dataframe["adx_4h"] < 25)
        )

        # Volume: above average (real interest)
        volume_ok = dataframe["volume"] > dataframe["volume_ma_20"]

        # BB width: not extremely compressed (normal volatility)
        width_ok = dataframe["bb_width"] >= dataframe["bb_width_median"] * 0.3

        dataframe.loc[
            at_lower_band
            & rsi_oversold
            & trend_4h_not_crashing
            & volume_ok
            & width_ok
            & (dataframe["volume"] > 0),
            ["enter_long", "enter_tag"],
        ] = (1, "bb_mean_reversion_1h_4h")

        return dataframe

    # ── exit signals ────────────────────────────────────────────
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Exit at BB middle (mean reversion target reached)
        at_mid = dataframe["close"] >= dataframe["bb_middle"]

        # Exit if RSI overbought (momentum exhausted)
        rsi_overbought = dataframe["rsi"] > 65

        # Exit if 1h trend turns strongly bearish
        trend_crash = (
            (dataframe["ema_20"] < dataframe["ema_50"] * 0.97)
            & (dataframe["adx"] > 25)
        )

        dataframe.loc[
            (at_mid | rsi_overbought) & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "mean_reversion_target")

        dataframe.loc[
            trend_crash & ~at_mid & (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "trend_crash_exit")

        return dataframe
