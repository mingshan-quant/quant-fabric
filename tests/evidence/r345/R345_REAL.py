import asyncio,json,resource,time
from pathlib import Path
from types import MethodType,SimpleNamespace
import ccxt
from freqtrade.enums import CandleType,TradingMode
from freqtrade.exchange import Exchange
from freqtrade.exchange.binance import Binance
from executor.account_native_ordinary import _observe_closed_flow
from executor.account_native_client import h

root=Path('/tmp');source=json.loads((root/'current/CURRENT_SOURCES_RO.json').read_bytes())
summary=json.loads((root/'capture/R333_SUMMARY.json').read_bytes());boundary=summary['boundary']
pairs=sorted({p for v in source['members'] for p in v['rule']['pairs']}); assert len(pairs)==30
def path(pair,long):
 symbol=pair.replace('/','').replace(':USDT','')
 return (root/'capture'/('R333_676.json' if long else 'R333_499.json') if symbol=='ETHUSDT'
         else root/('multi' if long else 'short')/(symbol+'.json'))
async def collect(long,offset=10000):
 api=ccxt.binanceusdm();api.markets={p:{'symbol':p,'id':p.replace('/','').replace(':USDT',''),
  'linear':True,'swap':True,'settle':'USDT'} for p in pairs}
 calls=[]
 async def fetch(pair,timeframe,since,limit,params):
  raw=json.loads(path(pair,long).read_bytes());calls.append((pair,limit));return api.parse_ohlcvs(raw,api.markets[pair],timeframe,since,limit,False)
 api.fetch_ohlcv=fetch
 sdk=SimpleNamespace(name='Binance',trading_mode=TradingMode.FUTURES,combine_ft_has=Binance.combine_ft_has,
   _api_async=api,_ohlcv_late_candle_grace_ms=5000,_klines={},_pairs_last_poll_time={},_pairs_last_refresh_time={},
   _config={'candle_type_def':CandleType.FUTURES},_startup_candle_count=0,
   features=lambda *args:500,_drop_incomplete_candle=lambda *args:True)
 Exchange.build_ft_has(sdk,{'_ft_has_params':{'ohlcv_candle_limit':676}} if long else {})
 for name in ('ohlcv_candle_limit','_async_get_candle_history','_process_ohlcv_df','_candle_is_final','_ohlcv_candle_grace_ms'):
  setattr(sdk,name,MethodType(getattr(Exchange,name),sdk))
 _,candles,panel,_=_observe_closed_flow(sdk,pairs,60,lambda:boundary+offset,capture_candles=True,legacy_limit=499 if long else None)
 for pair in pairs:
  found=await sdk._async_get_candle_history(pair,'1h',CandleType.FUTURES,None)
  sdk._process_ohlcv_df(pair,'1h',CandleType.FUTURES,found[3],True,found[4],boundary+offset)
 return {'calls':calls,'candles':candles(boundary),'panel':panel(boundary),
         'legacy':candles.legacy(boundary,pairs) if long else None}
start=time.monotonic();cpu=time.process_time();a=asyncio.run(collect(False));b=asyncio.run(collect(True));early=asyncio.run(collect(True,1000))
assert len(a['calls'])==len(b['calls'])==30 and all(v==499 for _,v in a['calls']) and all(v==676 for _,v in b['calls'])
assert b['legacy'] is not None and all(a['candles'][p]==b['legacy']['prices'][p] for p in pairs)
assert all(a['panel'][p]==b['legacy']['panels'][p] for p in pairs) and early['legacy'] is None
print(json.dumps({'pairs':len(pairs),'same_prices':True,'same_panels':True,'early_grace_rejected':True,
 'short_calls':len(a['calls']),'long_calls':len(b['calls']),'prices_sha256':h(dict(a['candles'])),
 'panel_sha256':h(dict(a['panel'])),'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,
 'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
