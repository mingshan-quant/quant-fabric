import base64,hashlib,json,resource,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
import ccxt,pandas as pd
from freqtrade.enums import CandleType
import test_live_rule_exit_evaluation as f
from executor.account_native_ordinary import ClosedRuleMarket,closed_flow_rows,closed_panel_rows

r=json.loads(Path('/tmp/current/CURRENT_SOURCES_RO.json').read_bytes());raw=json.loads(Path('/tmp/evidence/R168_ETHUSDT_single.json').read_bytes())['result']
boundary=raw[-1][0]+3600000;bd=datetime.fromtimestamp(boundary/1000,timezone.utc);f.BOUNDARY=bd
pairs=sorted({p for member in r['members'] for p in member['rule']['pairs']})
api=ccxt.binanceusdm(); parsed=api.parse_ohlcvs(raw,None,'1h')
frame=pd.DataFrame([(datetime.fromtimestamp(row[0]/1000,timezone.utc),*row[1:]) for row in parsed],columns=['date','open','high','low','close','volume'])
flowrows=closed_flow_rows(raw,parsed,boundary);panelrows=closed_panel_rows(raw,parsed,boundary)
assert flowrows and panelrows and len(panelrows)==675
flow=lambda _:{pair:flowrows for pair in pairs}
def panel(n):return lambda _:{pair:panelrows[-n:] for pair in pairs}
def market(n,window=None):
 rows=parsed[-n:];fr=frame.tail(n).reset_index(drop=True)
 return ClosedRuleMarket(SimpleNamespace(ohlcv=lambda *args,**kwargs:fr),{p:rows for p in pairs},pairs,'1h',bd,timedelta(hours=1),CandleType.FUTURES,window_rows=window)
f.LiveRuleExitEvaluation.setUpClass();t=f.LiveRuleExitEvaluation('test_extended_history_cannot_change_a_short_rule_signal');t.setUp()
old=market(499);long_short=market(675,499);assert old.sha256==long_short.sha256
results=[]; start=time.monotonic(); cpu=time.process_time()
for member in r['members']:
 source=member['rule'];files={name:base64.b64decode(v['base64'],validate=True) for name,v in member['files'].items()}
 for name,b in files.items():assert hashlib.sha256(b).hexdigest()==member['files'][name]['sha256']
 states={}
 for key,mkt,pnl in [('A',old,panel(499)),('B',long_short,panel(499)),('C',long_short,panel(675))]:
  try:
   out=t.evaluator._signals(source,files,mkt,bd+timedelta(seconds=5),bd,timedelta(hours=1),flow,exit_only=False,panel=pnl)
   states[key]={'signals':out['signals'],'panel_sha256':out.get('closed_panel_sha256'),'flow_sha256':out.get('closed_flow_sha256')}
  except Exception as e:states[key]={'error':type(e).__name__+': '+str(e)}
 results.append({'package':source['package_sha256'],'class':source['strategy_class'],'cases':states,
  'AB_equal':states['A']==states['B'],'AC_signals_equal':states['A'].get('signals')==states['C'].get('signals') if 'signals' in states['A'] and 'signals' in states['C'] else None})
print(json.dumps({'revision_sha256':r['revision_sha256'],'pairs':len(pairs),'synthetic_pairs_all_eth':True,
 'rows':[old.rows,long_short.rows],'same_market':old.sha256==long_short.sha256,'rules':results,
 'wall':time.monotonic()-start,'cpu':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
t.doCleanups()
