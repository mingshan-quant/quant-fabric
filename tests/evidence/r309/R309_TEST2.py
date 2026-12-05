import json,os,resource,signal,subprocess,sys,tempfile,time
import ccxt
from pathlib import Path
from executor import account_native_ordinary as new
from executor import r309_old as old
from executor.account_native_client import atomic_bytes,read_fixed
H=3600000;B=700*H;PAIR='BTC/USDT';REV='a'*64;NEXT='b'*64
rows=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-675*H,B-425*H,H)]
def make(mod,root,revision=REV,requirements=None,markets=None,clock=B-2000,fetch=None):
 return mod.ClosedHistoryPrefetch({PAIR:'BTCUSDT'} if markets is None else markets,500,lambda:clock,lambda:(revision,{PAIR:674} if requirements is None else requirements),state_dir=str(root),fetch=fetch or (lambda *a:rows))
if len(sys.argv)>1:
 root=Path(sys.argv[1]);b=make(new,root,fetch=lambda *a:((root/'wire').write_text('one'),rows)[1]);b._finish_uncertain=lambda intent:os.kill(os.getpid(),signal.SIGKILL);b.collect(B);raise SystemExit(98)
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as tmp:
 for mode in 'ABC':
  out[mode]={}
  for case in ('same','revision','removed','required','missing','corrupt','wrongid','expired'):
   root=Path(tmp,mode+case).resolve();root.mkdir();child=subprocess.run([sys.executable,__file__,str(root)],timeout=10);assert child.returncode==-signal.SIGKILL
   marker=root/'closed_history_uncertain.json';intent=read_fixed(marker,os.geteuid(),4096);page=root/('closed_history_prefetch_'+new.h(PAIR)+'.json')
   if case=='missing':page.unlink()
   if case=='corrupt':
    data=read_fixed(page,os.geteuid(),2_100_000);data['raw'][0][4]='999';atomic_bytes(page,new.encoded(data).encode(),maximum=2_100_000)
   if case=='wrongid':
    intent['request_id']='c'*32;atomic_bytes(marker,new.encoded(intent).encode(),maximum=4096)
   revision=NEXT if case=='revision' else REV;requirements={} if case=='removed' else {PAIR:700 if case=='required' else 674};markets={} if case=='removed' else {PAIR:'BTCUSDT'};clock=B+3*H if case=='expired' else B-1000
   mod=old if mode=='A' else new;b=make(mod,root,revision,requirements,markets,clock)
   if mode=='C' and case=='revision':b.plan=lambda:(REV,{PAIR:674})
   with b._request_lease() as acquired:
    assert acquired;b._recover_uncertain_page()
   if mode=='C' and case=='revision':b.plan=lambda:(NEXT,{PAIR:674})
   page_after=b.get(PAIR,B);joined=False
   if page_after:
    api=ccxt.binanceusdm();raw=[list(r) for r in page_after['raw']];recent=[[t,'1','2','0.5','1.5','3',t+H-1,'4',1,'1','1','0'] for t in range(B-499*H,B,H)]
    joined=len(new.merge_closed_candle_pages(raw,api.parse_ohlcvs(raw,None,'1h'),recent,api.parse_ohlcvs(recent,None,'1h'),B))==675
   assert (root/'wire').read_text()=='one'
   out[mode][case]={'status':b.status(),'marker':marker.exists(),'page':page_after is not None,'page_revision':page_after.get('revision_sha256') if page_after else None,'joined_675':joined,'requests':1}

   if mode=='B':
    if case in ('same','revision','removed','required','expired'):assert not marker.exists()
    if case in ('revision','removed','expired'):assert page_after is None
    if case in ('missing','corrupt','wrongid'):assert marker.exists() and page_after is None
    if case=='same':assert page_after is not None and joined
   if mode=='C' and case=='revision':assert page_after is not None and page_after['revision_sha256']!=NEXT
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True))
