"""Run the real differing-authority fixture in an isolated Hub tree."""
import base64
import hashlib
import json
import sys
import zlib
from pathlib import Path
W=Path(__file__).resolve().parent
C=W.parent
sys.path.insert(0,str(C))
from context import run,save,REMOTE,SSH
SSH.insert(1,'-C')
A=W/'abstention-authority-correction'
test=json.loads((A/'test-results.json').read_bytes())
assert test['successful']
deps=json.loads((A/'hub-test-dependencies.json').read_bytes())
files={}
for row in deps['files']:
 raw=(C/row['relative_to_C']).read_bytes()
 assert hashlib.sha256(raw).hexdigest()==row['sha256']
 files[row['relative_to_C']]=base64.b64encode(raw).decode()
packed=base64.b64encode(zlib.compress(json.dumps(files).encode())).decode()
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,datetime,hashlib,json,subprocess,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-authority-rehearsal';C=D/'continuation-01'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
assert not D.exists()
sha=lambda b:hashlib.sha256(b).hexdigest()
inventory=[]
for n,b64 in json.loads(zlib.decompress(base64.b64decode(PACKED))).items():
 assert not Path(n).is_absolute() and '..' not in Path(n).parts
 raw=base64.b64decode(b64);p=C/n;frozen(p,raw)
 inventory.append({'path':str(p),'sha256':sha(raw),'bytes':len(raw)})
A=C/'r48-continuation/abstention-authority-correction'
p=subprocess.run([sys.executable,'-I','-B',str(A/'verify_authority_candidate.py'),'--output','hub-test-results.json'],cwd=C,capture_output=True,text=True,timeout=120)
frozen(D/'output.txt',(p.stdout+'\n'+p.stderr).encode())
result=json.loads((A/'hub-test-results.json').read_bytes()) if (A/'hub-test-results.json').exists() else {}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'successful':p.returncode==0 and result.get('successful',False),
 'returncode':p.returncode,'tests':result,'inventory':inventory,'scope':'ISOLATED_BUILDER_TEST_NOT_INDEPENDENT_ACCEPTANCE',
 'production_writes':False,'model_calls':0,'economic_runs':0}
frozen(D/'receipt.json',encoded(out));print(json.dumps(out))
''',180)
save('r48-continuation/abstention-authority-correction/hub-rehearsal-receipt.json',value)
print(json.dumps({'at':value['at'],'successful':value['successful'],'returncode':value['returncode'],'tests':value['tests']}))
if not value['successful']:raise SystemExit(1)
