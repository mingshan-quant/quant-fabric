import json,os,resource,signal,socket,ssl,subprocess,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import account_native_ordinary as m
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B,H)];older=rows[:250];recent=rows[176:]
def bank(root):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
def lookup(port):return lambda host,p,**kw:[(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
if len(sys.argv)>2:
 root=Path(sys.argv[1]);port=int(sys.argv[2]);cert=sys.argv[3]
 ctx=ssl.create_default_context(cafile=cert)
 with patch.object(m,'_HISTORY_RESOLVER',m._HistoryResolver(lookup=lookup(port),ttl=60)),patch.object(m.ssl,'create_default_context',return_value=ctx):
  b=bank(root);b._finish_uncertain=lambda intent:os.kill(os.getpid(),signal.SIGKILL);b.collect(B)
 raise SystemExit(98)
events=[];case=['success']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0]);status=429 if case[0]=='rate' else 200;body=json.dumps(older,separators=(',',':')).encode()
  self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if status==429:self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start();start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for name in ('success','rate'):
  case[0]=name;root=Path(tmp,name).resolve();root.mkdir()
  child=subprocess.run([sys.executable,__file__,str(root),str(server.server_port),os.environ['QF_TEST_CERT']],timeout=10)
  before={'marker':(root/'closed_history_uncertain.json').exists(),'guard':(root/'closed_history_rate_guard.json').exists()};ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
  with patch.object(m,'_HISTORY_RESOLVER',m._HistoryResolver(lookup=lookup(server.server_port),ttl=60)),patch.object(m.ssl,'create_default_context',return_value=ctx):
   b=bank(root);b.collect(B);q=b.get(PAIR,B)
  joined=False
  if q:
   api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=list(map(list,m.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B)))==api.parse_ohlcvs(rows,None,'1h')
  out[name]={'exit':child.returncode,'before':before,'state':b.status(),'joined_675':joined,'requests':events.count(name)}
  assert child.returncode==-signal.SIGKILL and events.count(name)==1
  if name=='success':assert joined and b.status()['state']=='CLEAR'
  else:assert not joined and b.status()['state']=='RATE_LIMITED'
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
