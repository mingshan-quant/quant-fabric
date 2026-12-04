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
 sdk.klines=lambda key,copy=False:sdk._klines[key]
 flow,candles,panel,_=_observe_closed_flow(sdk,pairs,60,lambda:boundary+offset,capture_candles=True,legacy_limit=499 if long else None)
 for pair in pairs:
  found=await sdk._async_get_candle_history(pair,'1h',CandleType.FUTURES,None)
  sdk._process_ohlcv_df(pair,'1h',CandleType.FUTURES,found[3],True,found[4],boundary+offset)
 return {'calls':calls,'candles':candles,'panel':panel,'flow':flow,'sdk':sdk}

import base64,hashlib
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import test_live_rule_exit_evaluation as f
from executor.account_native_client import h
from executor.account_native_ordinary import ClosedRuleMarket
bd=datetime.fromtimestamp(boundary/1000,timezone.utc);f.BOUNDARY=bd
original=json.loads((root/'evidence/R145_HUB_SIGNED_EXIT_INPUT_RO.json').read_bytes())
strategy=base64.b64decode(original['originals']['strategy.py']['data'],validate=True)
assert hashlib.sha256(strategy).hexdigest()==original['originals']['strategy.py']['sha256']
f.LiveRuleExitEvaluation.setUpClass()
def evaluate(case,observed):
 t=f.LiveRuleExitEvaluation('test_extended_history_cannot_change_a_short_rule_signal');t.setUp()
 t.binding['pairs']=pairs;t.worker.binding['pairs']=pairs;t.revision['rules']=[v['rule'] for v in source['members']]
 for member in source['members']:
  for item in member['files'].values():
   raw=base64.b64decode(item['base64'],validate=True);assert hashlib.sha256(raw).hexdigest()==item['sha256']
   blob=t.blobs/(item['sha256']+'.blob')
   if blob.exists():assert blob.read_bytes()==raw
   else:blob.write_bytes(raw);blob.chmod(0o444)
 candidate=t.member('d'*64,'RegisteredWarmup',False,bd+timedelta(hours=1))
 candidate['strategy_class']='QFFrozenReturnCostProbe';candidate['strategy_sha256']=hashlib.sha256(strategy).hexdigest()
 blob=t.blobs/(candidate['strategy_sha256']+'.blob');blob.write_bytes(strategy);blob.chmod(0o444)
 if case!='A':t.revision['rules'].append(candidate)
 t.bot.dataprovider.ohlcv=lambda pair,*args,**kw:observed['sdk']._klines[(pair,'1h',CandleType.FUTURES)]
 t.bot._qf_closed_candle_snapshot=observed['candles'];t.bot._qf_closed_panel_snapshot=observed['panel']
 t.bot._qf_closed_flow_snapshot=observed['flow'];t.publish(None)
 prior=t.evaluator._signals
 if case=='B':
  def prototype(source,files,mkt,now,boundary_dt,interval,flow,*,exit_only,panel=None):
   if source['package_sha256']!='d'*64:
    wanted=source['pairs'];proof=observed['candles'].legacy(boundary,wanted)
    assert proof is not None
    short=ClosedRuleMarket(t.bot.dataprovider,proof['prices'],wanted,'1h',bd,timedelta(hours=1),CandleType.FUTURES)
    return prior(source,files,short,now,boundary_dt,interval,flow,exit_only=exit_only,panel=lambda _:proof['panels'])
   return prior(source,files,mkt,now,boundary_dt,interval,flow,exit_only=exit_only,panel=panel)
  t.evaluator._signals=prototype
 frames=[];orig=t.strategy_type.get_entry_signal
 def record(strategy,*args,**kwargs):
  if type(strategy).__name__=='QFFrozenReturnCostProbe':frames.append(hashlib.sha256(args[2].to_csv(index=False).encode()).hexdigest())
  return orig(strategy,*args,**kwargs)
 with patch.object(t.strategy_type,'get_entry_signal',record):
  status=t.evaluator.evaluate(t.bot,t.revision,h(t.revision),t.revision['rules'])
 result={'status':status['state'],'rules':json.loads(t.receipt.read_bytes())['rules'],'candidate_frames':frames}
 t.doCleanups();return result
start=time.monotonic();cpu=time.process_time()
short=asyncio.run(collect(False));long=asyncio.run(collect(True))
out={key:evaluate(key,obs) for key,obs in (('A',short),('B',long),('C',long))}
out['comparison']={'old_AB_equal':out['A']['rules']==out['B']['rules'][:6],
 'old_AC_equal':out['A']['rules']==out['C']['rules'][:6],
 'candidate_BC_frame_equal':out['B']['candidate_frames']==out['C']['candidate_frames'],
 'candidate_BC_signals_equal':out['B']['rules'][6]['signals']==out['C']['rules'][6]['signals']}
out['resources']={'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
print(json.dumps(out,sort_keys=True))
assert out['comparison']['old_AB_equal'] and out['comparison']['candidate_BC_frame_equal'] and out['comparison']['candidate_BC_signals_equal']
