import hashlib,importlib.util,json,os,resource,socket,ssl,sys,threading,time,urllib.request
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from executor.account_native_client import read_fixed,atomic_bytes
from executor import account_native_ordinary as baseline
from executor import r295_candidate as previous
from executor import r300_candidate as candidate
spec=importlib.util.spec_from_file_location('transport',sys.argv[1]);transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(BOUNDARY-675*H,BOUNDARY,H)]
older=rows[:250];events=[]
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  events.append(self.path)
  if self.path=='/drop':self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();return
  body=json.dumps(older,separators=(',',':')).encode();self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
def fail_dns(*a,**kw):raise socket.gaierror('synthetic')
def experiment(variant,case,root):
 mod=baseline if variant=='A' else previous if variant=='B' else candidate
 tries=[];results=[]
 def fetch(symbol,since,limit):
  intent_path=root/'closed_history_uncertain.json';intent=read_fixed(intent_path,os.geteuid(),4096)
  first=not tries;tries.append(1)
  host='localhost';port=server.server_port;path='/success';resolver=transport.Resolver(lookup=lookup)
  if first and case=='dns':resolver=transport.Resolver(lookup=fail_dns)
  if first and case=='refused':port=1
  if first and case=='tls':host='127.0.0.1'
  if first and case=='sent':path='/drop'
  if first and case=='changed':
   intent2=dict(intent);intent2['request_id']='b'*32
   atomic_bytes(intent_path,json.dumps(intent2,sort_keys=True,separators=(',',':')).encode(),maximum=4096)
  if first and case=='pagefail':pass
  if variant=='A':
   context=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
   opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context))
   class LocalFixture:
    def open(self,request,timeout):return opener.open('https://'+host+':'+str(port)+path,timeout=timeout)
   try:
    with patch.object(urllib.request,'build_opener',return_value=LocalFixture()):
     if first and case=='dns':
      with patch.object(socket,'getaddrinfo',side_effect=socket.gaierror('synthetic')):
       result=baseline.ClosedHistoryPrefetch._public_fetch(symbol,since,limit)
     else:result=baseline.ClosedHistoryPrefetch._public_fetch(symbol,since,limit)
    results.append({'state':'COMPLETE'});return result
   except Exception as exc:
    results.append({'state':'ERROR','type':type(exc).__name__});raise
  stage_path=root/('closed_history_stage_'+intent['request_id']+'.json');attempt=[False]
  if variant in ('C','D'):
   atomic_bytes(stage_path,json.dumps({'request_id':intent['request_id'],'phase':'PRE_SEND'},sort_keys=True,separators=(',',':')).encode(),maximum=4096)
  def gate():
   attempt[0]=True
   atomic_bytes(stage_path,json.dumps({'request_id':intent['request_id'],'phase':'MAY_SEND'},sort_keys=True,separators=(',',':')).encode(),maximum=4096)
  result=transport.fetch(host,port,path,os.environ['QF_TEST_CERT'],resolver,str(intent_path),intent['request_id'],timeout=3,gate=gate if variant in ('C','D') else None)
  if variant in ('C','D') and not attempt[0] and (result.get('state')=='DNS_FAILED' or (result.get('state')=='INTENT_UNRESOLVED' and result.get('error') in ('ConnectionError','SSLCertVerificationError'))):
   if read_fixed(intent_path,os.geteuid(),4096)==intent:
    atomic_bytes(stage_path,json.dumps({'request_id':intent['request_id'],'phase':'NOT_SENT_COMPLETE'},sort_keys=True,separators=(',',':')).encode(),maximum=4096)

  results.append({k:v for k,v in result.items() if k!='body'})
  if result['state']=='COMPLETE':return json.loads(result['body'])
  definitely_not_sent=result.get('sent') is False and result['state'] not in ('INTENT_MISMATCH','INVALID_INPUT')
  if variant in ('B','C','D') and (definitely_not_sent or (variant=='D' and first and case=='sent')):
   raise mod.DefinitelyNotSent(result['state'])
  raise RuntimeError(result['state'])
 bank=mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=fetch)
 if case=='clearfail':bank._finish_uncertain=lambda intent:False
 if case=='pagefail':bank._persist=lambda value: (_ for _ in ()).throw(OSError('page write failed'))
 bank.collect(BOUNDARY);first=bank.status()
 restarted=mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=fetch)
 restarted.collect(BOUNDARY);second=restarted.status();page=restarted.get(PAIR,BOUNDARY)
 joined=False
 if page:
  import ccxt
  api=ccxt.binanceusdm();raw=[list(row) for row in page['raw']];recent=rows[176:]
  merged=baseline.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),BOUNDARY)
  joined=list(map(list,merged))==api.parse_ohlcvs(rows,None,'1h')
 return {'tries':len(tries),'results':results,'first':first,'second':second,'page':page is not None,'joined_675':joined,'marker':(root/'closed_history_uncertain.json').exists()}

start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
 for variant in ('A','B','C','D'):
  out[variant]={}
  for case in ('dns','refused','tls','sent','changed','clearfail','pagefail'):
   root=Path(tmp,variant+'-'+case).resolve();root.mkdir();out[variant][case]=experiment(variant,case,root)
checks={}
for v in ('A','B','C','D'):
 checks[v]={}
 for case in ('dns','refused','tls'):
  q=out[v][case];checks[v][case]=q['tries']==2 and q['joined_675'] and not q['marker']
 for case in ('sent','changed','pagefail'):
  q=out[v][case];checks[v][case]=q['tries']==1 and q['marker'] and not q['page']
print(json.dumps({'checks':checks,'out':out,'events':events,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'transport_sha256':hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()},sort_keys=True))
server.shutdown();server.server_close();thread.join()
