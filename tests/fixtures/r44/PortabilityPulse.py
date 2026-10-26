"""Synthetic, keyless spot engine ABI fixture; not an economic strategy or production package."""
from freqtrade.strategy import IStrategy
class PortabilityPulse(IStrategy):
 INTERFACE_VERSION=3
 timeframe='5m'
 minimal_roi={'0':100.0}
 stoploss=-0.5
 startup_candle_count=1
 can_short=False
 process_only_new_candles=True
 def populate_indicators(self,dataframe,metadata):return dataframe
 def populate_entry_trend(self,dataframe,metadata):
  slot=(dataframe['date'].dt.hour*12+dataframe['date'].dt.minute//5)%12
  dataframe.loc[slot==1,['enter_long','enter_tag']]=(1,'SYNTHETIC_ABI_ONLY')
  return dataframe
 def populate_exit_trend(self,dataframe,metadata):
  slot=(dataframe['date'].dt.hour*12+dataframe['date'].dt.minute//5)%12
  dataframe.loc[slot==4,['exit_long','exit_tag']]=(1,'SYNTHETIC_ABI_ONLY')
  return dataframe
