"""Freeze one operating component in the original Mission; never accept it."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
import sys
ROOT=Path('/opt/quant-fabric');M='CODEX-QUANT-ROOT-ASCENT-20260909';D=ROOT/'04_reports'/M;R=D/'r3'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,sha,record,frozen
host=host_identity();target=R/'operating_delivery_manifest.json';out=R/'FROZEN'
assert not target.exists() and not out.exists(),'ALREADY_FROZEN_DO_NOT_OVERWRITE'
assert sha((D/'closure_R2_manifest.json').read_bytes())=='96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
live={}
for name in ['attention-10895fd53868fef7.json','reporting-a5e33f84f44f6def.json']:
    for row in json.loads((R/'deployment-plans'/name).read_bytes())['files']:live[row['target']]=row['after_sha256']
for name,digest in json.loads((R/'knowledge/correction-pins.json').read_bytes()).items():
    if name.startswith('candidate/'):live['10_scripts/'+Path(name).name]=digest
for path,digest in live.items():assert sha((ROOT/path).read_bytes())==digest,path
assert len(live)==10
files=[];seen=set()
def add(path,role):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path in seen:return
    assert path.resolve()==path
    raw=path.read_bytes();assert len(raw)<20*1024*1024
    files.append({'path':str(path),'sha256':sha(raw),'size':len(raw),'role':role});seen.add(path)
for p in R.rglob('*'):
    if not p.is_file() or any(x.startswith('.') or x=='__pycache__' for x in p.relative_to(R).parts) or p.suffix in {'.pyc','.pyo'}:continue
    if p.name in {'latest_handoff.md','publication.json'} and 'isolated' not in p.parts:continue
    add(p,'R3_COMPONENT_EVIDENCE_OR_SOURCE_NOT_INDEPENDENT_ACCEPTANCE')
for p in (D/'knowledge/r3-received').iterdir():add(p,'OWNER_CONTINUATION_AND_RECEIPT')
for path in live:add(ROOT/path,'DEPLOYED_RUNTIME_SOURCE')
out.mkdir(mode=0o750)
frozen(out/'README.md',(R/'DELIVERY.md').read_bytes())
frozen(out/'MISSION.snapshot.md',(D/'MISSION.md').read_bytes())
scope={'mission':M,'component':'R3_OPERATIONS','mission_complete':False,'independent_acceptance':False,
       'economic_delta_this_r3':0,'root_changed':False,'mac_r2_timer_recreated':False,'services_restarted':False,
       'r2_superseded':False,'builder_tests':{'reporting':75,'knowledge':61,'attention':41},
       'formal_acceptance':'NOT_PROVEN','natural_morning_first_active':'2026-09-11T06:00:00+08:00',
       'new_plan_budget':'NO_NEW_ALLOCATION_PROVEN_OLD_6_OF_6_CHARGED',
       'unattended_drive':'OFFLINE_AUTHORIZATION_AND_CONSUMPTION_GAP','live_sources':live,'host':host}
record(out/'scope.json',scope)
for p in out.iterdir():add(p,'FROZEN_SCOPE_AND_ACCEPTANCE_PROCEDURE')
manifest={'manifest_id':M+'-R3-OPERATIONS','task_id':M,'delivery_revision':'R3-OPS',
          'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
          'generated_at':datetime.now(timezone.utc).isoformat(),
          'active_root_sha256':'30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
          'builder':'OpenAI Codex','mission_complete':False,'independent_acceptance':False,
          'status':'PARTIAL_BUILDER_DELIVERY_WITH_OPEN_OBLIGATIONS',
          'component_scope':'OPERATING_CONTINUATION_NOT_NEW_ROOT_OR_R2_SUPERSESSION',
          'related_r2_manifest_sha256':'96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469',
          'files':sorted(files,key=lambda x:x['path'])}
record(target,manifest);raw=target.read_bytes()
identity=sha(json.dumps({'manifest_id':manifest['manifest_id'],'manifest_sha256':sha(raw),'active_root_sha256':manifest['active_root_sha256']},sort_keys=True,separators=(',',':')).encode())
receipt={'manifest_path':str(target),'manifest_sha256':sha(raw),'delivery_identity':identity,'files':len(files),
         'mission_complete':False,'independent_acceptance':False,'root_changed':False,'r2_superseded':False}
record(out/'freeze_receipt.json',receipt);print(json.dumps(receipt))
