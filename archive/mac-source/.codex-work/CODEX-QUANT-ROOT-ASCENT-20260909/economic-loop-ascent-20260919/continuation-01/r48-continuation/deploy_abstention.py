"""Install a narrow governance disposition; never enqueue or edit a result."""
import base64
import hashlib
import json
import sys
import zlib
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,SSH,REMOTE
SSH.insert(1,'-C')
A=W/'abstention-correction'
test=json.loads((A/'test-results-v2.json').read_bytes())
if not test.get('successful'):
    raise ValueError('candidate tests not complete')
hubtest=json.loads((A/'hub-rehearsal-receipt.json').read_bytes())
if not hubtest.get('successful'):
    raise ValueError('Hub isolated tests not complete')
names=('research_proposal_abstention.py','research_development_material_reopen.py',
       'research_development_governance.py','research_development_supply.py')
payload={n:(A/n).read_text() for n in names}
assert {n:hashlib.sha256((A/n).read_bytes()).hexdigest() for n in names}==hubtest['candidate_pins']
packed=base64.b64encode(zlib.compress(json.dumps(payload).encode())).decode()
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,datetime,fcntl,hashlib,importlib,json,sys,zlib
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-deployment'
sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as S
import research_development_governance as G
import research_development_material_reopen as M
from research_program_controller import program_runtime
sha=lambda b:hashlib.sha256(b).hexdigest()
new={n:v.encode() for n,v in json.loads(zlib.decompress(base64.b64decode(PACKED))).items()}
expected={'research_development_supply.py':'39225ba7448b54e234a7e7212c1ae1b140344879effac8782463e32635aafcda',
 'research_development_governance.py':'5adc0c81217d8a15ab6891b4de5111f07d5ad275693436a8a8ee4859427f57cd',
 'research_development_material_reopen.py':'386a4c649a53119268f638e92669ee2a2244789c9bab9bf9e169f08024b8caf1',
 'research_proposal_abstention.py':None}
def inspect():
 reg=S.load(R/S.REGISTRY);policy=S.load(S.checked(R,reg['development_supply']))
 rounds=S.rounds_at(R,policy);planned=S.planning_rounds(R,policy,rounds)
 active=next(p for p in reg['programs'] if p.get('enabled'))
 selection,_=program_runtime(S.load(S.checked(R,active)),R)
 choice=S.decision(policy,planned,selection['status'],datetime.datetime.now(datetime.timezone.utc))
 reqs=[]
 for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json')):
  req=S.load(p);pol=S.load(p.parent.parent.parent/'policy.json')
  assert S.model_request(pol,req['sequence'],req['context'],S.load(S.checked(R,pol['template']))['model_observations'])==req['task']
  G.validate_context(R,pol,req,reg,for_admission=False);reqs.append(req['task']['task_id'])
 return {'current_policy':reg['development_supply'],'historical_last':rounds[-1]['decision'],
  'planning_last':planned[-1]['decision'],'next_choice':choice,'reconstructed_requests':reqs,
  'old_decision_hashes':{str(r['directory']/'decision.json'):sha((r['directory']/'decision.json').read_bytes()) for r in rounds if r.get('decision')}}
def install(name,raw):
 p=R/'10_scripts'/name
 if p.exists():S.replace_checked(p,p.read_bytes(),raw)
 else:S.frozen(p,raw)
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_abstention_deployment')
 original={n:(R/'10_scripts'/n).read_bytes() if (R/'10_scripts'/n).exists() else None for n in new}
 assert {n:sha(b) if b is not None else None for n,b in original.items()}==expected
 assert sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
 before=inspect();registry=(R/S.REGISTRY).read_bytes()
 for n,b in original.items():
  if b is not None:S.frozen(D/'preimage'/n,b)
 for n,b in new.items():compile(b,n,'exec');S.frozen(D/'candidate'/n,b)
 S.frozen(D/'intent.json',S.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'expected':expected,'pins':{n:sha(b) for n,b in new.items()}}))
 S.frozen(D/'before.json',S.encoded(before))
 try:
  for n,b in new.items():install(n,b)
  M=importlib.reload(M);G=importlib.reload(G);S=importlib.reload(S)
  after=inspect()
  assert before['old_decision_hashes']==after['old_decision_hashes']
  assert after['historical_last']['status']=='EXECUTION_FAILURE'
  assert after['planning_last']['status']=='HONEST_ABSTAIN'
  assert after['next_choice']['status']=='WAIT_MATERIAL_INPUT_OR_GOVERNANCE'
  assert after['next_choice']['reopen_if']
  assert (R/S.REGISTRY).read_bytes()==registry
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED_PENDING_INDEPENDENT_REVIEW',
   'before':before,'after':after,'pins':{n:sha(b) for n,b in new.items()},'registry_unchanged':True,'task_created':False,
   'service_restart':False,'charges_unchanged':True,'consumer':'existing observer on natural tick',
   'economic_effect':False,'abstention_reasons':'MODEL_PRIOR_NOT_VERIFIED_SOURCE_ABSENCE',
   'rollback':'Restore all three modified modules from preimage under the same locks; preserve all canonical/registry/reservation records and append-only dispositions. Remove the new pure module only when unreferenced. New v2 reopen requests must be reconciled before restoring a consumer unable to reconstruct them.'}
  S.frozen(D/'receipt.json',S.encoded(receipt))
 except BaseException as exc:
  for n,b in original.items():
   if b is not None:install(n,b)
   elif (R/'10_scripts'/n).exists() and sha((R/'10_scripts'/n).read_bytes())==sha(new[n]):(R/'10_scripts'/n).unlink()
  M=importlib.reload(M);G=importlib.reload(G);S=importlib.reload(S);restored=inspect()
  S.frozen(D/'rollback.json',S.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'error':str(exc),'restored':restored}))
  raise
print(json.dumps(receipt))
''',120)
save('r48-continuation/abstention-correction/deploy-receipt.json',value)
print(json.dumps({'at':value['at'],'status':value['status'],'pins':value['pins'],
 'old_decision':value['after']['historical_last']['status'],
 'current_planning':value['after']['planning_last']['status'],
 'choice':value['after']['next_choice'],
 'frozen_requests_reconstructed':len(value['after']['reconstructed_requests'])}))
