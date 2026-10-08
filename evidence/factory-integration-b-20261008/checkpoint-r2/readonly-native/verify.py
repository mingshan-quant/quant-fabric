"""One fixed original receiver verification in a ledger-readonly mount namespace."""
import ast
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path('/opt/quant-fabric')
OUT=Path(__file__).resolve().parent/'factory-integration-20261008-b/READONLY_CONSUMER_DUE_R3.json'
assert not OUT.exists(),'existing_result_reconcile_do_not_repeat'
ledger=ROOT/'14_ledgers'
database=ledger/'v8_canonical_core.sqlite3'
assert os.access(database,os.R_OK) and not os.access(database,os.W_OK) and not os.access(ledger,os.W_OK),'strict_readonly_namespace_not_actual'
source=ROOT/'10_scripts/hub_cognitive_observer.py'
raw=source.read_bytes()
binding=json.loads((ROOT/'04_reports/github_delivery_receiver_install/receipt.json').read_bytes())
assert hashlib.sha256(raw).hexdigest()==binding['observer_sha256']
tree=ast.parse(raw)
fn=next(v for v in tree.body if isinstance(v,ast.FunctionDef) and v.name=='run_github_delivery_consumer')
ns={'__file__':str(source),'Path':Path,'json':json,'os':os,'subprocess':subprocess}
exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),ns)
result=ns[fn.name](ROOT,'/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
report={'schema':'factory-readonly-consumer-due-r3/1','observed_utc':datetime.now(timezone.utc).isoformat(),'actual_trigger':'Main explicit original wrapper after observed poll due; ReadOnlyPaths qualification, not natural adoption','ledger_writable':os.access(ledger,os.W_OK),'database_writable':os.access(database,os.W_OK),'original_observer_sha256':hashlib.sha256(raw).hexdigest(),'whole_observer_executed':False,'result':result,'formal_acceptance':False,'new_economic_results':0}
with OUT.open('xb') as f:
    f.write((json.dumps(report,indent=2)+'\n').encode());f.flush();os.fsync(f.fileno())
print(json.dumps(report))
