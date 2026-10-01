"""Publish only the prepared attended entrance; never launch Hermes or change policy."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

A=Path(__file__).resolve().parent
names=['OWNER_CONTINUATION.txt','receipt.json','REVIEW_CHECKLIST.md',
       'launch_attended_review.py','Open_Hermes_R3_Acceptance.command','test_launch.py']
rows=[]
for name in names:
    b=(A/name).read_bytes()
    rows.append({'name':name,'data':base64.b64encode(b).decode(),
                 'sha256':hashlib.sha256(b).hexdigest(),'size':len(b)})
code=r'''
import base64,hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record
host=host_identity()
A=D/'approval-20260910-055218'
A.mkdir(exist_ok=True,mode=0o750)
rows=json.load(sys.stdin)
assert len(rows)==6
out=[]
for r in rows:
    assert Path(r['name']).name==r['name']
    b=base64.b64decode(r['data'],validate=True)
    assert len(b)==r['size'] and sha(b)==r['sha256']
    p=A/r['name']
    assert not p.is_symlink()
    if p.exists(): assert p.read_bytes()==b,'EXISTING_ENTRY_DIFFERS'
    else:
        frozen(p,b)
        p.chmod(0o640)
    out.append({'path':str(p),'sha256':sha(p.read_bytes()),'size':len(b)})
r={'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909','at':datetime.now(timezone.utc).isoformat(),
   'status':'NATIVE_ATTENDED_ENTRY_PREPARED_NOT_STARTED','host':host,'files':out,
   'old_session_resumed':False,'model_api_provider_config_modified':False,
   'approval_override':False,'native_approval_received':False,'economic_execution_delta':0,
   'builder_launch_tests':6,'original_frozen_R2_R3_modified':False,
   'deepseek_notice':'OWNER_REPORTED_ONLY_NO_MIGRATION_OR_SCHEDULE',
   'native_attempt_started':(A/'launch_started.json').exists()}
p=A/'entry_receipt.json'
if not p.exists(): record(p,r)
print(json.dumps(r))
'''
argv=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10',
      'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(code)]
p=subprocess.run(argv,input=json.dumps(rows).encode(),capture_output=True,timeout=40)
if p.returncode:raise SystemExit(p.stderr.decode())
r=json.loads(p.stdout)
(A/'entry_receipt.json').write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(r,indent=2))
