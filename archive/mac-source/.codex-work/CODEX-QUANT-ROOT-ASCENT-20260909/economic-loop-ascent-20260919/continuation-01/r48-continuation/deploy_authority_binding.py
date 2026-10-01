"""CAS-install a validated successor binding; no material or task publication."""
import base64
import json
import sys
import zlib
from pathlib import Path

W = Path(__file__).resolve().parent
sys.path.insert(0, str(W.parent))
from context import run, save, REMOTE, SSH
SSH.insert(1, '-C')
A = W / 'abstention-authority-correction'
test = json.loads((A / 'hub-rehearsal-receipt.json').read_bytes())
assert test['successful']
names = ('research_development_governance.py', 'research_development_supply.py')
files = {name: (A / name).read_text() for name in names}
packed = base64.b64encode(zlib.compress(json.dumps(files).encode())).decode()
value = run('BASE=' + repr(REMOTE + '/r48-continuation') + '\nPACKED=' + repr(packed) + '\n' + r'''
import base64,datetime,fcntl,hashlib,importlib,json,sys,zlib
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-authority-deployment'
sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as S
import research_development_governance as G
sha=lambda b:hashlib.sha256(b).hexdigest()
new={n:v.encode() for n,v in json.loads(zlib.decompress(base64.b64decode(PACKED))).items()}
expected={'research_development_supply.py':'c6012ea7a42ff09082a2d88f6d7428c2b7b733ae73fdb56bb98f942b19179f1d',
 'research_development_governance.py':'9b825f9ef7b30e2ad684bb38a6682d53d43718b1e5dc130b2116989f7099d693'}
def inspect():
 reg=S.load(R/S.REGISTRY);pol=S.load(S.checked(R,reg['development_supply']))
 historical=S.rounds_at(R,pol);planning=S.planning_rounds(R,pol,historical)
 rows=[]
 for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json')):
  req=S.load(p);policy=S.load(p.parent.parent.parent/'policy.json')
  assert S.model_request(policy,req['sequence'],req['context'],S.load(S.checked(R,policy['template']))['model_observations'])==req['task']
  G.validate_context(R,policy,req,reg,for_admission=False)
  rows.append({'task_id':req['task']['task_id'],'sha256':sha(p.read_bytes())})
 preserved={str(p.relative_to(R)):sha(p.read_bytes()) for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/decision.json'))}
 return {'historical_last':historical[-1]['decision']['status'],
  'planning_last':planning[-1]['decision']['status'],'requests':rows,'decisions':preserved,
  'registry_sha256':sha((R/S.REGISTRY).read_bytes()),
  'parent_envelope_sha256':sha((B/'parent-allocation/envelope.json').read_bytes())}
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('existing_revision_requires_reconciliation')
 assert sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
 original={n:(R/'10_scripts'/n).read_bytes() for n in new}
 assert {n:sha(b) for n,b in original.items()}==expected
 before=inspect()
 for n,b in original.items():S.frozen(D/'preimage'/n,b)
 for n,b in new.items():compile(b,n,'exec');S.frozen(D/'candidate'/n,b)
 S.frozen(D/'intent.json',S.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'expected':expected,'pins':{n:sha(b) for n,b in new.items()}}))
 S.frozen(D/'before.json',S.encoded(before))
 try:
  for n,b in new.items():S.replace_checked(R/'10_scripts'/n,original[n],b)
  G=importlib.reload(G);S=importlib.reload(S)
  after=inspect();assert before==after
  assert after['historical_last']=='EXECUTION_FAILURE' and after['planning_last']=='HONEST_ABSTAIN'
  out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED_PENDING_INDEPENDENT_REVIEW',
   'pins':{n:sha(b) for n,b in new.items()},'before':before,'after':after,
   'root_registry_envelope_requests_decisions_unchanged':True,'task_created':False,'model_calls':0,
   'service_restart':False,'material_published':False,'economic_execution':False,
   'scope':'Carry the resolver-verified successor material authority into both producer and verifier bindings; parent allocation reference remains unchanged',
   'rollback':'Restore these two preimages under the same locks only after reconciling any new successor requests; never remove history or refund reservations'}
  S.frozen(D/'receipt.json',S.encoded(out))
 except BaseException as exc:
  for n,b in original.items():S.replace_checked(R/'10_scripts'/n,(R/'10_scripts'/n).read_bytes(),b)
  G=importlib.reload(G);S=importlib.reload(S)
  restored=inspect();assert restored==before
  S.frozen(D/'rollback.json',S.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'error':str(exc),'restored':restored}))
  raise
print(json.dumps(out))
''', 120)
save('r48-continuation/abstention-authority-correction/deploy-receipt.json', value)
print(json.dumps(value))
