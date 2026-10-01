"""Append a post-freeze worker observation; never change the frozen target."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
probe = (HERE/'read_worker_recovery.py').read_bytes()
compile(probe, 'read_worker_recovery.py', 'exec')
p = subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'], input=probe,capture_output=True,timeout=35)
if p.returncode:
    raise RuntimeError('recovery_probe_failed')
observed = json.loads(p.stdout)
assert observed['root_pointer_sha256'] == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
assert observed['frozen_R2_sha256'] == '96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
observed['evidence_class'] = 'POST_FREEZE_BUILDER_RUNTIME_OBSERVATION_NOT_INDEPENDENT_ACCEPTANCE'
observed['probe_sha256'] = hashlib.sha256(probe).hexdigest()
observed['windows_direct_access'] = False
observed['owner_reboot_and_vpn_report'] = 'USER_REPORTED_NOT_INDEPENDENT_ROOT_CAUSE_PROOF'
observed['harness_os_repair_dispatched'] = False
observed['scope_limits'] = ['No proof of future uptime or every Windows restart', 'Heartbeat alone does not prove execution', 'No economic promotion or independent acceptance']
out = HERE/('worker-recovery-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
raw = (json.dumps(observed,ensure_ascii=False,indent=2)+'\n').encode()
with out.open('xb') as f:
    f.write(raw)
print(json.dumps({'path':str(out),'sha256':hashlib.sha256(raw).hexdigest(),'observed_at':observed['observed_at'],'worker':observed['worker'],'tasks':{k:v['tasks.jsonl'][:1] for k,v in observed['tasks'].items()}}))
