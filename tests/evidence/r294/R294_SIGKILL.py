import ccxt,hashlib,importlib.util,io,json,os,resource,signal,socket,ssl,subprocess,sys,threading,time,urllib.request
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from executor.account_native_client import read_fixed
from executor.account_native_ordinary import ClosedHistoryPrefetch,merge_closed_candle_pages
spec=importlib.util.spec_from_file_location('transport',sys.argv[1]);transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64
VARIANT=os.environ.get('QF_VARIANT','B')
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0']
      for t in range(BOUNDARY-675*H,BOUNDARY,H)]
older=rows[:250];recent=rows[176:]
def lookup(host,port,**kw):return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
def bank(root,case,port,cert):
    resolver=transport.Resolver(lookup=lookup,ttl=60)
    holder={}
    def perform(symbol,since,limit):
        marker=root/'closed_history_uncertain.json'
        intent=read_fixed(marker,os.geteuid(),4096)
        assert symbol=='BTCUSDT' and intent['pair']==PAIR and intent['since']==since and limit==500
        if VARIANT=='A':
            context=ssl.create_default_context(cafile=cert)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
                       urllib.request.HTTPSHandler(context=context))
            class LocalFixture:
                def open(self,request,timeout):
                    return opener.open(f'https://localhost:{port}/'+case,timeout=timeout)
            with patch.object(urllib.request,'build_opener',return_value=LocalFixture()):
                return ClosedHistoryPrefetch._public_fetch(symbol,since,limit)
        result=transport.fetch('localhost',port,'/'+case,cert,resolver,str(marker),intent['request_id'])
        status=result.get('status')
        if result['state']=='COMPLETE' and status==200:
            return json.loads(result['body'],parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        if result['state']=='GUARD_REQUIRED' or (result['state']=='COMPLETE' and status!=200):
            body=result.get('body',b'')
            headers={'Content-Length':str(len(body))}
            if result.get('retry_after'):headers['Retry-After']=result['retry_after'][0]
            raise HTTPError('https://localhost',status,'received',headers,io.BytesIO(body))
        raise RuntimeError('transport_'+result['state'])
    def callback(symbol,since,limit):
        try:return perform(symbol,since,limit)
        except Exception:
            if VARIANT=='C':
                intent=read_fixed(root/'closed_history_uncertain.json',os.geteuid(),4096)
                holder['bank']._finish_uncertain(intent)
            raise
    result=ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,
        lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=callback)
    holder['bank']=result
    return result
if len(sys.argv)>2 and sys.argv[2]=='--child':
    root=Path(sys.argv[3]).resolve();port=int(sys.argv[4]);cert=sys.argv[5]
    child=bank(root,'crash429',port,cert)
    child._finish_uncertain=lambda intent:os.kill(os.getpid(),signal.SIGKILL)
    child.collect(BOUNDARY)
    raise SystemExit(98)
events=[];lock=threading.Lock();base=None
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        case=self.path[1:]
        with lock:events.append(case)
        try:
            if case=='slowhead':
                for byte in b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}':
                    self.connection.sendall(bytes([byte]));time.sleep(.25)
            elif case=='slow':
                self.connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 30\r\nConnection: close\r\n\r\n')
                for _ in range(30):self.connection.sendall(b'x');time.sleep(.25)
            else:
                status={'rate429':429,'rate418':418,'rate503':503,'fail429':429,'crash429':429}.get(case,200)
                body=json.dumps(older,separators=(',',':')).encode() if case=='success' else b'{}'
                self.send_response(status);self.send_header('Connection','close')
                if case=='bad':self.send_header('Transfer-Encoding','chunked')
                else:self.send_header('Content-Length',str(len(body)))
                if status!=200:self.send_header('Retry-After','60')
                self.end_headers();self.wfile.write(b'2\r\n{}\r\n0' if case=='bad' else body)
        except OSError:pass
        self.close_connection=True
    def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
start=time.monotonic();cpu=time.process_time();out={}
with TemporaryDirectory() as tmp:
    base=Path(tmp).resolve()
    for case in ('success','rate429','rate418','rate503','bad','slow','slowhead','fail429'):
        root=base/case;root.mkdir();b=bank(root,case,server.server_port,os.environ['QF_TEST_CERT'])
        if case=='fail429':b._persist_rate_guard=lambda *a,**kw:False
        b.collect(BOUNDARY)
        original_events=events.count(case)
        second=bank(root,case,server.server_port,os.environ['QF_TEST_CERT'])
        second.collect(BOUNDARY)
        value=second.get(PAIR,BOUNDARY)
        out[case]={'events_first':original_events,'events_after_restart':events.count(case),
                   'state':second.status(),'marker':(root/'closed_history_uncertain.json').exists(),
                   'guard':(root/'closed_history_rate_guard.json').exists(),'restored':value is not None}
        if case=='success':
            assert value is not None
            raw=[list(r) for r in value['raw']]
            api=ccxt.binanceusdm()
            joined=merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),
                       recent,api.parse_ohlcvs(recent,None,'1h'),BOUNDARY)
            assert list(map(list,joined))==api.parse_ohlcvs(rows,None,'1h')
            out[case]['joined_rows']=len(joined)
            assert not out[case]['marker'] and out[case]['events_after_restart']==1
        elif VARIANT=='B' and case in ('rate429','rate418','rate503'):
            assert out[case]['state']['state']=='RATE_LIMITED' and not out[case]['marker']
            assert out[case]['events_after_restart']==1
        elif VARIANT=='B':
            assert out[case]['marker'] and out[case]['events_after_restart']==1
    root=base/'crash429';root.mkdir()
    child=subprocess.run([sys.executable,__file__,sys.argv[1],'--child',str(root),str(server.server_port),
                          os.environ['QF_TEST_CERT']],timeout=10)
    assert child.returncode==-signal.SIGKILL
    second=bank(root,'crash429',server.server_port,os.environ['QF_TEST_CERT'])
    second.collect(BOUNDARY)
    out['crash429']={'exit':child.returncode,'events':events.count('crash429'),
                     'state':second.status(),'marker':(root/'closed_history_uncertain.json').exists()}
    if VARIANT=='B':
        assert out['crash429']['events']==1 and out['crash429']['state']['state']=='RATE_LIMITED'
    print(json.dumps({'variant':VARIANT,'cases':out,'events':events,'wall_seconds':time.monotonic()-start,
       'cpu_seconds':time.process_time()-cpu,'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
       'ccxt':ccxt.__version__,'transport_sha256':hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()},sort_keys=True))
server.shutdown();server.server_close();thread.join()
