"""Read only the existing claim/result/custody API edges used by paired work."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

result = run(r'''
import ast,datetime,hashlib,json
from pathlib import Path
p=Path('/opt/quant-fabric/06_services/cloud-hub-api/main.py')
raw=p.read_bytes();s=raw.decode();lines=s.splitlines(True)
names={'worker_claim_gate','claim_task_atomically','task_result','evidence_upload',
       'evidence_identity_context','result_fence_state','evidence_index_record',
       'build_producer_attestation','producer_attestation_for_task'}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(p),
 'sha256':hashlib.sha256(raw).hexdigest(),'functions':[]}
for n in ast.parse(s).body:
 if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names:
  out['functions'].append({'name':n.name,'start':n.lineno,'end':n.end_lineno,
                          'source':''.join(lines[n.lineno-1:n.end_lineno])})
out['attestation_imports']=[line for line in lines if 'attestation' in line and (line.startswith('from ') or line.startswith('import '))]
print(json.dumps(out))
''')
with (HERE / 'api-edges.json').open('x') as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
