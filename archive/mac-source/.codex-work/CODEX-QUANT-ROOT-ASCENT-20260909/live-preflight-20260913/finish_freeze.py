"""Resume interrupted evidence staging without overwriting mutable historical helpers."""
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files

facts=json.loads((B/'delivery-facts.json').read_bytes())
required=[B/row['relative_path'] for row in facts['evidence']]
for row,p in zip(facts['evidence'],required):
    assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
roots=['hub-integration/r3','hub-diagnostic/r2','worker/delivery-v1',
       'worker/release117-verification','worker/post-activation-recovery117',
       'publication117','report','preimage']
paths=set(required+[B/name for name in ('DELIVERY.md','ACCEPTANCE-DELTA.md','delivery-facts.json',
    'freeze_delivery.py','context.py','finish_freeze.py','prepare_freeze.py')])
for root in roots:
    paths.update(p for p in (B/root).rglob('*') if p.is_file() and not p.is_symlink()
                 and '__pycache__' not in p.parts)
inventory={str(p.relative_to(B)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
check=run('BASE='+repr(REMOTE)+'\nEXPECTED='+repr(inventory)+r'''
from pathlib import Path
import hashlib,json
B=Path(BASE);same=[];missing=[];conflicts=[]
for name,want in EXPECTED.items():
 p=B/name
 if p.is_symlink():raise RuntimeError('symlink:'+name)
 if not p.exists():missing.append(name);continue
 current=hashlib.sha256(p.read_bytes()).hexdigest()
 if current==want:same.append(name)
 else:conflicts.append({'path':name,'Hub_preserved_sha256':current,'local_sha256':want})
print(json.dumps({'same':same,'missing':missing,'conflicts':conflicts}))
''',90)
save('verification/freeze-resume-inventory.json',check)
assert not check['conflicts'],check['conflicts']
save('verification/freeze-resume-stage.json',stage_files([B/n for n in check['missing']]))
save('verification/freeze-stage-gap.json',{'interrupted_before_freeze':True,
 'path':'hub/run_regressions.py','cause':'Mutable earlier local test-runner differs from preserved Hub copy',
 'resolution':'Current final r3 originals/fixtures and exact receipt references staged; old unconsumed helper not overwritten',
 'delivery_facts_unchanged':True,'production_mutation':False})
result=run("import json,subprocess,sys\np=subprocess.run([sys.executable,'-B',"+repr(REMOTE+'/freeze_delivery.py')+"],capture_output=True,text=True,timeout=100)\nprint(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))",120)
save('freeze-transport.json',result)
assert result['returncode']==0,result
receipt=json.loads(result['stdout']);save('frozen-receipt.json',receipt)
data=run("from pathlib import Path\nimport json\nB=Path("+repr(REMOTE)+")\nprint(json.dumps({n:(B/'frozen'/n).read_text() for n in ('delivery-manifest.json','delivery-facts.json','DELIVERY.md','ACCEPTANCE-DELTA.md')}))",45)
for name,text in data.items():
 p=B/'frozen'/name;p.parent.mkdir(exist_ok=True)
 if p.exists():assert p.read_text()==text
 else:
  with p.open('x') as out:out.write(text)
assert hashlib.sha256((B/'frozen/delivery-manifest.json').read_bytes()).hexdigest()==receipt['manifest']['sha256']
assert hashlib.sha256((B/'frozen/delivery-facts.json').read_bytes()).hexdigest()==receipt['delivery']['sha256']
stage_files([B/'verification/freeze-stage-gap.json',B/'verification/freeze-resume-inventory.json',B/'verification/freeze-resume-stage.json'])
print(json.dumps(receipt))
