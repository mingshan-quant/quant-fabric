"""Snapshot named read-only test dependencies, never execute Hub functions."""
import base64
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

names = ['strategy_compatibility.py', 'active_root_contract.py', 'jsonl_safe_reader.py',
         'research_data_time_contract.py', 'research_identity_v7.py', 'v8_canonical_kernel.py',
         'metadata_preflight_observability_contract.py', 'topology_policy.py']
records = run('NAMES=' + repr(names) + r'''
from pathlib import Path
import base64,json,hashlib
R=Path('/opt/quant-fabric/10_scripts')
out={}
for n in NAMES:
 p=R/n
 if p.is_file() and p.stat().st_size<250000:
  raw=p.read_bytes()
  out[n]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'content':base64.b64encode(raw).decode()}
 else:out[n]={'gap':'missing_or_over_limit'}
print(json.dumps(out))
''')
folder = HERE / 'dependencies'
folder.mkdir(exist_ok=True)
for name, record in records.items():
    if 'content' in record:
        raw = base64.b64decode(record.pop('content'))
        assert hashlib.sha256(raw).hexdigest() == record['sha256']
        (folder / name).write_bytes(raw)
(HERE / 'dependency-hashes.json').write_text(json.dumps(records, indent=2) + '\n')
print(json.dumps(records, indent=2))
