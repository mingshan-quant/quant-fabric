from pathlib import Path
from datetime import datetime, timezone
import json, math, hashlib, collections
import numpy as np

root=Path(__file__).parent
symbols=['BTCUSDT','ETHUSDT','BNBUSDT','SOLUSDT','XRPUSDT','ADAUSDT']
hour=3600000
start=int(datetime(2025,12,1,1,tzinfo=timezone.utc).timestamp()*1000)
end=int(datetime(2026,1,31,17,tzinfo=timezone.utc).timestamp()*1000)
capital=10000

def load(sym,kind):
    arr=[]
    for f in sorted(root.glob(f'{sym}_{kind}*.json')):
        page=json.loads(f.read_text())
        rows=page['rows']
        idx=[r['fundingTime'] if kind=='f' else r[0] for r in rows]
        assert page['args']['startTime']<=min(idx)<=max(idx)<=page['args']['endTime']
        assert len(rows)<=page['args']['limit']
        arr+=rows
    return arr

ks=[]; ms=[]; fs=[]
for s in symbols:
    k,m,f=[load(s,t) for t in ('k','m','f')]
    assert len(k)==len(m)==1536
    assert [r[0] for r in k]==[r[0] for r in m]==list(range(start-49*hour,end+7*hour,hour))
    assert all(r[6]==r[0]+hour-1 and min(map(float,r[1:5]))>0 and float(r[3])<=min(float(r[1]),float(r[4]))<=max(float(r[1]),float(r[4]))<=float(r[2]) for r in k+m)
    assert all(float(r[5])>0 and float(r[7])>0 for r in k)
    assert all(r['symbol']==s and float(r['markPrice'])>0 and math.isfinite(float(r['fundingRate'])) for r in f)
    assert len({r['fundingTime'] for r in f})==len(f)==192
    # This is a coverage check on this dataset, not a general 8h-settlement assumption.
    slots=[r['fundingTime']//(8*hour) for r in f]
    assert slots==list(range(slots[0],slots[-1]+1))
    ks.append(np.array([[float(v) for v in r[:5]] for r in k])); ms.append(np.array([[float(v) for v in r[:5]] for r in m]));fs.append(f)
timeline=ks[0][:,0].astype('int64'); t0=timeline[0]; K=np.array(ks); M=np.array(ms)
rawfund=[(r['fundingTime'],i,float(r['fundingRate'])*float(r['markPrice'])) for i,f in enumerate(fs) for r in f]
fund_hour=np.zeros((len(timeline),len(symbols)))
for ts,s,val in rawfund:
    fund_hour[(ts-t0)//hour,s]+=val
idxs=[(x-t0)//hour for x in range(start,end+8*hour,8*hour)]
assert len(idxs)==186

def target(eq,qty,p,long,short,fee,slip):
    # Rebalance to the same gross exposure *after* trading costs. Terminal positions go flat.
    weights=np.zeros(len(p))
    if long is not None: weights[long]=.49; weights[short]=-.49
    equity=eq
    for i in range(12):
        q=weights*equity/p;delta=q-qty; fill=p*(1+np.sign(delta)*slip)
        tr=float(np.dot(abs(delta),p));cross=tr*slip;fees=float(np.dot(abs(delta),fill))*fee
        post=eq-cross-fees
        if abs(post-equity)<1e-10:break
        equity=post
    assert abs(post-equity)<1e-10
    return q,post,tr,cross,fees

def probe(band,slip=.0005,fee=.0014):
    eq=float(capital);qty=np.zeros(6); long=short=None; last=None; curve=[eq]; hist=[]; markcurve=[eq]; drawrows=[]
    total={k:0.0 for k in ['gross','funding','commission','slippage','traded','turnover_x','gross_norm','funding_norm','cost_norm']}
    side_changes=[0,0]; deltas=[]; held=collections.Counter();adverse_max=0; acc_sh=acc_lo=None
    for i,j in enumerate(idxs):
        p=K[:,j,1]; back=K[:,j-9,4]/K[:,j-33,4]-1; pre=eq
        rank=sorted(range(6),key=lambda k:(-back[k],symbols[k])); terminal=i==len(idxs)-1
        if terminal: newlong=newshort=None
        else:
            newlong=long if long in rank[:band] else rank[0]
            newshort=short if short in rank[-band:] else rank[-1]
            assert newlong!=newshort
            held[(symbols[newlong],symbols[newshort])]+=1
            if long is not None:
                side_changes[0]+=newlong!=long; side_changes[1]+=newshort!=short
        nextq,after,tr,cross,commission=target(eq,qty,p,newlong,newshort,fee,slip)
        if newshort!=short: acc_sh=None
        if newlong!=long: acc_lo=None
        if newshort is not None:
            acc_sh=p[newshort] if acc_sh is None else min(acc_sh,p[newshort]); acc_lo=p[newlong] if acc_lo is None else max(acc_lo,p[newlong])
        long,short=newlong,newshort;qty=nextq
        gross=funding=0.0
        if not terminal:
            assert abs(np.dot(qty,p))<1e-8 and abs(np.dot(abs(qty),p)/after-.98)<1e-10
            j2=idxs[i+1]
            adverse_max=max(adverse_max,max(M[short,j:j2,2])/acc_sh-1,1-min(M[long,j:j2,3])/acc_lo)
            assert np.all(np.isfinite(M[:,j:j2]))
            cumfund=0.0
            for h in range(j,j2):
                cumfund-=float(np.dot(qty,fund_hour[h]))
                markcurve.append(after+float(np.dot(qty,M[:,h,4]-p))+cumfund)
            gross=float(np.dot(qty,K[:,j2,1]-p));funding=cumfund
        eq=after+gross+funding;curve.append(eq)
        ts=int(timeline[j]);day=datetime.fromtimestamp(ts/1000,timezone.utc).date().isoformat()
        hist.append({'day':day,'equity':eq,'gross':gross,'funding':funding,'traded':tr,'commission':commission,'slippage':cross,'long':long,'short':short,'gross_ret':gross/pre,'net_ret':eq/pre-1,'turnover':tr/pre})
        for key,v in [('gross',gross),('funding',funding),('traded',tr),('slippage',cross),('commission',commission),('turnover_x',tr/pre),('gross_norm',gross/pre),('funding_norm',funding/pre),('cost_norm',(cross+commission)/pre)]:total[key]+=v
    assert abs(eq-capital-total['gross']-total['funding']+total['commission']+total['slippage'])<1e-6
    markcurve.append(eq)
    def dd(c):
        x=np.array(c); return float(np.min(x/np.maximum.accumulate(x)-1))
    simple=np.array([r['net_ret'] for r in hist[:-1]]); simple[-1]=(1+simple[-1])*(1+hist[-1]['net_ret'])-1
    months={}
    for month in ('2025-12','2026-01'):
        selected=[r for r in hist if r['day'].startswith(month)]
        months[month]=sum(r['gross']+r['funding']-r['slippage']-r['commission'] for r in selected)
    total.update(final=eq,return_pct=(eq/capital-1)*100,mdd_8h=dd(curve),mdd_hourmark=dd(markcurve),periods=len(idxs)-1, switch_long_short=side_changes,monthly_attribution_by_entry=months, mark_adverse_episode_bound=adverse_max,paired_period_simple_mean_bps=float(simple.mean())*10000, exposure_periods=sum(held.values()),leg_cash={s:sum(1 for r in hist if r['long']==k or r['short']==k) for k,s in enumerate(symbols)})
    return total,hist

def main():
    a,ah=probe(1); b,bh=probe(2)
    days=sorted({r['day'] for r in ah});daily={}
    for name,arm in [('A',ah),('B',bh)]:
        daily[name]=np.array([math.prod(1+r['net_ret'] for r in arm if r['day']==d)-1 for d in days]); assert len(days)==62
    paired=daily['B']-daily['A']; n=len(paired); rng=np.random.default_rng(40)
    starts=rng.integers(0,n,(10000,math.ceil(n/7))); bs=(starts[:,:,None]+np.arange(7))%n
    ci=np.percentile(paired[bs.reshape(-1,bs.shape[1]*7)[:,:n]].mean(axis=1),[2.5,97.5]).tolist()
    details={'weeks_block_bootstrap_95_mean_daily_delta_bps':[x*10000 for x in ci],'mean_daily_delta_bps':float(paired.mean())*10000,'positive_days':int(sum(paired>0)),'days':n,'identical_ranked_books':sum(A['long']==B['long'] and A['short']==B['short'] for A,B in zip(ah[:-1],bh[:-1])),'traded_reduction':1-b['traded']/a['traded'],'norm_turnover_reduction':1-b['turnover_x']/a['turnover_x'],'sensitivity_bps':{str(k):[probe(c,slip=k/10000)[0]['return_pct'] for c in (1,2)] for k in (0,2.5,5,10)},'source_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(root.glob('*USDT_*.json'))},'code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (root/'result.json').write_text(json.dumps({'A':a,'B':b,'delta':details},indent=2)+'\n'); (root/'book.json').write_text(json.dumps({'A':ah,'B':bh},separators=(',',':'))+'\n');details.pop('source_sha256');print(json.dumps({'A':a,'B':b,'delta':details},indent=2))

if __name__=='__main__':main()
