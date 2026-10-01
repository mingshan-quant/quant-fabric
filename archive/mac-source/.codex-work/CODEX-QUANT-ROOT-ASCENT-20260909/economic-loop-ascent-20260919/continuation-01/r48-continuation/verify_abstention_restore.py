"""Restore actual preimages in isolation and exercise read-only behavior."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-deployment';V=D/'restore-verification'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
intent=json.loads((D/'intent.json').read_bytes())
assert not V.exists()
copied={}
for n,h in intent['expected'].items():
 if h is None:continue
 raw=(D/'preimage'/n).read_bytes();assert sha(raw)==h
 frozen(V/'restored'/n,raw);copied[n]=h
script=r"""
import json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');V=Path(__file__).resolve().parent
sys.path[:0]=[str(V/'restored'),str(R/'10_scripts')]
import research_development_supply as S
import research_development_governance as G
import research_development_material_reopen as M
assert Path(S.__file__).parent==V/'restored' and Path(G.__file__).parent==V/'restored' and Path(M.__file__).parent==V/'restored'
reg=S.load(R/S.REGISTRY);pol=S.load(S.checked(R,reg['development_supply']))
rounds=S.rounds_at(R,pol);planned=S.planning_rounds(R,pol,rounds)
assert rounds[-1]['decision']['status']=='EXECUTION_FAILURE'
assert planned[-1]['decision']['status']=='EXECUTION_FAILURE'
ids=[]
for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json')):
 req=S.load(p);policy=S.load(p.parent.parent.parent/'policy.json')
 if 'material_reopen' in req['context'] and req['context']['material_reopen'].get('prior_abstention_disposition_reference'):
  raise ValueError('new_v2_request_requires_reconciliation_before_rollback')
 assert S.model_request(policy,req['sequence'],req['context'],S.load(S.checked(R,policy['template']))['model_observations'])==req['task']
 G.validate_context(R,policy,req,reg,for_admission=False);ids.append(req['task']['task_id'])
print(json.dumps({'restored_failure_disposition':'EXECUTION_FAILURE','frozen_requests_reconstructed':ids,'modules':{m.__name__:m.__file__ for m in (S,G,M)},'production_writes':False}))
"""
frozen(V/'exercise.py',script.encode())
p=subprocess.run([sys.executable,'-B',str(V/'exercise.py')],capture_output=True,text=True,timeout=90)
frozen(V/'output.txt',(p.stdout+'\n'+p.stderr).encode())
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'restored_hashes':copied,
 'returncode':p.returncode,'successful':p.returncode==0,'scope':'ISOLATED_FUNCTIONAL_RESTORE_NOT_PRODUCTION_ROLLBACK',
 'behavior':json.loads(p.stdout) if p.returncode==0 else None,'production_rewound':False,
 'future_guard':'If v2 material-reopen requests have since been reserved, preserve their compatible verifier until those obligations are reconciled; never delete requests or refund.'}
frozen(V/'receipt.json',encoded(receipt));print(json.dumps(receipt))
''',120)
save('r48-continuation/abstention-correction/restore-receipt.json',value)
print(json.dumps(value))
if not value['successful']:raise SystemExit(1)
