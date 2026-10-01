"""Same-Mission reference publication and checkpoint; never acceptance or retry."""
import base64,json,shlex,subprocess
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import base64,hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';A=D/'knowledge-closure-20260910T134028Z'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host=host_identity();payload=json.load(sys.stdin)
for name,data in payload.items():
    assert '/' not in name and not name.startswith('.') and len(name)<100
    raw=base64.b64decode(data,validate=True);assert len(raw)<100000
    path=A/name
    if path.exists():assert path.read_bytes()==raw,'SUPPORTING_ARTIFACT_CONFLICT:'+name
    else:frozen(path,raw);path.chmod(0o640)
sys.path.insert(0,str(R/'10_scripts'));import observer_knowledge_projection as k
out=D/'knowledge';index=out/'delivery-checkpoint.json'
with deployment_lock(),k.writer(out):
    k.reconcile(out)
    if (A/'final_reference_receipt.json').exists():
        print((A/'final_reference_receipt.json').read_text());sys.exit(0)
    old=index.read_bytes();assert sha(old)=='6b0403b9dc55c9c699ddf6d89b209a2b6de25ba9b9d7ac032ab99657bfa2ccd6'
    frozen(A/'delivery-checkpoint.preimage.json',old)
    data=json.loads(old);mac=json.loads((A/'chain-final.json').read_bytes())
    assert mac['mac_equals_hub_snapshot'] and mac['mac_contains_new_record_sha256'] and mac['mac_note_matches_checkpoint']
    data['entries'].append({'role':'mac_mirror','path':A.name+'/chain-final.json','sha256':sha((A/'chain-final.json').read_bytes()),'recorded_at':mac['observed_at']})
    for row in data['entries']:
        if row['role']=='coordination':
            row.update(path=A.name+'/CLOSURE.md',sha256=sha((A/'CLOSURE.md').read_bytes()),recorded_at='2026-09-10T14:00:27Z')
    new=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    frozen(A/'delivery-checkpoint.successor.json',new)
    install(index,new,metadata(index),expected_sha256=sha(old))
    projected=k.project_status(R)
    pub=k.commit_unlocked(out,projected)
    assert k.commit_unlocked(out,projected)['status']=='DEDUP_NOOP'
    mission=D/'MISSION.md';before=mission.read_bytes()
    assert sha(before)=='fd274f854c91a832633ee074def9b32f469bac0bd463b0ec517f30b467364e8b','MISSION_CHANGED'
    prefix=('## Knowledge Delivery Checkpoint / 2026-09-10\n\nSame Mission, no new Root. See `'+A.name+'/CLOSURE.md`.\n'
    'Owner source received: d916ae21f0cc5512c9f3da317e2863e02b734839322ddd48105a2d8254a5fea4.\n'
    'Source coverage fixed in existing reader, mission-live-facts/v3; v2 retained.\n'
    '47 Builder tests; isolated restored publication behavior PASS; no self-acceptance.\n'
    'Source records, session Drive upload, unattended publication, and Mac mirror are separate.\n'
    'Natural Hub revision87 -> session Drive readback -> natural Mac receipt at13:58:34 UTC match.\n'
    'Hub->Drive offline grant/client missing; native publisher scheduling not found in bounded scan.\n'
    'No automatic Google upload, qualified acceptance, seventh experiment or budget refill is claimed.\n'
    'Stopped native review stays stopped. Do not open a window until Owner explicitly can attend; native consent must be real.\n'
    'Budget governance, economic work and Sep11 morning natural observation remain pending with scoped consumers/gaps.\n'
    'Original frozen targets and deleted Mac r2 loop unchanged. History below is byte-preserved.\n\n').encode()
    frozen(A/'MISSION.preimage.md',before);frozen(A/'MISSION.successor.md',prefix+before)
    install(mission,prefix+before,metadata(mission),expected_sha256=sha(before))
    result={'task_id':k.MISSION,'at':datetime.now(timezone.utc).isoformat(),'status':'SCOPED_KNOWLEDGE_CLOSURE_BUILDER_PROOF_WITH_EXTERNAL_AND_ACCEPTANCE_GAPS','host':host,'publication':pub,'index_sha256':sha(new),'mission_sha256':sha(mission.read_bytes()),'mac_proof_revision':87,'drive_proof_revision':87,'native_approval_retried':False,'independent_acceptance':False}
    record(A/'final_reference_receipt.json',result)
    files=[]
    for p in sorted(A.rglob('*')):
        if p.is_file() and not p.is_symlink() and p.name not in {'supporting_manifest.json'}:
            b=p.read_bytes();files.append({'path':str(p.relative_to(A)),'sha256':sha(b),'bytes':len(b)})
    record(A/'supporting_manifest.json',{'task_id':k.MISSION,'artifact_kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET','registry_role':'PACKAGE_MANIFEST_DEPENDENCY','frozen_R2_R3_modified':False,'independent_acceptance':False,'files':files})
    result['manifest_sha256']=sha((A/'supporting_manifest.json').read_bytes())
print(json.dumps(result))
'''
names=[p.name for p in A.iterdir() if p.is_file() and p.suffix in {'.py','.md','.json','.txt'}]
payload={n:base64.b64encode((A/n).read_bytes()).decode() for n in names}
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=60)
if p.returncode:raise SystemExit(p.stderr.decode())
result=json.loads(p.stdout);(A/'finalize_result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
