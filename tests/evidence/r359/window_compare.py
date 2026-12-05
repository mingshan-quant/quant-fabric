"""Synthetic closed price/panel overlap comparisons, not a production validator."""
import hashlib,json,resource,time
H=3600000; boundary=216*H
# (open time, open, high, low, close, volume, quote, taker)
original=tuple((i*H,100,103,99,101,5,30,7) for i in range(120,216))
def encoded(x):return json.dumps(x,separators=(',',':')).encode()
def digest(x):return hashlib.sha256(encoded(x)).hexdigest()
def valid(rows):
    return bool(rows) and all(type(r) is tuple and len(r)==8 and type(r[0]) is int for r in rows) and all(
        b[0]-a[0]==H for a,b in zip(rows,rows[1:])) and rows[-1][0]==boundary-H

def overlap(old,new):
    if not valid(old) or not valid(new):return ('INVALID_UNKNOWN',None)
    a={x[0]:x for x in old};b={x[0]:x for x in new};common=a.keys() & b.keys()
    if not common:return ('NO_OVERLAP_UNKNOWN',None)
    if any(a[k]!=b[k] for k in common):return ('CONFLICT',None)
    return ('MATCH',old if len(old)>=len(new) else new)

def exact(old,new):
    if not valid(old) or not valid(new):return 'INVALID_UNKNOWN'
    return 'MATCH' if digest(old)==digest(new) else 'DIFFERENT'

def baseline(old,new):return 'ACCEPT_UNCHECKED'
price=list(original[-60:]);q=list(price[-2]);q[4]=102;price[-2]=tuple(q)
panel=list(original[-60:]);q=list(panel[-2]);q[6]=31;panel[-2]=tuple(q)
duplicate=list(original[-60:]);duplicate[10]=duplicate[9]
gap=list(original[-60:]);del gap[10]
# A disjoint older page is not anchored to the boundary; rejected at grid check.
disjoint=tuple((r[0]-96*H,*r[1:]) for r in original)
cases={'same':original,'short_consistent':original[-60:],'price_changed':tuple(price),
       'panel_changed':tuple(panel),'duplicate':tuple(duplicate),'gap':tuple(gap),'disjoint':disjoint}
def main():
 out={}
 for name,fn in [('memory',baseline),('whole_hash',exact),('overlap',lambda a,b:overlap(a,b)[0])]:
  t=time.perf_counter();cpu=time.process_time();r={k:fn(original,v) for k,v in cases.items()}
  out[name]={'results':r,'wall_s':time.perf_counter()-t,'cpu_s':time.process_time()-cpu,
             'rss_cumulative':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
 assert out['overlap']['results']['short_consistent']=='MATCH'
 assert overlap(original,original[-60:])[1]==original
 assert out['overlap']['results']['price_changed']=='CONFLICT'
 assert out['overlap']['results']['panel_changed']=='CONFLICT'
 assert all(out['overlap']['results'][x]=='INVALID_UNKNOWN' for x in ('duplicate','gap','disjoint'))
 assert out['whole_hash']['results']['short_consistent']=='DIFFERENT'
 print(json.dumps({'boundary':boundary,'original_sha256':digest(original),'cases_sha256':{k:digest(v) for k,v in cases.items()},
                   'groups':out},sort_keys=True))
if __name__=='__main__':main()
