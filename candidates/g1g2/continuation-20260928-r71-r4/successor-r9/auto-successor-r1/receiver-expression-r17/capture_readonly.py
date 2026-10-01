"""Bounded Hub readback. No native calls, signing, registration or Root writes."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

REMOTE = r'''
import hashlib,json,pathlib,types,datetime,sys
r=pathlib.Path('/opt/quant-fabric')
sys.path.insert(0,str(r/'10_scripts'))
b=r/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
p=b/'finite-migration-r13/receiver-compat/receiver_identity21.py'
source=p.read_bytes()
assert hashlib.sha256(source).hexdigest()=='f6f23b0c188b51298848a94823890efd3d7ffc90cae4047e7bbc4723b9fb3d70'
i=types.ModuleType('readonly_identity21');i.__file__=str(p)
exec(compile(source,str(p),'exec'),i.__dict__)
v=i.release(r,r/i.RELEASE,i.RELEASE_SHA)
reg=i.authority_registry(r,v)
sig,event=i.acceptance(r,v,reg)
pins={n:hashlib.sha256(i.raw(r/'10_scripts'/n,h,524288)).hexdigest() for n,h in v['source_pins'].items()}
f,loaded=i.installed(r,r/i.RELEASE,i.RELEASE_SHA)
assert loaded==pins
paths=[p,r/i.RELEASE,r/i.ORIGINAL_HANDOFF,r/i.ORIGINAL_ADAPTER,
 b/'finite-migration-r13/receiver-compat/prepare_native_intake21.py',
 b/'finite-migration-r13/receiver-compat/handoff21.py',
 b/'finite-migration-r13/receiver-compat/qualification_adapter21.py',
 b/'choices-compat-r16/operating_entry.py',b/'choices-compat-r16/choices_contract22.py',
 r/'09_configs/research_programs_v1.json',r/'09_configs/research_settlement_receiver.json',
 r/v['migration_manifest_path'],r/v['migration_scope']['path'],r/sig['path']]
pointer=json.loads((r/'09_configs/research_programs_v1.json').read_bytes())['development_supply']
policy_path=r/pointer['path'];policy=json.loads(policy_path.read_bytes())
f.verify_policy(r,policy,{},for_admission=False)
paths += [policy_path,policy_path.parent/'publication.json',policy_path.parent/'registration-intent.json']
paths += [r/policy[k]['path'] for k in ('template','consumer_version','material_contract','proposal_interface')]
paths += [r/'10_scripts'/name for name in pins]
paths += [b/'choices-compat-r16/operating_resource.py',r/'10_scripts/research_settlement_runner_r1.py']
files=[];total=0
for path in dict.fromkeys(paths):
 assert path.resolve()==path and path.is_file() and path.stat().st_size<=1048576
 data=path.read_bytes();total+=len(data);assert total<=4194304
 files.append(dict(path=str(path.relative_to(r)),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),text=data.decode()))
print(json.dumps(dict(schema_version='receiver_expression_readonly_evidence_v1',at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),root=str(r),old_acceptance_verified=True,original_publication_verified=True,checked_loaded21_verified=True,source21_pins=pins,current_pointer=pointer,original_acceptance_signature=sig,original_acceptance_event=json.loads(event),files=files,root_writes=False,paid_calls=0)))
'''

def main():
    command = ['/usr/bin/ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
               'cloud-hub-01', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c ' + shlex.quote(REMOTE)]
    result = subprocess.run(command, capture_output=True, timeout=40)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:2000])
    value = json.loads(result.stdout)
    target = Path(__file__).resolve().parent / 'evidence'
    target.mkdir(exist_ok=True)
    path = target / ('hub-readonly-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    with path.open('xb') as stream:
        stream.write(result.stdout)
    print(json.dumps(dict(path=str(path),sha256=hashlib.sha256(result.stdout).hexdigest(),
                         files=len(value['files']),source_pins=len(value['source21_pins']),
                         old_acceptance_verified=value['old_acceptance_verified'],paid_calls=0,root_writes=False)))

if __name__ == '__main__':
    main()
