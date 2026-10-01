"""Append same-Mission references; reuse the existing source index, not a queue."""
import base64,json,shlex,subprocess
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import base64,json,sys,subprocess,hashlib
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
A=D/'sop-closure-20260910T141900Z';K=D/'knowledge-closure-20260910T134028Z'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host_identity(); payload=json.load(sys.stdin)
for name,encoded in payload.items():
    assert name in {'DELIVERY.md','drive_receipt.json','test_auth_setup.py','SOP-1.connector-text.md','publish_references.py'}
    b=base64.b64decode(encoded,validate=True);assert len(b)<65536
    path=A/name
    if path.exists():assert path.read_bytes()==b
    else:frozen(path,b)
sys.path.insert(0,str(R/'10_scripts'));import observer_knowledge_projection as k
if (A/'reference_receipt.json').exists():print((A/'reference_receipt.json').read_text());sys.exit(0)
at=datetime.now(timezone.utc).isoformat()
proof=subprocess.run([sys.executable,'-B',str(A/'test_auth_setup.py')],cwd=R/'10_scripts',
    env={'PYTHONPATH':str(R/'10_scripts'),'PATH':'/usr/bin:/bin'},capture_output=True,timeout=20)
frozen(A/'auth_tests.stdout',proof.stdout);frozen(A/'auth_tests.stderr',proof.stderr);assert proof.returncode==0
check=subprocess.run(['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python','-B',str(A/'authorize_google.py')],
    cwd=R/'10_scripts',env={'PYTHONPATH':str(R/'10_scripts'),'PATH':'/usr/bin:/bin'},capture_output=True,timeout=20)
auth=json.loads(check.stdout);assert auth['status']=='DESKTOP_OAUTH_CLIENT_REQUIRED' and not auth['listening']
record(A/'auth_default_live.json',{'at':at,'returncode':check.returncode,'result':auth,'not_oauth_success':True})
source=json.loads((A/'receipt.json').read_bytes())
refs={
    'source_record':('SOP_SOURCE_RECEIPT.json',dict(source,original_path=str((A/'OWNER_SOURCE.txt').relative_to(D)))),
    'coordination':('SOP_SUCCESSOR_REFERENCE.json',{'at':at,'mission':D.name,'role':'BUILDER_SUPPORTING_DELIVERY_NOT_ACCEPTANCE',
        'delivery_path':str((A/'DELIVERY.md').relative_to(D)),'delivery_sha256':sha((A/'DELIVERY.md').read_bytes()),
        'drive_file_id':'16UhcIoY3-Zd5s0tvTWKov2pWUOuk3KRA','native_review':'STOPPED_WAIT_OWNER_ATTENDANCE',
        'research_request':{'state':'REQUESTED_NOT_GRANTED','executions':1,'seconds':1800,'concurrency':1,'retry':False,'model_calls':0},
        'google':'CONSUMER_DEPLOYED_WAIT_DESKTOP_CLIENT_AND_OWNER_CONSENT','canonical_accepted':False}),
    'google_upload':('SOP_DRIVE_RECEIPT.json',json.loads((A/'drive_receipt.json').read_bytes()))}
for role,(name,data) in refs.items():record(K/name,data)
with deployment_lock(),k.writer(D/'knowledge'):
    index=D/'knowledge/delivery-checkpoint.json';old=index.read_bytes()
    assert sha(old)=='e730fca9c89fba626188c20aa62778cfa083359a20ca9a5dd89592e83a466068','INDEX_CHANGED'
    frozen(A/'index.preimage.json',old); data=json.loads(old)
    for row in data['entries']:
        if row['role'] in refs:
            name,_=refs[row['role']];target=K/name
            row.update(path=str(target.relative_to(D)),sha256=sha(target.read_bytes()),recorded_at=at)
    new=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    frozen(A/'index.successor.json',new);install(index,new,metadata(index),expected_sha256=sha(old))
    # No manual projection commit: the existing natural observer must consume this.
    projection=k.project_status(R)
    assert all(row['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for row in projection['payload']['runtime_facts']['knowledge_delivery']['records'])
    mission=D/'MISSION.md';before=mission.read_bytes()
    assert sha(before)=='b04f99d5684e12b0f9000e89800e117a9a1addd9f93e5cbf62d6ce92da06ac0e','MISSION_CHANGED'
    prefix=('## Fixed SOP Runtime Integration / 2026-09-10\n\n'
      'Same Mission. Current Builder increment: '+A.name+'/DELIVERY.md.\n'
      'Owner source b13cb174f9a7d2f4ede41d17bf8d8fd7aadea1cbf3fe5d46a50f7c0cffcfb081 received.\n'
      'Existing observer now calls the single bounded native Drive consumer after its control work.\n'
      'Missing client/offline grant remains fail-closed; real OAuth/upload not proved.\n'
      'No new scheduler, research grant, task, native acceptance launch or root.\n'
      '16 isolated consumer/rollback behavior tests and 6 auth preparation tests; Builder only.\n'
      'Owner actions remain separate: Desktop OAuth client/consent; explicit Mac attendance for native acceptance;\n'
      'one research allocation <=1800s, concurrency1, zero model calls, no retry if no existing allocation is supplied.\n'
      'No Codex background invocation receipt is claimed. Keep one same-Mission pending obligation, not a retry loop.\n'
      'Natural observer/Mac/06:00-06:05 consumers remain. Read timed receipts; no self-acceptance.\n'
      'Historical text below remains byte-preserved and is superseded only for these runtime facts.\n\n').encode()
    frozen(A/'MISSION.preimage.md',before);frozen(A/'MISSION.successor.md',prefix+before)
    install(mission,prefix+before,metadata(mission),expected_sha256=sha(before))
result={'at':at,'status':'REFERENCES_INSTALLED_WAIT_NATURAL_CONSUMPTION','index_sha256':sha(new),'mission_sha256':sha(mission.read_bytes()),
        'manual_projection_commit':False,'alias_role':'small compatibility reference records only; original source stored once',
        'source_reference_sha256':sha((K/'SOP_SOURCE_RECEIPT.json').read_bytes()),'coordination_reference_sha256':sha((K/'SOP_SUCCESSOR_REFERENCE.json').read_bytes())}
record(A/'reference_receipt.json',result);print(json.dumps(result))
'''
names=['DELIVERY.md','drive_receipt.json','test_auth_setup.py','SOP-1.connector-text.md','publish_references.py']
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85',
     '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,input=json.dumps({n:base64.b64encode((A/n).read_bytes()).decode() for n in names}).encode(),capture_output=True,timeout=60)
(A/'references.stdout').write_bytes(p.stdout);(A/'references.stderr').write_bytes(p.stderr)
print(p.stdout.decode())
if p.returncode:raise SystemExit(p.stderr.decode())
