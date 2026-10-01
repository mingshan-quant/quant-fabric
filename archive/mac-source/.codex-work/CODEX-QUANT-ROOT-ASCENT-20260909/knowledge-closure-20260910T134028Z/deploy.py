"""Append supporting artifacts; transition one existing reader under its writer lock."""
import base64
import json
from pathlib import Path
import shlex
import subprocess

A=Path(__file__).resolve().parent
REMOTE=r'''
import base64,hashlib,importlib.util,json,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';A=D/'knowledge-closure-20260910T134028Z'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host=host_identity();payload=json.load(sys.stdin)
A.mkdir(mode=0o750,exist_ok=True)
for name,item in payload.items():
    assert '/' not in name and name in {'OWNER_CONTINUATION.md','receipt.json','DELIVERY.md','drive_record_receipt.json','mission_live_facts.py','test_knowledge_delivery.py','deploy.py'}
    raw=base64.b64decode(item,validate=True);assert len(raw)<65536
    p=A/name
    if p.exists():assert p.read_bytes()==raw,'ARTIFACT_CONFLICT:'+name
    else:frozen(p,raw);p.chmod(0o640)
assert sha((A/'OWNER_CONTINUATION.md').read_bytes())=='d916ae21f0cc5512c9f3da317e2863e02b734839322ddd48105a2d8254a5fea4'
if (A/'deployment_receipt.json').exists():
    print((A/'deployment_receipt.json').read_text());sys.exit(0)
sys.path.insert(0,str(R/'10_scripts'))
import observer_knowledge_projection as k
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
live=R/'10_scripts/mission_live_facts.py';oldraw=live.read_bytes();newraw=(A/'mission_live_facts.py').read_bytes()
assert sha(oldraw)=='087d700b84219bd9565d141f0bcf939722697bc67bb93400b36634b82b033282'
compile(newraw,str(live),'exec')
old=load('original_facts',live);new=load('candidate_facts',A/'mission_live_facts.py')
index=D/'knowledge/delivery-checkpoint.json'
assert not index.exists() and not index.is_symlink(),'INDEX_ALREADY_EXISTS'
entries=[]
for role,p,at in [('source_record',A/'OWNER_CONTINUATION.md','2026-09-10T13:47:54Z'),('coordination',A/'DELIVERY.md','2026-09-10T13:53:21Z'),('google_upload',A/'drive_record_receipt.json',json.loads((A/'drive_record_receipt.json').read_bytes())['recorded_at']),('native_approval',D/'approval-20260910-055218/launch_end.json','2026-09-10T13:16:06.195999Z')]:
    entries.append({'role':role,'path':str(p.relative_to(D)),'sha256':sha(p.read_bytes()),'recorded_at':at})
data={'schema':'mission-knowledge-index/v1','mission':k.MISSION,'entries':entries}
indexraw=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
out=D/'knowledge';pre=A/'transition';pre.mkdir(mode=0o750)
with deployment_lock(),k.writer(out):
    k.reconcile(out)
    frozen(pre/'mission_live_facts.preimage.py',oldraw)
    frozen(pre/'index.successor.json',indexraw)
    info=metadata(live)
    record(pre/'intent.json',{'host':host,'before':sha(oldraw),'after':sha(newraw),'metadata':info,'index_before':None,'index_after':sha(indexraw)})
    sys.modules['mission_live_facts']=old
    oldprojection=k.project_status(R)
    isolated=pre/'isolated';isolated.mkdir()
    for name in ('publication.json','latest_handoff.md'):frozen(isolated/name,(out/name).read_bytes())
    # Exercise candidate -> restored original behavior without touching real tasks.
    sys.modules['mission_live_facts']=new
    candidate=k.project_status(R)
    k.commit_projection(isolated,candidate)
    sys.modules['mission_live_facts']=old
    restored=k.commit_projection(isolated,oldprojection)
    assert k.commit_projection(isolated,oldprojection)['status']=='DEDUP_NOOP'
    assert k.current_publication(isolated)[2]==k.render(oldprojection,restored['revision'])
    try:
        frozen(index,indexraw);index.chmod(0o640)
        install(live,newraw,info,expected_sha256=sha(oldraw))
        sys.modules['mission_live_facts']=new
        p=k.project_status(R)
        assert len(p['payload']['runtime_facts']['knowledge_delivery']['records'])==4
        assert all(x['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for x in p['payload']['runtime_facts']['knowledge_delivery']['records'])
        publication=k.commit_unlocked(out,p)
        assert k.commit_unlocked(out,p)['status']=='DEDUP_NOOP'
        result={'task_id':k.MISSION,'at':datetime.now(timezone.utc).isoformat(),'status':'DEPLOYED_BUILDER_TESTED_NOT_ACCEPTED','publication':publication,'source_sha256':sha(newraw),'index_sha256':sha(indexraw),'functional_isolated_restore':'PASS','duplicate_commit':'DEDUP_NOOP','production_tasks_written':False,'services_restarted':False,'native_approval_retried':False,'new_scheduler':False,'initiator':'CURRENT_CODEX_SESSION'}
        record(A/'deployment_receipt.json',result)
    except BaseException:
        k.reconcile(out)
        if sha(live.read_bytes())==sha(newraw):install(live,oldraw,info,expected_sha256=sha(newraw))
        if index.exists() and sha(index.read_bytes())==sha(indexraw):index.unlink()
        sys.modules['mission_live_facts']=old;k.commit_unlocked(out,oldprojection)
        record(A/'deployment_failure.json',{'status':'ROLLED_BACK','at':datetime.now(timezone.utc).isoformat()});raise
print(json.dumps(result))
'''
names=['OWNER_CONTINUATION.md','receipt.json','DELIVERY.md','drive_record_receipt.json','mission_live_facts.py','test_knowledge_delivery.py','deploy.py']
payload={n:base64.b64encode((A/n).read_bytes()).decode() for n in names}
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=60)
with (A/'deploy.stdout').open('wb') as f:f.write(p.stdout)
with (A/'deploy.stderr').open('wb') as f:f.write(p.stderr)
if p.returncode:raise SystemExit(p.stderr.decode())
print(p.stdout.decode())
