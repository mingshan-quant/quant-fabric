"""Research-only BNB residual-momentum hypothesis; never live authorized."""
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
