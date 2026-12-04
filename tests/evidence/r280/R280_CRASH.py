import json,os,resource,signal,subprocess,sys,threading,time,urllib.parse,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from executor.account_native_ordinary import ClosedHistoryPrefetch
events={x:threading.Event() for x in 'ABC'}; seen=[]; lock=threading.Lock()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query);label=query['id'][0]
        with lock:seen.append({'label':label,'path':urllib.parse.urlsplit(self.path).path})
        if self.path.startswith('/old'):
            events[label].set();time.sleep(6)
        try:
            self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'[]')
        except OSError:pass
    def log_message(self,*args):pass
srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.daemon_threads=True
thr=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':.01},daemon=True);thr.start()
parent_code="""import os,subprocess,sys,time,urllib.request
from executor.account_native_ordinary import ClosedHistoryPrefetch
root,label,url,pidfile=sys.argv[1:]
h=3600000;boundary=216*h;pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
bank=ClosedHistoryPrefetch(pairs,60,lambda:boundary-2000,lambda:('a'*64,{p:96 for p in pairs}),state_dir=root,fetch=lambda *a:[])
if label!='C':
 assert bank._begin_uncertain('BTC/USDT',boundary,'a'*64,96,boundary-97*h)
if label=='A':
 urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url,timeout=20)
else:
 code='import sys,urllib.request;urllib.request.build_opener(urllib.request.ProxyHandler({})).open(sys.argv[1],timeout=20)'
 child=subprocess.Popen([sys.executable,'-I','-c',code,url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True)
 open(pidfile,'w').write(str(child.pid))
 time.sleep(30)
"""
results={};begin=time.monotonic();h=3600000;boundary=216*h
with TemporaryDirectory() as tmp:
    for label in 'ABC':
        root=Path(tmp,label).resolve();root.mkdir();pidfile=root/'test-child.pid'
        old=f'http://127.0.0.1:{srv.server_port}/old?id={label}'
        parent=subprocess.Popen([sys.executable,'-c',parent_code,str(root),label,old,str(pidfile)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        assert events[label].wait(8), 'old request did not arrive'
        if label!='A':
            deadline=time.monotonic()+3
            while not pidfile.exists() and time.monotonic()<deadline:time.sleep(.01)
            child_pid=int(pidfile.read_text())
        parent.kill();parent.wait(timeout=3)
        child_alive=False
        if label!='A':
            try:os.kill(child_pid,0);child_alive=True
            except ProcessLookupError:pass
        calls=[];pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
        def fetch(symbol,*args):
            calls.append(symbol)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f'http://127.0.0.1:{srv.server_port}/new?id={label}',timeout=2) as response:response.read()
            return []
        bank=ClosedHistoryPrefetch(pairs,60,lambda:boundary-2000,lambda:('a'*64,{p:96 for p in pairs}),state_dir=str(root),fetch=fetch)
        bank.collect(boundary)
        marker=(root/'closed_history_uncertain.json').exists()
        terminal='none'
        if child_alive:
            os.kill(child_pid,signal.SIGTERM)
            for _ in range(50):
                check=subprocess.run(['ps','-o','stat=','-p',str(child_pid)],capture_output=True,text=True)
                state=check.stdout.strip()
                if not state or state.startswith('Z'):
                    terminal='absent' if not state else 'zombie';break
                time.sleep(.02)
            else:terminal='still_running'
        results[label]={'parent_returncode':parent.returncode,'child_alive_after_parent_death':child_alive,
                        'child_after_cleanup':terminal,'restart_calls':calls,'marker':marker}
srv.shutdown();srv.server_close();thr.join()
print(json.dumps({'results':results,'server_requests':seen,'wall_seconds':time.monotonic()-begin,
 'cpu_seconds':time.process_time(),'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert results['A']['marker'] and not results['A']['restart_calls']
assert results['B']['marker'] and results['B']['child_alive_after_parent_death'] and not results['B']['restart_calls']
assert results['C']['child_alive_after_parent_death'] and len(results['C']['restart_calls'])==2
assert results['B']['child_after_cleanup'] in ('absent','zombie')
assert results['C']['child_after_cleanup'] in ('absent','zombie')
