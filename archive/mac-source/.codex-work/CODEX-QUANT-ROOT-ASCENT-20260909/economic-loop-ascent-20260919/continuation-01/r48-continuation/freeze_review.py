"""Freeze the installed delta and start exactly one uninvolved native review."""
import base64
import hashlib
import json
import sys
import zlib
import shutil
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent;sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE,SSH
SSH.insert(1,'-C')
deployment=json.loads((B/'deploy-final-receipt.json').read_bytes())
revision=deployment['receipt']['revision'];pins=deployment['receipt']['files']
build=B/('build-'+revision);build.mkdir(exist_ok=True)
for name,h in pins.items():
    if hashlib.sha256((B/'candidate'/name).read_bytes()).hexdigest()!=h:raise ValueError('local_source_changed')
    shutil.copyfile(B/'candidate'/name,build/name)
old=json.loads((C/'resume-governance-r9/frozen/delivery-manifest.json').read_bytes())
paths=[p for p in B.iterdir() if p.is_file() and p.suffix in ('.json','.md','.py','.txt')]
for name in ('build-'+revision,'preimage','parent-allocation'):
    paths += [p for p in (B/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.log' and p.stat().st_size<2000000]
# Tests are retained under their declared relative layout for independent replay.
paths += [B/'candidate/test_parent_governance.py',B/'candidate/test_legacy_governance.py']
paths += list((B/'candidate/runs').glob('*/results.json')) + list((B/'candidate/runs').glob('*/parent-results.json'))
payload={str(p.relative_to(B)):base64.b64encode(p.read_bytes()).decode() for p in set(paths)}
compressed=base64.b64encode(zlib.compress(json.dumps(payload).encode())).decode()
result=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nimport zlib,base64,json\nPAYLOAD=json.loads(zlib.decompress(base64.b64decode('+repr(compressed)+')))\nPINS='+repr(pins)+'\n'+r'''
import base64,datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
def ref(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
files=[]
for name,encoded in PAYLOAD.items():
 p=B/name;raw=base64.b64decode(encoded)
 if not p.is_relative_to(B) or '..' in Path(name).parts:raise ValueError('path')
 if p.exists() and p.read_bytes()!=raw:p=B/'frozen/source-custody'/hashlib.sha256(raw).hexdigest()/name
 frozen(p,raw);files.append(ref(p))
runtime=[]
for name,h in PINS.items():
 p=R/'10_scripts'/name
 if ref(p)['sha256']!=h:raise ValueError('runtime_drift')
 runtime.append(ref(p))
files += [ref(p) for p in (B/'deployment').rglob('*') if p.is_file()]
files += [ref(p) for p in (B/'json-roundtrip-correction').rglob('*') if p.is_file()]
files += [ref(p) for p in (B/'economic-truth').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.log']
for name in ('delivery.json','delivery-manifest.json','delivery-receipt.json','functional-recovery-smoke.json','STAGE_RETURN.md'):
 p=B/'capacity'/name
 if p.exists():files.append(ref(p))
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,'deployed_runtime':runtime}))
''',240)
manifest={k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')}
manifest.update(manifest_id='QF-C01-R48-FINITE-PARENT-ECONOMIC-TRUTH-CAPACITY-20260920',created_at=result['at'],
    builder='OpenAI Codex',registry_role='CURRENT_FROZEN_DELIVERY',immutable_delivery_manifest=True,
    status='DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE',independent_acceptance=False,whole_mission_complete=False,
    files=result['files'],deployed_runtime=result['deployed_runtime'],
    scope=['finite_parent_transition_and_existing_observer','bounded_cost_observed_input_feedback',
           'append_only_R48_economic_correction','dependency_proven_capacity_cleanup_and_recovery'],
    excluded=['20_percent_disk_target_not_reached','independent_positive_or_live','infinite_parent_refill',
              'natural_next_research_until_observed','destination_publication_until_readback'],
    predecessor={'manifest_id':old['manifest_id'],'manifest_path':REMOTE+'/resume-governance-r9/frozen/delivery-manifest.json'},
    supersede_semantics='Only declared live source delta; preserve old allocations, trials, reports, results, evidence and acceptance.')
save('r48-continuation/frozen/delivery-manifest.json',manifest)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha(B/'frozen/delivery-manifest.json'),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
identity['manifest_path']=REMOTE+'/r48-continuation/frozen/delivery-manifest.json'
save('r48-continuation/frozen/identity.json',identity)
stage_files([B/'frozen/delivery-manifest.json',B/'frozen/identity.json'])
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE);D=B/'independent-review';H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
if D.exists():raise ValueError('reconcile_existing_review')
if subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()!='939e45c91d751fadd94dcd1b873ac3cb44846213':raise ValueError('judge_identity')
D.mkdir(mode=0o700)
prompt=(B/'ACCEPTANCE_REQUEST.md').read_text()+'\nTarget directory: '+str(B)+'\nOutput: '+str(D)+'\nFrozen target: '+(B/'frozen/identity.json').read_text()
(D/'request.md').write_text(prompt)
runner="""import datetime,hashlib,json,os,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent;H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
env=dict(os.environ)
for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=30s','960s','nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','48','--run-budget','900','--query-file',str(D/'request.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'command':cmd,'approval_override':False}));rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_acceptance':True}))
"""
(D/'runner.py').write_text(runner)
with (D/'launcher.log').open('xb') as f:p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'output':str(D),'uninvolved_native_context':True,'old_session_resumed':False,'approval_override':False}))
''',45)
save('r48-continuation/acceptance-launch.json',out);print(json.dumps({'identity':identity,'launch':out}))
