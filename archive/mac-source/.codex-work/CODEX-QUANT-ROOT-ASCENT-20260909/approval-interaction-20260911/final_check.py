"""Final identity readback only; no repeated review or economic execution."""
import datetime,hashlib,json,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent;D=B.parent;R=Path('/opt/quant-fabric')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
p0=json.loads((B/'fresh-p0.json').read_text())
m=json.loads((B/'supporting_manifest_r1.json').read_text())
checks={}
for row in m['files']:
 checks[row['path']]=sha(B/row['path'])==row['sha256']
checks['scanner']=sha(R/'09_configs/hermes/bin/tirith')==m['deployed_runtime']['sha256']
checks['approval_config']=sha(R/'09_configs/hermes/config.yaml')=='c331d8a17c1feeff728abb82d50b8d3b52a9b4270195cefe77b24450f44116d5'
checks['root_pointer']=sha(R/'00_root_seed/current_root_package.json')==p0['root_pointer_sha256']
checks['mission']=sha(D/'MISSION.md')==p0['mission_sha256']
checks['old_attempt_end']=json.loads((D/'approval-visible-20260911-061405/launch_end.json').read_text())==p0['native_end']
for row in m['unchanged_mature_scopes']:
 checks['mature:'+row['path']]=sha(D/row['path'])==row['sha256']
H=(R/'06_services/hermes/hermes-agent').resolve()
for path,v in p0['source'].items():checks['native_source:'+path]=sha(H/path)==v['sha256']
end=json.loads((B/'launch_end.json').read_text())
proc=subprocess.run(['ps','-p',str(end['pid']),'-o','pid=,comm='],capture_output=True,text=True)
checks['review_pid_gone']=proc.returncode==1 and not proc.stdout.strip()
assert all(checks.values()),[k for k,v in checks.items() if not v]
r={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':checks,
 'new_native_session':'20260911_163717_ae422a','review_process_running':False,
 'launch_end_sha256':sha(B/'launch_end.json'),'supporting_manifest_r1_sha256':sha(B/'supporting_manifest_r1.json'),
 'new_economic_executions_by_this_work':0,'canonical_acceptance':'NOT_ASSERTED',
 'scope':'Fresh artifact/runtime identity, not independent behavioral Acceptance.'}
with (B/'final-runtime-readback.json').open('x') as f:json.dump(r,f,indent=2)
print(json.dumps(r))
