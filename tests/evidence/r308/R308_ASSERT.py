import json,os,resource,socket,ssl,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import account_native_ordinary as m
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B,H)]
older=rows[:250];recent=rows[176:];events=[];current=['success']
class Handler(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def do_GET(self):
  case=current[0];events.append((case,self.path))
  try:
   if case=='slow':
    self.connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 30\r\nConnection: close\r\n\r\n')
    for _ in range(30):self.connection.sendall(b'x');time.sleep(.25)
   elif case=='slowhead':
    for byte in b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}':self.connection.sendall(bytes([byte]));time.sleep(.25)
   else:
    status={'r429':429,'r503':503,'bad503':503,'r400':400}.get(case,200)
    body=b'{}' if case=='bad503' else json.dumps(older,separators=(',',':')).encode()
    self.send_response(status);self.send_header('Content-Length',str(len(body)+(7 if case=='bad503' else 0)));self.send_header('Connection','close')
    if status in (429,503):self.send_header('Retry-After','60')
    self.end_headers();self.wfile.write(body)
  except OSError:pass
  self.close_connection=True
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def bank(root):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for case in ('success','r429','r503','r400','bad503','slow','slowhead','badcert'):
  current[0]=case;root=Path(tmp,case).resolve();root.mkdir()
  ca=None if case=='badcert' else os.environ['QF_TEST_CERT'];testctx=ssl.create_default_context(cafile=ca)
  with patch.object(m,'_HISTORY_RESOLVER',m._HistoryResolver(lookup=lookup,ttl=60)),patch.object(m.ssl,'create_default_context',return_value=testctx):
   before=time.monotonic();a=bank(root);a.collect(B);one=a.status();b=bank(root);b.collect(B);q=b.get(PAIR,B)
  joined=False
  if q:
   raw=[list(r) for r in q['raw']];api=ccxt.binanceusdm();merged=m.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B);joined=list(map(list,merged))==api.parse_ohlcvs(rows,None,'1h')
  out[case]={'first':one,'second':b.status(),'events':sum(x[0]==case for x in events),'joined_675':joined,'page':q is not None,'seconds':time.monotonic()-before}
print(json.dumps({'cases':out,'events':events,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert out['success']['joined_675'] and out['success']['events']==1
for case in ('r429','r503'):
 assert out[case]['second']['state']=='RATE_LIMITED' and not out[case]['page'] and out[case]['events']==1
assert not out['r400']['page'] and out['r400']['events']==1
for case in ('bad503','slow','slowhead'):
 assert out[case]['second']['state']=='UNKNOWN_PENDING' and not out[case]['page']
assert out['slow']['seconds']<4.5 and out['slowhead']['seconds']<4.5
assert out['badcert']['events']==0 and out['badcert']['second']['state']=='CLEAR'
server.shutdown();server.server_close();thread.join()
