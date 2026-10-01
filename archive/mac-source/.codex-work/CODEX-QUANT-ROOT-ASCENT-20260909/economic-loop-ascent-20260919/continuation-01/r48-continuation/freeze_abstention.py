"""Freeze the installed delta and launch one fresh independent native review."""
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
receipt=json.loads((A/'deploy-receipt.json').read_bytes())
assert receipt['status']=='INSTALLED_PENDING_INDEPENDENT_REVIEW'
assert json.loads((A/'restore-receipt.json').read_bytes())['successful']
assert json.loads((A/'hub-rehearsal-receipt.json').read_bytes())['successful']
paths=[p for p in A.rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md') and '__pycache__' not in p.parts]
paths.extend(W/n for n in ('ABSTENTION_ACCEPTANCE_REQUEST.md','deploy_abstention.py',
 'rehearse_abstention.py','verify_abstention_restore.py','freeze_abstention.py'))
files={str(p.relative_to(W)):base64.b64encode(p.read_bytes()).decode() for p in paths}
payload=base64.b64encode(zlib.compress(json.dumps(files).encode())).decode()
result=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nBLOB='+repr(payload)+'\nPINS='+repr(receipt['pins'])+'\n'+r'''
import base64,datetime,hashlib,json,os,subprocess,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);T=B/'abstention-frozen';D=B/'abstention-independent-review'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
if T.exists() or D.exists():raise ValueError('existing_abstention_freeze_or_review_must_reconcile')
inventory=[]
for n,b64 in json.loads(zlib.decompress(base64.b64decode(BLOB))).items():
 if '..' in Path(n).parts:raise ValueError('path')
 p=B/'abstention-build'/n;frozen(p,base64.b64decode(b64));inventory.append(ref(p))
runtime=[]
for n,h in PINS.items():
 p=R/'10_scripts'/n
 assert sha(p.read_bytes())==h
 runtime.append(ref(p))
for p in (B/'abstention-deployment').rglob('*'):
 if p.is_file():inventory.append(ref(p))
for p in (B/'abstention-rehearsal').rglob('*'):
 if p.is_file():inventory.append(ref(p))
prior=B/'successor-frozen/delivery-manifest.json';old=json.loads(prior.read_bytes())
manifest={k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')}
manifest.update(manifest_id='QF-C01-R48-AUTHENTICATED-ABSTENTION-20260921',
 created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',
 immutable_delivery_manifest=True,status='DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',independent_acceptance=False,
 whole_mission_complete=False,files=inventory,deployed_runtime=runtime,
 scope=['strict governance-only disposition of completed authenticated null-contract abstention',
 'append-only planning classification and existing material-reopen integration; no Worker success rewrite',
 'original failed result, charge, frozen requests and positive verification preserved'],
 excluded=old['excluded']+['whole Mission, all model schema errors, model source-absence claims, profitability or new independent economic evidence'],
 predecessor=ref(prior),supersede_semantics='Only this explicit additive governance interpretation; preceding acceptance, raw records and charges remain.')
frozen(T/'delivery-manifest.json',encoded(manifest))
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((T/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=str(T/'delivery-manifest.json');frozen(T/'identity.json',encoded(identity))
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
assert subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()=='939e45c91d751fadd94dcd1b873ac3cb44846213'
D.mkdir(mode=0o700)
prompt=(B/'abstention-build/ABSTENTION_ACCEPTANCE_REQUEST.md').read_text()+'\nFrozen target: '+json.dumps(identity)+'\nOutput directory: '+str(D)+'\nPreceding accepted verdict: '+str(B/'successor-independent-completion/verdict.json')
frozen(D/'request.md',prompt.encode());frozen(D/'runner.py',(B/'successor-independent-completion/runner.py').read_bytes())
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':identity,'manifest':manifest,'review':{'pid':p.pid,'output':str(D),'old_session_resumed':False,'approval_override':False}}))
''',120)
save('r48-continuation/abstention-correction/freeze-receipt.json',result)
print(json.dumps({'identity':result['identity'],'review':result['review']}))
