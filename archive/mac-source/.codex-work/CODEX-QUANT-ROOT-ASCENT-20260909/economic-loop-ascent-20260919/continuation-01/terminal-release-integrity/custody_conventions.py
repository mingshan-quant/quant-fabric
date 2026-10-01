from collect import context
import json

CODE=r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for name in ['10_scripts/finalize_append_only_snapshot_race_fix_20260703.py','10_scripts/original_export_custody.py','10_scripts/durable_worker_autonomy_monitor.py','06_services/cloud-hub-api/run.sh','06_services/cloud-hub-api/run-tls.sh']:
 p=R/name
 if p.is_file():
  raw=p.read_bytes();out['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode(),'bytes':len(raw)}
print(json.dumps(out))
'''
value=context.run(CODE,45)
p=context.save('terminal-release-integrity/custody-conventions-p0.json',value)
print(json.dumps({'path':str(p),'files':{k:v['sha256'] for k,v in value['files'].items()}},indent=2))
