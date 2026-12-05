import json,os,resource,socket,ssl,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import r311_a as A,r311_b as B,account_native_ordinary as C
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(BOUNDARY-675*H,BOUNDARY,H)];older=rows[:250];recent=rows[176:];events=[];case=['']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0])
  if case[0]=='drop':self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
  status=429 if case[0]=='rate' else 503 if case[0]=='server' else 200;body=json.dumps(older,separators=(',',':')).encode();self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if status in (429,503):self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True);t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def lookup(*a,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for label,mod in [('A',A),('B',B),('C',C)]:
  out[label]={}
  for name in ('cross','stop','clearfail','success','drop','rate','server'):
   case[0]=name;root=Path(tmp,label+name).resolve();root.mkdir();clock=[BOUNDARY-2000];b=mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:clock[0],lambda:(REV,{PAIR:674}),state_dir=str(root));original=b._begin_uncertain
   def begin(*a,**kw):
    intent=original(*a,**kw)
    if name in ('cross','clearfail'):clock[0]=BOUNDARY
    if name=='stop':b._stop.set()
    if name=='clearfail':b._finish_uncertain=lambda _:False
    return intent
   b._begin_uncertain=begin;before=len(events);ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
   with patch.object(mod,'_HISTORY_RESOLVER',mod._HistoryResolver(lookup=lookup)),patch.object(mod.ssl,'create_default_context',return_value=ctx):b.collect(BOUNDARY)
   q=b.get(PAIR,BOUNDARY);joined=False
   if q:
    api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=len(C.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),BOUNDARY))==675
   state=b.status();marker=(root/'closed_history_uncertain.json').exists();claims=len(list(root.glob('closed_history_attempt_*.json')));count=len(events)-before
   out[label][name]={'state':state,'marker':marker,'claims':claims,'requests':count,'joined':joined}
   if label=='C':
    if name in ('cross','stop'):assert count==0 and not marker and claims==0
    if name=='clearfail':assert count==0 and marker and claims==1 and state['state']=='UNKNOWN_PENDING'
    if name=='success':assert joined and count==1
    if name=='drop':assert count==1 and state['state']=='UNKNOWN_PENDING'
    if name in ('rate','server'):assert count==1 and state['state']=='RATE_LIMITED'
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
