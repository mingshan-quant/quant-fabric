"""Freeze installed successor scope and launch one independent native review."""
import base64
import hashlib
import json
import sys
import zlib
from pathlib import Path

C=Path(__file__).resolve().parent;sys.path.insert(0,str(C))
from context import run,save,SSH,REMOTE
SSH.insert(1,'-C');W=C/'r48-continuation'
config=json.loads((W/'successor-freeze-input.json').read_bytes())
payload={str(Path(p).relative_to(C)):base64.b64encode(Path(p).read_bytes()).decode()
         for p in config['local_files']}
expected={n:hashlib.sha256(base64.b64decode(b)).hexdigest() for n,b in payload.items()}
reused=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nEXPECTED='+repr(expected)+'\n'+r'''
import hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
if (B/'successor-independent-review').exists() or (B/'successor-frozen').exists():raise ValueError('existing_review_or_freeze_reconcile')
missing=[]
for name,h in EXPECTED.items():
 p=B/'successor-build'/name;original=B.parent/name
 if '..' in Path(name).parts:raise ValueError('path')
 if p.exists():
  if hashlib.sha256(p.read_bytes()).hexdigest()!=h:raise ValueError('staging_conflict')
 elif original.is_file() and hashlib.sha256(original.read_bytes()).hexdigest()==h:frozen(p,original.read_bytes())
 else:missing.append(name)
print(json.dumps({'missing':missing,'reused':len(EXPECTED)-len(missing)}))
''',60)
for name in reused['missing']:
 blob=base64.b64encode(zlib.compress(json.dumps({name:payload[name]}).encode())).decode()
 run('BASE='+repr(REMOTE+'/r48-continuation')+'\nBLOB='+repr(blob)+'\n'+r'''
import base64,hashlib,json,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
for n,v in json.loads(zlib.decompress(base64.b64decode(BLOB))).items():
 p=B/'successor-build'/n
 if '..' in Path(n).parts:raise ValueError('path')
 raw=base64.b64decode(v);frozen(p,raw)
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))
''',60)
result=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nCONFIG='+repr(config)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import base64,datetime,hashlib,json,os,subprocess,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
files=[]
for name,h in EXPECTED.items():
 p=B/'successor-build'/name
 if not p.is_relative_to(B) or '..' in Path(name).parts:raise ValueError('custody_path')
 if sha(p.read_bytes())!=h:raise ValueError('staged_hash')
 files.append(ref(p))
old=json.loads((B/'frozen/delivery-manifest.json').read_bytes())
runtime=[]
for name,h in CONFIG['runtime_pins'].items():
 p=R/'10_scripts'/name
 if sha(p.read_bytes())!=h:raise ValueError('runtime_drift:'+name)
 runtime.append(ref(p))
for name in CONFIG['remote_evidence']:
 p=Path(name)
 p.resolve().relative_to(R)
 files.append(ref(p))
manifest={k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')}
manifest.update(manifest_id=CONFIG['manifest_id'],created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
 builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',immutable_delivery_manifest=True,
 status='DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',independent_acceptance=False,whole_mission_complete=False,
 files=files,deployed_runtime=runtime,scope=CONFIG['scope'],excluded=old['excluded'],
 predecessor=ref(B/'frozen/delivery-manifest.json'),
 supersede_semantics='Only the explicitly changed implementation and read-side interpretation. Preserve all old frozen artifacts, decisions, allocations, charges, results and acceptance.')
target=B/'successor-frozen';frozen(target/'delivery-manifest.json',encoded(manifest))
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((target/'delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
identity['manifest_path']=str(target/'delivery-manifest.json');frozen(target/'identity.json',encoded(identity))
D=B/'successor-independent-review';H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
if D.exists():raise ValueError('review_exists_reconcile_do_not_relaunch')
if subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()!='939e45c91d751fadd94dcd1b873ac3cb44846213':raise ValueError('acceptor_identity')
D.mkdir(mode=0o700)
prompt=(B/'DELTA_ACCEPTANCE_REQUEST.md').read_text()+'\nAdditional delta: strict verified malformed-model-output rejection may continue within the SAME finite parent cap, preserving original failed tasks and decisions. Authentication, network, timeout, missing guards or unknown failures must remain stopped. Historical disposition must bind raw canonical evidence and unchanged charges. The reporting delta must distinguish current mount samples from hash-bound frozen batch net reduction; no missing/bad-hash proof may become PASS. Test affected behavior independently. Do not request or manufacture new research.\nFrozen target: '+json.dumps(identity)+'\nOutput directory: '+str(D)
frozen(D/'request.md',prompt.encode())
runner=(B/'independent-review/runner.py').read_bytes()
frozen(D/'runner.py',runner)
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'identity':identity,'manifest':manifest,'review':{'pid':p.pid,'output':str(D),'old_session_resumed':False,'approval_override':False}}))
''',180)
save('r48-continuation/successor-freeze-receipt.json',result)
print(json.dumps({'identity':result['identity'],'review':result['review']}))
