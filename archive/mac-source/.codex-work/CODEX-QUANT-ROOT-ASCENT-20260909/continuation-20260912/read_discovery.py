"""Resolve the Owner's Discovery -003 shorthand to its actual canonical identity."""
import json
import subprocess
from collect import B,SSH
REMOTE=r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
deadline=time.monotonic()+20;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tasks':{}}
for tid in ('hermes-cross-asset-blind-hypothesis-20260912-003','hermes-cross-asset-blind-hypothesis-20260912-002','auto-local-01-strategy-audit-current-202609121155-001'):
 out['tasks'][tid]={}
 for name in ('tasks.jsonl','results.jsonl','evidence_index.jsonl'):
  q="SELECT commit_seq,ordinal,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 8"
  rows=c.execute(q,(str(R/'14_ledgers'/name),tid)).fetchall()
  out['tasks'][tid][name]=[{'commit_seq':x['commit_seq'],'ordinal':x['ordinal'],'sha256':x['payload_sha256'],'record':json.loads(x['payload_json'])} for x in rows]
print(json.dumps(out,ensure_ascii=False))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=REMOTE,text=True,capture_output=True,check=True,timeout=30)
d=json.loads(p.stdout)
with (B/'discovery-003.json').open('x') as f:json.dump(d,f,ensure_ascii=False,indent=2)
for tid,ledgers in d['tasks'].items():
 print(tid)
 for name,rows in ledgers.items():
  print(name,json.dumps(rows,ensure_ascii=False)[:22000])
