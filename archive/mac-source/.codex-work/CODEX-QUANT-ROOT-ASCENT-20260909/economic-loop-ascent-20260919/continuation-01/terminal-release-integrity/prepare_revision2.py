"""Extract checked source bytes into a new local-only additive revision."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
R = B / 'revision2'
p0 = json.loads((B / 'report-p0.json').read_text())
for rel, record in p0['files'].items():
    rel = Path(rel)
    if rel.is_absolute():
        rel = rel.relative_to('/opt/quant-fabric')
    raw = record['text'].encode()
    assert hashlib.sha256(raw).hexdigest() == record['sha256']
    for directory in ('preimage', 'candidate'):
        target = R / directory / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        candidate = B / 'candidate' / rel
        data = candidate.read_bytes() if directory == 'candidate' and candidate.exists() else raw
        with target.open('xb') as stream:
            stream.write(data)
print(str(R))
