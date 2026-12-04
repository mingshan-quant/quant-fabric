import json,os,re,resource,threading,time,urllib.error,urllib.request,sys,ssl
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
WIRE_LIMIT=131072;BODY_LIMIT=65536;SECONDS=3.0
fixtures={
 'complete':b'2\r\n{}\r\n0\r\n\r\n',
 'trailer':b'2\r\n{}\r\n0\r\nX-Foo: bar\r\n\r\n',
 'short_terminal':b'2\r\n{}\r\n0',
 'missing_final_crlf':b'2\r\n{}\r\n0\r\n',
 'bad_separator':b'2\r\n{}XX0\r\n\r\n',
 'bad_hex':b'+2\r\n{}\r\n0\r\n\r\n',
 'short_body':b'10\r\n{}',
 'oversize':b'10001\r\n',
 'long_trailer':b'0\r\nX-Long: '+b'a'*9000+b'\r\n\r\n',
 'slow':b'1\r\n'
}
def strict(response):
    raw=response.fp
    if raw is None or not hasattr(raw,'read1') or not hasattr(raw,'raw') or not hasattr(raw.raw,'_sock'):
        raise ValueError('unsupported_transport')
    sock=raw.raw._sock; prior=sock.gettimeout();deadline=time.monotonic()+SECONDS;total=0
    def read(n):
        nonlocal total
        remain=deadline-time.monotonic()
        if remain<=0:raise TimeoutError('deadline')
        if total>=WIRE_LIMIT:raise ValueError('wire_limit')
        sock.settimeout(remain)
        data=raw.read1(min(n,WIRE_LIMIT-total))
        if not data:raise EOFError('truncated')
        total+=len(data);return data
    def exact(n):
        out=bytearray()
        while len(out)<n:out.extend(read(n-len(out)))
        return bytes(out)
    def line():
        data=bytearray()
        while len(data)<=8192:
            data.extend(read(1))
            if data.endswith(b'\r\n'):return bytes(data[:-2])
            if data[-1:]==b'\n':raise ValueError('bad_line')
        raise ValueError('line_limit')
    body=bytearray()
    try:
        while True:
            size_line=line()
            if len(size_line)>8 or not re.fullmatch(b'[0-9A-Fa-f]+',size_line):raise ValueError('bad_size')
            size=int(size_line,16)
            if size>BODY_LIMIT-len(body):raise ValueError('body_limit')
            if size==0:
                while True:
                    trailer=line()
                    if not trailer:return bytes(body),total
                    name,sep,value=trailer.partition(b':')
                    if not sep or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+",name) or any(c<32 and c!=9 or c==127 for c in value):
                        raise ValueError('bad_trailer')
            body.extend(exact(size))
            if exact(2)!=b'\r\n':raise ValueError('bad_separator')
    finally:
        sock.settimeout(prior)
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        self.send_response(500);self.send_header('Transfer-Encoding','chunked');self.send_header('Connection','close');self.end_headers()
        try:
            if self.path=='/slow':
                for byte in b'1\r\nZ\r\n0\r\n\r\n':
                    self.wfile.write(bytes([byte]));self.wfile.flush();time.sleep(0.5)
            else:
                self.wfile.write(fixtures[self.path[1:]]);self.wfile.flush()
        except (OSError,BrokenPipeError):pass
        self.close_connection=True
    def log_message(self,*a):pass
srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(os.environ['R275_TEST_CERT'],os.environ['R275_TEST_KEY'])
srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
thr=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':.01},daemon=True);thr.start()
name=sys.argv[1];out={};started=time.monotonic();cpu=time.process_time()
for case in fixtures:
    at=time.monotonic()
    try:urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ssl._create_unverified_context())).open('https://127.0.0.1:%d/%s'%(srv.server_port,case),timeout=2)
    except urllib.error.HTTPError as e:
        try:
            if name=='A':raise ValueError('unknown')
            if name=='B':body,wire=strict(e.fp)
            else:body=e.read(65537);wire=None
            result={'accepted':True,'body_size':len(body),'wire_size':wire}
        except Exception as x:result={'accepted':False,'error':type(x).__name__}
        finally:e.close()
        result['seconds']=time.monotonic()-at;out[case]=result
srv.shutdown();srv.server_close();thr.join()
print(json.dumps({'variant':name,'cases':out,'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
