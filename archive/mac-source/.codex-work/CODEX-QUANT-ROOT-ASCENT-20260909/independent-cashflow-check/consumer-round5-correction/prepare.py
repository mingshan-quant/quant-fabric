import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;OLD=HERE.parent/'consumer-round5';BASE=HERE.parent.parent
rows=[]
for previous in json.loads((OLD/'PIN.json').read_bytes())['files']:
    rel=previous['path']
    fresh=rel in {'candidate/original_export_consumer.py','candidate/original_export_custody.py','tests/test_original_export_consumer.py'}
    src=(BASE if fresh else OLD/'snapshot')/rel;raw=src.read_bytes()
    assert fresh or hashlib.sha256(raw).hexdigest()==previous['sha256']
    target=HERE/'snapshot'/rel;assert not target.exists();target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    assert src.read_bytes()==raw
    rows.append(dict(path=rel,sha256=hashlib.sha256(raw).hexdigest(),fresh_target=fresh))
(HERE/'snapshot/tests/consumer-test-fixtures').mkdir()
(HERE/'PIN.json').write_text(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),files=rows),indent=2)+'\n')
print(json.dumps([r for r in rows if r['fresh_target']]))
