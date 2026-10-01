import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parent
previous=json.loads((HERE.parent/'consumer-round3/PIN.json').read_bytes())
files=[r['path'] for r in previous['files']]+['tests/test_original_custody.py']
rows=[]
for rel in files:
    src=BASE/rel;raw=src.read_bytes();dst=HERE/'snapshot'/rel
    assert not dst.exists()
    dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(raw)
    assert src.read_bytes()==raw
    rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest()))
(HERE/'snapshot/tests/consumer-test-fixtures').mkdir()
(HERE/'PIN.json').write_text(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),files=rows),indent=2)+'\n')
print(json.dumps(rows))
