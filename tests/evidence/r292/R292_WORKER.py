import concurrent.futures,importlib.util,json,os,resource,socket,ssl,subprocess,sys,threading,time,types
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
                          "        sent=True;sock.sendall(request)\n        write_intent(intent_path,identity)\n",1)
ns=types.ModuleType('prototype');exec(compile(source,'prototype','exec'),ns.__dict__)
requests=[];lock=threading.Lock();slow_event=threading.Event();fail_event=threading.Event()
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        with lock:requests.append(self.path)
        if self.path=='/slow':slow_event.set();time.sleep(5)
        if self.path=='/fail':fail_event.set()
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
h=3600000;boundary=216*h
def ident(token):
    return {'pair':'BTC/USDT','boundary':boundary,'revision_sha256':'a'*64,'required':96,
            'since':boundary-97*h,'request_id':token*32}
def lookup(host,port,**kw):
    return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
def fetch(path,directory,token,timeout=3):
    return ns.fetch('localhost',server.server_port,path,os.environ['QF_TEST_CERT'],
                    ns.Resolver(lookup=lookup),str(directory),ident(token),timeout=timeout)
started=time.monotonic();cpu=time.process_time()
with TemporaryDirectory() as temp:
    root=Path(temp).resolve()
    dirs={k:root/k for k in ('race','fail','corrupt','crash')}
    for p in dirs.values():p.mkdir()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        race=list(pool.map(lambda token:fetch('/race',dirs['race'],token),'ab'))
    time.sleep(.1)
    with lock:race_count=requests.count('/race')
    original=ns.write_intent
    def fail(*a,**kw):raise OSError('synthetic_write_failure')
    ns.write_intent=fail
    failed=fetch('/fail',dirs['fail'],'c')
    fail_event.wait(.5)
    ns.write_intent=original
    with lock:fail_count=requests.count('/fail')
    marker=dirs['corrupt']/'closed_history_uncertain.json';marker.write_bytes(b'broken-marker')
    corrupt=fetch('/corrupt',dirs['corrupt'],'d')
    time.sleep(.05)
    with lock:corrupt_count=requests.count('/corrupt')
    script=root/'variant.py';script.write_text(source)
    child_code="""import importlib.util,socket,sys
spec=importlib.util.spec_from_file_location('p',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
h=3600000;b=216*h
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
i={'pair':'BTC/USDT','boundary':b,'revision_sha256':'a'*64,'required':96,'since':b-97*h,'request_id':'e'*32}
m.fetch('localhost',int(sys.argv[2]),'/slow',sys.argv[3],m.Resolver(lookup=lookup),sys.argv[4],i,timeout=20)
"""
    child=subprocess.Popen([sys.executable,'-c',child_code,str(script),str(server.server_port),
                            os.environ['QF_TEST_CERT'],str(dirs['crash'])],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    assert slow_event.wait(8)
    child.kill();child.wait(timeout=3)
    time.sleep(.05)
    marker_before={p.name:p.read_bytes().decode() for p in dirs['crash'].glob('*')}
    retry=fetch('/slow',dirs['crash'],'f',timeout=3)
    with lock:slow_count=requests.count('/slow')
    original_preserved=all((dirs['crash']/name).read_bytes().decode()==value
                           for name,value in marker_before.items())
    out={'variant':variant,'original_preserved':original_preserved,'race':race,'race_requests':race_count,'write_failure':failed,
         'failure_requests':fail_count,'corrupt':corrupt,'corrupt_requests':corrupt_count,
         'corrupt_unchanged':marker.read_bytes()==b'broken-marker','crash_exit':child.returncode,
         'crash_original_markers':marker_before,'restart':retry,'slow_requests':slow_count,
         'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,
         'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    print(json.dumps(out,sort_keys=True,default=lambda value:value.decode() if isinstance(value,bytes) else str(value)))
    if variant=='B':
        assert race_count==1 and fail_count==0 and corrupt_count==0 and out['corrupt_unchanged']
        assert child.returncode<0 and retry['state']=='INTENT_UNRESOLVED' and slow_count==1
        assert original_preserved and json.loads(marker_before['closed_history_uncertain.json'])==ident('e')
    if variant=='A':assert race_count==2 and slow_count==2
    if variant=='C':assert fail_count==1 and failed['state']=='UNKNOWN'
server.shutdown();server.server_close();thread.join()
