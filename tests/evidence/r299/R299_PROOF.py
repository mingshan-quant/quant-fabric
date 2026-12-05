import hashlib,importlib.util,json,os,resource,signal,socket,ssl,subprocess,sys,tempfile,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from executor.account_native_client import atomic_bytes,read_fixed
spec=importlib.util.spec_from_file_location('transport',sys.argv[1]);transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
def store(root,name,value):atomic_bytes(root/name,json.dumps(value,sort_keys=True,separators=(',',':')).encode(),maximum=4096)
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
def bad_dns(*a,**kw):raise socket.gaierror('synthetic')
def kill():os.kill(os.getpid(),signal.SIGKILL)
def state(root):
 try:
  i=read_fixed(root/'intent.json',os.geteuid(),4096);s=read_fixed(root/'stage.json',os.geteuid(),4096)
  if set(s)!={'request_id','phase'} or s['request_id']!=i['request_id']:return 'UNKNOWN'
  return 'UNISSUED' if s['phase']=='NOT_SENT_COMPLETE' else 'UNKNOWN'
 except Exception:return 'UNKNOWN'
if len(sys.argv)>2:
 root=Path(sys.argv[2]);port=int(sys.argv[3]);point=sys.argv[4];cert=sys.argv[5];attempt=[False]
 host='127.0.0.1' if point=='tls' else 'localhost';port=1 if point=='refused' else port
 resolver=transport.Resolver(lookup=bad_dns if point in ('dns','proofwritefail','afterproof') else lookup)
 def gate():
  attempt[0]=True
  if point=='beforegate':kill()
  if point=='gatewritefail':raise OSError('write_failure')
  store(root,'stage.json',{'request_id':'a'*32,'phase':'MAY_SEND'})
  if point=='aftergate':kill()
 def after():
  if point=='aftersend':time.sleep(.1);kill()
 result=transport.fetch(host,port,'/drop',cert,resolver,str(root/'intent.json'),'a'*32,gate=gate,after_send=after)
 if point=='spoof':result={'state':'DNS_FAILED','sent':False}
 whitelist=(result.get('state')=='DNS_FAILED' or (result.get('state')=='INTENT_UNRESOLVED' and result.get('error') in ('ConnectionError','SSLCertVerificationError')))
 if whitelist and result.get('sent') is False and not attempt[0]:
  try:
   intent=read_fixed(root/'intent.json',os.geteuid(),4096);stage=read_fixed(root/'stage.json',os.geteuid(),4096)
   if intent=={'request_id':'a'*32} and stage=={'request_id':'a'*32,'phase':'PRE_SEND'}:
    if point=='proofwritefail':raise OSError('proof_failure')
    store(root,'stage.json',{'request_id':'a'*32,'phase':'NOT_SENT_COMPLETE'})
    if point=='afterproof':kill()
  except Exception:pass
 store(root,'result.json',{'transport':{k:v for k,v in result.items() if k!='body'},'gate_attempted':attempt[0]})
 raise SystemExit(0)
events=[]
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):events.append(self.path);self.connection.shutdown(socket.SHUT_RDWR);self.connection.close()
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as tmp:
 for point in ('dns','refused','tls','proofwritefail','afterproof','gatewritefail','beforegate','aftergate','aftersend','spoof'):
  root=Path(tmp,point);root.mkdir();store(root,'intent.json',{'request_id':'a'*32});store(root,'stage.json',{'request_id':'a'*32,'phase':'PRE_SEND'})
  before=len(events);child=subprocess.run([sys.executable,__file__,sys.argv[1],str(root),str(server.server_port),point,os.environ['QF_TEST_CERT']]);time.sleep(.05)
  try:result=read_fixed(root/'result.json',os.geteuid(),4096)
  except FileNotFoundError:result=None
  out[point]={'exit':child.returncode,'decision':state(root),'receipts':len(events)-before,'stage':read_fixed(root/'stage.json',os.geteuid(),4096),'result':result}
 for point,stage in [('mismatch',{'request_id':'b'*32,'phase':'NOT_SENT_COMPLETE'}),('corrupt',None)]:
  root=Path(tmp,point);root.mkdir();store(root,'intent.json',{'request_id':'a'*32})
  if stage:store(root,'stage.json',stage)
  else:(root/'stage.json').write_text('{bad')
  out[point]={'decision':state(root)}
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'transport_sha256':hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()},sort_keys=True))
server.shutdown();server.server_close();thread.join()
