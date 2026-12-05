import concurrent.futures,http.client,io,json,os,resource,socket,ssl,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
cases={'success_120k':(200,120000,120000),'success_exact':(200,2000000,2000000),
       'success_over':(200,2000001,2000001),'success_short':(200,2000000,120000),
       'error_exact':(500,65536,65536),'error_over':(500,65537,65537)}
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        status,declared,actual=cases[self.path[1:]]
        try:
            self.send_response(status);self.send_header('Content-Length',str(declared))
            self.send_header('Connection','close');self.end_headers();self.wfile.write(b'x'*actual)
        except OSError:pass
        self.close_connection=True
    def log_message(self,*a):pass
class Reader(io.RawIOBase):
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def readable(self):return True
    def readinto(self,buf):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('deadline')
        self.sock.settimeout(min(2,remaining));return self.sock.recv_into(buf)
class Adapter:
    def __init__(self,sock,deadline):self.sock=sock;self.deadline=deadline
    def makefile(self,mode):return io.BufferedReader(Reader(self.sock,self.deadline))
def fetch(variant,name):
    started=time.monotonic();deadline=started+3
    sock=socket.create_connection(('127.0.0.1',server.server_port),timeout=2)
    try:
        sock.settimeout(2)
        sock=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT']).wrap_socket(sock,server_hostname='localhost')
        sock.sendall(('GET /'+name+' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n').encode())
        response=http.client.HTTPResponse(Adapter(sock,deadline));response.begin()
        limit=2000000 if variant=='B' and response.status==200 else 65536
        headers=response.headers.get_all('Content-Length',[])
        if variant!='A':
            if len(headers)!=1 or not headers[0].isascii() or not headers[0].isdecimal() or int(headers[0])>limit:
                return {'accepted':False,'reason':'length_limit','seconds':time.monotonic()-started}
        body=response.read(limit+1)
        if variant!='A' and (response.length!=0 or len(body)!=int(headers[0])):
            return {'accepted':False,'reason':'truncated','seconds':time.monotonic()-started}
        return {'accepted':True,'status':response.status,'body_length':len(body),'seconds':time.monotonic()-started}
    finally:sock.close()
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=tls.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
def run(variant):
    return variant,{name:fetch(variant,name) for name in cases}
started=time.monotonic();cpu=time.process_time()
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=dict(pool.map(run,'ABC'))
server.shutdown();server.server_close();thread.join()
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-started,
 'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert results['B']['success_120k']['body_length']==120000 and results['B']['success_exact']['body_length']==2000000
for name in ('success_over','success_short','error_over'):assert not results['B'][name]['accepted']
assert results['B']['error_exact']['body_length']==65536
assert results['A']['success_120k']['body_length']==65537 and not results['C']['success_120k']['accepted']
