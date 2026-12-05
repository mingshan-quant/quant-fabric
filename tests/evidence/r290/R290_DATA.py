import hashlib,json,os,platform,resource,time
import ccxt
from executor.account_native_ordinary import merge_closed_candle_pages
HOUR=3600000;BOUNDARY=700*HOUR
rows=[[t,'1','2','0.5','1.5','3',t+HOUR-1,'4',1,'1','1','0']
      for t in range(BOUNDARY-675*HOUR,BOUNDARY,HOUR)]
valid=json.dumps(rows,separators=(',',':')).encode()
def pad(data,n):
    assert len(data)<=n
    return data+b' '*(n-len(data))
badrow=[list(x) for x in rows];badrow[3]=badrow[3][:3]
reordered=[list(x) for x in rows];reordered[4],reordered[5]=reordered[5],reordered[4]
cases={'valid675':(200,valid),'valid120k':(200,pad(valid,120000)),
       'valid2m':(200,pad(valid,2000000)),'invalid_json':(200,b'[oops]'),
       'not_array':(200,b'{"x":1}'),'nan':(200,b'[[NaN]]'),
       'infinity':(200,b'[[Infinity]]'),'bad_row':(200,json.dumps(badrow).encode()),
       'reordered':(200,json.dumps(reordered).encode()),'truncated':(200,valid[:-1]),
       'rate429':(429,b'[]')}
variant=os.environ['QF_VARIANT'];api=ccxt.binanceusdm()
started=time.monotonic();cpu=time.process_time();result={}
def reject_constant(x):raise ValueError('nonfinite_json')
for name,(status,data) in cases.items():
    before=time.monotonic()
    if status!=200:
        result[name]={'state':'GUARD_REQUIRED','status':status};continue
    try:
        value=json.loads(data,parse_constant=reject_constant if variant in ('A','B') else None)
        if variant=='B':
            if type(value) is not list:raise ValueError('not_array')
            parsed=api.parse_ohlcvs(value,None,'1h')
            joined=merge_closed_candle_pages(value[:400],parsed[:400],value[200:],parsed[200:],BOUNDARY)
            if len(joined)!=675:raise ValueError('row_count')
            result[name]={'state':'VALIDATED','rows':len(joined)}
        else:
            result[name]={'state':'ACCEPTED','rows':len(value) if hasattr(value,'__len__') else None}
    except Exception as exc:
        result[name]={'state':'ACCEPTED_EMPTY' if variant=='C' else 'REJECTED','error':type(exc).__name__}
    result[name]['seconds']=time.monotonic()-before
expected={'valid675','valid120k','valid2m'}
if variant=='B':
    for name in expected:assert result[name]['state']=='VALIDATED', (name,result[name])
    for name in set(cases)-expected-{'rate429'}:assert result[name]['state']=='REJECTED', (name,result[name])
    assert result['rate429']['state']=='GUARD_REQUIRED'
print(json.dumps({'variant':variant,'result':result,'input_sha256':{k:hashlib.sha256(v[1]).hexdigest() for k,v in cases.items()},
 'source_sha256':hashlib.sha256(open(__file__,'rb').read()).hexdigest(),
 'wall_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,
 'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
 'python':platform.python_version(),'ccxt':ccxt.__version__},sort_keys=True))
