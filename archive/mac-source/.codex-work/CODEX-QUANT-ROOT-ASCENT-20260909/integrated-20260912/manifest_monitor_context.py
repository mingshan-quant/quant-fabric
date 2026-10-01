import json
import subprocess
from context import B,SSH,PY

code=r'''
from pathlib import Path
import json,sqlite3,hashlib
R=Path('/opt/quant-fabric');p=R/'09_configs/hermes/scripts/manifest_version_check.py'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
rows={}
for (raw,) in c.execute("SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_type')='worker_self_update' ORDER BY commit_seq DESC,ordinal DESC",(str(R/'14_ledgers/tasks.jsonl'),)):
 d=json.loads(raw);rows.setdefault(d['task_id'],d)
c.close()
j=next(j for j in json.loads((R/'09_configs/hermes/cron/jobs.json').read_text())['jobs'] if j['id']=='1b652f87ede0')
print(json.dumps({'code':p.read_text(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
 'last_run':{k:j.get(k) for k in ('id','name','last_run_at','last_error','last_status')},
 'active':[{k:d.get(k) for k in ('task_id','status','timestamp','target_node','params')} for d in rows.values() if d.get('status') in ('pending','claimed','running','pending_activation')]}))
'''

q=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,check=True,timeout=35)
d=json.loads(q.stdout)
with (B/'manifest-monitor-context.json').open('x') as f:json.dump(d,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in d.items() if k!='code'},ensure_ascii=False,indent=2))
