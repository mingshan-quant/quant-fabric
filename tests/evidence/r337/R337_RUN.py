import base64,hashlib,json,resource,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
import ccxt,pandas as pd
from freqtrade.enums import CandleType
from executor.account_native_ordinary import ClosedRuleMarket,closed_flow_rows,closed_panel_rows
import test_live_rule_exit_evaluation as f
from executor.account_native_client import h
overall_start=time.monotonic();overall_cpu=time.process_time()

x=json.loads(Path('/tmp/current/CURRENT_SOURCES_RO.json').read_bytes())
meta=json.loads(Path('/tmp/capture/R333_SUMMARY.json').read_bytes());boundary=meta['boundary']
bd=datetime.fromtimestamp(boundary/1000,timezone.utc);f.BOUNDARY=bd
pairs=sorted({p for v in x['members'] for p in v['rule']['pairs']});api=ccxt.binanceusdm()
raws={};rawfull={}
for p in pairs:
 symbol=p.replace('/','').replace(':USDT','')
 path=Path('/tmp/capture/R333_676.json') if symbol=='ETHUSDT' else Path('/tmp/multi',symbol+'.json')
 rows=json.loads(path.read_bytes());rawfull[p]=rows;raws[p]=[row for row in rows if row[0]<boundary]
parsed={p:api.parse_ohlcvs(rows,None,'1h') for p,rows in raws.items()}
assert all(len(v)==675 and v[-1][0]+3600000==boundary for v in parsed.values())
from window_prototype import project
from copy import deepcopy
nativefull={p:api.parse_ohlcvs(rows,None,'1h') for p,rows in rawfull.items()}
attest={p:True for p in pairs}
projection=project(rawfull,nativefull,attest,boundary,499,pairs)
assert projection['price_rows']==498 and set(projection['pair_rows'].values())=={498}
short=json.loads(Path('/tmp/capture/R333_499.json').read_bytes())
assert rawfull['ETH/USDT:USDT'][-499:-1]==short[:-1]
negative={}
for mode in ('short','gap','duplicate','wrong_boundary','mismatch','not_final','future'):
 r=deepcopy(rawfull);n=deepcopy(nativefull);a=dict(attest);b=boundary;p=pairs[0]
 if mode=='short':r[p]=r[p][-498:];n[p]=n[p][-498:]
 elif mode=='gap':r[p][10][0]+=3600000
 elif mode=='duplicate':r[p][10][0]=r[p][9][0]
 elif mode=='wrong_boundary':b+=1
 elif mode=='mismatch':n[p][10][4]+=1
 elif mode=='not_final':a[p]=False
 elif mode=='future':r[p][-1][0]+=3600000;n[p][-1][0]+=3600000
 try:project(r,n,a,b,499,pairs)
 except ValueError as e:negative[mode]=str(e)
 else:raise AssertionError(mode+' accepted')
closed=deepcopy(rawfull);closedticks=deepcopy(nativefull);p=pairs[0];closed[p]=closed[p][:-1];closedticks[p]=closedticks[p][:-1]
mixed=project(closed,closedticks,attest,boundary,499,pairs)
assert mixed['price_rows']==498 and mixed['pair_rows'][p]==499 and len(mixed['panels'][p])==499
flows={p:closed_flow_rows(raws[p],parsed[p],boundary) for p in pairs};panels={p:closed_panel_rows(raws[p],parsed[p],boundary) for p in pairs}
actual_short={}
for pair in pairs:
 symbol=pair.replace('/','').replace(':USDT','')
 path=Path('/tmp/capture/R333_499.json') if symbol=='ETHUSDT' else Path('/tmp/short',symbol+'.json')
 actual_short[pair]=[row for row in json.loads(path.read_bytes()) if row[0]<boundary]
shortparsed={p:api.parse_ohlcvs(rows,None,'1h') for p,rows in actual_short.items()}
assert all(len(v)==498 and v[-1][0]+3600000==boundary for v in shortparsed.values())
shortflows={p:closed_flow_rows(actual_short[p],shortparsed[p],boundary) for p in pairs}
shortpanels={p:closed_panel_rows(actual_short[p],shortparsed[p],boundary) for p in pairs}
assert all(shortflows.values()) and all(shortpanels.values())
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
 selected=shortparsed if case=='A' else parsed
 frames={p:pd.DataFrame([(datetime.fromtimestamp(a[0]/1000,timezone.utc),*a[1:]) for a in selected[p][-n:]],columns=['date','open','high','low','close','volume']) for p in pairs}
 witness={p:selected[p][-n:] for p in pairs}
 t.bot.dataprovider.ohlcv=lambda pair,*args,**kw:frames[pair]
 t.bot._qf_closed_candle_snapshot=lambda _:witness
 t.bot._qf_closed_flow_snapshot=lambda _:(shortflows if case=='A' else flows)
 t.bot._qf_closed_panel_snapshot=lambda _:(shortpanels if case=='A' else {p:panels[p][-n:] for p in pairs})
 t.publish(None); prior=t.evaluator._signals
 if case=='C':
  short=ClosedRuleMarket(t.bot.dataprovider,witness,pairs,'1h',bd,timedelta(hours=1),CandleType.FUTURES,window_rows=projection['price_rows'])
  def prototype(source,files,mkt,now,boundary,interval,flow,*,exit_only,panel=None):
   if source['package_sha256']!='d'*64:
    return prior(source,files,short,now,boundary,interval,flow,exit_only=exit_only,panel=lambda _:projection['panels'])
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
out['prototype']={'price_rows':projection['price_rows'],'pair_rows':projection['pair_rows'],'negative':negative,'mixed_short_rows':mixed['price_rows'],'mixed_pair_rows':mixed['pair_rows'][p]}
out['resources']={'rule_wall':time.monotonic()-start,'rule_cpu':time.process_time()-cpu,
 'whole_wall':time.monotonic()-overall_start,'whole_cpu':time.process_time()-overall_cpu,
 'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
out['scope']={'revision':x['revision_sha256'],'actual_pair_count':30,'copied_eth_pair_count':0,'candidate_historical':True,'prototype':True}
print(json.dumps(out,sort_keys=True))
assert all('rules' in out[c] for c in 'ABC'), 'scenario_error'
assert out['comparison']['old_AC_equal'], 'old_rule_changed'
assert out['comparison']['candidate_BC_frame_equal'], 'candidate_frame_changed'
assert out['comparison']['candidate_BC_signals_equal'], 'candidate_signal_changed'
assert out['prefetch_reconstructed_same'], 'page_join_changed'
