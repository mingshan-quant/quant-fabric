"""Original observer in disposable child processes; synthetic inputs only."""
import asyncio,json,os,resource,signal,subprocess,sys,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
root=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(root),str(root/'tests')]
from test_native_closed_flow import Fixture,PAIRS,BOUNDARY,FUTURES
from executor.account_native_ordinary import _observe_closed_flow

async def observe(conflict):
    fixture=Fixture();fixture.clock=BOUNDARY+10_000
    modules={'freqtrade.enums':SimpleNamespace(CandleType=SimpleNamespace(FUTURES=FUTURES))}
    with patch.dict(sys.modules,modules):
        _,snapshot,_,_=_observe_closed_flow(fixture.exchange,PAIRS,60,lambda:fixture.clock,capture_candles=True)
        for pair in PAIRS:await fixture.fetch(pair,'1h',FUTURES)
        before=snapshot(BOUNDARY) is not None
        if conflict:
            fixture.raw[PAIRS[0]][-2][4]='4'
            await fixture.fetch(PAIRS[0],'1h',FUTURES)
        after=snapshot(BOUNDARY) is not None
        return {'before':before,'after':after}

def child(mode):
    print(json.dumps(asyncio.run(observe(mode=='conflict')),sort_keys=True),flush=True)
    if mode=='conflict':
        while True:signal.pause()

def main():
    if len(sys.argv)>1:child(sys.argv[1]);return
    start=time.monotonic();out={}
    for mode in ('control','conflict','restart'):
        proc=subprocess.Popen([sys.executable,__file__,mode],stdout=subprocess.PIPE,text=True)
        out[mode]=json.loads(proc.stdout.readline())
        if mode=='conflict':os.kill(proc.pid,signal.SIGKILL)
        status=proc.wait();assert status==(-signal.SIGKILL if mode=='conflict' else 0)
        out[mode]['exit']=status
    assert out['control']['after'] is True and out['conflict']['after'] is False
    assert out['restart']['after'] is True
    ru=resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({'results':out,'wall_s':round(time.monotonic()-start,6),
      'children_cpu_s':round(ru.ru_utime+ru.ru_stime,6),'children_peak_rss':ru.ru_maxrss},sort_keys=True))
if __name__=='__main__':main()
