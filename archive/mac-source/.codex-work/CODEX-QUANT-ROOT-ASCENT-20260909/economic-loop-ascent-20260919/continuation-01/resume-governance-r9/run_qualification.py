import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import B, REMOTE, run, save, stage_files
N=B/'resume-governance-r9'
files=sorted((N/'candidate').glob('*.py'))
revision=hashlib.sha256(b''.join(p.name.encode()+p.read_bytes() for p in files)).hexdigest()[:16]
qhash=hashlib.sha256((N/'qualify.py').read_bytes()).hexdigest()[:12]
qualifier=N/('qualify-'+revision+'-'+qhash+'.py')
if qualifier.exists(): assert qualifier.read_bytes()==(N/'qualify.py').read_bytes()
else: qualifier.write_bytes((N/'qualify.py').read_bytes())
stage_files([qualifier])
result=run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\nREVISION='+repr(revision)+'\nQUALIFIER='+repr(qualifier.name)+'\n'+'''
import json,subprocess,sys
from pathlib import Path
N=Path(BASE)
out=[]
for optimize in (False,True):
 p=subprocess.run([sys.executable,'-B',*(['-O'] if optimize else []),str(N/QUALIFIER),str(N/('candidate-'+REVISION))],capture_output=True,text=True,timeout=90)
 out.append({'optimized':optimize,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
print(json.dumps(out))
''',200)
save('resume-governance-r9/qualification-'+revision+'-'+qhash+'.json',result)
for row in result:
    print(json.dumps(row,ensure_ascii=False))
assert all(x['returncode']==0 for x in result)
