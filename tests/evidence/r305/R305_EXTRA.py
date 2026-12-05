import errno,json,os,resource,socket,ssl,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import account_native_ordinary as m
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B,H)];older=rows[:250];recent=rows[176:];events=[];case=['']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0]);body=json.dumps(older,separators=(',',':')).encode();self.send_response(200);self.send_header('Content-Length',str(len(body)))
  if case[0]=='gzip':self.send_header('Content-Encoding','gzip')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def addr():return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def bank(root):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for name in ('dns_slow','dns_fail','ipv6','gzip'):
  case[0]=name;root=Path(tmp,name).resolve();root.mkdir();calls=[0]
  def lookup(host,port,**kw):
   calls[0]+=1
   if name=='dns_slow':time.sleep(.9)
   if name=='dns_fail' and calls[0]==1:raise socket.gaierror('temporary')
   if name=='ipv6':return [(socket.AF_INET6,socket.SOCK_STREAM,0,'',('::1',server.server_port,0,0))]+addr()
   return addr()
  resolver=m._HistoryResolver(lookup=lookup,ttl=.1 if name=='dns_fail' else 60);testctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT']);orig=socket.socket
  def make_socket(family,*a,**kw):
   if name=='ipv6' and family==socket.AF_INET6:raise OSError(errno.EAFNOSUPPORT,'unsupported')
   return orig(family,*a,**kw)
  with patch.object(m,'_HISTORY_RESOLVER',resolver),patch.object(m.ssl,'create_default_context',return_value=testctx),patch.object(m.socket,'socket',side_effect=make_socket):
   a=bank(root);a.collect(B);first={'status':a.status(),'marker':(root/'closed_history_uncertain.json').exists(),'claims':len(list(root.glob('closed_history_attempt_*.json')))}
   if name=='dns_slow':time.sleep(.3)
   if name=='dns_fail':time.sleep(.15)
   b=bank(root);b.collect(B);q=b.get(PAIR,B)
  joined=False
  if q:
   api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=list(map(list,m.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B)))==api.parse_ohlcvs(rows,None,'1h')
  out[name]={'first':first,'second':b.status(),'joined_675':joined,'events':events.count(name),'lookups':calls[0]}
  if name in ('dns_slow','dns_fail'):assert not first['marker'] and first['claims']==0 and joined
  if name=='ipv6':assert joined
  if name=='gzip':assert b.status()['state']=='UNKNOWN_PENDING' and not joined
 release=threading.Event()
 def hang(*a,**kw):release.wait(10);return addr()
 resolver=m._HistoryResolver(lookup=hang,ttl=60)
 resolver.resolve('fapi.binance.com',443,time.monotonic()+.01)
 with resolver.lock:resolver.records[('fapi.binance.com',443)]['started']-=6
 resolver.resolve('fapi.binance.com',443,time.monotonic()+.01)
 with resolver.lock:resolver.records[('fapi.binance.com',443)]['started']-=6
 resolver.resolve('fapi.binance.com',443,time.monotonic()+.01)
 with resolver.lock:out['hung']={'active':resolver.active,'calls':resolver.calls[('fapi.binance.com',443)]}
 assert out['hung']=={'active':2,'calls':2};release.set()
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
