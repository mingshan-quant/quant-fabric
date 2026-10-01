"""Read back this already-frozen package without invoking discovery again."""
import base64
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / 'economic-pipeline-20260914'))
from context import B, REMOTE, run

rows = run('BASE=' + repr(REMOTE) + r'''
from pathlib import Path
import base64,hashlib,json
B=Path(BASE)
paths=list((B/'frozen').glob('*'))+[B/'frozen-receipt.json']
out=[]
for p in paths:
 raw=p.read_bytes();out.append({'relative_path':str(p.relative_to(B)), 'sha256':hashlib.sha256(raw).hexdigest(), 'content':base64.b64encode(raw).decode()})
print(json.dumps(out))
''')
for r in rows:
    p = B / r['relative_path']
    raw = base64.b64decode(r['content'])
    assert hashlib.sha256(raw).hexdigest() == r['sha256']
    p.parent.mkdir(exist_ok=True, parents=True)
    if p.exists():
        assert p.read_bytes() == raw
    else:
        with p.open('xb') as f:
            f.write(raw)
        p.chmod(0o444)
print(json.dumps([{k:v for k,v in r.items() if k!='content'} for r in rows]))
