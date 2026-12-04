import asyncio,json,resource,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import MethodType,SimpleNamespace
import ccxt
from freqtrade.enums import CandleType,TradingMode
from freqtrade.exchange import Exchange
from freqtrade.exchange.binance import Binance
from executor.account_native_ordinary import _observe_closed_flow,ClosedRuleMarket
PAIR='ETH/USDT:USDT'; H=3600000
raw=json.loads(Path('/tmp/evidence/R168_ETHUSDT_single.json').read_bytes())['result']
boundary=raw[-1][0]+H
older=list(raw[0]);older[0]-=H;older[6]-=H
forming=list(raw[-1]);forming[0]=boundary;forming[6]=boundary+H-1
async def run(limit,forming_tail):
 api=ccxt.binanceusdm();api.markets={PAIR:{'symbol':PAIR,'id':'ETHUSDT','linear':True,'swap':True,'settle':'USDT'}}
 calls=[];source=[older]+raw+([forming] if forming_tail else [])
 async def fetch(pair,timeframe,since,limit,params):
  selected=source[-limit:];calls.append({'limit':limit,'tail':selected[-1][0],'count':len(selected)})
  return api.parse_ohlcvs(selected,api.markets[pair],timeframe,since,None,False)
 api.fetch_ohlcv=fetch
 sdk=SimpleNamespace(name='Binance',trading_mode=TradingMode.FUTURES,combine_ft_has=Binance.combine_ft_has,
   _api_async=api,_ohlcv_late_candle_grace_ms=5000,_klines={},_pairs_last_poll_time={},_pairs_last_refresh_time={},
   _config={'candle_type_def':CandleType.FUTURES},_startup_candle_count=0,
   features=lambda *args:500,_drop_incomplete_candle=lambda *args:True)
 Exchange.build_ft_has(sdk,{'_ft_has_params':{'ohlcv_candle_limit':limit}} if limit!=499 else {})
 for name in ('ohlcv_candle_limit','_async_get_candle_history','_process_ohlcv_df','_candle_is_final','_ohlcv_candle_grace_ms'):
  setattr(sdk,name,MethodType(getattr(Exchange,name),sdk))
 _,candles,_,_=_observe_closed_flow(sdk,[PAIR],60,lambda:boundary+10000,capture_candles=True)
 result=await sdk._async_get_candle_history(PAIR,'1h',CandleType.FUTURES,None)
 frame=sdk._process_ohlcv_df(PAIR,'1h',CandleType.FUTURES,result[3],True,result[4],boundary+10000)
 witnessed=candles(boundary);provider=SimpleNamespace(ohlcv=lambda *args,**kw:frame)
 # Prototype: the short original request is a suffix of this exact response.
 closed_in_old_suffix=sum(row[0]<boundary for row in result[3][-499:])
 market=ClosedRuleMarket(provider,witnessed,[PAIR],'1h',datetime.fromtimestamp(boundary/1000,timezone.utc),timedelta(hours=1),CandleType.FUTURES,window_rows=closed_in_old_suffix)
 return {'calls':calls,'closed_rows':len(witnessed[PAIR]),'projected_rows':market.rows,'projected_hash':market.sha256}
start=time.monotonic();cpu=time.process_time();out={}
for tail in (True,False):
 a=asyncio.run(run(499,tail));b=asyncio.run(run(676,tail))
 out['forming' if tail else 'closed_only']={'base':a,'long':b,'same':a['projected_hash']==b['projected_hash']}
out['resources']={'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
print(json.dumps(out,sort_keys=True))
assert all(out[k]['same'] and out[k]['long']['closed_rows']>=675 for k in ('forming','closed_only'))
