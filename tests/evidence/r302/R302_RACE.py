import contextlib,json,os,resource,signal,subprocess,sys,tempfile,time
from pathlib import Path
from executor import r300_candidate as m
from executor.account_native_client import atomic_bytes,read_fixed
H=3600000;BOUNDARY=700*H;PAIR='BTC/USDT';REV='a'*64

def make(root):return m.ClosedHistoryPrefetch({PAIR:'BTCUSDT'},500,lambda:BOUNDARY-2000,lambda:(REV,{PAIR:674}),state_dir=str(root),fetch=lambda *a:(_ for _ in ()).throw(RuntimeError('simulated_unknown')))
def files(root):
 def get(name):
  try:return read_fixed(root/name,os.geteuid(),8192)
  except FileNotFoundError:return None
 return {'marker':get('closed_history_uncertain.json'),'proof':get('closed_history_not_sent.json'),'claim':get('closed_history_attempt_'+m.h(PAIR)+'.json')}
def wait_for(path,seconds=5):
 end=time.monotonic()+seconds
 while not path.exists():
  if time.monotonic()>end:raise TimeoutError(str(path))
  time.sleep(.005)
def bypass():
 @contextlib.contextmanager
 def fake(self):yield True
 m.ClosedHistoryPrefetch._request_lease=fake
if len(sys.argv)>1:
 root=Path(sys.argv[1]);mode=sys.argv[2];role=sys.argv[3]
 if mode=='C':bypass()
 bank=make(root)
 if role=='first':
  original=m.read_fixed;paused=[False]
  def intercept(path,*args):
   value=original(path,*args)
   if path.name.startswith('closed_history_attempt_') and (root/'closed_history_not_sent.json').exists() and not paused[0]:
    paused[0]=True;(root/'ready').write_text('ready');wait_for(root/'release')
   return value
  m.read_fixed=intercept
 bank.collect(BOUNDARY)
 (root/(role+'-done.json')).write_text(json.dumps({'status':bank.status(),'files':files(root)},sort_keys=True))
 raise SystemExit(0)
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as tmp:
 for mode in ('B','C','KILL'):
  root=Path(tmp,mode);root.mkdir();bank=make(root)
  with bank._request_lease() as locked:
   assert locked and bank._claim_request(PAIR,BOUNDARY)
   intent=bank._begin_uncertain(PAIR,BOUNDARY,REV,674,BOUNDARY-675*H);assert intent
   stage=root/('closed_history_stage_'+intent['request_id']+'.json')
   atomic_bytes(stage,m.encoded({'request_id':intent['request_id'],'phase':'NOT_SENT_COMPLETE'}).encode(),maximum=4096)
   assert bank._write_not_sent_proof(intent)
  first=subprocess.Popen([sys.executable,__file__,str(root),'B' if mode=='KILL' else mode,'first'])
  wait_for(root/'ready')
  if mode=='KILL':
   first.kill();first.wait(timeout=5)
   second=subprocess.run([sys.executable,__file__,str(root),'B','second'],timeout=5)
  else:
   second=subprocess.run([sys.executable,__file__,str(root),mode,'second'],timeout=5)
   (root/'release').write_text('release');first.wait(timeout=5)
  after=files(root);second_out=json.loads((root/'second-done.json').read_text())
  out[mode]={'first_exit':first.returncode,'second_exit':second.returncode,'second':second_out,'final':after,'new_marker_without_claim':after['marker'] is not None and after['claim'] is None}
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
