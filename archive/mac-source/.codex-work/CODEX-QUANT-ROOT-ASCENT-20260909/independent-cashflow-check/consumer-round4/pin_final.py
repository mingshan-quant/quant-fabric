import hashlib
import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
rows=[]
for rel in ['candidate/original_export_custody.py','candidate/original_export_consumer.py']:
    raw=(BASE/rel).read_bytes();target=HERE/'snapshot-final'/rel
    assert not target.exists();target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    assert raw==(BASE/rel).read_bytes()
    rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest()))
(HERE/'FINAL_PIN.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(rows))
