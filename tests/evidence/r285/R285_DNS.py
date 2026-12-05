import concurrent.futures,json,resource,subprocess,sys,threading,time
class SharedResolver:
    def __init__(self,ttl=1):
        self.ttl=ttl;self.lock=threading.Lock();self.records={};self.calls={}
    def resolve(self,host,delay,wait=.75):
        with self.lock:
            rec=self.records.get(host)
            if rec is None or (rec['event'].is_set() and time.monotonic()-rec['at']>=self.ttl):
                rec={'event':threading.Event(),'answer':None,'at':0}
                self.records[host]=rec;self.calls[host]=self.calls.get(host,0)+1
                def work(target=rec):
                    time.sleep(delay);target['answer']='address-for-'+host
                    target['at']=time.monotonic();target['event'].set()
                threading.Thread(target=work,daemon=True).start()
        if not rec['event'].wait(wait):return 'DNS_PENDING'
        if time.monotonic()-rec['at']>=self.ttl:return 'DNS_PENDING'
        return rec['answer']
resolver=SharedResolver();child_code='import sys,time;time.sleep(float(sys.argv[1]));print("address-for-"+sys.argv[2])'
def client(variant,host,delay):
    start=time.monotonic()
    if variant=='A':
        time.sleep(delay);result='address-for-'+host
    elif variant=='B':
        p=subprocess.Popen([sys.executable,'-I','-c',child_code,str(delay),host],stdout=subprocess.PIPE,stderr=subprocess.PIPE,close_fds=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
        try:out,_=p.communicate(timeout=.75);result=out.decode().strip()
        except subprocess.TimeoutExpired:p.kill();p.communicate();result='DNS_PENDING'
    else:result=resolver.resolve(host,delay)
    return {'elapsed':time.monotonic()-start,'result':result,'http_would_start':result!='DNS_PENDING'}
def batch(variant,host,delay):
    with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:
        return list(pool.map(lambda _:client(variant,host,delay),range(30)))
started=time.monotonic();cpu=time.process_time()
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    futures={x:pool.submit(batch,x,'slow.invalid',4) for x in 'ABD'}
    slow={x:f.result() for x,f in futures.items()}
after=resolver.resolve('slow.invalid',4)
host_a=resolver.resolve('one.invalid',.05)
host_b=resolver.resolve('two.invalid',.05)
ttl=SharedResolver(ttl=.2);first=ttl.resolve('ttl.invalid',.05);time.sleep(.25);second=ttl.resolve('ttl.invalid',.05)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    futures={x:pool.submit(batch,x,'fast.invalid',.05) for x in 'ABD'}
    fast={x:f.result() for x,f in futures.items()}
def summarize(data):
    return {'n':len(data),'pending':sum(x['result']=='DNS_PENDING' for x in data),
      'http_would_start':sum(x['http_would_start'] for x in data),
      'min_seconds':min(x['elapsed'] for x in data),'max_seconds':max(x['elapsed'] for x in data)}
out={'slow':{k:summarize(v) for k,v in slow.items()},'fast':{k:summarize(v) for k,v in fast.items()},
 'resolver_calls':resolver.calls,'post_slow':after,'different_hosts':[host_a,host_b],
 'ttl_values':[first,second],'ttl_calls':ttl.calls,'wall_seconds':time.monotonic()-started,
 'parent_cpu_seconds':time.process_time()-cpu,'parent_max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
 'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,
 'child_max_rss':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss}
print(json.dumps(out,sort_keys=True))
assert out['slow']['D']['pending']==30 and out['slow']['D']['http_would_start']==0
assert out['resolver_calls']['slow.invalid']==1 and after=='address-for-slow.invalid'
assert out['different_hosts']==['address-for-one.invalid','address-for-two.invalid']
assert out['ttl_calls']['ttl.invalid']==2
