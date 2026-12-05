import hashlib,json,os,resource,socket,ssl,subprocess,sys,threading,time,types
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
variant=sys.argv[1];source=Path(sys.argv[2]).read_text()
if variant=='A':
    source=source.replace("intent_path=str(Path(state_dir)/'closed_history_uncertain.json')",
                          "intent_path=str(Path(state_dir)/(identity['request_id']+'.intent'))",1)
if variant=='C':
    source=source.replace("        write_intent(intent_path,identity)\n","",1)
    source=source.replace("        sent=True;sock.sendall(request)\n",
"""        sent=True;sock.sendall(request)
        if path=='/race':
            (Path(state_dir)/('sent-'+identity['request_id'])).touch()
            until=time.monotonic()+2
            while len(list(Path(state_dir).glob('sent-*')))<2 and time.monotonic()<until:time.sleep(.005)
        write_intent(intent_path,identity)
""",1)
requests=[];lock=threading.Lock();slow_event=threading.Event()
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        with lock:requests.append(self.path)
        if self.path=='/slow':slow_event.set();time.sleep(5)
        try:
            self.send_response(200);self.send_header('Content-Length','2')
            self.send_header('Connection','close');self.end_headers();self.wfile.write(b'{}')
        except OSError:pass
        self.close_connection=True
    def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=tls.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
child_code="""import importlib.util,json,os,socket,sys,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('p',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
port=int(sys.argv[2]);cert,root,token,path,mode,barrier=sys.argv[3:]
h=3600000;b=216*h
i={'pair':'BTC/USDT','boundary':b,'revision_sha256':'a'*64,'required':96,'since':b-97*h,'request_id':token*32}
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
if mode=='midwrite':
 def die(path,identity):
  fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.fsync(fd);os.close(fd);os._exit(29)
 m.write_intent=die
if barrier!='-':
 Path(barrier+'.'+token).touch()
 until=time.monotonic()+5
 while not Path(barrier).exists() and time.monotonic()<until:time.sleep(.005)
result=m.fetch('localhost',port,path,cert,m.Resolver(lookup=lookup),root,i,timeout=3)
print(json.dumps(result,default=lambda x:x.decode() if isinstance(x,bytes) else str(x)))
"""
start=time.monotonic();cpu=time.process_time()
with TemporaryDirectory() as temp:
    root=Path(temp).resolve();script=root/'variant.py';script.write_text(source)
    race_dir=root/'race';race_dir.mkdir();mid_dir=root/'mid';mid_dir.mkdir()
    barrier=str(root/'go')
    def launch(directory,token,path,mode='normal',barrier_path='-'):
        return subprocess.Popen([sys.executable,'-c',child_code,str(script),str(server.server_port),
            os.environ['QF_TEST_CERT'],str(directory),token,path,mode,barrier_path],
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    children=[launch(race_dir,x,'/race',barrier_path=barrier) for x in ('a','b')]
    until=time.monotonic()+5
    while not all(Path(barrier+'.'+x).exists() for x in ('a','b')) and time.monotonic()<until:time.sleep(.005)
    assert all(Path(barrier+'.'+x).exists() for x in ('a','b'))
    Path(barrier).touch()
    race=[]
    for child in children:
        out,err=child.communicate(timeout=10)
        race.append({'exit':child.returncode,'result':json.loads(out),'stderr':err})
    time.sleep(.1)
    with lock:race_count=requests.count('/race')
    mid=launch(mid_dir,'e','/mid',mode='midwrite');midout,miderr=mid.communicate(timeout=10)
    assert mid.returncode==29
    marker_files={p.name:{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
                  for p in mid_dir.iterdir() if p.is_file()}
    retry=launch(mid_dir,'f','/mid');retryout,retryerr=retry.communicate(timeout=10)
    retry_result=json.loads(retryout)
    time.sleep(.1)
    with lock:mid_count=requests.count('/mid')
    preserved=all((mid_dir/name).exists() and hashlib.sha256((mid_dir/name).read_bytes()).hexdigest()==v['sha256']
                  for name,v in marker_files.items())
    result={'variant':variant,'race':race,'race_requests':race_count,'mid_exit':mid.returncode,
      'mid_markers':marker_files,'mid_retry':retry_result,'mid_requests':mid_count,'marker_preserved':preserved,
      'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,
      'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    print(json.dumps(result,sort_keys=True))
    if variant=='A':assert race_count==2 and mid_count==1
    if variant=='B':
        assert race_count==1 and mid_count==0 and retry_result['state']=='INTENT_UNRESOLVED' and preserved
        assert marker_files['closed_history_uncertain.json']['bytes']==0
    if variant=='C':assert race_count==2 and mid_count>=1
server.shutdown();server.server_close();thread.join()
