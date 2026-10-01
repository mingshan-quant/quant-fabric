"""Wait boundedly for the existing observer; never invoke or create a scheduler."""
import json,shlex,subprocess
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import json,time,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');K=D/'knowledge-closure-20260911-claim-fault';N=D/'knowledge'
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,sha,record
host_identity()
end=time.monotonic()+240
while time.monotonic()<end:
    p=(N/'publication.json').read_bytes();m=json.loads(p);b=(N/'latest_handoff.md').read_bytes()
    ref=m['documents'][0]
    if sha(b)==ref['sha256'] and b'knowledge-closure-20260911-claim-fault/coordination.json' in b:
        rec={'at':datetime.now(timezone.utc).isoformat(),'status':'EXISTING_NATURAL_OBSERVER_CONSUMED_INDEX','manual_observer_invoked':False,'revision':m['revision'],'handoff_sha256':sha(b),'publication_sha256':sha(p),'index_sha256':sha((N/'delivery-checkpoint.json').read_bytes()),'canonical_acceptance':False,'unattended_google':json.loads((N/'native-publication/consumer-state.json').read_bytes())}
        record(K/'natural-consumption.json',rec);print(json.dumps(rec));break
    time.sleep(10)
else:
    raise SystemExit('NATURAL_CONSUMPTION_NOT_OBSERVED_WITHIN_240_SECONDS')
'''
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,capture_output=True,timeout=255)
(A/'natural-consumption.stdout').write_bytes(p.stdout);(A/'natural-consumption.stderr').write_bytes(p.stderr)
print(p.stdout.decode())
if p.returncode:raise SystemExit(p.stderr.decode())
