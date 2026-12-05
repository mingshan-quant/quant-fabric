import hashlib,json,resource,sys,time,threading,urllib.request,os
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
a=Path(sys.argv[1]).read_text();b=Path('executor/account_native_ordinary.py').read_text()
start=a.index('                if isinstance(exc, HTTPError) and type(exc.code) is int and 400 <= exc.code <= 599:')
end=a.index('                break  # Unknown response stays unresolved;',start)
c=a[:start]+'''                if isinstance(exc, HTTPError) and type(exc.code) is int and 400 <= exc.code <= 599:
                    if self._finish_uncertain(intent):
                        continue
'''+a[end:]
variants={'A_current':a,'B_guard':b,'C_immediate':c}
results={}; wall=time.monotonic();cpu=time.process_time()
for name,source in variants.items():
    if os.environ.get("R271_VARIANT") != name: continue
    ns={'__name__':'executor.r271_'+name};exec(compile(source,name,'exec'),ns)
    results[name]={}
    for case in ('chunked_complete','chunked_short','retry_complete'):
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def do_GET(self):
                self.send_response(503 if case=='retry_complete' else 500)
                self.send_header('Connection','close')
                if case=='retry_complete':
                    self.send_header('Content-Length','2');self.send_header('Retry-After','5')
                else:self.send_header('Transfer-Encoding','chunked')
                self.end_headers()
                self.wfile.write(b'{}' if case=='retry_complete' else (b'2\r\n{}\r\n0\r\n\r\n' if case=='chunked_complete' else b'2\r\n{}\r\n'))
                self.close_connection=True
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Handler)
        th=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.01},daemon=True);th.start()
        calls=[];boundary=216*3600000;clock=[boundary-2000]
        def fetch(symbol,*args):
            calls.append(symbol)
            return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{server.server_port}/',timeout=2).read()
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();pairs={'BTC/USDT':'BTCUSDT','ETH/USDT':'ETHUSDT'}
            kwargs=dict(markets=pairs,candle_limit=60,clock_ms=lambda:clock[0],plan=lambda:('a'*64,{p:96 for p in pairs}),state_dir=str(root),fetch=fetch)
            ns['ClosedHistoryPrefetch'](**kwargs).collect(boundary)
            results[name][case]={'calls':calls,'unknown':(root/'closed_history_uncertain.json').exists(),'guard':(root/'closed_history_rate_guard.json').exists()}
        server.shutdown();server.server_close();th.join()
print(json.dumps({'results':results,'source_sha256':{k:hashlib.sha256(v.encode()).hexdigest() for k,v in variants.items()},'wall_seconds':time.monotonic()-wall,'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
