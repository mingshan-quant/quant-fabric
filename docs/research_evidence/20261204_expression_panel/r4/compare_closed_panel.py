"""Frozen three-arm, keyless interface experiment; synthetic inputs are not profit evidence."""
import argparse, ast, hashlib, importlib.util, json, os, resource, sys, time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from dataclasses import asdict
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT/'r3/impl'),str(ROOT/'r3/impl/tools'),str(ROOT/'r3/source'),str(ROOT/'r3/source/tools'),str(ROOT/'r3/check/tests')]
from test_expression_panel import Corpus
from tools.expression_panel import PanelSpec, evaluate_panel

SOURCE=ROOT/'r4/source/executor/account_native_ordinary.py'
RAW=SOURCE.read_bytes()
assert hashlib.sha1(b'blob '+str(len(RAW)).encode()+b'\0'+RAW).hexdigest()=='32fb92ba5bc3d08e64dd9e890032b267e15fe1bd'
def need(ok,reason):
    if not ok: raise ValueError(reason)
tree=ast.parse(RAW)
nodes=[n for n in tree.body if getattr(n,'name',None) in ('RuleDataProvider','closed_panel_snapshot')]
owner=next(n for n in tree.body if getattr(n,'name',None)=='LiveRuleEvaluator')
method=next(n for n in owner.body if getattr(n,'name',None)=='_signals')
block=next(n for n in method.body if isinstance(n,ast.With))
start=next(i for i,n in enumerate(block.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='attach_panel' for t in n.targets))
fn=ast.parse('def attach_original(strategy,provider,panel,pairs,boundary):\n    pass\n').body[0]
fn.body=block.body[start:start+2]
ns={'need':need}
exec(compile(ast.fix_missing_locations(ast.Module(body=nodes+[fn],type_ignores=[])),str(SOURCE),'exec'),ns)

f,s=ModuleType('freqtrade'),ModuleType('freqtrade.strategy')
class IStrategy:
    def __init__(self,config):self.config=config
s.IStrategy=IStrategy
sys.modules.update({'freqtrade':f,'freqtrade.strategy':s})
sp=importlib.util.spec_from_file_location('baseline_strategy',ROOT/'r3/impl/producer/expression_panel_strategy.py')
m=importlib.util.module_from_spec(sp);sys.modules[sp.name]=m;sp.loader.exec_module(m)

def data():
    d=Corpus(rows=337,columns=30)
    full={};extra={}
    for j,(pair,frame) in enumerate(d.frames.items()):
        frame=frame.copy()
        t=np.arange(len(frame))
        frame['quote_volume']=frame['close']*frame['volume']*(1+.05*np.sin(t/(j+3)))
        frame['count']=100+j+(t*7+j*11)%83
        frame['taker_quote']=frame['quote_volume']*(.45+.15*np.sin(t/(j+5)))
        full[pair]=frame
        extra[pair]=tuple((int(d.ms[k]),str(float(frame.iloc[k].quote_volume)),int(frame.iloc[k]['count']),str(float(frame.iloc[k].taker_quote))) for k in range(len(frame)))
    canonical={p:{k:[x.isoformat() if isinstance(x,pd.Timestamp) else x for x in v] for k,v in frame.to_dict('list').items()} for p,frame in full.items()}
    raw=json.dumps(canonical,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    return d,full,extra,hashlib.sha256(raw).hexdigest()

def run(mode):
    d,full,extra,input_sha=data()
    boundary=pd.Timestamp(d.ms[-1]+3_600_000,unit='ms',tz='UTC').to_pydatetime()
    expressions=['ret_24h','trade_size','trades','taker_imb','rank_mul(ret_24h,trade_size)','delta(trades,6)']
    points=[int(d.ms[k]) for k in range(95,336,24)]
    results=[]
    cpu0=time.process_time();wall0=time.perf_counter()
    for expr in expressions:
        spec=PanelSpec(expr,d.pairs,24,.2,6,int(d.ms[96]))
        config={'dry_run':True,'timeframe':'1h','qf_expression_panel':asdict(spec),'exchange':{'pair_whitelist':list(d.pairs)}}
        strategy=m.QFExpressionPanel(config)
        market=SimpleNamespace(frames=d.frames,timeframe='1h',candle_type='futures')
        provider=ns['RuleDataProvider'](market,d.pairs,'live')
        if mode=='B':
            strategy.bind_closed_panel=lambda callback:None
            ns['attach_original'](strategy,provider,lambda at:extra if at==int(pd.Timestamp(boundary).value//1_000_000) else None,d.pairs,boundary)
        elif mode=='C':
            # Competing adapter-side merge, same exact raw snapshot and same core.
            def get(pair,timeframe):
                frame=d.frames[pair].copy()
                fields=pd.DataFrame(extra[pair],columns=['date','quote_volume','count','taker_quote'])
                fields['date']=pd.to_datetime(fields['date'],unit='ms',utc=True)
                return frame.merge(fields,on='date',how='left',validate='one_to_one')
            provider.get_pair_dataframe=get
        strategy.dp=provider
        start=time.perf_counter()
        try:
            actual=strategy.populate_indicators(d.frames[d.pairs[0]].copy(),{'pair':d.pairs[0]})
            recomputed=evaluate_panel(spec,{p:provider.get_pair_dataframe(p,'1h') for p in d.pairs},points)
            oracle=evaluate_panel(spec,full,points)
            different=sum(a!=b for a,b in zip(recomputed,oracle))
            results.append({'expression':expr,'status':'MATCH' if different==0 else 'DIFFERENT','points':len(points),'different_points':different,'seconds':time.perf_counter()-start})
        except (ValueError,KeyError,TypeError) as err:
            results.append({'expression':expr,'status':'UNAVAILABLE','reason':str(err),'seconds':time.perf_counter()-start})
    seconds=time.perf_counter()-wall0
    out={'arm':mode,'input_sha256':input_sha,'seed':20261203,'coins':30,'rows':337,'window_start_ms':int(d.ms[0]),'window_end_ms':int(d.ms[-1]+3_600_000),
         'scope':'SYNTHETIC_INTERFACE_EXPERIMENT_NOT_S24','results':results,
         'matching_points':sum(x.get('points',0) for x in results if x['status']=='MATCH'),
         'wall_seconds':seconds,'cpu_seconds':time.process_time()-cpu0,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
         'net_after_double_real_commission_and_funding':'UNKNOWN_NO_REAL_COST_PATH',
         'maximum_drawdown':'UNKNOWN_NO_REAL_COST_PATH','fine_positive_to_live_seconds':'UNKNOWN_NO_FIELD_EVENTS'}
    out['matching_points_per_hour']=out['matching_points']/seconds*3600
    return out

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--arm',choices=['A','B','C'],required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();result=run(args.arm)
    raw=json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
    with open(args.output,'x') as file:file.write(raw)
    print(raw,end='')
