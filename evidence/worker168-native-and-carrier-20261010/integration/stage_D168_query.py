"""CAS only the reviewed pre-intent query delta; preserve the same task."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
C = B / 'worker168-caller-query-r1'
OLD = B / 'worker168-readonly-diagnostic/caller-bound'
TARGET = '/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-d-once'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
review_raw = (C/'REVIEW.json').read_bytes()
review = json.loads(review_raw)
assert review['verdict'] == 'QUALIFIED_EXACT_WORKER168_D_READONLY_ONCE'
assert review['blocking_findings'] == []
assert review['task_id'] == 'qf-worker168-D-readonly-20261010-001'
assert review['reviewer_thread_id'] == '01a1222b-44fe-71c1-85ec-8bb7784eebb7'
rows = []
for name in ('d_once.py', 'collect.py', 'INPUT.json', 'DEPENDENCIES.json',
             'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py'):
    source = (C/'candidate' if name == 'd_once.py' else OLD)/name
    raw = source.read_bytes()
    assert review['files'][name] == sha(raw)
    rows.append({'name':name, 'old_sha256':sha((OLD/name).read_bytes()),
                 'new_sha256':sha(raw), 'data':base64.b64encode(raw).decode()})
assert sha((OLD/'REVIEW.json').read_bytes()) == '9a2092d92253f5f842d4481865383cb48b5e1cc8019006d8e3162a4daba6a21e'
rows.append({'name':'REVIEW.json', 'old_sha256':sha((OLD/'REVIEW.json').read_bytes()),
             'new_sha256':sha(review_raw), 'data':base64.b64encode(review_raw).decode()})
remote = r'''
import base64,fcntl,hashlib,json,os,pathlib,sys
from datetime import datetime,timezone
os.umask(0o077)
b=pathlib.Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-d-once')
assert b.resolve()==b and b.stat().st_mode&0o077==0
rows=json.load(sys.stdin);sha=lambda x:hashlib.sha256(x).hexdigest()
assert {x['name'] for x in rows}=={'d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py','REVIEW.json'}
for x in rows:
    raw=base64.b64decode(x['data'],validate=True)
    assert len(raw)<50000 and sha(raw)==x['new_sha256']
    x['raw']=raw
def save(p,raw):
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
def sync_dir(p):
    fd=os.open(p,os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
lockfd=os.open(b/'invocation.lock',os.O_RDWR|os.O_NOFOLLOW)
with os.fdopen(lockfd,'a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for mode in ('dryrun','ingest'):
        for suffix in ('intent.json','result.json','stdout','stderr'):
            assert not os.path.lexists(b/(mode+'.'+suffix)), 'prior_attempt_reconcile_only'
    for x in rows:
        p=b/x['name'];assert p.is_file() and not p.is_symlink()
        assert sha(p.read_bytes())==x['old_sha256'], 'preimage_drift_reconcile_only'
    changed=[x for x in rows if x['old_sha256']!=x['new_sha256']]
    assert {x['name'] for x in changed}=={'d_once.py','REVIEW.json'}
    restore=b/'query-r1-preimage';restore.mkdir(mode=0o700)
    for x in changed:save(restore/x['name'],(b/x['name']).read_bytes())
    plan={'started_utc':datetime.now(timezone.utc).isoformat(),'task_id':'qf-worker168-D-readonly-20261010-001',
          'files':[{k:x[k] for k in ('name','old_sha256','new_sha256')} for x in changed],
          'state':'INTENT_NO_DISPATCH','same_original_invocation_lock':True}
    save(restore/'intent.json',(json.dumps(plan,indent=2)+'\n').encode())
    sync_dir(restore);sync_dir(b)
    # Caller first, receipt last. A partial switch cannot pass hash qualification.
    for name in ('d_once.py','REVIEW.json'):
        x=next(v for v in changed if v['name']==name)
        temp=b/(name+'.query-r1.new');save(temp,x['raw']);os.replace(temp,b/name)
    sync_dir(b)
    for x in rows:assert sha((b/x['name']).read_bytes())==x['new_sha256']
    plan.update(state='CAS_APPLIED_NOT_DISPATCHED',finished_utc=datetime.now(timezone.utc).isoformat())
    save(restore/'result.json',(json.dumps(plan,indent=2)+'\n').encode())
    sync_dir(restore)
print(json.dumps(plan))
'''
result = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+__import__('shlex').quote(remote)],
    input=json.dumps(rows),text=True,capture_output=True,timeout=40)
if result.returncode:
    print(result.stderr[-1600:]);raise SystemExit(result.returncode)
receipt=json.loads(result.stdout)
with (C/'HUB_CAS_RECEIPT.json').open('x') as stream:
    json.dump(receipt,stream,indent=2);stream.write('\n')
print(json.dumps(receipt));print('review_sha256='+sha(review_raw))
