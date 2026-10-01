#!/usr/bin/env python3
"""Materialize captured code artifacts in this sidecar directory only."""
import hashlib
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
captured = json.loads((HERE/'live-capture.json').read_text())
(HERE/'live').mkdir(exist_ok=True)
for row in captured['sources']:
    if row['exists']:
        raw = row['source'].encode()
        assert hashlib.sha256(raw).hexdigest() == row['sha256']
        (HERE/'live'/Path(row['path']).name).write_bytes(raw)
print(json.dumps({k:v for k,v in captured.items() if k != 'sources'}, indent=2))
