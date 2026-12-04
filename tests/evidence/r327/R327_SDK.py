import asyncio,json,resource,time
from datetime import datetime,timezone
from pathlib import Path
from types import MethodType,SimpleNamespace
import ccxt
from freqtrade.enums import CandleType
from freqtrade.exchange import Exchange
from executor.account_native_ordinary import _observe_closed_flow,ClosedRuleMarket
PAIR='ETH/USDT:USDT'; H=3600000
raw=json.loads(Path('/tmp/evidence/R168_ETHUSDT_single.json').read_bytes())['result']
boundary=raw[-1][0]+H; assert len(raw)==675
forming=list(raw[-1]);forming[0]=boundary;forming[6]=boundary+H-1
clock=lambda:boundary+10000
async def one(limit):
 api=ccxt.binanceusdm();api.markets={PAIR:{'symbol':PAIR,'id':'ETHUSDT','linear':True,'swap':True,'settle':'USDT'}}
 calls=[]
 async def fetch(pair,timeframe,since,limit,params):
  calls.append({'pair':pair,'timeframe':timeframe,'since':since,'limit':limit})
  data=(raw+[forming])[-limit:]
  return api.parse_ohlcvs(data,api.markets[pair],timeframe,since,None,False)
 api.fetch_ohlcv=fetch
 sdk=SimpleNamespace(name='Binance',_api_async=api,_ft_has={'ohlcv_candle_limit':limit},
   _ohlcv_late_candle_grace_ms=5000,_klines={},_pairs_last_poll_time={},_pairs_last_refresh_time={},
   _config={'candle_type_def':CandleType.FUTURES},_startup_candle_count=0,
   features=lambda *args:500,_drop_incomplete_candle=lambda *args:True)
 for name in ('ohlcv_candle_limit','_async_get_candle_history','_process_ohlcv_df','_candle_is_final','_ohlcv_candle_grace_ms'):
  setattr(sdk,name,MethodType(getattr(Exchange,name),sdk))
 _,candles,_,hist=_observe_closed_flow(sdk,[PAIR],60,clock,capture_candles=True)
 found=await sdk._async_get_candle_history(PAIR,'1h',CandleType.FUTURES,None)
 frame=sdk._process_ohlcv_df(PAIR,'1h',CandleType.FUTURES,found[3],True,found[4],clock())
 witness=candles(boundary)
 provider=SimpleNamespace(ohlcv=lambda *args,**kw:frame)
 bd=datetime.fromtimestamp(boundary/1000,timezone.utc)
 from datetime import timedelta
 full=ClosedRuleMarket(provider,witness,[PAIR],'1h',bd,timedelta(hours=1),CandleType.FUTURES)
 short=ClosedRuleMarket(provider,witness,[PAIR],'1h',bd,timedelta(hours=1),CandleType.FUTURES,window_rows=499)
 return {'calls':calls,'cache_rows':len(frame),'witness_rows':len(witness[PAIR]),'full_rows':full.rows,'short_rows':short.rows,
         'short_sha256':short.sha256,'full_sha256':full.sha256}
if __name__=='__main__':
 start=time.monotonic();cpu=time.process_time();a=asyncio.run(one(500));b=asyncio.run(one(676))
 print(json.dumps({'native_500':a,'native_676':b,'short_equal':a['short_sha256']==b['short_sha256'],
  'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
 assert a['cache_rows']==499 and b['cache_rows']==675 and a['short_sha256']==b['short_sha256']
