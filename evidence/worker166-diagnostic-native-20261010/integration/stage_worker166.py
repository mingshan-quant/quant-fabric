"""Stage exact reviewed publication inputs, with no publication side effects."""
import base64
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

BASE=Path(__file__).resolve().parent
candidate=BASE/'worker166-publisher-candidate'
delta=BASE/'worker166-diagnostic-candidate'
review=BASE/'worker166-publisher-independent-review/review/results.json'
sources={
    'publish_worker166.py':candidate/'publish_worker166.py',
    'binding-delta-MANIFEST.json':candidate/'binding-delta-MANIFEST.json',
    'local-worker-client_windows_v1.1.23.166.zip':delta/'prepared/local-worker-client_windows_v1.1.23.166.zip',
    'local-worker-client_windows_v1.1.23.166_manifest.json':delta/'prepared/local-worker-client_windows_v1.1.23.166_manifest.json',
    'review/bootstrap-results.json':BASE/'worker166-publisher-independent-review/review/bootstrap-results.json',
    'review/results.json':review,
}
record=json.loads(review.read_bytes())
assert record['verdict']=='QUALIFIED_FIXED_WORKER_NATIVE_D_READONLY_BOOTSTRAP'
assert record['publisher_sha256']==hashlib.sha256(sources['publish_worker166.py'].read_bytes()).hexdigest()
assert record['bootstrap_review_sha256']==hashlib.sha256(sources['review/bootstrap-results.json'].read_bytes()).hexdigest()
rows=[]
for name,path in sources.items():
    assert not path.is_symlink()
    raw=path.read_bytes();assert len(raw)<2000000
    rows.append({'path':name,'sha256':hashlib.sha256(raw).hexdigest(),'data':base64.b64encode(raw).decode()})
target='/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker166-publication'
code=r'''
import base64,hashlib,json,os,pathlib,sys
os.umask(0o077);root=pathlib.Path(sys.argv[1]);root.mkdir(exist_ok=True,mode=0o700)
assert root.resolve()==root and root.stat().st_mode&0o077==0
out=[]
for row in json.load(sys.stdin):
    rel=pathlib.PurePosixPath(row['path']);assert not rel.is_absolute() and '..' not in rel.parts
    path=root/rel;path.parent.mkdir(exist_ok=True,mode=0o700)
    assert path.parent.resolve()==path.parent
    data=base64.b64decode(row['data'],validate=True);assert hashlib.sha256(data).hexdigest()==row['sha256']
    if path.exists(): assert not path.is_symlink() and path.read_bytes()==data
    else:
        with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600),'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
    out.append({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':len(data)})
print(json.dumps({'files':out,'canonical_changed':False,'publication_run':False}))
'''
cmd='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)+' '+shlex.quote(target)
result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',cmd],
                      input=json.dumps(rows).encode(),capture_output=True,timeout=60)
if result.returncode:
    print(result.stderr.decode()[-1500:]);raise SystemExit(result.returncode)
value=json.loads(result.stdout)
with (BASE/'worker166-publication-staging.json').open('x') as stream:json.dump(value,stream,indent=2)
print(json.dumps(value))

