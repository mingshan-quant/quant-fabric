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
boundary=raw[-1][0]+H; assert len(raw)==675
new_closed=list(raw[-1]);new_closed[0]=boundary;new_closed[6]=boundary+H-1
forming=list(new_closed);forming[0]+=H;forming[6]+=H
async def one(override):
 api=ccxt.binanceusdm();api.markets={PAIR:{'symbol':PAIR,'id':'ETHUSDT','linear':True,'swap':True,'settle':'USDT'}}
 calls=[];now=[boundary+10000];data=[raw+[new_closed]]
 async def fetch(pair,timeframe,since,limit,params):
  calls.append({'pair':pair,'timeframe':timeframe,'since':since,'limit':limit})
  return api.parse_ohlcvs(data[0][-limit:],api.markets[pair],timeframe,since,None,False)
 api.fetch_ohlcv=fetch
 sdk=SimpleNamespace(name='Binance',trading_mode=TradingMode.FUTURES,combine_ft_has=Binance.combine_ft_has,
   _api_async=api,_ohlcv_late_candle_grace_ms=5000,_klines={},_pairs_last_poll_time={},_pairs_last_refresh_time={},
   _config={'candle_type_def':CandleType.FUTURES},_startup_candle_count=0,
   features=lambda *args:500,_drop_incomplete_candle=lambda *args:True)
 Exchange.build_ft_has(sdk,{'_ft_has_params':{'ohlcv_candle_limit':override}} if override else {})
 for name in ('ohlcv_candle_limit','_async_get_candle_history','_process_ohlcv_df','_candle_is_final','_ohlcv_candle_grace_ms'):
  setattr(sdk,name,MethodType(getattr(Exchange,name),sdk))
 _,candles,_,_=_observe_closed_flow(sdk,[PAIR],60,lambda:now[0],capture_candles=True)
 rounds=[]
 for i in range(2):
  if i:now[0]=boundary+H+10000;data[0]=raw+[new_closed,forming]
  b=boundary+i*H
  found=await sdk._async_get_candle_history(PAIR,'1h',CandleType.FUTURES,None)
  frame=sdk._process_ohlcv_df(PAIR,'1h',CandleType.FUTURES,found[3],True,found[4],now[0])
  witness=candles(b);provider=SimpleNamespace(ohlcv=lambda *args,**kw:frame)
  print('DEBUG',override,i,'calls',calls,'ft_has_limit',sdk._ft_has.get('ohlcv_candle_limit'),'per_timeframe',sdk._ft_has.get('ohlcv_candle_limit_per_timeframe'),'cache',len(frame),'witness',len(witness[PAIR]),'first',str(frame['date'].iloc[0]),str(witness[PAIR][0][0]),flush=True)
  market=ClosedRuleMarket(provider,witness,[PAIR],'1h',datetime.fromtimestamp(b/1000,timezone.utc),timedelta(hours=1),CandleType.FUTURES,window_rows=498)
  rounds.append({'cache_rows':len(frame),'witness_rows':len(witness[PAIR]),'short_rows':market.rows,'short_sha256':market.sha256})
 return {'effective_limit':sdk.ohlcv_candle_limit('1h',CandleType.FUTURES),'calls':calls,'rounds':rounds}
start=time.monotonic();cpu=time.process_time();a=asyncio.run(one(None));b=asyncio.run(one(676))
out={'default':a,'override':b,'round_short_equal':[a['rounds'][i]['short_sha256']==b['rounds'][i]['short_sha256'] for i in range(2)],
     'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
print(json.dumps(out,sort_keys=True))
assert [x['limit'] for x in a['calls']]==[499,499] and [x['limit'] for x in b['calls']]==[676,676]
assert [x['witness_rows'] for x in a['rounds']]==[498,498] and [x['witness_rows'] for x in b['rounds']]==[675,675]
assert all(out['round_short_equal'])
