import json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE,PY
P=X/'package132'
for name in ('normal.stderr.txt','optimized.stderr.txt','delta.stderr.txt','delta-optimized.stderr.txt'):
    if not (P/name).read_text().endswith('\nOK\n'):raise ValueError('behavior_and_CAS_tests_required')
files=[p for p in (P/'stage-v132').glob('*') if p.is_file()]+[P/'publish_worker_v132.py',P/'preparation-receipt.json']
save('resume-governance-r9/native-export-recovery/package132/hub-stage.json',stage_files(files))
base=REMOTE+'/resume-governance-r9/native-export-recovery/package132'
v=run('BASE='+repr(base)+'\nPY='+repr(PY)+'\n'+r'''
import subprocess,json,datetime
results=[]
for action in ('validate-stage','dry-run','publish'):
 p=subprocess.run([PY,BASE+'/publish_worker_v132.py','--action',action,'--stage',BASE+'/stage-v132'],capture_output=True,text=True,timeout=60)
 results.append({'action':action,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
 if p.returncode:break
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'actions':results}))
''',210)
save('resume-governance-r9/native-export-recovery/package132/hub-publication.json',v)
print(json.dumps(v,indent=2))
