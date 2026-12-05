"""Test-only adapter around actual observer, synthetic data and local SQLite."""
import asyncio,json,os,resource,signal,sqlite3,subprocess,sys,tempfile,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
root=Path(__file__).resolve().parents[3];sys.path[:0]=[str(root),str(root/'tests')]
from test_native_closed_flow import Fixture,PAIRS,BOUNDARY,FUTURES
from executor.account_native_ordinary import _observe_closed_flow

def write(path,state):
    db=sqlite3.connect(str(path));db.execute('PRAGMA synchronous=FULL')
    db.execute('CREATE TABLE IF NOT EXISTS gate (id INTEGER PRIMARY KEY CHECK (id=1), state TEXT NOT NULL)')
    with db:db.execute('INSERT OR REPLACE INTO gate VALUES (1,?)',(state,))
    db.close()

def read(path,mode):
    if mode=='memory':return 'CLEAR'
    if not path.exists():return 'UNKNOWN'
    try:
        db=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)
        try:row=db.execute('SELECT state FROM gate WHERE id=1').fetchone()
        finally:db.close()
        return row[0] if row and row[0] in ('CLEAR','PENDING','QUARANTINE') else 'UNKNOWN'
    except sqlite3.Error:return 'UNKNOWN'

async def worker(mode,stage,path):
    f=Fixture();f.clock=BOUNDARY+10_000
    modules={'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
    with patch.dict(sys.modules,modules):
        _,snap,_,_=_observe_closed_flow(f.exchange,PAIRS,60,lambda:f.clock,capture_candles=True)
        for pair in PAIRS:await f.fetch(pair,'1h',FUTURES)
        assert snap(BOUNDARY) is not None
        if stage=='restart':
            gate=read(path,mode)
            print(json.dumps({'gate':gate,'raw':True,'accepted':gate=='CLEAR'},sort_keys=True),flush=True);return
        if mode!='memory':write(path,'CLEAR')
        if stage=='control':
            print(json.dumps({'gate':read(path,mode),'accepted':True}),flush=True);return
        if mode=='prearm':write(path,'PENDING')
        if stage!='armed':
            f.raw[PAIRS[0]][-2][4]='4';await f.fetch(PAIRS[0],'1h',FUTURES)
            assert snap(BOUNDARY) is None
            if stage=='recorded' and mode!='memory':write(path,'QUARANTINE')
        print(json.dumps({'stage':stage,'gate':read(path,mode)},sort_keys=True),flush=True)
        while True:signal.pause()

def child(mode,stage,path):asyncio.run(worker(mode,stage,path))
def run_child(mode,stage,path,kill):
    p=subprocess.Popen([sys.executable,__file__,mode,stage,str(path)],stdout=subprocess.PIPE,text=True)
    value=json.loads(p.stdout.readline())
    if kill:os.kill(p.pid,signal.SIGKILL)
    status=p.wait();assert status==(-signal.SIGKILL if kill else 0)
    return value

def main():
    if len(sys.argv)>1:child(sys.argv[1],sys.argv[2],Path(sys.argv[3]));return
    t=time.monotonic();results={}
    with tempfile.TemporaryDirectory(prefix='qf-r357-') as temp:
        for mode in ('memory','posthoc','prearm'):
            at=time.monotonic();cpu0=resource.getrusage(resource.RUSAGE_CHILDREN);items={}
            for stage in ('control','armed','detected','recorded'):
                path=Path(temp)/(mode+'-'+stage+'.db')
                first=run_child(mode,stage,path,stage!='control')
                restart=run_child(mode,'restart',path,False)
                items[stage]={'before_kill':first,'restart':restart}
            cpu1=resource.getrusage(resource.RUSAGE_CHILDREN)
            results[mode]={'cases':items,'wall_s':round(time.monotonic()-at,6),
                'children_cpu_s':round(cpu1.ru_utime+cpu1.ru_stime-cpu0.ru_utime-cpu0.ru_stime,6),
                'children_peak_rss_cumulative':cpu1.ru_maxrss}
        missing=Path(temp)/'missing.db';broken=Path(temp)/'broken.db'
        broken.write_bytes(b'corrupt')
        invalid={'missing':read(missing,'prearm'),'corrupt':read(broken,'prearm')}
        assert invalid=={'missing':'UNKNOWN','corrupt':'UNKNOWN'}
    assert results['prearm']['cases']['control']['restart']['accepted']
    for stage in ('armed','detected','recorded'):assert not results['prearm']['cases'][stage]['restart']['accepted']
    assert results['posthoc']['cases']['detected']['restart']['accepted']
    assert results['memory']['cases']['recorded']['restart']['accepted']
    print(json.dumps({'results':results,'invalid':invalid,'wall_s':round(time.monotonic()-t,6)},sort_keys=True))
if __name__=='__main__':main()
