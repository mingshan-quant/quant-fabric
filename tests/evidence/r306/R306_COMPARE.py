import importlib.util,io,json,os,resource,socket,ssl,sys,threading,time,urllib.request
from urllib.error import HTTPError
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import ccxt
from executor import account_native_ordinary as current
from executor import r306_baseline as baseline
from executor.account_native_client import read_fixed
spec=importlib.util.spec_from_file_location('transport',sys.argv[1]);transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(BOUNDARY-675*H,BOUNDARY,H)];older=rows[:250];recent=rows[176:];events=[];case=['']
class Handler(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def do_GET(self):
  k=case[0];events.append(k)
  body=json.dumps(older,separators=(',',':')).encode();status={'partial':206,'r429bad':429,'ban418':418,'close503':503,'big503':503,'duplicate503':503}.get(k,200)
  if k=='big503':body=b'x'*66000
  self.send_response(status);self.send_header('Connection','close')
  if k in ('chunk','badchunk'):self.send_header('Transfer-Encoding','chunked')
  elif k!='close503':self.send_header('Content-Length',str(len(body)+(10 if k=='r429bad' else 0)))
  if k in ('r429bad','close503','big503','duplicate503'):self.send_header('Retry-After','60')
  if k=='duplicate503':self.send_header('Retry-After','0')
  if k=='gzip':self.send_header('Content-Encoding','gzip')
  self.end_headers()
  try:
   if k in ('chunk','badchunk'):
    self.wfile.write(('%x\r\n'%len(body)).encode()+body+b'\r\n0\r\n'+(b'\r\n' if k=='chunk' else b''))
   elif k=='r429bad':self.wfile.write(body[:10])
   else:self.wfile.write(body)
  except OSError:pass
  self.close_connection=True
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
def mk(mod,root,fetch=None):return mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=fetch)
def experiment(v,k,root):
 case[0]=k;mod=baseline if v in ('A','B') else current;before=len(events);ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
 original_getaddr=socket.getaddrinfo
 def mapped(host,port,*a,**kw):return original_getaddr('127.0.0.1',server.server_port,*a,**kw)
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
 class RedirectFixture:
  def open(self,req,timeout):
   url=req.full_url.replace('https://fapi.binance.com/','https://fapi.binance.com:'+str(server.server_port)+'/')
   return opener.open(url,timeout=timeout)
 def fetch(symbol,since,limit):
  intent=read_fixed(root/'closed_history_uncertain.json',os.geteuid(),4096)
  result=transport.fetch('fapi.binance.com',server.server_port,'/fapi/v1/klines',os.environ['QF_TEST_CERT'],transport.Resolver(lookup=lookup,ttl=60),str(root/'closed_history_uncertain.json'),intent['request_id'])
  if result['state']=='GUARD_REQUIRED' or (result['state']=='COMPLETE' and result.get('status')!=200):
   body=result.get('body',b'');headers={'Content-Length':str(len(body))}
   if result.get('retry_after'):headers['Retry-After']=result['retry_after'][0]
   raise HTTPError('https://fapi.binance.com',result['status'],'received',headers,io.BytesIO(body))
  if result['state']=='COMPLETE':return json.loads(result['body'])
  raise RuntimeError(result['state'])
 with patch.object(socket,'getaddrinfo',side_effect=mapped),patch.object(urllib.request,'build_opener',return_value=RedirectFixture()),patch.object(current,'_HISTORY_RESOLVER',current._HistoryResolver(lookup=lookup,ttl=60)),patch.object(current.ssl,'create_default_context',return_value=ctx):
  a=mk(mod,root,fetch if v=='B' else None);a.collect(BOUNDARY);first=a.status();b=mk(mod,root,fetch if v=='B' else None);b.collect(BOUNDARY);q=b.get(PAIR,BOUNDARY)
 joined=False
 if q:
  api=ccxt.binanceusdm();raw=[list(r) for r in q['raw']];joined=list(map(list,baseline.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),BOUNDARY)))==api.parse_ohlcvs(rows,None,'1h')
 return {'first':first,'second':b.status(),'page':q is not None,'joined_675':joined,'requests':len(events)-before}
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for v in 'ABC':
  out[v]={}
  for k in ('success','partial','r429bad','ban418','close503','big503','duplicate503','chunk','badchunk','gzip'):
   root=Path(tmp,v+'-'+k).resolve();root.mkdir();out[v][k]=experiment(v,k,root)
checks={v:{k:(q['joined_675'] if k in ('success','chunk') else not q['page']) for k,q in items.items()} for v,items in out.items()}
print(json.dumps({'out':out,'checks':checks,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();t.join()
