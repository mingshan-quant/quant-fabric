"""CAS additive fresh-admission identity; never rewrite reservations or history."""
import hashlib
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent;C=W.parent;sys.path.insert(0,str(C))
from context import run,save,SSH,REMOTE
SSH.insert(1,'-C')
tests=json.loads((W/'dedup-correction/test-results.json').read_bytes())
pre=json.loads((W/'dedup-delta/native-preflight.json').read_bytes())
if pre['reconstruction_returncode']!=0:raise ValueError('preflight')
pins={n:hashlib.sha256(p.read_bytes()).hexdigest() for n,p in {
 'fresh_behavior_identity.py':W/'dedup-correction/fresh_behavior_identity.py',
 'research_development_supply.py':W/'dedup-delta/research_development_supply.py'}.items()}
v=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPINS='+repr(pins)+'\n'+r'''
import datetime,fcntl,hashlib,json,os,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'dedup-deployment'
sha=lambda b:hashlib.sha256(b).hexdigest()
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded
def install(path,raw):
 if path.exists():replace_checked(path,path.read_bytes(),raw)
 else:frozen(path,raw)
with ExitStack() as stack:
 for path in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(path.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_dedup_deployment')
 original=(R/'10_scripts/research_development_supply.py').read_bytes()
 if sha(original)!='3a6564ce80b461277f89613335f09c9baf9315048bba043d1ba4432e596e4691':raise ValueError('source_drift')
 if (R/'10_scripts/fresh_behavior_identity.py').exists():raise ValueError('module_exists_reconcile')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
 sources={n:(B/('dedup-delta' if n=='research_development_supply.py' else 'dedup-correction')/n).read_bytes() for n in PINS}
 for n,raw in sources.items():
  if sha(raw)!=PINS[n]:raise ValueError('candidate_drift')
  compile(raw,n,'exec')
 frozen(D/'preimage/research_development_supply.py',original)
 registry=(R/'09_configs/research_programs_v1.json').read_bytes()
 frozen(D/'registry-at-switch.json',registry)
 frozen(D/'intent.json',encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pins':PINS,'preimage':sha(original),'scope':'fresh-admission-only'}))
 try:
  install(R/'10_scripts/fresh_behavior_identity.py',sources['fresh_behavior_identity.py'])
  install(R/'10_scripts/research_development_supply.py',sources['research_development_supply.py'])
  import importlib
  import research_development_supply as S
  import research_development_governance as G
  S=importlib.reload(S)
  from fresh_behavior_identity import behavior_dsl
  reg=S.load(R/S.REGISTRY);behavior=S.observed_execution_keys(R,reg,identity=behavior_dsl)
  reconstructed=[]
  for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json')):
   q=S.load(p);policy=S.load(p.parent.parent.parent/'policy.json')
   task=S.model_request(policy,q['sequence'],q['context'],S.load(S.checked(R,policy['template']))['model_observations'])
   if task!=q['task']:raise ValueError('frozen_request_changed')
   G.validate_context(R,policy,q,reg,for_admission=False);reconstructed.append(q['task']['task_id'])
  if (R/'09_configs/research_programs_v1.json').read_bytes()!=registry:raise ValueError('unexpected_registry_write')
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pins':PINS,'status':'INSTALLED',
   'historical_behavior_keys':sorted(behavior),'frozen_requests_exact_and_valid':reconstructed,
   'registry_unchanged':True,'service_restart':False,'economic_attempts_created':0,
   'rollback':'Restore saved supply.py under same locks; remove only unreferenced new module. Never rewind registry, reservations, tasks or evidence.',
   'limits':'Conservative structural identity only; lt/lte and sample-equivalent different mathematics remain distinct. No independent economic acceptance.'}
  frozen(D/'receipt.json',encoded(receipt))
 except BaseException as exc:
  install(R/'10_scripts/research_development_supply.py',original)
  p=R/'10_scripts/fresh_behavior_identity.py'
  if p.exists() and sha(p.read_bytes())==PINS['fresh_behavior_identity.py']:p.unlink()
  frozen(D/'rollback.json',encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'error':str(exc),'source_restored':sha((R/'10_scripts/research_development_supply.py').read_bytes())==sha(original)}))
  raise
print(json.dumps(receipt))
''',120)
save('r48-continuation/dedup-delta/deploy-receipt.json',v)
print(json.dumps(v))
