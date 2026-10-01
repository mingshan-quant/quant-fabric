import json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE,PY
files=[p for p in (X/'migration').iterdir() if p.is_file()]+[X/'authenticated-recovered.json',X/'exact-parser-root.json',X/'parser-deployment.json']
save('resume-governance-r9/native-export-recovery/migration-stage.json',stage_files(files))
v=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery/migration')+'\nPY='+repr(PY)+'\n'+r'''
import subprocess,json
from pathlib import Path
p=Path(BASE)
if (p/'governance-session').exists():raise ValueError('already_started')
with (p/'launcher.private.log').open('xb') as f:
 q=subprocess.Popen([PY,str(p/'governance_runner.py')],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'pid':q.pid,'role':'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'}))
''',30)
save('resume-governance-r9/native-export-recovery/migration-launch.json',v);print(json.dumps(v))
