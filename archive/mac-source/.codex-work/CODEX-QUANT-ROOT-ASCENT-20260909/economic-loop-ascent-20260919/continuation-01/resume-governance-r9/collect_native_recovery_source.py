"""Read only the sources needed by normal-run result custody recovery."""
import base64
import hashlib
import json
import sys
from pathlib import Path

C = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(C))
from context import run, save

names = [
    '10_scripts/safe_task_ingestion.py',
    '10_scripts/research_program_controller.py',
    '10_scripts/native_execution_result_custody.py',
    '10_scripts/qf_native_execution_artifact.py',
    '10_scripts/qf_native_execution_contract.py',
    '10_scripts/qf_research_cashflow.py',
    '10_scripts/development_economic_interpretation.py',
    '10_scripts/research_development_governance.py',
    '10_scripts/research_development_supply.py',
    '10_scripts/research_development_supply_contract.py',
    '11_packages/local-worker-client_windows_v1_manifest.json',
]
result = run('NAMES=' + repr(names) + '\n' + r'''
import base64, datetime, hashlib, json
from pathlib import Path
R=Path('/opt/quant-fabric');out=[]
for name in NAMES:
 p=R/name;raw=p.read_bytes()
 out.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
             'base64':base64.b64encode(raw).decode('ascii')})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out}))
''', 45)
dest = C/'resume-governance-r9/native-export-recovery/preimage'
for entry in result['files']:
    target = dest/entry['path']
    raw = base64.b64decode(entry.pop('base64'), validate=True)
    if hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('transport hash mismatch')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError('existing snapshot changed')
    else:
        with target.open('xb') as stream:
            stream.write(raw)
save('resume-governance-r9/native-export-recovery/source-receipt.json', result)
print(json.dumps(result, indent=2))
