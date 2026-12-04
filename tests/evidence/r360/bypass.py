"""Reproduce R358 bypasses using only disposable temporary databases."""
import json,os,resource,sys,tempfile,time
from pathlib import Path
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'tests/evidence/r358'))
from scoped_fence import Fence,Busy
S=('live-'+'a'*32,'BTC/USDT:USDT',216*3600000,'b'*64)
def make(path):
 f=Fence(path);token=f.begin(S);f.finish(S,token,conflict=True);assert f.status(S)=='QUARANTINE';return f
start=time.monotonic();cpu=time.process_time();results={}
with tempfile.TemporaryDirectory(prefix='qf-r360-') as temp:
 for case in ('control','delete','revision'):
  path=Path(temp)/(case+'.db');f=make(path);scope=S
  if case=='delete':path.unlink()
  if case=='revision':scope=(*S[:3],'c'*64)
  before=f.status(scope)
  try:
   token=f.begin(scope);f.finish(scope,token,conflict=False);out='NO_ERROR'
  except Busy:out='BUSY'
  results[case]={'before':before,'begin_finish':out,'after':f.status(scope)}
assert results['control']['after']=='QUARANTINE' and results['control']['begin_finish']=='BUSY'
assert results['delete']['before']=='UNKNOWN' and results['delete']['after']=='VERIFIED'
assert results['revision']['before']=='UNKNOWN' and results['revision']['after']=='VERIFIED'
print(json.dumps({'cases':results,'wall_s':round(time.monotonic()-start,6),'cpu_s':round(time.process_time()-cpu,6),
 'peak_rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
