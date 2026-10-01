"""Identity/CAS guarded same-Mission deployment, serialized with existing observer."""
import base64
import json
from pathlib import Path
import shlex
import subprocess

A = Path(__file__).resolve().parent
REMOTE = r'''
import base64,fcntl,hashlib,json,os,subprocess,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';A=D/'sop-closure-20260910T141900Z'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host=host_identity(); payload=json.load(sys.stdin);A.mkdir(mode=0o750,exist_ok=True)
allowed={'OWNER_SOURCE.txt','receipt.json','consumer.py','authorize_google.py','test_consumer.py','observer_candidate_bridge.py','deploy.py'}
assert set(payload)==allowed
for name,encoded in payload.items():
    raw=base64.b64decode(encoded,validate=True);assert len(raw)<1000000
    path=A/name
    if path.exists():assert path.read_bytes()==raw,'STAGING_IDENTITY_CONFLICT'
    else:frozen(path,raw);path.chmod(0o640)
if (A/'deployment_receipt.json').exists():
    print((A/'deployment_receipt.json').read_text());sys.exit(0)
bridge=R/'10_scripts/observer_candidate_bridge.py'; module=R/'10_scripts/qf_knowledge_publication/consumer.py'
old=bridge.read_bytes();new=(A/bridge.name).read_bytes()
assert sha(old)=='3f7b39fe246542469673d1d1b4610b0358f66bdf061700f36b96dde65fd79229','LIVE_BRIDGE_CHANGED'
assert not module.exists() and not module.is_symlink(),'MODULE_EXISTS'
for name in ['consumer.py','authorize_google.py','observer_candidate_bridge.py','test_consumer.py']:
    compile((A/name).read_bytes(),name,'exec')
pre=A/'preimage';pre.mkdir(exist_ok=True);frozen(pre/bridge.name,old)
check=subprocess.run([sys.executable,'-B',str(A/'test_consumer.py')],cwd=R/'10_scripts',
    env=dict(os.environ,PYTHONPATH=str(R/'10_scripts')),capture_output=True,timeout=45)
frozen(A/'hub_tests.stdout',check.stdout);frozen(A/'hub_tests.stderr',check.stderr)
assert check.returncode==0,'BUILDER_TESTS_FAILED'
state=D/'knowledge/native-publication';state.mkdir(mode=0o700,exist_ok=True)
assert state.resolve()==state
lf=os.open('/run/lock/quant-fabric-research-observer.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
try:
    fcntl.flock(lf,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with deployment_lock():
        assert sha(bridge.read_bytes())==sha(old),'BRIDGE_CAS'
        info=metadata(bridge);record(pre/'metadata.json',info)
        try:
            frozen(module,(A/'consumer.py').read_bytes());module.chmod(0o644)
            install(bridge,new,info,expected_sha256=sha(old))
            smoke=subprocess.run(['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python','-B','-m','qf_knowledge_publication.consumer'],
                cwd=R/'10_scripts',capture_output=True,timeout=30)
            result=json.loads(smoke.stdout)
            assert smoke.returncode==0 and result['status']=='WAIT_GOOGLE_OFFLINE_GRANT'
            assert result['attempts']==0 and result['published'] is False
            proof={'mission':D.name,'at':datetime.now(timezone.utc).isoformat(),'host':host,
                'status':'DEPLOYED_BUILDER_TESTED_NOT_ACCEPTED','before_sha256':sha(old),
                'bridge_sha256':sha(new),'consumer_sha256':sha(module.read_bytes()),'smoke':result,
                'new_scheduler':False,'native_review_launched':False,'credentials_created':False,
                'new_research_tasks':0,'services_restarted':False,
                'rollback_behavior':'isolated original epilogue restored; local behavior equal',
                'tests_sha256':sha(check.stderr)}
            record(A/'deployment_receipt.json',proof)
        except BaseException:
            if sha(bridge.read_bytes())==sha(new):install(bridge,old,info,expected_sha256=sha(new))
            if module.exists() and sha(module.read_bytes())==sha((A/'consumer.py').read_bytes()):module.unlink()
            record(A/'rollback_failure_receipt.json',{'restored_bridge_sha256':sha(bridge.read_bytes())})
            raise
finally:os.close(lf)
print(json.dumps(proof))
'''
names=['OWNER_SOURCE.txt','receipt.json','consumer.py','authorize_google.py','test_consumer.py','observer_candidate_bridge.py','deploy.py']
payload={n:base64.b64encode((A/n).read_bytes()).decode() for n in names}
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85',
     '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=90)
(A/'deploy.stdout').write_bytes(p.stdout);(A/'deploy.stderr').write_bytes(p.stderr)
print(p.stdout.decode())
if p.returncode:raise SystemExit(p.stderr.decode())
