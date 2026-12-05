import base64,hashlib,json,resource,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
import ccxt,pandas as pd
from freqtrade.enums import CandleType
from executor.account_native_ordinary import ClosedRuleMarket,closed_flow_rows,closed_panel_rows
import test_live_rule_exit_evaluation as f
from executor.account_native_client import h

x=json.loads(Path('/tmp/current/CURRENT_SOURCES_RO.json').read_bytes())
meta=json.loads(Path('/tmp/capture/R333_SUMMARY.json').read_bytes());boundary=meta['boundary']
bd=datetime.fromtimestamp(boundary/1000,timezone.utc);f.BOUNDARY=bd
pairs=sorted({p for v in x['members'] for p in v['rule']['pairs']});api=ccxt.binanceusdm()
raws={}
for p in pairs:
 symbol=p.replace('/','').replace(':USDT','')
 path=Path('/tmp/capture/R333_676.json') if symbol=='ETHUSDT' else Path('/tmp/multi',symbol+'.json')
 rows=json.loads(path.read_bytes());raws[p]=[row for row in rows if row[0]<boundary]
parsed={p:api.parse_ohlcvs(rows,None,'1h') for p,rows in raws.items()}
assert all(len(v)==675 and v[-1][0]+3600000==boundary for v in parsed.values())
flows={p:closed_flow_rows(raws[p],parsed[p],boundary) for p in pairs};panels={p:closed_panel_rows(raws[p],parsed[p],boundary) for p in pairs}
assert all(flows.values()) and all(panels.values())
original=json.loads(Path('/tmp/evidence/R145_HUB_SIGNED_EXIT_INPUT_RO.json').read_bytes())
src=base64.b64decode(original['originals']['strategy.py']['data'],validate=True)
assert hashlib.sha256(src).hexdigest()==original['originals']['strategy.py']['sha256']
f.LiveRuleExitEvaluation.setUpClass()
def run(case):
 t=f.LiveRuleExitEvaluation('test_extended_history_cannot_change_a_short_rule_signal');t.setUp()
 t.binding['pairs']=pairs;t.worker.binding['pairs']=pairs;t.revision['rules']=[member['rule'] for member in x['members']]
 for member in x['members']:
  for item in member['files'].values():
   raw=base64.b64decode(item['base64'],validate=True);assert hashlib.sha256(raw).hexdigest()==item['sha256']
   blob=t.blobs/(item['sha256']+'.blob')
   if blob.exists():assert blob.read_bytes()==raw
   else:blob.write_bytes(raw);blob.chmod(0o444)
 candidate=t.member('d'*64,'RegisteredWarmup',False,bd+timedelta(hours=1))
 candidate['strategy_class']='QFFrozenReturnCostProbe';candidate['strategy_sha256']=hashlib.sha256(src).hexdigest()
 blob=t.blobs/(candidate['strategy_sha256']+'.blob');blob.write_bytes(src);blob.chmod(0o444)
 if case!='A':t.revision['rules'].append(candidate)
 n=498 if case=='A' else 675
 frames={p:pd.DataFrame([(datetime.fromtimestamp(a[0]/1000,timezone.utc),*a[1:]) for a in parsed[p][-n:]],columns=['date','open','high','low','close','volume']) for p in pairs}
 witness={p:parsed[p][-n:] for p in pairs}
 t.bot.dataprovider.ohlcv=lambda pair,*args,**kw:frames[pair]
 t.bot._qf_closed_candle_snapshot=lambda _:witness
 t.bot._qf_closed_flow_snapshot=lambda _:flows
 t.bot._qf_closed_panel_snapshot=lambda _:{p:panels[p][-n:] for p in pairs}
 t.publish(None); prior=t.evaluator._signals
 if case=='C':
  short=ClosedRuleMarket(t.bot.dataprovider,witness,pairs,'1h',bd,timedelta(hours=1),CandleType.FUTURES,window_rows=498)
  def prototype(source,files,mkt,now,boundary,interval,flow,*,exit_only,panel=None):
   if source['package_sha256']!='d'*64:
    return prior(source,files,short,now,boundary,interval,flow,exit_only=exit_only,panel=lambda _:{p:panels[p][-498:] for p in pairs})
   return prior(source,files,mkt,now,boundary,interval,flow,exit_only=exit_only,panel=panel)
  t.evaluator._signals=prototype
 frames_seen=[];entry=t.strategy_type.get_entry_signal
 def record(strategy,*args,**kwargs):
  if type(strategy).__name__=='QFFrozenReturnCostProbe':frames_seen.append(hashlib.sha256(args[2].to_csv(index=False).encode()).hexdigest())
  return entry(strategy,*args,**kwargs)
 try:
  with patch.object(t.strategy_type,'get_entry_signal',record):status=t.evaluator.evaluate(t.bot,t.revision,h(t.revision),t.revision['rules'])
  receipt=json.loads(t.receipt.read_bytes());result={'status':status['state'],'rules':receipt['rules'],'candidate_frames':frames_seen}
 except Exception as e:result={'error':type(e).__name__+': '+str(e)}
 t.doCleanups();return result
start=time.monotonic();cpu=time.process_time();out={c:run(c) for c in 'ABC'}
if all('rules' in out[c] for c in 'ABC'):
 out['comparison']={'old_AC_equal':out['A']['rules']==out['C']['rules'][:6],
   'old_AB_equal':out['A']['rules']==out['B']['rules'][:6],
   'candidate_BC_frame_equal':out['B']['candidate_frames']==out['C']['candidate_frames'],
   'candidate_BC_signals_equal':out['B']['rules'][6]['signals']==out['C']['rules'][6]['signals']}
from executor.account_native_ordinary import merge_closed_candle_pages
e=raws['ETH/USDT:USDT']; older=e[:500]; recent=e[-499:]
merged=merge_closed_candle_pages(older,api.parse_ohlcvs(older,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),boundary)
out['prefetch_reconstructed_same']=[list(v) for v in merged]==parsed['ETH/USDT:USDT']
out['resources']={'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
out['scope']={'revision':x['revision_sha256'],'actual_pair_count':30,'copied_eth_pair_count':0,'candidate_historical':True,'prototype':True}
print(json.dumps(out,sort_keys=True))
