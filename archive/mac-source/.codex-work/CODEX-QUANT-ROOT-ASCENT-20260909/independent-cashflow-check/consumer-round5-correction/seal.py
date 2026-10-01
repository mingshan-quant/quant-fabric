import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;OLD=HERE.parent/'consumer-round5';BASE=HERE.parent.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
pin=json.loads((HERE/'PIN.json').read_bytes());current=[]
for row in pin['files']:
    assert sha(HERE/'snapshot'/row['path'])==row['sha256']
    if row['fresh_target']:
        assert sha(BASE/row['path'])==row['sha256'],row
        current.append(dict(path=row['path'],sha256=row['sha256'],unchanged_at_seal=True))
oldseal=OLD/'FINAL_SEAL.json';previous=json.loads(oldseal.read_bytes())
for row in previous['artifacts']:assert sha(OLD/row['path'])==row['sha256'],row
for row in previous['prior_seals']:assert sha(HERE.parent/row['path'])==row['sha256'],row
results=json.loads((HERE/'results.json').read_bytes())
assert len(results)==7 and all(r['met'] for r in results)
out=dict(finished_at=datetime.now(timezone.utc).isoformat(),scope='four_original_max_falsifiers_and_three_positive_controls_only',conditional_R5_F1='CLOSED_FOR_PINNED_STATIC_REQUEST_SCOPE',formal_acceptance=False,production_writes=False,original_export_read=False,review_stopped=True,named_probes=7,expectations_met=7,source_identity=current,prior_round5_seal_sha256=sha(oldseal),prior_round5_artifacts_verified=len(previous['artifacts']),earlier_seal_hashes_verified=len(previous['prior_seals']),artifacts=[dict(path=str(p.relative_to(HERE)),sha256=sha(p)) for p in sorted(HERE.rglob('*')) if p.is_file() and p.name!='FINAL_RECEIPT.json'])
target=HERE/'FINAL_RECEIPT.json';assert not target.exists();target.write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(dict(finished_at=out['finished_at'],source_identity=current,expectations_met=7,receipt_sha256=sha(target),prior_round5_unchanged=True,earlier_seals_unchanged=True)))
