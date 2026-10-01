"""Append a new frozen successor and request affected-scope independent review."""
import base64
import json
import sys
import zlib
from pathlib import Path
W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
A=W/'abstention-authority-correction'
receipt=json.loads((A/'deploy-receipt.json').read_bytes())
assert json.loads((A/'restore-receipt.json').read_bytes())['successful']
assert json.loads((A/'hub-rehearsal-receipt.json').read_bytes())['successful']
# Large exact fixtures already reside in the immutable Hub rehearsal inventory.
paths=[p for p in A.iterdir() if p.is_file() and p.suffix in ('.py','.json','.md')
       and p.name not in ('actual-authority-fixture.json','actual-authority-supplement.json')]
paths += [W/n for n in ('AUTHORITY_BINDING_ACCEPTANCE.md','rehearse_authority_binding.py','deploy_authority_binding.py','restore_authority_binding.py','freeze_authority_binding.py')]
packed=base64.b64encode(zlib.compress(json.dumps({str(p.relative_to(W)):base64.b64encode(p.read_bytes()).decode() for p in paths}).encode())).decode()
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPACKED='+repr(packed)+'\nPINS='+repr(receipt['pins'])+'\n'+r'''
import base64,datetime,hashlib,json,subprocess,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);T=B/'abstention-authority-frozen';D=B/'abstention-authority-independent'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
assert not T.exists() and not D.exists()
files=[]
for n,b64 in json.loads(zlib.decompress(base64.b64decode(PACKED))).items():
 assert '..' not in Path(n).parts and not Path(n).is_absolute()
 p=B/'abstention-authority-build'/n;frozen(p,base64.b64decode(b64));files.append(ref(p))
prior=B/'abstention-frozen/delivery-manifest.json';old=json.loads(prior.read_bytes())
pins={Path(x['path']).name:x['sha256'] for x in old['deployed_runtime']};pins.update(PINS)
runtime=[]
for n,h in pins.items():
 p=R/'10_scripts'/n;assert sha(p.read_bytes())==h;runtime.append(ref(p))
for name in ('abstention-authority-deployment','abstention-authority-rehearsal'):
 for p in (B/name).rglob('*'):
  if p.is_file():files.append(ref(p))
manifest={k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')}
manifest.update(manifest_id='QF-C01-R48-ABSTENTION-AUTHORITY-CORRECTION-20260921',
 created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',
 immutable_delivery_manifest=True,status='DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',independent_acceptance=False,
 whole_mission_complete=False,files=files,deployed_runtime=runtime,
 scope=old['scope']+['Resolver-verified successor material authority carried consistently in request and receiver; allocation authority remains separately bound'],
 excluded=old['excluded'],predecessor=ref(prior),
 supersedes_delivery_identity=json.loads((B/'abstention-frozen/identity.json').read_bytes())['delivery_identity'],
 prior_findings=ref(B/'abstention-independent-completion/diag-material-authority.log'),
 supersede_semantics='Correct only the failed additive material binding; preserve prior frozen bytes, valid preceding acceptance, raw economic results and reservations.')
frozen(T/'delivery-manifest.json',encoded(manifest))
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((T/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=str(T/'delivery-manifest.json');frozen(T/'identity.json',encoded(identity))
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
assert subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()=='939e45c91d751fadd94dcd1b873ac3cb44846213'
assert sha((R/'10_scripts/hub_canonical_accept.py').read_bytes())=='b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d'
prompt=(B/'abstention-authority-build/AUTHORITY_BINDING_ACCEPTANCE.md').read_text()+'\nExact target: '+json.dumps(identity)+'\nExact output: '+str(D)+'\n'
frozen(D/'request.md',prompt.encode())
runner=(B/'abstention-independent-review/runner.py').read_text().replace("'960s'","'720s'").replace("'64'","'36'").replace("'900'","'660'")
frozen(D/'runner.py',runner.encode())
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity':identity,'manifest':manifest,'review_pid':p.pid,'review_directory':str(D),'old_session_resumed':False,'builder_edited_evaluator':False}))
''',180)
save('r48-continuation/abstention-authority-correction/freeze-receipt.json',out)
print(json.dumps({k:out[k] for k in ('at','identity','review_pid','review_directory')}))
