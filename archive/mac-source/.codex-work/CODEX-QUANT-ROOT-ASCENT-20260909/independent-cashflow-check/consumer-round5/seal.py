import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;BASE=HERE.parent.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
official=HERE/'official';official.mkdir(exist_ok=True)
source=HERE.parent/'official/optimize_reports.py';target=official/source.name
assert not target.exists();target.write_bytes(source.read_bytes())
pin=json.loads((HERE/'PIN.json').read_bytes());current=[]
for row in pin['files']:
    assert sha(HERE/'snapshot'/row['path'])==row['sha256']
    current.append(dict(path=row['path'],pinned=row['sha256'],current=sha(BASE/row['path']),unchanged=sha(BASE/row['path'])==row['sha256']))
prior=[]
for directory,filename in [(HERE.parent,'seal.json'),(HERE.parent/'round2','FINAL_PIN.json'),(HERE.parent/'round2-successor','FINAL_SEAL.json'),(HERE.parent/'round2-successor/followup','SEAL.json'),(HERE.parent/'consumer-round3','FINAL_SEAL.json'),(HERE.parent/'consumer-round4','FINAL_SEAL.json')]:
    p=directory/filename;v=json.loads(p.read_bytes());rows=v.get('artifact_hashes',v.get('artifacts',[]))
    for r in rows:assert sha(directory/r['path'])==r['sha256'],r
    prior.append(dict(path=str(p.relative_to(HERE.parent)),sha256=sha(p),verified_artifacts=len(rows)))
results=json.loads((HERE/'results.json').read_bytes())
assert len(results)==55 and sum(not r['met'] for r in results)==4
assert not any(r['actual']=='harness_error' for r in results)
out=dict(finished_at=datetime.now(timezone.utc).isoformat(),formal_acceptance=False,production_writes=False,original_export_read=False,named_probes=55,unexpected_returns=4,findings=1,prior_seals=prior,current_sources=current,artifacts=[dict(path=str(p.relative_to(HERE)),sha256=sha(p)) for p in sorted(HERE.rglob('*')) if p.is_file() and p.name!='FINAL_SEAL.json'])
target=HERE/'FINAL_SEAL.json';assert not target.exists();target.write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(dict(finished_at=out['finished_at'],report_sha256=sha(HERE/'REPORT.md'),seal_sha256=sha(target),drift=[r for r in current if not r['unchanged']],prior_seals=prior)))
