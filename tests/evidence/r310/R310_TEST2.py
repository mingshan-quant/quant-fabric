import json,os,resource,socket,ssl,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import r310_a as A,r310_b as B,account_native_ordinary as C
from executor.account_native_client import atomic_bytes
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(BOUNDARY-675*H,BOUNDARY,H)];older=rows[:250];recent=rows[176:];events=[];tls=[];case=['']
class Server(ThreadingHTTPServer):
 def get_request(self):
  result=super().get_request();tls.append(case[0]);return result
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0])
  if case[0]=='drop':self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
  status=429 if case[0]=='rate' else 503 if case[0]=='server' else 200;body=json.dumps(older,separators=(',',':')).encode();self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if status in (429,503):self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=Server(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True);t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def lookup(*a,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def bank(mod,root):return mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for label,mod in [('A',A),('B',B),('C',C)]:
  out[label]={}
  for name in ('delay','claimed','corrupt','success','drop','rate','server'):
   case[0]=name;root=Path(tmp,label+name).resolve();root.mkdir();b=bank(mod,root)
   if name=='claimed':atomic_bytes(root/('closed_history_attempt_'+mod.h(PAIR)+'.json'),mod.encoded({'pair':PAIR,'boundary':BOUNDARY}).encode(),maximum=4096)
   if name=='corrupt':(root/('closed_history_attempt_'+mod.h(PAIR)+'.json')).write_text('bad')
   if name=='delay':
    original=b._begin_uncertain
    def slow(*a,**kw):time.sleep(3.2);return original(*a,**kw)
    b._begin_uncertain=slow
   before_tls=len(tls);before_http=len(events);ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT']);now=time.monotonic()
   with patch.object(mod,'_HISTORY_RESOLVER',mod._HistoryResolver(lookup=lookup)),patch.object(mod.ssl,'create_default_context',return_value=ctx):
    b.collect(BOUNDARY)
    if name in ('claimed','corrupt'):b.collect(BOUNDARY)
   time.sleep(.05)  # let the local accept thread record completed handshakes
   q=b.get(PAIR,BOUNDARY);joined=False
   if q:
    api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=len(C.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),BOUNDARY))==675
   out[label][name]={'state':b.status(),'tls':len(tls)-before_tls,'requests':len(events)-before_http,'joined':joined,'seconds':time.monotonic()-now}
   if label=='C':
    if name in ('claimed','corrupt'):assert out[label][name]['tls']==0 and out[label][name]['requests']==0
    if name in ('delay','success'):assert joined and out[label][name]['requests']==1
    if name=='drop':assert b.status()['state']=='UNKNOWN_PENDING' and out[label][name]['requests']==1
    if name in ('rate','server'):assert b.status()['state']=='RATE_LIMITED' and out[label][name]['requests']==1
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
