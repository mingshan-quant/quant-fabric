"""Extract exact captured source bytes into this isolated Builder workspace."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
names = {'observer_knowledge_projection.py', 'mission_live_facts.py', 'contract.py'}
receipts = []
for capture in ('p0-20260913T193433116376Z.json', 'contract-20260913T193538587179Z.json'):
    for row in json.loads((HERE / capture).read_text())['sources']:
        name = Path(row['path']).name
        if name not in names:
            continue
        raw = row['text'].encode()
        assert hashlib.sha256(raw).hexdigest() == row['sha256']
        suffix = 'qf_knowledge_publication/contract.py' if name == 'contract.py' else name
        for folder in ('preimage', 'candidate'):
            dest = HERE / folder / suffix
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as f:
                f.write(raw)
        receipts.append({k: row[k] for k in ('path', 'sha256', 'bytes')})
with (HERE / 'preimage-manifest.json').open('x') as f:
    json.dump({'sources': receipts, 'classification': 'RAW_PREIMAGE_NOT_ACCEPTANCE'}, f, indent=2)
