"""Run only the candidate existence reader in a read-only live snapshot."""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

B=Path(__file__).resolve().parent
source=B/'worker168-caller-query-r1/candidate/d_once.py'
raw=source.read_bytes();tree=ast.parse(raw)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='existing_task']
assert len(nodes)==1
function=ast.get_source_segment(raw.decode(),nodes[0])
remote='''import pathlib,sqlite3,json,time
from datetime import datetime,timezone
ROOT=pathlib.Path('/opt/quant-fabric')
TASK='qf-worker168-D-readonly-20261010-001'
def need(ok,why):
    if not ok:raise ValueError(why)
'''+function+'''
db=sqlite3.connect('file:'+str(ROOT/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True,timeout=3)
db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
floor=db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()[0]
start=time.monotonic()
result={'observed_utc':datetime.now(timezone.utc).isoformat(),'readonly':True,'fixed_snapshot_floor':floor,'task_id':TASK}
try:result.update(existing=existing_task(db),state='RETURNED')
except Exception as exc:result.update(state='FAILED_CLOSED',error_type=type(exc).__name__,error=str(exc))
finally:db.close()
result['elapsed_seconds']=time.monotonic()-start
print(json.dumps(result))
'''
p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],
    input=remote,text=True,capture_output=True,timeout=45)
if p.returncode:print(p.stderr[-1200:]);raise SystemExit(p.returncode)
result=json.loads(p.stdout)
result.update(candidate_sha256=hashlib.sha256(raw).hexdigest(),dispatch_occurred=False)
name='worker168-query-live-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
with (B/name).open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(dict(result,receipt=name)))
