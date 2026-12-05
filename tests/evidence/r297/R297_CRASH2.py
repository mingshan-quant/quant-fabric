import json,os,resource,signal,subprocess,sys,tempfile,time
from pathlib import Path
from executor import r297_candidate as m
from executor.account_native_client import read_fixed
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B-425*H,H)]
def make(root,fetch):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:B-2000,lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=fetch)
if len(sys.argv)>1:
 root=Path(sys.argv[1]);point=sys.argv[2]
 def fetch(*a):raise m.DefinitelyNotSent('DNS')
 bank=make(root,fetch)
 if point=='afterproof':bank._recover_not_sent_proof=lambda:(os.kill(os.getpid(),signal.SIGKILL) if (root/'closed_history_not_sent.json').exists() else True)
 elif point in ('afterclaim','aftermarker'):
  original=bank._finish_uncertain
  def finish(intent):
   if point=='aftermarker':original(intent)
   os.kill(os.getpid(),signal.SIGKILL)
  bank._finish_uncertain=finish
 elif point=='writefail':
  original=m.atomic_bytes
  def fail(path,*a,**kw):
   if path.name=='closed_history_not_sent.json':raise OSError('injected')
   return original(path,*a,**kw)
  m.atomic_bytes=fail
 bank.collect(B);raise SystemExit(0)
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as tmp:
 for point in ('afterproof','afterclaim','aftermarker','writefail'):
  root=Path(tmp,point);root.mkdir();child=subprocess.run([sys.executable,__file__,str(root),point])
  before={'marker':(root/'closed_history_uncertain.json').exists(),'proof':(root/'closed_history_not_sent.json').exists()}
  calls=[]
  def fetch(*a):calls.append(1);return rows
  bank=make(root,fetch);bank.collect(B);out[point]={'exit':child.returncode,'before':before,'after':bank.status(),'calls':len(calls),'page':bank.get(PAIR,B) is not None}
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'children_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
