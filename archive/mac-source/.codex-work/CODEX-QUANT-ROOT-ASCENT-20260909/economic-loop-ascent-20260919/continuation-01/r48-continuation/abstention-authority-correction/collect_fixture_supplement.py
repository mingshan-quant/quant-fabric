"""Read only two already hash-pinned test dependencies missing from the trace."""
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
base=json.loads((HERE/'actual-authority-fixture.json').read_bytes())
refs=[base['policy']['sop_source']]+[x for x in base['registry']['programs'] if x.get('enabled')]
sys.path.insert(0,str(HERE.parent.parent))
from context import run,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
result=run('REFS='+repr(refs)+'\n'+r'''
import base64,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');files={}
for ref in REFS:
 rel=ref['path'];p=R/rel
 assert not Path(rel).is_absolute() and '..' not in Path(rel).parts
 assert p.resolve()==p and p.stat().st_size<1000000
 raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==ref['sha256']
 files[rel]={'sha256':ref['sha256'],'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
print(json.dumps({'read_only':True,'files':files}))
''',30)
with (HERE/'actual-authority-supplement.json').open('x') as stream:
 json.dump(result,stream,indent=2);stream.write('\n')
print(json.dumps({'files':len(result['files']),'sha256':hashlib.sha256((HERE/'actual-authority-supplement.json').read_bytes()).hexdigest()}))
