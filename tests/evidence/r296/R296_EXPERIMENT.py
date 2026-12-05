import json,os,resource,signal,subprocess,sys,tempfile,time
from pathlib import Path

def durable(root,name,value):
 p=root/name;temp=root/('tmp-'+name)
 with open(temp,'w') as f:json.dump(value,f,sort_keys=True);f.flush();os.fsync(f.fileno())
 os.replace(temp,p);sync(root)
def sync(root):
 fd=os.open(root,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
 try:os.fsync(fd)
 finally:os.close(fd)
def remove(root,name):
 (root/name).unlink();sync(root)
def read(root,name):
 try:return json.loads((root/name).read_text())
 except FileNotFoundError:return None

def killpoint(actual,point):
 if actual==point:os.kill(os.getpid(),signal.SIGKILL)
def release(root,proof):
 claim=read(root,'claim.json');expected={'pair':'BTC','boundary':10};prior=proof['prior']
 if claim==expected:
  if prior is None:remove(root,'claim.json')
  else:durable(root,'claim.json',prior)
 elif claim!=prior:raise ValueError('claim_mismatch')

def act(root,variant,point):
 intent=read(root,'intent.json');proof={'intent':intent,'prior':None,'not_sent':True}
 killpoint(point,'beforeproof')
 if variant=='C':durable(root,'proof.json',proof)
 killpoint(point,'afterproof')
 if variant=='A':remove(root,'intent.json')
 else:release(root,proof)
 killpoint(point,'afterfirst')
 if variant=='A':release(root,proof)
 else:remove(root,'intent.json')
 killpoint(point,'aftersecond')
 if variant=='C':remove(root,'proof.json')

def recover(root,variant):
 intent=read(root,'intent.json');proof=read(root,'proof.json');claim=read(root,'claim.json')
 if variant=='C' and proof is not None:
  if (not isinstance(proof,dict) or proof.get('not_sent') is not True or
      set(proof)!={'intent','prior','not_sent'}):return 'BLOCKED_PROOF'
  if intent is not None and intent!=proof['intent']:return 'BLOCKED_MISMATCH'
  if intent is None:
   if claim!=proof['prior']:return 'BLOCKED_INCONSISTENT'
   remove(root,'proof.json');return 'READY'
  try:release(root,proof);remove(root,'intent.json');remove(root,'proof.json')
  except Exception:return 'BLOCKED_WRITE'
  return 'READY'
 if intent is not None:return 'UNKNOWN'
 if claim is not None:return 'STALE_CLAIM'
 return 'READY'
if len(sys.argv)>1 and sys.argv[1]=='child':
 act(Path(sys.argv[2]),sys.argv[3],sys.argv[4]);raise SystemExit(0)
start=time.monotonic();cpu=time.process_time();out={}
with tempfile.TemporaryDirectory() as t:
 for variant in 'ABC':
  out[variant]={}
  for point in ('beforeproof','afterproof','afterfirst','aftersecond','none'):
   root=Path(t,variant+'-'+point);root.mkdir();durable(root,'intent.json',{'id':'original','pair':'BTC','boundary':10});durable(root,'claim.json',{'pair':'BTC','boundary':10})
   child=subprocess.run([sys.executable,__file__,'child',str(root),variant,point],check=False)
   state=recover(root,variant)
   out[variant][point]={'exit':child.returncode,'state':state,'intent':read(root,'intent.json'),'claim':read(root,'claim.json'),'proof':read(root,'proof.json')}
 # Proof for different current intent must never release any claim.
 root=Path(t,'mismatch');root.mkdir();durable(root,'intent.json',{'id':'new'});durable(root,'claim.json',{'pair':'BTC','boundary':10});durable(root,'proof.json',{'intent':{'id':'old'},'prior':None,'not_sent':True})
 out['mismatch']={'state':recover(root,'C'),'intent':read(root,'intent.json'),'claim':read(root,'claim.json')}
 # A sent/unknown request never gets a not-sent proof; recovery must stay unknown.
 root=Path(t,'sent');root.mkdir();durable(root,'intent.json',{'id':'sent'});durable(root,'claim.json',{'pair':'BTC','boundary':10})
 out['sent']={'state':recover(root,'C'),'intent':read(root,'intent.json'),'claim':read(root,'claim.json')}
print(json.dumps({'cases':out,'wall_seconds':time.monotonic()-start,'parent_cpu_seconds':time.process_time()-cpu,'parent_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'child_cpu_seconds':resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime+resource.getrusage(resource.RUSAGE_CHILDREN).ru_stime},sort_keys=True))
