"""Identity-gated staged tests and CAS deployment, same existing control owner."""
import hashlib
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent.parent))
from context import run,save,stage_files,REMOTE,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
NAMES=['research_development_supply.py','research_development_supply_contract.py',
       'research_development_governance.py','research_development_material_reopen.py',
       'research_material_projection.py','research_program_review.py','research_program_controller.py']
BASE=REMOTE+'/r48-continuation/r55-successor-closure'
mode=sys.argv[1]
if mode=='stage':
    paths=[p for folder in ('source','candidate') for p in (HERE/folder).glob('*.py')]
    paths += [HERE/n for n in ('test_successor.py','verify_candidate.py','local-tests-r1.json',
        'successor-initial.json','successor-support.json','material-source.json','runtime-fixture.json',
        'deploy.py','scope.json','shared-sop.md','navigation.md','worker-and-native-configuration.json')]
    value=stage_files(paths)
    save('r48-continuation/r55-successor-closure/stage-receipt.json',value)
    print(json.dumps({'files':len(value['files']),'bytes':sum(x['bytes'] for x in value['files'])}))
elif mode=='test':
    value=run('BASE='+repr(BASE)+'\n'+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(BASE);receipt=B/'hub-tests-r1.json'
if not receipt.exists():
 p=subprocess.run(['nice','-n','15',sys.executable,'-I','-B',str(B/'verify_candidate.py'),'hub-tests-r1.json'],
                  cwd=B,capture_output=True,text=True,timeout=120)
 if p.returncode:raise RuntimeError(p.stdout[-5000:]+p.stderr[-3000:])
value=json.loads(receipt.read_bytes());assert value['success']
print(json.dumps(value))
''',150)
    save('r48-continuation/r55-successor-closure/hub-tests-readback.json',value)
    print(json.dumps({k:v for k,v in value.items() if k!='raw_output'}))
elif mode=='deploy':
    revision=sys.argv[2]
    assert revision.startswith('build-') and Path(revision).name==revision
    BASE=BASE+'/'+revision
    expected={n:hashlib.sha256((HERE/'source'/n).read_bytes()).hexdigest() for n in NAMES}
    if len(sys.argv)>3:
        previous=sys.argv[3]
        assert previous.startswith('build-') and Path(previous).name==previous
        expected=json.loads((HERE/previous/'deployment-readback.json').read_bytes())['after']
    value=run('BASE='+repr(BASE)+'\nEXPECTED='+repr(expected)+'\n'+r'''
import ast,datetime,fcntl,hashlib,json,os,subprocess,tempfile
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'deployment';D.mkdir(exist_ok=True)
sha=lambda b:hashlib.sha256(b).hexdigest()
def write_new(p,raw):
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==raw,str(p)
 else:
  with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
tests=json.loads((B/'hub-tests.json').read_bytes());assert tests['success']
with (R/'14_ledgers/.research_development_supply.lock').open('a') as supply, (R/'14_ledgers/.research_program_admission.lock').open('a') as admission:
 fcntl.flock(supply,fcntl.LOCK_EX);fcntl.flock(admission,fcntl.LOCK_EX)
 registry=(R/'09_configs/research_programs_v1.json').read_bytes()
 assert json.loads(registry)['development_supply']['enabled'] is False,'supply_changed'
 intent={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'preimage':EXPECTED,'candidate':{},
         'registry_sha256':sha(registry),'allocation_changed':False,'economic_dispatch':False}
 for n,pin in EXPECTED.items():
  old=(R/'10_scripts'/n).read_bytes();new=(B/'candidate'/n).read_bytes()
  assert sha(old)==pin,'concurrent_source_change:'+n
  assert sha(new)==tests['candidate_sha256'][n]
  ast.parse(new,filename=n);intent['candidate'][n]=sha(new)
  write_new(D/'preimage'/n,old)
 write_new(D/'registry-before.json',registry)
 write_new(D/'intent.json',(json.dumps(intent,indent=2,sort_keys=True)+'\n').encode())
 try:
  for n in EXPECTED:
   dst=R/'10_scripts'/n;raw=(B/'candidate'/n).read_bytes()
   fd,tmp=tempfile.mkstemp(prefix='.'+n+'.',dir=dst.parent)
   with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
   os.chmod(tmp,dst.stat().st_mode & 0o777);os.replace(tmp,dst)
  fd=os.open(R/'10_scripts',os.O_RDONLY);os.fsync(fd);os.close(fd)
 except BaseException:
  for n in EXPECTED:
   dst=R/'10_scripts'/n
   if sha(dst.read_bytes())==intent['candidate'][n]:
    fd,tmp=tempfile.mkstemp(prefix='.restore.',dir=dst.parent)
    with os.fdopen(fd,'wb') as f:f.write((D/'preimage'/n).read_bytes());f.flush();os.fsync(f.fileno())
    os.chmod(tmp,dst.stat().st_mode & 0o777);os.replace(tmp,dst)
  raise
 receipt=dict(intent,status='DEPLOYED_SUPPLY_STILL_PAUSED',
              after={n:sha((R/'10_scripts'/n).read_bytes()) for n in EXPECTED},
              finished_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
 write_new(D/'receipt.json',(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode())
print(json.dumps(receipt))
''',60)
    save('r48-continuation/r55-successor-closure/'+revision+'/deployment-readback.json',value)
    print(json.dumps(value))
else:
    raise ValueError('unknown_mode')
