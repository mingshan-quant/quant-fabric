import json,os,resource,signal,socket,ssl,subprocess,sys,tempfile,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from executor import account_native_ordinary as m
from executor.account_native_client import atomic_bytes,read_fixed
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64;NEXT='b'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B-425*H,H)]
def append(root):
 i=read_fixed(root/'closed_history_uncertain.json',os.geteuid(),4096)
 with open(root/'wire','a') as f:f.write(json.dumps({'request_id':i['request_id'],'revision':i['revision_sha256']})+'\n');f.flush();os.fsync(f.fileno())
 return rows
def make(root,clock,revision=REV,fetch=None):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:clock[0],lambda:(revision,{PAIR:674}),state_dir=str(root),fetch=fetch)
if len(sys.argv)>2 and sys.argv[1]=='child':
 root=Path(sys.argv[2]);b=make(root,[B-2000],fetch=lambda *a:append(root));b._finish_uncertain=lambda _:os.kill(os.getpid(),signal.SIGKILL);b.collect(B);raise SystemExit(98)
events=[];case=[''];accepted=[]
class Server(ThreadingHTTPServer):
 def get_request(self):
  conn,peer=super().get_request();accepted.append(case[0]);return conn,peer
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):events.append(case[0]);self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'[]')
 def log_message(self,*a):pass
server=Server(('127.0.0.1',0),Handler);server.daemon_threads=True;ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY']);server.socket=ctx.wrap_socket(server.socket,server_side=True);thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
def lookup(*a,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',server.server_port))]
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as tmp:
 for mode in ('normal','mismatch','unsafe'):
  case[0]=mode;root=Path(tmp,mode).resolve();root.mkdir();clock=[B-2000];b=make(root,clock)
  with b._request_lease() as got:
   assert got and b._claim_request(PAIR,B-H)
  prior_path=root/('closed_history_attempt_'+m.h(PAIR)+'.json');prior=read_fixed(prior_path,os.geteuid(),4096);b._claim_priors.clear();original=b._begin_uncertain
  def begin(*a,**kw):
   intent=original(*a,**kw);clock[0]=B
   if mode in ('mismatch','unsafe'):
    altered=dict(intent,request_id='c'*32);atomic_bytes(root/'closed_history_uncertain.json',m.encoded(altered).encode(),maximum=4096)
   return intent
  b._begin_uncertain=begin
  if mode=='unsafe':
   def clear_any(intent):
    (root/'closed_history_uncertain.json').unlink();return True
   b._finish_uncertain=clear_any
  context=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
  with patch.object(m,'_HISTORY_RESOLVER',m._HistoryResolver(lookup=lookup)),patch.object(m.ssl,'create_default_context',return_value=context):b.collect(B)
  claim=read_fixed(prior_path,os.geteuid(),4096);marker=root/'closed_history_uncertain.json';state=b.status();next_claim=None
  if mode=='normal':
   with b._request_lease() as got:next_claim=got and b._claim_request(PAIR,B+H)
  out[mode]={'prior':prior,'claim_after':claim,'marker':marker.exists(),'state':state,'next_claim':next_claim,'http':events.count(mode)}
  if mode=='normal':assert claim==prior and next_claim and not marker.exists() and events.count(mode)==0
  if mode=='mismatch':assert marker.exists() and claim['boundary']==B and events.count(mode)==0
  if mode=='unsafe':assert not marker.exists() and claim==prior and events.count(mode)==0
 for scenario in ('same','revision','corrupt'):
  root=Path(tmp,scenario).resolve();root.mkdir();child=subprocess.run([sys.executable,__file__,'child',str(root)],timeout=10);assert child.returncode==-signal.SIGKILL
  if scenario=='corrupt':
   page=root/('closed_history_prefetch_'+m.h(PAIR)+'.json');value=read_fixed(page,os.geteuid(),2_100_000);value['raw'][0][4]='999';atomic_bytes(page,m.encoded(value).encode(),maximum=2_100_000)
  clock=[B-1000];revision=NEXT if scenario=='revision' else REV;b=make(root,clock,revision,fetch=lambda *a:append(root));b.collect(B)
  first=[json.loads(x) for x in (root/'wire').read_text().splitlines()];state=b.status()
  assert len(first)==1
  if scenario=='corrupt':assert state['state']=='UNKNOWN_PENDING'
  else:assert state['state']=='CLEAR'
  clock[0]=B+H-2000;b.collect(B+H);later=[json.loads(x) for x in (root/'wire').read_text().splitlines()]
  if scenario=='corrupt':assert len(later)==1
  else:assert len(later)==2 and later[1]['request_id']!=later[0]['request_id'] and later[1]['revision']==revision
  out[scenario]={'child_exit':child.returncode,'after_same_boundary_count':len(first),'after_next_boundary_count':len(later),'state_after_same':state,'request_ids_distinct':len(later)==2 and later[1]['request_id']!=later[0]['request_id']}
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp).resolve();clock=[B-2000]
 def spoof(*args):
  append(root)
  raise m._HistoryNotIssued('untrusted injection after simulated send')
 first=make(root,clock,fetch=spoof);first.collect(B)
 second=make(root,clock,fetch=spoof);second.collect(B)
 lines=(root/'wire').read_text().splitlines();out['spoof_injected_fetch']={'requests':len(lines),'state':second.status()}
 assert len(lines)==1 and second.status()['state']=='UNKNOWN_PENDING'
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
server.shutdown();server.server_close();thread.join()
