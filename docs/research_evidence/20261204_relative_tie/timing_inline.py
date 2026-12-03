import sys, time, importlib, json
import numpy as np
root=sys.argv[1]; sys.path[:0]=[root+'/tools', root]
V=importlib.import_module('vec_panel_screen'); B0=V.book; REL=1e-9
def B1i(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    v = sig_r[idx]
    hi, lo = v.max(), v.min()
    if hi - lo <= REL * max(abs(hi), abs(lo)):   # relative tie (exact tie included)
        return None
    k = max(1, int(np.floor(idx.size * q)))
    if 2 * k > idx.size:
        return None
    order = np.lexsort((idx, -v))
    longs = idx[order[:k]]
    rest = order[k:]
    shorts = idx[rest[np.lexsort((idx[rest], v[rest]))][:k]]
    return longs, shorts
rng=np.random.default_rng(11); S=rng.normal(size=(1368*64,30)); ok=np.ones(30,bool)
res={}
for name,fn in (('B0',B0),('B1_inline',B1i),('B0_again',B0),('B1_inline_again',B1i)):
    best=9e9
    for _ in range(3):
        t=time.perf_counter()
        for row in S: fn(row,ok,.2,6)
        best=min(best,time.perf_counter()-t)
    res[name]=round(best,4)
same=sum((lambda a,b:(a is None and b is None) or (a is not None and b is not None and list(a[0])==list(b[0]) and list(a[1])==list(b[1])))(B1i(r,ok,.2,6),B0(r,ok,.2,6)) for r in S[:20000])
res['B1_inline_same_as_B0_first20000']=same
print(json.dumps(res))
