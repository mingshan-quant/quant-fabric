"""Preserve the exact UTF-8 source capture; no remote writes."""
import hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
p0=json.loads((B/'source-p0.json').read_text())
for remote,record in p0['files'].items():
    raw=record['text'].encode()
    assert hashlib.sha256(raw).hexdigest()==record['sha256']
    for directory in ('preimage','candidate'):
        p=B/directory/Path(remote).relative_to('/opt/quant-fabric')
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:f.write(raw)
print(json.dumps({p:r['sha256'] for p,r in p0['files'].items()}))
