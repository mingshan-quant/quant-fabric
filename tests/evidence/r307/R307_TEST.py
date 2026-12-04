import json,os,resource,socket,ssl,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import r307_old as old
from executor import account_native_ordinary as new
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B,H)];older=rows[:250];recent=rows[176:];events=[];case=['']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0]);status=503 if case[0]=='gzip503' else 200;body=(b'{}' if status==503 else json.dumps(older,separators=(',',':')).encode())
  self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if case[0].startswith('gzip'):self.send_header('Content-Encoding','gzip')
  if status==503:self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def addr():return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def bank(mod,root):return mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for name,mod in [('A',old),('C',new)]:
  case[0]=name;root=Path(tmp,name).resolve();root.mkdir()
  class ExpireAfterPreflight:
   calls=0
   def resolve(self,host,port,deadline):
    self.calls+=1
    return (addr(),None) if self.calls==1 else (None,'DNS_PENDING')
  resolver=ExpireAfterPreflight();ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
  with patch.object(mod,'_HISTORY_RESOLVER',resolver),patch.object(mod.ssl,'create_default_context',return_value=ctx):
   b=bank(mod,root);b.collect(B);q=b.get(PAIR,B)
  joined=False
  if q:
   api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=list(map(list,new.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B)))==api.parse_ohlcvs(rows,None,'1h')
  out[name]={'status':b.status(),'calls':resolver.calls,'joined_675':joined,'events':events.count(name)}
  if name=='A':assert b.status()['state']=='UNKNOWN_PENDING' and resolver.calls==2 and not joined
  else:assert joined and resolver.calls==1 and events.count(name)==1
 for name in ('gzip503','gzip200'):
  case[0]=name;root=Path(tmp,name).resolve();root.mkdir();ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
  resolver=new._HistoryResolver(lookup=lambda *a,**kw:addr())
  with patch.object(new,'_HISTORY_RESOLVER',resolver),patch.object(new.ssl,'create_default_context',return_value=ctx):b=bank(new,root);b.collect(B)
  out[name]={'status':b.status(),'events':events.count(name)}
  assert b.status()['state']==('RATE_LIMITED' if name=='gzip503' else 'UNKNOWN_PENDING')
 calls=[0]
 def transient(*a,**kw):
  calls[0]+=1
  if calls[0]==1:raise socket.gaierror('temporary')
  return addr()
 resolver=new._HistoryResolver(lookup=transient,ttl=60);_,first=resolver.resolve('fapi.binance.com',443,time.monotonic()+.5);time.sleep(1.05);value,second=resolver.resolve('fapi.binance.com',443,time.monotonic()+.5)
 out['negative_cache']={'first':first,'second':second,'calls':calls[0]};assert first=='DNS_FAILED' and second is None and value and calls[0]==2
 release=threading.Event();calls=[0]
 def hang_once(*a,**kw):
  calls[0]+=1
  if calls[0]<=2:release.wait(10)
  return addr()
 resolver=new._HistoryResolver(lookup=hang_once,ttl=60)
 for _ in range(2):
  resolver.resolve('fapi.binance.com',443,time.monotonic()+.01)
  with resolver.lock:resolver.records[('fapi.binance.com',443)]['started']-=6
 release.set();deadline=time.monotonic()+2
 while time.monotonic()<deadline:
  with resolver.lock:active=resolver.active
  if active==0:break
  time.sleep(.01)
 with resolver.lock:resolver.records[('fapi.binance.com',443)]['at']-=61
 value,problem=resolver.resolve('fapi.binance.com',443,time.monotonic()+.5)
 out['hung_recovery']={'active_after_release':active,'calls':calls[0],'problem':problem};assert active==0 and value and problem is None and calls[0]==3
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
