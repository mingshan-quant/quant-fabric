"""Bounded read-only inspection of existing governance receipt surfaces."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

result = run(r'''
import json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON')
o={'schema':dict(c.execute("SELECT name,sql FROM sqlite_master WHERE type='table'"))}
o['governance_ledgers']=[list(r) for r in c.execute("SELECT ledger_path,COUNT(*) FROM outbox WHERE ledger_path LIKE '%gate%' OR ledger_path LIKE '%governance%' OR ledger_path LIKE '%budget%' OR ledger_path LIKE '%reopen%' GROUP BY ledger_path")]
o['allocation_rows']=[dict(commit_seq=r[0],ledger=r[1],payload=json.loads(r[2])) for r in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq BETWEEN 2700 AND 2880 AND (payload_json LIKE '%OWNER_EXPLICIT%' OR payload_json LIKE '%owner_grant_sha256%' OR payload_json LIKE '%REOPEN%') ORDER BY commit_seq LIMIT 15")]
c.close()
print(json.dumps(o))
''')
path = HERE / 'authority-surface.json'
path.write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
