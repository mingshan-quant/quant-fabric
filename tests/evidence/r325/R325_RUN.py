import asyncio,base64,hashlib,json,os,resource,socket,ssl,threading,time,unittest
from datetime import datetime,timedelta,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from types import MethodType,SimpleNamespace
from unittest.mock import patch
import ccxt
from collections import Counter
from urllib.parse import urlparse,parse_qs
from freqtrade.enums import CandleType
from freqtrade.exchange import Exchange
import test_live_rule_exit_evaluation as fixture
from executor import account_native_ordinary as m
from executor.account_native_client import h
from executor.daily_probe_ctl import Blocked

fixture.BOUNDARY=datetime(2026,12,4,13,tzinfo=timezone.utc)
BD=int(fixture.BOUNDARY.timestamp()*1000);PAIR=fixture.PAIR
E=Path('/tmp/evidence')
original=json.loads((E/'R145_HUB_SIGNED_EXIT_INPUT_RO.json').read_bytes())
entry=original['originals']['strategy.py'];source=base64.b64decode(entry['data'],validate=True)
assert original['status']=='VERIFIED' and hashlib.sha256(source).hexdigest()==entry['sha256']
older,recent,single=[json.loads((E/name).read_bytes())['result'] for name in
    ('R168_ETHUSDT_older.json','R168_ETHUSDT_recent.json','R168_ETHUSDT_single.json')]
assert older==single[:250]
replayed_500=[list(row) for row in single[:500]]
assert len(replayed_500)==500 and single[0][0]==BD-675*3600000 and single[-1][0]==BD-3600000
results={};received=[];mode=['']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  received.append((mode[0],self.path));url=urlparse(self.path);query=parse_qs(url.query)
  if self.headers.get('Host')!='fapi.binance.com' or url.path!='/fapi/v1/klines' or query!={'symbol':['ETHUSDT'],'interval':['1h'],
       'startTime':[str(BD-675*3600000)],'limit':['500']}:
   self.send_error(400);return
  data=[list(row) for row in replayed_500]
  if mode[0]=='X':data[176][5]=str(float(data[176][5])+1)
  if mode[0]=='L':data=data[:100]
  if mode[0]=='D':data[200]=list(data[199])
  status=503 if mode[0] in ('Y','G') else 429 if mode[0]=='T' else 418 if mode[0]=='I' else 200
  body=b'{}' if mode[0] in ('G','T','I') else json.dumps(data,separators=(',',':')).encode()
  self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if status in (503,429):self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def lookup(host,port,**kw):
 assert host=='fapi.binance.com' and port==443
 return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def run_case(self,variant):
 mode[0]=variant
 candidate=self.member('d'*64,'RegisteredWarmup',False,fixture.BOUNDARY+timedelta(hours=1))
 candidate['strategy_class']='QFFrozenReturnCostProbe';candidate['strategy_sha256']=entry['sha256']
 p=self.blobs/(entry['sha256']+'.blob');p.write_bytes(source);p.chmod(0o444)
 self.revision['rules'].append(candidate);pin=h(self.revision);bank=None
 if variant in ('C','U','X','Y','G','W','F','L','D','T','I','K'):
  bankpin='e'*64 if variant=='W' else pin
  bank=m.ClosedHistoryPrefetch({PAIR:'ETHUSDT'},500,lambda:BD-2000,lambda:(bankpin,{PAIR:674}),state_dir=str(self.state))
  ca='/nonexistent/r316-ca.pem' if variant=='K' else os.environ['QF_TEST_CERT']
  with patch.object(m,'_HISTORY_RESOLVER',m._HistoryResolver(lookup=lookup)),patch.dict(os.environ,{'SSL_CERT_FILE':ca}):
   bank.collect(BD)
  if variant=='Y':self.assertEqual(bank.status()['state'],'UNKNOWN_PENDING')
  elif variant in ('G','T','I'):self.assertEqual(bank.status()['state'],'RATE_LIMITED')
  elif variant=='K':self.assertEqual(bank.status()['state'],'CLEAR')
  else:self.assertIsNotNone(bank.get(PAIR,BD));self.assertEqual(bank.status()['state'],'CLEAR')
  self.assertIsNone(bank.get(PAIR,BD+3600000))
 recent_rows=[list(row) for row in recent]
 if variant=='U':
  unclosed=list(recent_rows[-1]);unclosed[0]=BD;unclosed[6]=BD+3600000-1;recent_rows.append(unclosed)
 raw=single if variant in ('B','Z') else recent_rows
 api=ccxt.binanceusdm();api.markets={PAIR:{'symbol':PAIR,'id':'ETHUSDT','linear':True,'swap':True,'settle':'USDT'}}
 parsed=api.parse_ohlcvs(raw,api.markets[PAIR],'1h')
 frame=self.pd.DataFrame([(datetime.fromtimestamp(r[0]/1000,timezone.utc),*r[1:]) for r in parsed],
                         columns=['date','open','high','low','close','volume'])
 self.bot.dataprovider.ohlcv=lambda *a,**kw:frame
 if variant not in ('C','U','X','Y','G','W','F','L','D','T','I','K'):
  self.bot._qf_closed_candle_snapshot=lambda _:{PAIR:parsed}
 else:
  async def history(pair,timeframe,candle_type,since):
   ticks=api.parse_ohlcvs(recent_rows,api.markets[pair],timeframe,since,None,False)
   return pair,timeframe,candle_type,ticks,True
  sdk_exchange=SimpleNamespace(_ohlcv_late_candle_grace_ms=5000)
  sdk_exchange._ohlcv_candle_grace_ms=MethodType(Exchange._ohlcv_candle_grace_ms,sdk_exchange)
  ex=SimpleNamespace(_api_async=api,_async_get_candle_history=history,
      _process_ohlcv_df=lambda pair,tf,ct,ticks,cache,drop,fetch_start:ticks,
      _candle_is_final=MethodType(Exchange._candle_is_final,sdk_exchange))
  _,candle_snapshot,_,history_snapshot=m._observe_closed_flow(
      ex,[PAIR],60,lambda:BD+10000,capture_candles=True,history_prefetch=bank)
  async def observe():
   arrived=await ex._async_get_candle_history(PAIR,'1h',CandleType.FUTURES,None)
   ex._process_ohlcv_df(PAIR,'1h',CandleType.FUTURES,arrived[3],True,arrived[4],BD+(1000 if variant=='F' else 10000))
  asyncio.run(observe());self.bot._qf_closed_candle_snapshot=candle_snapshot
  self.bot._qf_closed_history_snapshot=history_snapshot
  snapshot=history_snapshot(BD,pin)
  if variant in ('C','U'):
   self.assertEqual([list(row) for row in snapshot[PAIR]],api.parse_ohlcvs(single,None,'1h'))
  else:self.assertNotIn(PAIR,snapshot)
  self.assertEqual(dict(history_snapshot(BD,'f'*64)),{})
  if variant=='F':
   self.publish(None)
   with self.assertRaisesRegex(Blocked,'live_rule_candle_provenance_unavailable'):
    self.evaluate([self.active,candidate])
   results[variant]={'before_grace':'REJECTED'}
   return
 if variant=='Z':
  p.chmod(0o600);p.write_bytes(b'tampered source');self.publish(None)
  with self.assertRaisesRegex(Blocked,'worker_source_changed'):self.evaluate([self.active,candidate])
  results[variant]={'tampered_source':'REJECTED'}
  return
 frames=[];original_entry=self.strategy_type.get_entry_signal
 def capture(strategy,*args,**kwargs):
  if type(strategy).__name__=='QFFrozenReturnCostProbe':
   frame=args[2]
   frames.append({'rows':len(frame),'sha256':hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()})
  return original_entry(strategy,*args,**kwargs)
 self.publish(None)
 with patch.object(self.strategy_type,'get_entry_signal',capture):
  self.evaluate([self.active,candidate])
 receipt=json.loads(self.receipt.read_bytes());rule=receipt['rules'][1]
 if variant=='C':
  previous=self.receipt.read_bytes(); original_status=self.evaluate([self.active,candidate])
  backup=self.state/'live_rule_history_recovery.json'; saved_backup=backup.read_bytes()
  original_item=bank.get(PAIR,BD)
  def fresh_observer(prefetch):
   api2=ccxt.binanceusdm();api2.markets={PAIR:{'symbol':PAIR,'id':'ETHUSDT','linear':True,'swap':True,'settle':'USDT'}}
   async def fresh(pair,timeframe,candle_type,since):
    return pair,timeframe,candle_type,api2.parse_ohlcvs(recent_rows,api2.markets[pair],timeframe,since,None,False),True
   sdk=SimpleNamespace(_ohlcv_late_candle_grace_ms=5000)
   sdk._ohlcv_candle_grace_ms=MethodType(Exchange._ohlcv_candle_grace_ms,sdk)
   ex2=SimpleNamespace(_api_async=api2,_async_get_candle_history=fresh,
       _process_ohlcv_df=lambda pair,tf,ct,ticks,cache,drop,fetch_start:ticks,
       _candle_is_final=MethodType(Exchange._candle_is_final,sdk))
   _,candles,_,hist=m._observe_closed_flow(ex2,[PAIR],60,lambda:BD+10000,capture_candles=True,history_prefetch=prefetch)
   async def observe_fresh():
    found=await ex2._async_get_candle_history(PAIR,'1h',CandleType.FUTURES,None)
    ex2._process_ohlcv_df(PAIR,'1h',CandleType.FUTURES,found[3],True,found[4],BD+10000)
   asyncio.run(observe_fresh())
   self.bot._qf_closed_candle_snapshot=candles;self.bot._qf_closed_history_snapshot=hist
   return hist
  missing=fresh_observer(None)
  self.assertNotIn(PAIR,missing(BD,pin));self.assertNotIn(PAIR,missing.conflicts(BD,pin))
  recovered=self.evaluate([self.active,candidate]);self.assertEqual(recovered,original_status)
  self.assertEqual(previous,self.receipt.read_bytes())
  backup.unlink()
  with self.assertRaisesRegex(Blocked,'live_rule_candle_window_changed'):self.evaluate([self.active,candidate])
  backup.write_bytes(saved_backup)
  altered=dict(original_item); altered['raw']=[list(row) for row in original_item['raw']]
  altered['raw'][176][5]=str(float(altered['raw'][176][5])+1)
  conflict_bank=SimpleNamespace(get=lambda pair,boundary:altered,lead_ms=bank.lead_ms)
  conflict=fresh_observer(conflict_bank)
  self.assertNotIn(PAIR,conflict(BD,pin));self.assertIn(PAIR,conflict.conflicts(BD,pin))
  with self.assertRaisesRegex(Blocked,'live_rule_candle_window_changed'):self.evaluate([self.active,candidate])
  self.assertEqual(previous,self.receipt.read_bytes())
  # R325: observer above has just recorded a conflict. Reconstructing a
  # process-local observer loses it. Both cases must be rejected by the freeze.
  prior_conflict=fresh_observer(None)
  self.assertNotIn(PAIR,prior_conflict.conflicts(BD,pin))
  try:
   v=self.evaluate([self.active,candidate]);conflict_restart={'state':v['state'],'decision_sha256':v['decision_sha256']}
  except Blocked as e:conflict_restart={'blocked':str(e)}
  page=bank._path(PAIR);disk=json.loads(page.read_bytes());disk['market_id']='BADUSDT';page.write_text(json.dumps(disk))
  restarted=m.ClosedHistoryPrefetch({PAIR:'ETHUSDT'},500,lambda:BD+10000,lambda:(pin,{PAIR:674}),state_dir=str(self.state))
  restarted.restore(BD);self.assertIsNone(restarted.get(PAIR,BD))
  damaged=fresh_observer(restarted);self.assertNotIn(PAIR,damaged.conflicts(BD,pin))
  try:
   v=self.evaluate([self.active,candidate]);damaged_restore={'state':v['state'],'decision_sha256':v['decision_sha256']}
  except Blocked as e:damaged_restore={'blocked':str(e)}
  results['REVIEW_COUNTEREXAMPLE']={'conflict_restart':conflict_restart,'damaged_restore':damaged_restore,
    'receipt_unchanged':previous==self.receipt.read_bytes(),
    'acceptance':'FAIL' if any('state' in x for x in (conflict_restart,damaged_restore)) else 'PASS'}
  results['RECOVERY']={'same_decision':recovered['decision_sha256']==original_status['decision_sha256'],
    'receipt_unchanged':True,'no_backup':'REJECTED','observer_conflict':'REJECTED'}
 self.assertEqual(rule['source_sha256'],entry['sha256'])
 if variant in ('A','X','Y','G','W','L','D','T','I','K'):self.assertEqual(rule.get('data_unavailable'),'CANDLE_HISTORY_UNAVAILABLE')
 else:self.assertNotIn('data_unavailable',rule)
 if variant in ('C','U'):self.assertTrue(rule.get('used_extended_history'))
 results[variant]={'source_sha256':rule['source_sha256'],'unavailable':rule.get('data_unavailable'),
     'signals':rule['signals'],'used_extended_history':rule.get('used_extended_history',False),
     'page_requests':sum(v==variant for v,_ in received),'rows':len(raw),'strategy_frames':frames}
for variant in 'ABCUXYGWZFLDTIK':
 setattr(fixture.LiveRuleExitEvaluation,'test_r316_'+variant,lambda self,v=variant:run_case(self,v))
start=time.monotonic();cpu=time.process_time()
suite=unittest.defaultTestLoader.loadTestsFromNames(
    ['test_live_rule_exit_evaluation.LiveRuleExitEvaluation.test_r316_'+v for v in 'ABCUXYGWZFLDTIK'])
result=unittest.TextTestRunner(verbosity=2).run(suite)
if result.wasSuccessful():
 assert results['B']['signals']==results['C']['signals']==results['U']['signals']
 assert results['B']['strategy_frames']==results['C']['strategy_frames']==results['U']['strategy_frames']
 assert Counter(v for v,_ in received)==Counter('CUXYGWFLDTI')
 api=ccxt.binanceusdm();negative={}
 conflicting=[list(row) for row in recent];conflicting[0][5]=str(float(conflicting[0][5])+1)
 for name,left,right in [('overlap_conflict',older,conflicting),('out_of_order',list(reversed(older)),recent)]:
  try:
   m.merge_closed_candle_pages(left,api.parse_ohlcvs(left,None,'1h'),
                               right,api.parse_ohlcvs(right,None,'1h'),BD)
  except Blocked:
   negative[name]='REJECTED'
  else:
   raise AssertionError(name+' was accepted')
 print(json.dumps({'cases':results,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,
     'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'requests':received,'negative':negative},sort_keys=True))
server.shutdown();server.server_close();t.join()
raise SystemExit(not result.wasSuccessful())
