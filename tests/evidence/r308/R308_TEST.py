import json,os,resource,signal,socket,ssl,subprocess,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import ccxt
from executor import r308_old as old
from executor import account_native_ordinary as new
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B,H)];older=rows[:250];recent=rows[176:]
def bank(mod,root):return mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root))
def lookup(port):return lambda *a,**kw:[(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
if len(sys.argv)>2:
 root=Path(sys.argv[1]);port=int(sys.argv[2]);cert=sys.argv[3];context=ssl.create_default_context(cafile=cert);original=new._history_connect
 def kill_after_connect(*a,**kw):
  original(*a,**kw);os.kill(os.getpid(),signal.SIGKILL)
 with patch.object(new,'_HISTORY_RESOLVER',new._HistoryResolver(lookup=lookup(port))),patch.object(new.ssl,'create_default_context',return_value=context),patch.object(new,'_history_connect',side_effect=kill_after_connect):bank(new,root).collect(B)
 raise SystemExit(98)
events=[];case=['']
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(case[0])
  if case[0]=='drop':self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
  status=429 if case[0]=='rate' else 503 if case[0]=='server' else 200;body=json.dumps(older,separators=(',',':')).encode()
  self.send_response(status);self.send_header('Content-Length',str(len(body)))
  if status in (429,503):self.send_header('Retry-After','60')
  self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start();start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for label,mod in [('A',old),('C',new)]:
  out[label]={}
  for name in ('refused','badcert','success','drop','claimfail','markerfail','rate','server'):
   case[0]=name;root=Path(tmp,label+name).resolve();root.mkdir();port=1 if name=='refused' else server.server_port
   ctx=ssl.create_default_context(cafile=None if name=='badcert' else os.environ['QF_TEST_CERT'])
   with patch.object(mod,'_HISTORY_RESOLVER',mod._HistoryResolver(lookup=lookup(port))),patch.object(mod.ssl,'create_default_context',return_value=ctx):
    a=bank(mod,root)
    if name=='claimfail':a._claim_request=lambda *args:False
    if name=='markerfail':a._begin_uncertain=lambda *args:None
    a.collect(B);first=a.status();marker=(root/'closed_history_uncertain.json').exists();claims=len(list(root.glob('closed_history_attempt_*.json')))
    b=bank(mod,root)
    if name not in ('claimfail','markerfail','success','rate','server','drop'):pass
    elif name in ('claimfail','markerfail'):pass
    else:b.collect(B)
    q=b.get(PAIR,B)
   joined=False
   if q:
    api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=list(map(list,new.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B)))==api.parse_ohlcvs(rows,None,'1h')
   out[label][name]={'first':first,'marker':marker,'claims':claims,'joined_675':joined,'requests':events.count(name)-sum(out[v].get(name,{}).get('requests',0) for v in out if v!=label)}
   if label=='C':
    if name in ('refused','badcert','claimfail','markerfail'):assert not marker and claims==0
    if name=='success':assert joined
    if name=='drop':assert first['state']=='UNKNOWN_PENDING'
    if name in ('rate','server'):assert first['state']=='RATE_LIMITED'
 case[0]='killconnect';root=Path(tmp,'kill').resolve();root.mkdir();child=subprocess.run([sys.executable,__file__,str(root),str(server.server_port),os.environ['QF_TEST_CERT']],timeout=10)
 before={'marker':(root/'closed_history_uncertain.json').exists(),'claims':len(list(root.glob('closed_history_attempt_*.json')))}
 ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
 with patch.object(new,'_HISTORY_RESOLVER',new._HistoryResolver(lookup=lookup(server.server_port))),patch.object(new.ssl,'create_default_context',return_value=ctx):b=bank(new,root);b.collect(B);page=b.get(PAIR,B)
 out['killconnect']={'exit':child.returncode,'before':before,'recovered_page':page is not None,'requests':events.count('killconnect')}
 assert child.returncode==-signal.SIGKILL and not before['marker'] and before['claims']==0 and page is not None and events.count('killconnect')==1
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
