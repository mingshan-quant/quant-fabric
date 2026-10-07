"""Fixed synthetic engineering fixture. No market history or trading authority."""
from freqtrade.strategy import IStrategy


class SyntheticEngineeringStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = '1h'
    can_short = True
    startup_candle_count = 4
    minimal_roi = {'0': 0.05}
    stoploss = -0.05
    process_only_new_candles = False

    def populate_indicators(self, dataframe, metadata):
        dataframe['engineering_delta'] = dataframe['close'].diff().shift(1)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe['enter_long'] = ((dataframe['engineering_delta'] > 0) & (dataframe['volume'] > 0)).astype(int)
        dataframe['enter_short'] = ((dataframe['engineering_delta'] < 0) & (dataframe['volume'] > 0)).astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe['exit_long'] = (dataframe['engineering_delta'] < 0).astype(int)
        dataframe['exit_short'] = (dataframe['engineering_delta'] > 0).astype(int)
        return dataframe
