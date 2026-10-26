#!/usr/bin/env python3
"""Fixed 48-candle, offline Freqtrade engine portability backtest. Not field adoption.

The real Backtesting/strategy/wallet/order engine executes. Only the exchange's
public market/precision boundary is a deterministic stub, following upstream's
backtesting fixtures. No Backtesting method, strategy signal, trade or result is
mocked. This checks Linux ABI/core portability, not futures/data/profit validity.
"""
from pathlib import Path
from unittest.mock import MagicMock
from datetime import datetime,timezone
import json,hashlib,platform,tempfile,sys,time,resource,argparse,site

def main():
 a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);v=a.parse_args()
 if platform.system()!='Linux':raise RuntimeError('Linux fixture required; Mini ARM64 adoption remains untested')
 # The pinned upstream Dockerfile installs dependencies as ftuser with --user.
 # Keep -I and add only that read-only image path, never the runner HOME site.
 deps=Path('/home/ftuser/.local/lib')/f'python{sys.version_info.major}.{sys.version_info.minor}'/'site-packages'
 if not deps.is_dir():raise RuntimeError('fixed official image dependency path missing')
 site.addsitedir(str(deps))
 import pandas as pd
 import freqtrade
 from freqtrade.optimize.backtesting import Backtesting
 from freqtrade.exchange import Exchange
 from freqtrade.enums import RunMode,TradingMode,MarginMode,CandleType
 if freqtrade.__version__!='2026.9':raise RuntimeError('fixed Freqtrade version mismatch')
 pair='ETH/USDT';exchange=MagicMock(spec=Exchange)
 market={'symbol':pair,'base':'ETH','quote':'USDT','active':True,'spot':True,'swap':False,'type':'spot','contract':False,'contractSize':1.0,'precision':{'amount':6,'price':4},'limits':{'amount':{'min':0.000001,'max':100000},'cost':{'min':1.0,'max':1000000}}}
 exchange.id='binance';exchange.name='Binance';exchange.precisionMode=2;exchange.precision_mode_price=2;exchange.markets={pair:market}
 for method,result in {'get_markets':{pair:market},'market_is_tradable':True,'get_fee':0.001,'get_precision_price':4,'get_precision_amount':6,'get_pair_base_currency':'ETH','get_pair_quote_currency':'USDT','get_contract_size':1.0,'get_min_pair_stake_amount':1.0,'get_max_pair_stake_amount':1000000.0,'get_max_leverage':1.0,'get_proxy_coin':'USDT','exchange_has':False}.items():getattr(exchange,method).return_value=result
 exchange.get_option.side_effect=lambda name,default=None:default
 with tempfile.TemporaryDirectory(prefix='qf-keyless-engine-')as temp:
  root=Path(temp);strategy_dir=Path(__file__).resolve().parent/'fixtures/r44'
  cfg={'max_open_trades':1,'stake_currency':'USDT','stake_amount':20,'dry_run':True,'dry_run_wallet':1000,'tradable_balance_ratio':0.99,'timeframe':'5m','minimal_roi':{'0':100.0},'stoploss':-0.5,'fee':0.001,'cancel_open_orders_on_exit':False,'unfilledtimeout':{'entry':10,'exit':10},'entry_pricing':{'price_side':'same','use_order_book':False,'order_book_top':1,'price_last_balance':0.0,'check_depth_of_market':{'enabled':False,'bids_to_ask_delta':1}},'exit_pricing':{'price_side':'same','use_order_book':False,'order_book_top':1},'exchange':{'name':'binance','key':'','secret':'','enable_ws':False,'pair_whitelist':[pair],'pair_blacklist':[]},'pairlists':[{'method':'StaticPairList'}],'telegram':{'enabled':False},'datadir':root/'data','user_data_dir':root,'db_url':'sqlite://','strategy':'PortabilityPulse','strategy_path':str(strategy_dir),'disableparamexport':True,'internals':{},'export':'none','dataformat_ohlcv':'feather','dataformat_trades':'feather','runmode':RunMode.BACKTEST,'trading_mode':TradingMode.SPOT,'margin_mode':MarginMode.NONE,'candle_type_def':CandleType.SPOT,'original_config':{}}
  dates=pd.date_range('2026-01-01T00:00:00Z',periods=48,freq='5min');frame=pd.DataFrame({'date':dates,'open':[100.0]*48,'high':[101.0]*48,'low':[99.0]*48,'close':[100.0]*48,'volume':[1000.0]*48})
  start=time.monotonic();bt=Backtesting(cfg,exchange=exchange)
  try:
   bt._set_strategy(bt.strategylist[0]);processed=bt.strategy.advise_all_indicators({pair:frame});result=bt.backtest(processed,dates[0].to_pydatetime(),dates[-1].to_pydatetime());trades=result['results']
   if len(trades)<2 or trades['is_open'].any():raise AssertionError('real engine did not close two synthetic rounds')
   if not ((trades['fee_open']==0.001).all()and(trades['fee_close']==0.001).all()):raise AssertionError('frozen engine fee not applied')
   rows=trades[['pair','open_date','close_date','fee_open','fee_close','profit_abs','is_open']].to_json(orient='records',date_format='iso')
   receipt={'schema_version':1,'kind':'LINUX_FIXED_ENGINE_PORTABILITY_ONLY','engine_version':freqtrade.__version__,'expected_upstream_source_commit':'1f394eaebc2f46a83d26971388628707802f8602','image_source_commit_independently_verified':False,'machine':platform.machine(),'started_result_at_utc':datetime.now(timezone.utc).isoformat(),'candles':48,'input_kind':'SYNTHETIC_SPOT_NOT_MARKET_HISTORY','trades':len(trades),'closed':int((~trades['is_open']).sum()),'trades_sha256':hashlib.sha256(rows.encode()).hexdigest(),'strategy_sha256':hashlib.sha256((strategy_dir/'PortabilityPulse.py').read_bytes()).hexdigest(),'wall_seconds':time.monotonic()-start,'maxrss_kib_linux':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'trading_keys_present':False,'network_expected':'DOCKER_NETWORK_NONE','production_results':0,'mini_arrived_or_adopted':False}
  finally:bt.cleanup()
 raw=(json.dumps(receipt,sort_keys=True)+'\n').encode()
 if len(raw)>50000:raise AssertionError('bounded receipt')
 v.output.parent.mkdir(parents=True,exist_ok=True);v.output.write_bytes(raw);print(raw.decode(),end='')
 return 0
if __name__=='__main__':raise SystemExit(main())
