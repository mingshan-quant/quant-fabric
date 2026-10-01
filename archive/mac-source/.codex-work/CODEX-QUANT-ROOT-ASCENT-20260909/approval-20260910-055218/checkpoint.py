"""Record the stopped native attempt without retrying it or changing acceptance."""
import base64
import json
from pathlib import Path
import shlex
import subprocess

A = Path(__file__).resolve().parent
REMOTE = r"""
import base64, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
A=D/'approval-20260910-055218'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host=host_identity()
status=A/'STATUS.md'
assert sha(status.read_bytes())=='4628b0af96e98da3cbab49b790f5f59005463d59c486c449010010aa5fa3e493'
ended=json.loads((A/'launch_end.json').read_bytes())
assert ended['status']=='STOPPED_ON_NATIVE_BLOCK_NO_RETRY'
with deployment_lock():
    receipt=A/'checkpoint_receipt.json'
    if receipt.exists():
        result=json.loads(receipt.read_bytes())
        assert sha((D/'MISSION.md').read_bytes())==result['mission_after']
    else:
        mission=D/'MISSION.md'
        old=mission.read_bytes()
        assert sha(old)=='0a6ec4f60f5e74e111fb0ace7f10bf68414b3610736bdd3e74d8262add20d724','MISSION_CAS_CHANGED'
        prefix=b'''## September 10 Native Review Checkpoint / 13:18 UTC

Same Mission, no new Root or acceptance target. Latest scoped record:
`approval-20260910-055218/STATUS.md`.
Owner continuation received and read: Drive 1V8Eqf3eWbEOIgae4GNcSH93RIvgoaGmR.
Clean temporary native review 20260910_211441_6cff59 reached an approval timeout
on its first terminal action. No approval or command execution occurred. Its own
launcher stopped it; one-attempt marker prevents automatic retry. Do not resume
old unqualified sessions, reset this marker, bypass approval, or infer acceptance.
Ordinary engineering autonomy remains; native protected review is locally blocked.
No new economic execution or independent positive evidence. Existing research
program is BUDGET_COMPLETE; parent allocation remains UNKNOWN, not automatically
refilled. Conditional next comparison needs one legitimate charged allocation,
<=1800 seconds, concurrency one, no retry. Six prior charges remain.
No model/provider/API configuration change, new scheduler, or Mac r2 loop.
Morning consumers are preserved; future natural delivery is not yet proved here.
Private Drive readback of this same STATUS.md matched all 5003 bytes and SHA256:
4628b0af96e98da3cbab49b790f5f59005463d59c486c449010010aa5fa3e493.
https://drive.google.com/file/d/1rZFHUUy4Bxtgd_NYDJ3Q9ohG9Qi-xf08/view
This is a session publication, not unattended Hub Drive authentication proof.
History below remains byte-preserved and does not override these scoped facts.

'''
        new=prefix+old
        frozen(A/'MISSION.preimage.md',old)
        frozen(A/'MISSION.successor.md',new)
        info=metadata(mission)
        record(A/'checkpoint_intent.json',{'host':host,'before':sha(old),'after':sha(new),'metadata':info})
        install(mission,new,info,expected_sha256=sha(old))
        assert mission.read_bytes()==new and new.endswith(old)
        result={'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909','at':datetime.now(timezone.utc).isoformat(),
            'mission_before':sha(old),'mission_after':sha(new),'history_preserved':True,
            'role':'SUPPORTING_COORDINATION_RECORD_NOT_ACCEPTANCE','independent_acceptance':False,
            'drive_id':'1rZFHUUy4Bxtgd_NYDJ3Q9ohG9Qi-xf08','drive_readback_sha256':sha(status.read_bytes()),
            'drive_private_owner_only':True,'approval_injected':False,'review_retried':False,
            'rollback':'CAS restore MISSION.preimage.md with checkpoint_intent metadata; retain successor history'}
        record(receipt,result)
    out={}
    for name in ('MISSION.preimage.md','MISSION.successor.md','checkpoint_intent.json','checkpoint_receipt.json','native_attempt_evidence.json'):
        raw=(A/name).read_bytes()
        out[name]={'base64':base64.b64encode(raw).decode(),'sha256':sha(raw)}
    print(json.dumps({'receipt':result,'files':out}))
"""
args = ['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=10', 'root@47.239.19.85',
        '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p = subprocess.run(args, capture_output=True, timeout=45, check=True)
data = json.loads(p.stdout)
for name, item in data['files'].items():
    raw = base64.b64decode(item['base64'], validate=True)
    dst = A/name
    if dst.exists():
        assert dst.read_bytes() == raw
    else:
        with dst.open('xb') as f:
            f.write(raw)
mission = A.parent/'MISSION.md'
before = (A/'MISSION.preimage.md').read_bytes()
after = (A/'MISSION.successor.md').read_bytes()
assert mission.read_bytes() in (before, after), 'LOCAL_MISSION_CHANGED'
mission.write_bytes(after)
print(json.dumps(data['receipt'], indent=2))
