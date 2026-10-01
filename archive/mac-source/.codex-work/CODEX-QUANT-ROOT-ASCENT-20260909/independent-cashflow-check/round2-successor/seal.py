import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
prior=[]
for directory, filename in [(HERE.parent,'seal.json'),(HERE.parent/'round2','FINAL_PIN.json')]:
    seal=directory/filename
    data=json.loads(seal.read_bytes())
    rows=data.get('artifact_hashes',data.get('artifacts',[]))
    assert rows, data.keys()
    for row in rows:
        assert sha(directory/row['path'])==row['sha256'],row
    prior.append(dict(seal=str(seal.relative_to(HERE.parent)),sha256=sha(seal),artifacts_verified=len(rows)))
pin=json.loads((HERE/'PIN.json').read_bytes())
for row in pin['files']:
    assert sha(HERE/'snapshot'/row['path'])==row['sha256'],row
main=json.loads((HERE/'MAIN_FINAL_PIN.json').read_bytes())
current=[]
for rel,expected in main.items():
    assert sha(HERE/'snapshot/main-final'/rel)==expected
    current.append(dict(path=rel,pinned=expected,current=sha(BASE/rel),unchanged=sha(BASE/rel)==expected))
rows=json.loads((HERE/'results.json').read_bytes())
assert len(rows)==41 and sum(not r['met_expectation'] for r in rows)==8
assert not any(r['actual']=='harness_error' for r in rows)
out=dict(finished_at=datetime.now(timezone.utc).isoformat(),formal_acceptance=False,production_writes=False,prior_seals=prior,current_main=current,named_probes=len(rows),unexpected_accepts=8,root_findings=1,artifacts=[dict(path=str(p.relative_to(HERE)),sha256=sha(p)) for p in sorted(HERE.rglob('*')) if p.is_file() and p.name!='FINAL_SEAL.json'])
target=HERE/'FINAL_SEAL.json'
assert not target.exists()
target.write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(dict(finished_at=out['finished_at'],prior_seals=prior,current_main=current,report_sha256=sha(HERE/'REPORT.md'),seal_sha256=sha(target))))
