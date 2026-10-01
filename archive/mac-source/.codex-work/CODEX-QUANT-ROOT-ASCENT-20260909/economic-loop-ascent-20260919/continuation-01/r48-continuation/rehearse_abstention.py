"""Run the frozen candidate tests in an isolated Hub report tree."""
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
A=W/'abstention-correction'
test=json.loads((A/'test-results-v2.json').read_bytes())
assert test['successful']
deps=json.loads((A/'hub-test-dependencies.json').read_bytes())
paths={(C.parent/row['transfer_path']).resolve() for row in deps['files']}
for row in deps['files']:
    p=C.parent/row['transfer_path']
    assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
paths.update((A/n).resolve() for n in ('hub-test-dependencies.json','test-results-v2.json'))
files={str(p.relative_to(C.parent)):base64.b64encode(p.read_bytes()).decode() for p in sorted(paths)}
packed=base64.b64encode(zlib.compress(json.dumps(files).encode())).decode()
assert len(packed)<4000000
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,datetime,hashlib,json,os,subprocess,sys,zlib
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-rehearsal';P=D/'project';C=P/'continuation-01'
if D.exists():raise ValueError('reconcile_existing_rehearsal_before_retry')
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
sha=lambda b:hashlib.sha256(b).hexdigest()
inventory=[]
for n,b64 in json.loads(zlib.decompress(base64.b64decode(PACKED))).items():
 assert '..' not in Path(n).parts and not Path(n).is_absolute()
 p=P/n;raw=base64.b64decode(b64);frozen(p,raw)
 inventory.append({'path':str(p),'sha256':sha(raw),'bytes':len(raw)})
A=C/'r48-continuation/abstention-correction'
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(R/'10_scripts'))
proc=subprocess.run([sys.executable,'-I','-B',str(A/'verify_candidate.py'),'--output','hub-test-results.json'],cwd=A,env=env,capture_output=True,text=True,timeout=120)
frozen(D/'test-output.txt',(proc.stdout+'\n'+proc.stderr).encode())
result_path=A/'hub-test-results.json'
result=json.loads(result_path.read_bytes()) if result_path.exists() else {'successful':False,'stdout':proc.stdout,'stderr':proc.stderr}
pins={n:sha((A/n).read_bytes()) for n in ('research_proposal_abstention.py','research_development_material_reopen.py','research_development_governance.py','research_development_supply.py')}
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'ISOLATED_BUILDER_TEST_NOT_INDEPENDENT_ACCEPTANCE',
 'successful':proc.returncode==0 and result['successful'],'returncode':proc.returncode,'tests':result,
 'candidate_pins':pins,'files':inventory,'directory':str(D),'production_mutation':False,'model_calls':0,'economic_runs':0}
frozen(D/'receipt.json',encoded(receipt))
print(json.dumps(receipt))
''',180)
save('r48-continuation/abstention-correction/hub-rehearsal-receipt.json',value)
print(json.dumps({k:value[k] for k in ('successful','returncode','candidate_pins','directory')}))
if not value['successful']:raise SystemExit(1)
