"""CAS-deploy the reviewed caller delta while preserving pre-intent failure."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
C = B / 'worker165-d-once-bound-r3'
R = B / 'worker165-d-once-bound-r3-independent-review/REVIEW.json'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
review_raw = R.read_bytes()
review = json.loads(review_raw)
assert review['verdict'] == 'QUALIFIED_EXACT_WORKER165_D_READONLY_ONCE'
assert review['blocking_findings'] == []
assert sha((C/'MANIFEST.json').read_bytes()) == review['candidate_manifest_sha256']
rows = []
for name, digest in review['files'].items():
    raw = (C/name).read_bytes()
    assert sha(raw) == digest
    rows.append({'name': name, 'sha256': digest, 'data': base64.b64encode(raw).decode()})
rows.append({'name': 'REVIEW.json', 'sha256': sha(review_raw), 'data': base64.b64encode(review_raw).decode()})
payload = json.dumps(rows)
remote = r'''
import base64,fcntl,hashlib,json,os,pathlib,sys
from datetime import datetime,timezone
os.umask(0o077)
base=pathlib.Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker165-d-once')
sha=lambda raw:hashlib.sha256(raw).hexdigest()
old={'d_once.py':'1c7d61c66655a2a822348f485d89a6b6100232a367b922cea7f47fee50de2270','REVIEW.json':'c504153e61a402fb288026370d45ece5cf0806557d451223417f4ad5b14ceaeb'}
assert base.resolve()==base
fd=os.open(base/'invocation.lock',os.O_RDWR|os.O_NOFOLLOW)
with os.fdopen(fd,'a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for mode in ('dryrun','ingest'):
        for suffix in ('intent.json','result.json','stdout','stderr'):
            assert not os.path.lexists(base/(mode+'.'+suffix)), 'attempt_appeared_reconcile'
    rows=json.loads(PAYLOAD)
    assert set(row['name'] for row in rows)=={'d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json'}
    before={}
    for row in rows:
        p=base/row['name'];assert not p.is_symlink()
        raw=base64.b64decode(row['data'],validate=True)
        assert sha(raw)==row['sha256']
        current=p.read_bytes();before[row['name']]=sha(current)
        assert sha(current)==old.get(row['name'],row['sha256']), 'source_drift_no_overwrite'
    backup=base/'preimage-before-reviewed-SQL-r3'
    backup.mkdir(mode=0o700,exist_ok=False)
    for name in old:
        raw=(base/name).read_bytes()
        with (backup/name).open('xb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        assert sha((backup/name).read_bytes())==old[name]
    for row in rows:
        if row['name'] not in old:continue
        target=base/row['name'];temp=base/(row['name']+'.r3-new')
        raw=base64.b64decode(row['data'],validate=True)
        with temp.open('xb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        assert sha(target.read_bytes())==old[row['name']]
        os.replace(temp,target)
    dirfd=os.open(base,os.O_RDONLY|os.O_DIRECTORY);os.fsync(dirfd);os.close(dirfd)
    after={row['name']:sha((base/row['name']).read_bytes()) for row in rows}
    assert all(after[row['name']]==row['sha256'] for row in rows)
    receipt={'observed_utc':datetime.now(timezone.utc).isoformat(),'base':str(base),'before':before,'after':after,'preimage':str(backup),'original_lock_preserved':True,'no_attempt_artifacts':True,'new_tasks':0,'Provider_calls':0}
    with (base/'SQL_R3_DEPLOYMENT.json').open('x') as stream:
        json.dump(receipt,stream,indent=2);stream.flush();os.fsync(stream.fileno())
print(json.dumps(receipt))
'''
code = 'PAYLOAD='+repr(payload)+'\n'+remote
result = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],input=code,text=True,capture_output=True,timeout=40)
if result.returncode:
    print(result.stderr[-1800:]);raise SystemExit(result.returncode)
value=json.loads(result.stdout)
with (B/'D165_SQL_R3_DEPLOYMENT.json').open('x') as stream:json.dump(value,stream,indent=2)
print(json.dumps(value))
