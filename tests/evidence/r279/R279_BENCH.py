import concurrent.futures,json,os,resource,subprocess,sys,threading,time,urllib.error,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        try:
            if self.path=='/slow':
                self.connection.sendall(b'HTTP/1.1 503 X\r\nX-Slow: ')
                for _ in range(22):self.connection.sendall(b'a');time.sleep(.25)
                self.connection.sendall(b'\r\nContent-Length: 0\r\n\r\n')
            else:
                time.sleep(.020);body=b'{"fixture":"ok"}'
                self.send_response(503);self.send_header('Retry-After','60')
                self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close')
                self.end_headers();self.wfile.write(body)
        except OSError:pass
        self.close_connection=True
    def log_message(self,*args):pass
srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.daemon_threads=True
server_thread=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':.01},daemon=True);server_thread.start()
base='http://127.0.0.1:%s'%srv.server_port
child_code="""import json,sys,urllib.error,urllib.request
try:urllib.request.build_opener(urllib.request.ProxyHandler({})).open(sys.argv[1],timeout=2)
except urllib.error.HTTPError as e:
 print(json.dumps({'code':e.code,'retry':e.headers.get('Retry-After'),'body':e.read().decode()}))
"""
def direct(path):
    try:urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base+path,timeout=2)
    except urllib.error.HTTPError as e:return {'code':e.code,'retry':e.headers.get('Retry-After'),'body':e.read().decode()}
def proc(path,limit=3):
    p=subprocess.Popen([sys.executable,'-I','-c',child_code,base+path],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                       close_fds=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
    try:
        out,err=p.communicate(timeout=limit)
        return {'response':json.loads(out),'returncode':p.returncode,'reaped':p.poll() is not None}
    except subprocess.TimeoutExpired:
        p.kill();p.communicate()
        return {'timeout':True,'returncode':p.returncode,'reaped':p.poll() is not None}
def variant(label):
    at=time.monotonic();normal=[]
    for _ in range(30):
        if label=='B':normal.append(proc('/normal')['response'])
        else:normal.append(direct('/normal'))
    normal_elapsed=time.monotonic()-at
    started=time.monotonic()
    if label=='B':
        slow=proc('/slow')
    else:
        box={}
        def request():
            try:box['result']=direct('/slow')
            except Exception as e:box['error']=type(e).__name__
        t=threading.Thread(target=request,daemon=True);t.start();t.join(3 if label=='C' else 4)
        slow={'thread_alive':t.is_alive()}
        if t.is_alive():
            t.join(4)
            slow['finished_after_wait']=not t.is_alive()
    return {'label':label,'normal_elapsed':normal_elapsed,'normal_count':len(normal),
            'all_exact':all(x=={'code':503,'retry':'60','body':'{"fixture":"ok"}'} for x in normal),
            'slow_elapsed':time.monotonic()-started,'slow':slow}
start=time.monotonic();cpu=time.process_time()
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    results=list(pool.map(variant,['A','B','C']))
srv.shutdown();srv.server_close();server_thread.join()
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,
 'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'child_cpu_seconds':
 resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,
 'child_max_rss':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss},sort_keys=True))
