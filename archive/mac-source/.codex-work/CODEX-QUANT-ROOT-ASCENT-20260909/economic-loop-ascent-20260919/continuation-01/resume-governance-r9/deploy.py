"""CAS source install, retaining one preimage; activate only delegated registry input."""
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import B, REMOTE, run, save
N=B/'resume-governance-r9';files=sorted((N/'candidate').glob('*.py'))
revision=hashlib.sha256(b''.join(p.name.encode()+p.read_bytes() for p in files)).hexdigest()[:16]
qhash=hashlib.sha256((N/'qualify.py').read_bytes()).hexdigest()[:12]
qualifier='qualify-'+revision+'-'+qhash+'.py'
qualification=json.loads((N/('qualification-'+revision+'-'+qhash+'.json')).read_bytes())
assert all(x['returncode']==0 for x in qualification)
pin={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
tests=sorted((N/'governance-tests/runs').glob('*/results.json'),key=lambda p:p.stat().st_mtime)
test=json.loads(tests[-1].read_bytes())
assert test['passed'] and not test['source_changed_during_run']
tested={x['module']:x['sha256'] for x in test['sources']}
assert pin['research_development_governance.py'] in tested.values(), 'governance_changed_after_test'
expected={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
          (N/'fresh/20260920T041628901830Z/10_scripts').glob('*.py') if p.name in pin}
for name in pin: expected.setdefault(name,None)
code=r'''
import datetime,fcntl,hashlib,json,os,subprocess,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');N=Path(BASE);D=N/'deployment'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def frozen(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def replace(path,raw,st=None):
 fd,name=tempfile.mkstemp(prefix='.'+path.name+'.governed.',dir=path.parent)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(raw);os.fchmod(f.fileno(),st.st_mode&0o777 if st else 0o644)
   if st:os.fchown(f.fileno(),st.st_uid,st.st_gid)
   f.flush();os.fsync(f.fileno())
  os.replace(name,path)
  fd=os.open(path.parent,os.O_RDONLY)
  try:os.fsync(fd)
  finally:os.close(fd)
 finally:
  if os.path.exists(name):os.unlink(name)
with ExitStack() as stack:
 for path in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(path.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_transaction')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_changed')
 registry_path=R/'09_configs/research_programs_v1.json';before=registry_path.read_bytes();registry=json.loads(before)
 if sha(before)!='c34ed050fe82ff14ab5ca256e84bd9e036d5aaa15ec381d0dcfc389019a852e3':raise ValueError('registry_changed')
 if registry.get('development_governance'):raise ValueError('governance_already_registered')
 new={};pre={};stats={}
 for name,h in PINS.items():
  p=R/'10_scripts'/name
  if p.is_symlink():raise ValueError('symlink')
  pre[name]=p.read_bytes() if p.exists() else None;stats[name]=p.stat() if p.exists() else None
  if (sha(pre[name]) if pre[name] is not None else None)!=EXPECTED[name]:raise ValueError('runtime_drift:'+name)
  new[name]=(N/('candidate-'+REVISION)/name).read_bytes()
  if sha(new[name])!=h:raise ValueError('candidate_changed')
  compile(new[name],name,'exec')
 D.mkdir()
 for name,raw in pre.items():
  if raw is not None:frozen(D/'preimage'/name,raw)
 frozen(D/'preimage/registry.json',before)
 frozen(D/'intent.json',(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'old':EXPECTED,'new':PINS,'registry_sha256':sha(before),'test_reference':TEST_REF})+'\n').encode())
 applied=[];after=None
 try:
  for name in PINS:
   replace(R/'10_scripts'/name,new[name],stats[name]);applied.append(name)
  sys.path.insert(0,str(R/'10_scripts'))
  from research_development_governance import envelope,ref_at
  from research_development_supply_contract import encoded
  ref=ref_at(R,N/'delegation-envelope.json');env,base=envelope(R,ref,datetime.datetime.now(datetime.timezone.utc))
  if base['policy_id']!='economic-loop-supply-c01-20260919-repair4':raise ValueError('predecessor_changed')
  # The native real-source suite exercises current and restored legacy behavior.
  check=subprocess.run([sys.executable,'-B',str(N/QUALIFIER),str(R/'10_scripts')],capture_output=True,text=True,timeout=90)
  if check.returncode:raise ValueError('installed_behavior:'+check.stderr[-1500:])
  behavior=json.loads(check.stdout)
  if registry_path.read_bytes()!=before:raise ValueError('registry_cas')
  registry['development_governance']={**ref,'enabled':True}
  after=encoded(registry);replace(registry_path,after,registry_path.stat())
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED_DELEGATION_REGISTERED',
   'files':PINS,'preimage':EXPECTED,'registry_before_sha256':sha(before),'registry_after_sha256':sha(after),
   'envelope':ref,'existing_supply_unchanged_until_natural_observer':True,
   'behavior':behavior,'service_restart':False,'model_calls':0,'economic_attempts':0,
   'builder_acceptance':False,'next_consumer':'existing serialized research observer',
   'old_charges_preserved':env['old_charges'],'rollback':'source CAS + disable current governance/new admission; never rewind attempts/results/canonical'}
  frozen(D/'receipt.json',encoded(receipt))
 except BaseException:
  if after is not None and registry_path.read_bytes()==after:replace(registry_path,before,registry_path.stat())
  for name in reversed(applied):
   if pre[name] is None:(R/'10_scripts'/name).unlink()
   else:replace(R/'10_scripts'/name,pre[name],stats[name])
  raise
 print(json.dumps({'receipt':receipt,'sha256':sha((D/'receipt.json').read_bytes())}))
'''
result=run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\nPINS='+repr(pin)+'\nEXPECTED='+repr(expected)+
           '\nREVISION='+repr(revision)+'\nQUALIFIER='+repr(qualifier)+'\nTEST_REF='+repr(str(tests[-1].relative_to(B)))+'\n'+code,180)
save('resume-governance-r9/deploy-receipt.json',result)
print(json.dumps({'at':result['receipt']['at'],'status':result['receipt']['status'],'sha256':result['sha256']},indent=2))
