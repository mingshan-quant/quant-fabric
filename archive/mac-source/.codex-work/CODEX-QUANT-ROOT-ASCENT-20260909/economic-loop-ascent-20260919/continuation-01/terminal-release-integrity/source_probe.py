from collect import context
import json

CODE = r'''
import datetime,hashlib,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');S=R/'06_services'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
out['api_units']=subprocess.check_output(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','FragmentPath','-p','ExecStart','-p','WorkingDirectory'],text=True)
paths=sorted(set(S.glob('*.py'))|set(S.glob('*/*.py')))
out['searched_files']=[str(p) for p in paths]
for p in paths:
 raw=p.read_bytes()
 if b'current_task_terminal_release' in raw:
  out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps(out))
'''
value=context.run(CODE,60)
path=context.save('terminal-release-integrity/source-p0.json',value)
print(json.dumps({'path':str(path),'units':value['api_units'],'hits':list(value['files'])},indent=2))
