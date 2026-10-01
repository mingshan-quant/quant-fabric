"""Install one tested source generation; existing observer owns future work."""
import hashlib
import json
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent;sys.path.insert(0,str(C))
from context import run,save,REMOTE
identities=sorted(B.glob('build-*-identity.json'),key=lambda p:p.stat().st_mtime)
identity=json.loads(identities[-1].read_bytes());revision=identity['revision'];pins=identity['pins']
qualification=json.loads((B/('build-'+revision+'-qualification.json')).read_bytes())
if not all(x['returncode']==0 for x in qualification):raise ValueError('qualification')
expected={n:hashlib.sha256((B/'preimage'/n).read_bytes()).hexdigest() if (B/'preimage'/n).exists() else None for n in pins}
CODE=r'''
import datetime,fcntl,hashlib,json,os,subprocess,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'deployment'
sha=lambda b:hashlib.sha256(b).hexdigest()
def frozen(p,raw):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def replace(p,raw,st):
 fd,n=tempfile.mkstemp(prefix='.'+p.name+'.r48.',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(raw);os.fchmod(f.fileno(),st.st_mode&0o777 if st else 0o644)
   if st:os.fchown(f.fileno(),st.st_uid,st.st_gid)
   f.flush();os.fsync(f.fileno())
  os.replace(n,p)
 finally:
  if os.path.exists(n):os.unlink(n)
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_deployment')
 root=R/'00_root_seed/current_root_package.json'
 if sha(root.read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
 rp=R/'09_configs/research_programs_v1.json';before=rp.read_bytes();reg=json.loads(before)
 if sha(before)!='fa4826e5b3dc888c855303db2b88b01b86709c8e992e614874805a24ea1d3459':raise ValueError('registry_drift')
 pre={};stats={};new={}
 for n,h in PINS.items():
  p=R/'10_scripts'/n
  if p.is_symlink():raise ValueError('symlink')
  pre[n]=p.read_bytes() if p.exists() else None;stats[n]=p.stat() if p.exists() else None
  if (sha(pre[n]) if pre[n] is not None else None)!=EXPECTED[n]:raise ValueError('source_drift:'+n)
  new[n]=(B/('build-'+REVISION)/n).read_bytes()
  if sha(new[n])!=h:raise ValueError('candidate_drift')
  compile(new[n],n,'exec')
 D.mkdir()
 for n,raw in pre.items():
  if raw is not None:frozen(D/'preimage'/n,raw)
 frozen(D/'preimage/registry.json',before)
 frozen(D/'intent.json',json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'old':EXPECTED,'new':PINS,'registry_sha256':sha(before)}).encode())
 applied=[];after=None
 try:
  for n in PINS:replace(R/'10_scripts'/n,new[n],stats[n]);applied.append(n)
  check=subprocess.run([sys.executable,'-B',str(B/'native_qualifier.py'),str(R/'10_scripts')],capture_output=True,text=True,timeout=90)
  if check.returncode:raise ValueError('installed_behavior:'+check.stderr[-2000:])
  sys.path.insert(0,str(R/'10_scripts'))
  from research_development_governance import envelope,ref_at
  from research_development_supply_contract import encoded
  ref=ref_at(R,B/'parent-allocation/envelope.json');value,base=envelope(R,ref,datetime.datetime.now(datetime.timezone.utc))
  if {k:reg['development_supply'][k] for k in ('path','sha256')}!=value['predecessor_policy']:raise ValueError('predecessor_drift')
  if rp.read_bytes()!=before:raise ValueError('registry_cas')
  reg['development_governance']={'enabled':True,**ref}
  after=encoded(reg);replace(rp,after,rp.stat())
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED_PARENT_REGISTERED',
   'revision':REVISION,'files':PINS,'preimage':EXPECTED,'registry_before_sha256':sha(before),'registry_after_sha256':sha(after),
   'parent':ref,'child_pointer_unchanged_until_existing_observer':True,'old_charges':value['old_charges'],
   'old_reserved_worker_seconds':value['old_reserved_worker_seconds'],'behavior':json.loads(check.stdout),
   'service_restart':False,'economic_attempts_created_by_builder':0,'acceptance':False,
   'next_consumer':'existing serialized Hermes research observer',
   'rollback':'CAS source+registry restoration before child publication; after publication disable new admissions, retain matched v2 consumers until inflight settles; never rewind ledgers'}
  frozen(D/'receipt.json',encoded(receipt))
 except BaseException as e:
  if after is not None and rp.read_bytes()==after:replace(rp,before,rp.stat())
  for n in reversed(applied):
   if pre[n] is None:(R/'10_scripts'/n).unlink()
   else:replace(R/'10_scripts'/n,pre[n],stats[n])
  frozen(D/'rollback-on-error.json',json.dumps({'error':type(e).__name__+':'+str(e),'sources_restored':True,'registry_restored':rp.read_bytes()==before}).encode())
  raise
print(json.dumps({'receipt':receipt,'sha256':sha((D/'receipt.json').read_bytes())}))
'''
result=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nREVISION='+repr(revision)+'\nPINS='+repr(pins)+'\nEXPECTED='+repr(expected)+'\n'+CODE,180)
save('r48-continuation/deploy-receipt.json',result)
print(json.dumps(result))
