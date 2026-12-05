import concurrent.futures,json,resource,threading,time
cases={'blackholes':[('black',10),('black',10),('black',10)],
       'first_bad_then_good':[('black',10),('ok',.05),('black',10)],
       'rejected':[('reject',.02),('reject',.02),('reject',.02)]}
def run(variant,name):
    deadline=time.monotonic()+3;started=time.monotonic();attempts=[];lock=threading.Lock()
    def connect(index,kind,duration,timeout):
        t=time.monotonic();time.sleep(min(duration,timeout))
        outcome='timeout' if duration>timeout else kind
        with lock:attempts.append({'index':index,'outcome':outcome,'closed':outcome!='ok',
                                   'elapsed':time.monotonic()-t})
        return outcome
    if variant in ('A','B'):
        winner=None
        for i,(kind,duration) in enumerate(cases[name]):
            left=deadline-time.monotonic()
            if variant=='B' and left<=0:break
            timeout=2 if variant=='A' else min(2,left)
            outcome=connect(i,kind,duration,timeout)
            if outcome=='ok':winner=i;break
        return {'elapsed':time.monotonic()-started,'winner':winner,
                'http_sent':winner is not None and time.monotonic()<deadline,
                'attempts':attempts,'live_threads':0}
    winner=[];threads=[]
    for i,(kind,duration) in enumerate(cases[name]):
        def work(index=i,k=kind,delay=duration):
            outcome=connect(index,k,delay,5)
            if outcome=='ok':winner.append(index)
        t=threading.Thread(target=work,daemon=True);threads.append(t);t.start()
    while time.monotonic()<deadline and not winner and any(t.is_alive() for t in threads):time.sleep(.01)
    return {'elapsed':time.monotonic()-started,'winner':winner[0] if winner else None,
            'http_sent':bool(winner) and time.monotonic()<deadline,
            'attempts':list(attempts),'live_threads':sum(t.is_alive() for t in threads)}
started=time.monotonic();cpu=time.process_time()
jobs=[(v,n) for v in 'ABC' for n in cases]
with concurrent.futures.ThreadPoolExecutor(max_workers=9) as pool:
    values=list(pool.map(lambda x:run(*x),jobs))
results={v+':'+n:r for (v,n),r in zip(jobs,values)}
print(json.dumps({'results':results,'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,
                  'max_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
assert results['A:blackholes']['elapsed']>3.5
assert results['B:blackholes']['elapsed']<3.5 and not results['B:blackholes']['http_sent']
assert all(x['closed'] for x in results['B:blackholes']['attempts'])
assert results['B:first_bad_then_good']['winner']==1 and results['B:first_bad_then_good']['http_sent']
assert results['C:blackholes']['live_threads']>0
