"""Freeze a new build without overwriting the retained first-stage candidate."""
import hashlib
import json
from pathlib import Path
import sys

N=Path(__file__).resolve().parent
sys.path.insert(0,str(N.parent.parent))
from context import run,save,stage_files,REMOTE,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
revision=sys.argv[1]
assert revision.startswith('build-') and Path(revision).name==revision
B=N/revision
def retain(src,dst):
    raw=src.read_bytes();dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():assert dst.read_bytes()==raw,str(dst)
    else:dst.write_bytes(raw)
    return dst
paths=[]
for folder in ('source','candidate'):
    paths += [retain(p,B/folder/p.name) for p in (N/folder).glob('*.py')]
for name in ('test_successor.py','verify_candidate.py','feedback-correction-r2.json','successor-initial.json',
             'successor-support.json','material-source.json','runtime-fixture.json'):
    paths.append(retain(N/name,B/name))
for p in (N/'independent-r55-review/fixtures/hub/03_evidence/inbox').iterdir():
    paths.append(retain(p,B/p.relative_to(N)))
for p in (N/'independent-r55-review/fixtures/hub/14_ledgers/research_program_review_dispositions').glob('*.json'):
    paths.append(retain(p,B/p.relative_to(N)))
paths.append(retain(N/'independent-r55-review/fixtures/hub-capture.json',B/'independent-r55-review/fixtures/hub-capture.json'))
for rel in ('abstention-authority-correction/actual-authority-fixture.json',
            'abstention-authority-correction/actual-authority-supplement.json',
            'abstention-authority-correction/test_authority_reopen.py',
            'abstention-correction/actual-fixture.json','SOP-2.14.6.received.md'):
    paths.append(retain(N.parent/rel,N/rel))
receipt=stage_files(paths)
save('r48-continuation/r55-successor-closure/'+revision+'/stage-receipt.json',receipt)
base=REMOTE+'/r48-continuation/r55-successor-closure/'+revision
value=run('BASE='+repr(base)+'\n'+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(BASE);p=B/'hub-tests.json'
if not p.exists():
 r=subprocess.run(['nice','-n','15',sys.executable,'-I','-B',str(B/'verify_candidate.py'),p.name],cwd=B,
                  capture_output=True,text=True,timeout=120)
 if r.returncode:raise RuntimeError(r.stdout[-6000:]+r.stderr[-2000:])
print(p.read_text())
''',150)
save('r48-continuation/r55-successor-closure/'+revision+'/hub-tests-readback.json',value)
print(json.dumps({'files':len(paths),'bytes':sum(p.stat().st_size for p in paths),'success':value['success'],
                 'current':value['current_tests'],'compat':value['compatibility_tests']}))
