import concurrent.futures,json,resource,socketserver,subprocess,sys,threading,time
class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.request.sendall(b'HTTP/1.1 500 X\r\nX-Slow: ')
            for _ in range(100):
                self.request.sendall(b'a');time.sleep(.25)
            self.request.sendall(b'\r\n\r\n')
        except OSError:pass
class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True
server=Server(('127.0.0.1',0),Handler)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
code="""import sys,urllib.request
o=urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:o.open(sys.argv[1],timeout=None if sys.argv[2]=='C' else 2)
except Exception:pass
"""
url='http://127.0.0.1:%s/'%server.server_address[1]
def run(label):
    start=time.monotonic();deadline=3 if label=='B' else 5
    try:
        p=subprocess.run([sys.executable,'-c',code,url,label],timeout=deadline,capture_output=True)
        return {'label':label,'elapsed':time.monotonic()-start,'killed':False,'returncode':p.returncode}
    except subprocess.TimeoutExpired:
        return {'label':label,'elapsed':time.monotonic()-start,'killed':True}
begin=time.monotonic()
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(run,['A','B','C']))
server.shutdown();server.server_close();thread.join()
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-begin,'parent_cpu_seconds':time.process_time(),'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
