"""Append same-Mission evidence and CAS its checkpoint; no production/acceptance writes."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

C = Path(__file__).resolve().parent
REMOTE = r'''
import base64,hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
C=D/'continuation-20260910-045339'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host=host_identity()
payload=json.load(sys.stdin)
assert payload['scope']=='continuation-20260910-045339'
assert len(payload['files'])<200
rows=[]
with deployment_lock():
    for row in payload['files']:
        rel=Path(row['relative_path'])
        assert not rel.is_absolute() and '..' not in rel.parts
        p=C/rel
        assert p.resolve().is_relative_to(C) and not p.is_symlink()
        raw=base64.b64decode(row['data'],validate=True)
        assert len(raw)==row['size'] and sha(raw)==row['sha256']
        assert len(raw)<10*1024*1024
        p.parent.mkdir(parents=True,exist_ok=True,mode=0o750)
        if p.exists():
            assert p.is_file() and sha(p.read_bytes())==row['sha256'],str(rel)
            action='EXISTING_IDENTICAL_REUSED'
        else:
            frozen(p,raw)
            p.chmod(0o640)
            action='APPENDED'
        rows.append({'path':str(p),'sha256':row['sha256'],'size':len(raw),'action':action})
    mission=D/'MISSION.md'
    old=mission.read_bytes()
    checkpoint=(C/'MISSION_CHECKPOINT.md').read_bytes()
    pre=C/'mission-checkpoint'
    if pre.exists():
        mr=json.loads((pre/'receipt.json').read_bytes())
        assert sha(old)==mr['after'],'MISSION_CHANGED_AFTER_CHECKPOINT'
    else:
        assert sha(old)=='d8559223f836ae1f305532b3ab50f1e18963d190ff1ed4cb875372689d58cf4b','MISSION_CAS_CHANGED'
        pre.mkdir(mode=0o750)
        frozen(pre/'MISSION.preimage.md',old)
        new=checkpoint+b'\n'+old
        frozen(pre/'MISSION.successor.md',new)
        info=metadata(mission)
        record(pre/'intent.json',{'host':host,'before':sha(old),'after':sha(new),'metadata':info})
        install(mission,new,info,expected_sha256=sha(old))
        assert mission.read_bytes()==new and new.endswith(old)
        mr={'before':sha(old),'after':sha(new),'history_byte_preserved':True,
            'root_changed':False,'acceptance_changed':False,'rollback':'CAS restore MISSION.preimage.md using intent metadata; do not erase successor history'}
        record(pre/'receipt.json',mr)
    for p in pre.iterdir():
        raw=p.read_bytes()
        rows.append({'path':str(p),'sha256':sha(raw),'size':len(raw),'action':'CHECKPOINT_CUSTODY'})
    manifest=C/'continuation_manifest.json'
    if manifest.exists():
        data=json.loads(manifest.read_bytes())
        assert {(r['path'],r['sha256']) for r in data['files']}=={(r['path'],r['sha256']) for r in rows}
    else:
        record(manifest,{'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909',
            'artifact_kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET',
            'registry_role':'PACKAGE_MANIFEST_DEPENDENCY','revision':'CONTINUATION-20260910-045339',
            'created_at':datetime.now(timezone.utc).isoformat(),'host':host,
            'mission_complete':False,'independent_acceptance':False,
            'frozen_R2_R3_modified':False,'new_economic_execution_count':0,
            'related_frozen_manifest_sha256s':['96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469',
                'ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24'],
            'read_previously_not_reread_after_review_denial':{'OWNER_CONTINUATION.txt':'76ba494de1d01d9165853792d454bce5e1468c6203ea2479d5fe5425603cbf65'},
            'files':sorted(rows,key=lambda r:r['path'])})
    result={'status':'APPENDED_SAME_MISSION_PARTIAL_NOT_ACCEPTED','at':datetime.now(timezone.utc).isoformat(),
            'manifest':str(manifest),'manifest_sha256':sha(manifest.read_bytes()),'files':len(rows),
            'appended_file_bytes':sum(r['size'] for r in rows if r['action']=='APPENDED'),
            'mission_receipt':str(pre/'receipt.json'),'mission_sha256':mr['after'],
            'critical_boundary':'NATIVE_APPROVAL_AND_QUALIFIED_INDEPENDENT_ACCEPTANCE_UNRESOLVED'}
    dest=C/'publication_receipt.json'
    if not dest.exists(): record(dest,result)
    print(json.dumps(result))
'''

already_received = {'OWNER_CONTINUATION.txt', 'receipt.json', 'HERMES_CONTINUE.md',
                    'hermes_owner_forward.txt', 'acceptance_runtime_raw.json',
                    'launch_existing_hermes.py'}
generated_after = {'publication_receipt.json', 'continuation_manifest.json', 'DRIVE_ENTRY.md',
                   'drive_receipt.json', 'drive_readback.json', 'publication.stderr.txt'}
rows = []
for p in sorted(C.rglob('*')):
    if not p.is_file() or p.is_symlink():
        continue
    rel = p.relative_to(C)
    if any(x.startswith('.') or x == '__pycache__' for x in rel.parts) or p.suffix in {'.pyc', '.pyo'}:
        continue
    if len(rel.parts) == 1 and p.name in already_received | generated_after:
        continue
    if rel.parts[0] in {'mission-checkpoint', 'hermes-independent'}:
        continue
    raw = p.read_bytes()
    rows.append({'relative_path':str(rel),'size':len(raw),
                 'sha256':hashlib.sha256(raw).hexdigest(),'data':base64.b64encode(raw).decode()})
payload = json.dumps({'scope':C.name,'files':rows}).encode()
assert len(payload)<20*1024*1024
argv=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes',
      '-o','ConnectTimeout=10','root@47.239.19.85',
      '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+__import__('shlex').quote(REMOTE)]
p=subprocess.run(argv,input=payload,capture_output=True,timeout=90)
(C/'publication.stderr.txt').write_bytes(p.stderr)
if p.returncode:
    raise SystemExit(p.stderr.decode(errors='replace'))
result=json.loads(p.stdout)
(C/'publication_receipt.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
