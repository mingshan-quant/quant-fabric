import json,sys
from pathlib import Path
N=Path(__file__).resolve().parent;C=N.parents[1];sys.path.insert(0,str(C))
from context import run,save,REMOTE
x=run('BASE='+repr(REMOTE+'/resume-governance-r9/version-binding-correction/independent-finalization')+'\n'+r'''
import json,hashlib
from pathlib import Path
p=Path(BASE)
a={n:{'path':str(p/n),'sha256':hashlib.sha256((p/n).read_bytes()).hexdigest(),'value':json.loads((p/n).read_bytes())} for n in ('receipt.json','registry-readback.json')}
print(json.dumps(a))
''',30)
save('resume-governance-r9/version-binding-correction/finalization-readback.json',x)
print(json.dumps({'receipt_sha256':x['receipt.json']['sha256'],'registry':x['registry-readback.json']},indent=2))
