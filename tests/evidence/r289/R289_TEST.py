import concurrent.futures,importlib.util,json,os,resource,socket,ssl,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
spec=importlib.util.spec_from_file_location('unified',sys.argv[1]);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
cases={'ok':(200,b'{"ok":true}',None),'long':(200,b'x'*120000,None),'short':(200,b'x'*10,30),
       'chunk':(200,b'3\r\nabc\r\n0\r\n\r\n','chunk'),'badchunk':(200,b'3\r\nabc\r\n0','chunk'),
       'conflict':(200,b'3\r\nabc\r\n0\r\n\r\n','conflict'),'limit429':(429,b'x'*65537,None),
       'limit503':(503,b'x'*65537,None),'error_exact':(500,b'x'*65536,None),
       'error_over':(500,b'x'*65537,None),'success_exact':(200,b'x'*2000000,None),
       'success_over':(200,b'x'*2000001,None),
       'chunk_long':(200,b'1d4c0\r\n'+b'x'*120000+b'\r\n0\r\n\r\n','chunk'),
       'slowheader':(200,b'',None),'slowbody':(200,b'',None)}
events=[];lock=threading.Lock();root=None
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def do_GET(self):
        case=self.path[1:].split('?')[0];status,body,frame=cases[case]
        with lock:events.append({'case':case,'intent_exists':(root/(case+'.intent')).exists()})
        try:
            if case=='slowheader':
                self.connection.sendall(b'HTTP/1.1 200 OK\r\nX-Slow: ')
                for _ in range(22):self.connection.sendall(b'a');time.sleep(.25)
                self.connection.sendall(b'\r\nContent-Length: 0\r\n\r\n')
            elif case=='slowbody':
                self.connection.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 30\r\nConnection: close\r\n\r\n')
                for _ in range(30):self.connection.sendall(b'x');time.sleep(.25)
            else:
                self.send_response(status);self.send_header('Connection','close')
                if frame in ('chunk','conflict'):self.send_header('Transfer-Encoding','chunked')
                if frame!='chunk':self.send_header('Content-Length',str(frame if type(frame) is int else len(body)))
                if status in (429,503):self.send_header('Retry-After','60')
                self.end_headers();self.wfile.write(body)
        except OSError:pass
        self.close_connection=True
    def log_message(self,*a):pass
class Server(ThreadingHTTPServer): request_queue_size=64
server=Server(('127.0.0.1',0),Handler);server.daemon_threads=True
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(os.environ['QF_TEST_CERT'],os.environ['QF_TEST_KEY'])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01},daemon=True);thread.start()
started=time.monotonic();cpu=time.process_time()
with TemporaryDirectory() as temp:
    root=Path(temp).resolve()
    def lookup(host,port,**kw):
        if host=='failed.invalid':raise socket.gaierror('test')
        if host.startswith('slow'):time.sleep(4)
        return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.1',port))]
    resolver=module.Resolver(lookup=lookup,ttl=10)
    def run(case):
        before=time.monotonic()
        v=module.fetch('localhost',server.server_port,'/'+case,os.environ['QF_TEST_CERT'],
                       resolver,str(root/(case+'.intent')),case)
        if 'body' in v:v['body_length']=len(v.pop('body'))
        v['elapsed']=time.monotonic()-before;v['intent_exists']=(root/(case+'.intent')).exists();return case,v
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:results=dict(pool.map(run,cases))
    dns_fail=module.fetch('failed.invalid',server.server_port,'/ok',os.environ['QF_TEST_CERT'],resolver,str(root/'fail.intent'),'fail')
    dns_slow=module.fetch('slow.invalid',server.server_port,'/ok',os.environ['QF_TEST_CERT'],resolver,str(root/'slow.intent'),'slow')
    wrong=module.fetch('wrong.invalid',server.server_port,'/ok',os.environ['QF_TEST_CERT'],resolver,str(root/'wrong.intent'),'wrong')
    wrong_ca=module.fetch('localhost',server.server_port,'/ok',None,resolver,str(root/'badca.intent'),'badca')
    count_before=len(events)
    def pending(i):
        return module.fetch('slow-shared.invalid',server.server_port,'/ok',os.environ['QF_TEST_CERT'],
            resolver,str(root/('pending-%d.intent'%i)),'pending-%d'%i)
    with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:pending_results=list(pool.map(pending,range(30)))
    pending_event_delta=len(events)-count_before
    generation={'n':0}
    def rotating(host,port,**kw):
        generation['n']+=1
        return [(socket.AF_INET,socket.SOCK_STREAM,0,'',('127.0.0.'+str(generation['n']),port))]
    rotated=module.Resolver(lookup=rotating,ttl=.05)
    first,_=rotated.resolve('host-a.invalid',1,time.monotonic()+1);time.sleep(.06)
    second,_=rotated.resolve('host-a.invalid',1,time.monotonic()+1)
    other,_=rotated.resolve('host-b.invalid',1,time.monotonic()+1)
    out={'results':results,'dns_fail':dns_fail,'dns_slow':dns_slow,'wrong_hostname':wrong,'wrong_ca':wrong_ca,
         'pending_count':sum(x['state']=='DNS_PENDING' for x in pending_results),'pending_event_delta':pending_event_delta,
         'rotated_addresses':[first[0][4][0],second[0][4][0],other[0][4][0]],
         'resolver_calls':{str(k):v for k,v in resolver.calls.items()},'server_events':events,
         'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,
         'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    print(json.dumps(out,sort_keys=True))
    assert results['ok']['state']=='COMPLETE' and results['long']['body_length']==120000
    assert results['chunk']['state']=='COMPLETE' and results['chunk']['body_length']==3
    assert results['chunk_long']['state']=='COMPLETE' and results['chunk_long']['body_length']==120000
    assert results['success_exact']['body_length']==2000000 and results['error_exact']['body_length']==65536
    assert results['success_over']['state']=='BODY_REJECTED' and results['error_over']['state']=='BODY_REJECTED'
    for case in ('short','badchunk','conflict','slowheader','slowbody'):assert results[case]['state']=='UNKNOWN'
    assert results['limit429']['state']=='GUARD_REQUIRED' and results['limit429']['retry_after']==['60']
    assert results['limit503']['state']=='BODY_REJECTED' and results['limit503']['status']==503 and results['limit503']['retry_after']==['60']
    assert dns_fail['state']=='DNS_FAILED' and dns_slow['state']=='DNS_PENDING'
    assert wrong['state']=='NOT_SENT' and not (root/'wrong.intent').exists()
    assert wrong_ca['state']=='NOT_SENT' and not (root/'badca.intent').exists()
    assert out['pending_count']==30 and pending_event_delta==0 and resolver.calls[('slow-shared.invalid',server.server_port)]==1
    assert out['rotated_addresses']==['127.0.0.1','127.0.0.2','127.0.0.3']
    assert all(x['intent_exists'] for x in events)
server.shutdown();server.server_close();thread.join()
