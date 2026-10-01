"""Read only the named canonical evidence and frozen request; no remote writes."""
import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from context import run, SSH

SSH.insert(1, '-C')
out = run(r'''
import hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
name='2026-09-20T23-36-31_local-01_491cff65e568_deepseek_harness_real_research_local-01_20260920T233628Z.json'
e=R/'03_evidence/inbox'/name; raw=e.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='91f876e5af73f4e3b0d7d2769c7ff53f40554bb9e1357d38f65ddd1131337ead'
p=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-05/requests/001/request.json'
request=p.read_bytes()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
try:
 c.execute('PRAGMA query_only=ON')
 rows=[{'commit_seq':s,'ledger':l,'record':json.loads(v)} for s,l,v in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq BETWEEN 4557 AND 4562 AND json_extract(payload_json,\'$.task_id\')=? ORDER BY commit_seq,ordinal',('economic-loop-c01-governed-r10-child-05-idea-01',))]
finally:c.close()
print(json.dumps({'evidence':{'path':str(e),'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()},'request':{'path':str(p),'sha256':hashlib.sha256(request).hexdigest(),'text':request.decode()},'canonical':rows}))
''', 45)
out['collected_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
p = HERE / 'actual-fixture.json'
with p.open('x') as f:
    json.dump(out, f, indent=2)
    f.write('\n')
print(json.dumps({'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
                  'canonical_commits': [r['commit_seq'] for r in out['canonical']]}))
