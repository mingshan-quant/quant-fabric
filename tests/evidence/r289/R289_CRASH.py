import importlib.util,json,os,resource,socket,ssl,subprocess,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
spec=importlib.util.spec_from_file_location('unified',sys.argv[1]);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
seen=[];event=threading.Event()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append(self.path);event.set();time.sleep(6)
        try:self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'{}')
        except OSError:pass
    def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
program="""import importlib.util,socket,sys
spec=importlib.util.spec_from_file_location('u',sys.argv[1]);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
port=int(sys.argv[2])
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
r=u.Resolver(lookup=lookup)
u.fetch('localhost',port,'/crash',sys.argv[3],r,sys.argv[4],'request-original',timeout=20)
"""
start=time.monotonic()
with TemporaryDirectory() as temp:
    marker=Path(temp).resolve()/'intent'
    child=subprocess.Popen([sys.executable,'-c',program,sys.argv[1],str(server.server_port),
        os.environ['QF_TEST_CERT'],str(marker)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    assert event.wait(8) and marker.exists()
    child.kill();child.wait(timeout=3)
    saved=json.loads(marker.read_text())
    def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
    retry=module.fetch('localhost',server.server_port,'/crash',os.environ['QF_TEST_CERT'],
                       module.Resolver(lookup=lookup),str(marker),'new-request')
    time.sleep(.1)
    out={'original_exit':child.returncode,'original_intent':saved,'restart':retry,'server_requests':list(seen),
         'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time(),
         'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    print(json.dumps(out,sort_keys=True))
    assert saved['request_id']=='request-original' and retry['state']=='INTENT_UNRESOLVED' and len(seen)==1
server.shutdown();server.server_close();thread.join()
