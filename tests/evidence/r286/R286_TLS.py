import concurrent.futures,http.client,io,json,os,resource,socket,ssl,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        body=b'x'*10 if self.path=='/short' else (b'x'*70000 if self.path=='/large' else b'{"fixture":"ok"}')
        length=30 if self.path=='/short' else len(body)
        try:
            self.send_response(200);self.send_header('Content-Length',str(length))
            self.send_header('Connection','close');self.end_headers();self.wfile.write(body)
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
def fetch(variant,path,trust='correct'):
    deadline=time.monotonic()+3
    sock=socket.create_connection(('127.0.0.1',server.server_port),timeout=2)
    try:
        sock.settimeout(min(2,max(.001,deadline-time.monotonic())))
        if variant=='C':ctx=ssl._create_unverified_context()
        else:ctx=ssl.create_default_context(cafile=os.environ['QF_TEST_CERT'] if trust!='wrong_ca' else None)
        sock=ctx.wrap_socket(sock,server_hostname='wrong.example' if trust=='wrong_hostname' else 'localhost')
        sock.settimeout(min(2,max(.001,deadline-time.monotonic())))
        sock.sendall(('GET '+path+' HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n').encode())
        response=http.client.HTTPResponse(Adapter(sock,deadline));response.begin()
        if variant=='B':
            lengths=response.headers.get_all('Content-Length',[])
            if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdecimal() or int(lengths[0])>65536:
                raise ValueError('length_limit')
        body=response.read(65537)
        if variant=='B' and (response.length!=0 or len(body)!=int(lengths[0])):
            raise ValueError('truncated')
        return {'accepted':True,'code':response.status,'body_length':len(body)}
    finally:sock.close()
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=tls.wrap_socket(server.socket,server_side=True)
t=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);t.start()
def test_variant(variant):
    out={}
    for name,path,trust in [('valid','/ok','correct'),('short','/short','correct'),('large','/large','correct'),
                             ('wrong_ca','/ok','wrong_ca'),('wrong_hostname','/ok','wrong_hostname')]:
        try:out[name]=fetch(variant,path,trust)
        except Exception as exc:out[name]={'accepted':False,'error':type(exc).__name__,'reason':str(exc),'verify_code':getattr(exc,'verify_code',None)}
    return variant,out
start=time.monotonic();cpu=time.process_time()
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=dict(pool.map(test_variant,'ABC'))
server.shutdown();server.server_close();t.join()
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,
                  'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert results['A']['short']['accepted'] and results['A']['large']['accepted']
assert results['B']['valid']['accepted'] and not results['B']['short']['accepted'] and not results['B']['large']['accepted']
assert results['B']['wrong_ca']['error']=='SSLCertVerificationError'
assert results['B']['wrong_hostname']['error']=='SSLCertVerificationError'
assert results['C']['wrong_ca']['accepted'] and results['C']['wrong_hostname']['accepted']
