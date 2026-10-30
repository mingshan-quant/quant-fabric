"""QF_THIN frozen regression strategy (generated R40-existing-is-cross-v1).

Derived from the existing Strategy005.py sample (read-only source):
    ema_fast / ema_slow crossover, long only, no shorting.
    The sample's `rsi` column is a placeholder constant (50) and is NOT used
    by entry/exit signals, so it carries no signal weight.
Variant R40Td8d2ea05ee96: ema_fast=10, ema_slow=30, minimal_roi=0.018, stoploss=-0.035
"""
from freqtrade.strategy import IStrategy
from pandas import DataFrame


class QFThinR40Td8d2ea05ee96(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    minimal_roi = {"0": 0.018}
    stoploss = -0.035
    startup_candle_count = 30
    process_only_new_candles = True

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = dataframe["close"].ewm(span=10, adjust=False).mean()
        dataframe["ema_slow"] = dataframe["close"].ewm(span=30, adjust=False).mean()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["ema_fast"] > dataframe["ema_slow"]) & (dataframe["volume"] > 0),
            "enter_long",
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["ema_fast"] < dataframe["ema_slow"]) & (dataframe["volume"] > 0),
            "exit_long",
        ] = 1
        return dataframe
