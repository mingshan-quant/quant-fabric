#!/usr/bin/env python3
"""Portable independent trace/model/market-amount check. No venue calls.
Use --source-root for full candidate checkout, --original-root for main25e028f.
"""
from argparse import ArgumentParser
from pathlib import Path
import hashlib, importlib.util, json, sys
import numpy as np
NEW={'core/producer/development_funnel.py':'8bde89ff99dee4ad3cf47b52aa101407d353cdd2e5da64f6249e6ea9090bc636',
     'tools/vec_panel_screen.py':'746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40'}
OLD={'tools/vec_panel_screen.py':'a32b80be3fdc731d7c2b2ed55290c3ba68e67287'}
def verify(root,pins,git=False):
    for rel,pin in pins.items():
        raw=(root/rel).read_bytes()
        got=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() if git else hashlib.sha256(raw).hexdigest()
        if got!=pin:raise ValueError('wrong_exact_source:'+rel+':'+got)
def mod(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s)
    sys.modules[name]=m;s.loader.exec_module(m);return m
p=ArgumentParser(description=__doc__);p.add_argument('--source-root',type=Path,required=True);p.add_argument('--original-root',type=Path,required=True)
a=p.parse_args();new=a.source_root.resolve();old=a.original_root.resolve();verify(new,NEW);verify(old,OLD,git=True)
F=mod('r58_new_filter',new/'core/producer/development_funnel.py')
V0=mod('r58_original_vector',old/'tools/vec_panel_screen.py');V1=mod('r58_candidate_vector',new/'tools/vec_panel_screen.py')
orders=[dict(time_ms=1,column=0,price=100,quantity=.01,kind='EXIT'),dict(time_ms=1,column=0,price=100,quantity=-.01,kind='ENTRY')]
def filters(*args):return dict(source_sha256='a'*64,valid_from_ms=0,valid_until_ms=2,step_size='.01',min_qty='0',min_notional='5')
below=F.audit_order_filters(orders,['A'],filters);missing=F.audit_order_filters(orders,['A'],lambda *_:None)
assert below['status']=='UNKNOWN' and len(below['problems'])==2 and all('below_minimum' in row['reason'] for row in below['problems'])
assert missing['status']=='UNKNOWN' and len(missing['problems'])==2 and all(row['reason']=='filter_source' for row in missing['problems'])
assert below['qualification']==missing['qualification']=='NOT_GRANTED'
T,N=49,4;ms=np.arange(T,dtype=np.int64)*V0.HOUR;opn=np.ones((T,N))*100
opn[:,0]=np.linspace(100,102,T);opn[:,-1]=np.linspace(100,104,T)
qvol=np.ones_like(opn);funding=[(np.array([],np.int64),np.array([]),np.array([])) for _ in range(N)]
sig=np.tile(np.arange(N,dtype=float),(T,1));ok=np.ones_like(opn,dtype=bool)
kw=dict(kind='mom',L=1,skip=0,R=24,q=.25,start=0,end=48,capital=100,fee_bps=10,min_n=2,
        sig=sig,ok=ok,cost_known=ok,verified_settlement_marks=True,fees=V0.TURNOVER)
s0,s1,trace={},{},[]
original_result=V0.run(ms,opn,opn.copy(),qvol,funding,stats=s0,**kw)
candidate_result=V1.run(ms,opn,opn.copy(),qvol,funding,stats=s1,order_trace=trace,**kw)
assert original_result==candidate_result
assert s0=={key:s1[key] for key in s0}
traced_fee=sum(abs(order['quantity'])*order['price']*.001 for order in trace)
assert abs(traced_fee-s1['fees_usdt'])<1e-12
boundary=[row for row in trace if row['column']==0 and row['time_ms']==24*V0.HOUR]
assert {row['kind'] for row in boundary}=={'EXIT','ENTRY'}
print(json.dumps(dict(status='PASS',checks=7,original_main='25e028f08be389aaa9bd9f0a2354fb02833223fa',
    original_git_blobs=OLD,candidate_sha256=NEW,under_minimum=below,missing_filters=missing,
    original_model_result=original_result,candidate_model_result=candidate_result,
    preserved_original_stats=s0,traced_fee=traced_fee,model_fee=s1['fees_usdt'],short_boundary=boundary,
    scope='Synthetic model legs; original/new vector models separately pinned/imported; no venue/production calls'),ensure_ascii=False,indent=2))
