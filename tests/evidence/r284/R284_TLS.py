import concurrent.futures,http.client,io,json,os,resource,socket,ssl,subprocess,sys,threading,time,urllib.error,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        try:
            if self.path=='/slow_header':
                self.connection.sendall(b'HTTP/1.1 503 X\r\nX-Slow: ')
                for _ in range(22):self.connection.sendall(b'a');time.sleep(.25)
                self.connection.sendall(b'\r\nContent-Length: 0\r\n\r\n')
            elif self.path=='/slow_body':
                self.connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 30\r\nConnection: close\r\n\r\n')
                for _ in range(30):self.connection.sendall(b'x');time.sleep(.25)
            else:
                time.sleep(.020);body=b'{"fixture":"ok"}'
                self.send_response(503);self.send_header('Retry-After','60')
                self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close')
                self.end_headers();self.wfile.write(body)
        except OSError:pass
        self.close_connection=True
    def log_message(self,*args):pass
class Reader(io.RawIOBase):
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def readable(self):return True
    def readinto(self,buf):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('deadline')
        self.sock.settimeout(min(2,remaining))
        return self.sock.recv_into(buf)
class SocketAdapter:
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def makefile(self,mode):return io.BufferedReader(Reader(self.sock,self.deadline))
def deadline_fetch(path):
    deadline=time.monotonic()+3
    sock=socket.create_connection(('127.0.0.1',srv.server_port),timeout=2)
    try:
        sock.settimeout(min(2,max(.001,deadline-time.monotonic())))
        client=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
        sock=client.wrap_socket(sock,server_hostname='localhost')
        sock.settimeout(min(2,max(.001,deadline-time.monotonic())))
        sock.sendall(('GET '+path+' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n').encode())
        response=http.client.HTTPResponse(SocketAdapter(sock,deadline));response.begin()
        body=response.read(65537)
        return {'code':response.status,'retry':response.getheader('Retry-After'),'body':body.decode()}
    finally:sock.close()
srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.daemon_threads=True
tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
srv.socket=tls.wrap_socket(srv.socket,server_side=True)
server_thread=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':.01},daemon=True);server_thread.start()
base='https://localhost:%s'%srv.server_port
client_context=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
try:
    urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context())).open(base+'/normal',timeout=2)
    wrong_cert='unexpected_accept'
except urllib.error.URLError as ex:
    wrong_cert=type(ex.reason).__name__
child_code="""import json,os,ssl,sys,urllib.error,urllib.request
ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'])
try:
 r=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx)).open(sys.argv[1],timeout=2)
 print(json.dumps({'code':r.status,'retry':r.headers.get('Retry-After'),'body':r.read().decode()}))
except urllib.error.HTTPError as e:
 print(json.dumps({'code':e.code,'retry':e.headers.get('Retry-After'),'body':e.read().decode()}))
"""
def direct(path):
    try:
        r=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=client_context)).open(base+path,timeout=2)
        return {'code':r.status,'retry':r.headers.get('Retry-After'),'body':r.read().decode()}
    except urllib.error.HTTPError as e:return {'code':e.code,'retry':e.headers.get('Retry-After'),'body':e.read().decode()}
def proc(path):
    p=subprocess.Popen([sys.executable,'-I','-c',child_code,base+path],stdout=subprocess.PIPE,stderr=subprocess.PIPE,close_fds=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','QF_TEST_CERT':os.environ['QF_TEST_CERT']})
    try:
        out,err=p.communicate(timeout=3)
        return {'response':json.loads(out),'reaped':p.poll() is not None}
    except subprocess.TimeoutExpired:
        p.kill();p.communicate();return {'timeout':True,'reaped':p.poll() is not None}
def variant(label):
    t0=time.monotonic();normal=[]
    for _ in range(30):
        normal.append(proc('/normal')['response'] if label=='B' else (deadline_fetch('/normal') if label=='D' else direct('/normal')))
    normal_elapsed=time.monotonic()-t0
    slow={}
    for path in ('/slow_header','/slow_body'):
        start=time.monotonic()
        if label=='B':
            slow[path]=proc(path)
        else:
            result={}
            def target(request_path=path,box=result):
                try:box['response']=deadline_fetch(request_path) if label=='D' else direct(request_path)
                except Exception as e:box['error']=type(e).__name__
            t=threading.Thread(target=target,daemon=True);t.start();t.join(4 if label in ('A','D') else 3)
            slow[path]={'thread_alive':t.is_alive(),**result}
        slow[path]['elapsed']=time.monotonic()-start
    return {'label':label,'normal_count':len(normal),'normal_elapsed':normal_elapsed,
       'all_exact':all(x=={'code':503,'retry':'60','body':'{"fixture":"ok"}'} for x in normal),'slow':slow}
start=time.monotonic();cpu=time.process_time()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(variant,['A','B','C','D']))
srv.shutdown();srv.server_close();server_thread.join()
print(json.dumps({'wrong_cert':wrong_cert,'results':results,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,
 'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'child_cpu_seconds':
 resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,
 'child_max_rss':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss},sort_keys=True))
