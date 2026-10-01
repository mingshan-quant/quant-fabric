"""Hash-addressed source staging and real read-only qualification."""
import hashlib
import json
import shutil
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent;sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
names=['research_development_governance.py','research_development_supply.py',
       'research_development_feedback.py','research_material_projection.py']
pins={n:hashlib.sha256((B/'candidate'/n).read_bytes()).hexdigest() for n in names}
revision=hashlib.sha256(json.dumps(pins,sort_keys=True).encode()).hexdigest()[:16]
dest=B/('build-'+revision);dest.mkdir(exist_ok=True)
for n in names:shutil.copyfile(B/'candidate'/n,dest/n)
receipt=stage_files([*dest.iterdir(),B/'native_qualifier.py',B/'ACCEPTANCE_REQUEST.md'])
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nREVISION='+repr(revision)+'\n'+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(BASE);out=[]
for directory,extra in [(B/('build-'+REVISION),[]),(B/'preimage',['--legacy-only'])]:
 p=subprocess.run([sys.executable,'-B',str(B/'native_qualifier.py'),str(directory),*extra],capture_output=True,text=True,timeout=90)
 out.append({'path':str(directory),'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
print(json.dumps(out))
''',200)
save('r48-continuation/build-'+revision+'-qualification.json',out)
save('r48-continuation/build-'+revision+'-identity.json',{'revision':revision,'pins':pins,'stage':receipt})
print(json.dumps({'revision':revision,'pins':pins,'qualification':out}))
if any(x['returncode'] for x in out):raise SystemExit(1)
