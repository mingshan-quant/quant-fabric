"""Freeze exact current Worker package for a bounded successor publication."""
import ast
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent / 'integrated-20260912'))
from context import SSH, PY
P = B / 'publication'
NAME = 'local-worker-client_windows_v1'
OLD = B.parent / 'research/claim-no-result-20260911'

def sha(raw): return hashlib.sha256(raw).hexdigest()
def enc(value): return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
def freeze(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists(): assert path.read_bytes() == raw, path
    else:
        with path.open('xb') as f: f.write(raw)

def collect():
    code = r'''
import base64,hashlib,json,pathlib,socket,urllib.request
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
p=pathlib.Path('/opt/quant-fabric/11_packages');n='local-worker-client_windows_v1'
a=(p/(n+'.zip')).read_bytes();m=(p/(n+'_manifest.json')).read_bytes()
assert hashlib.sha256(a).hexdigest()=='85656bd405bacfba32c4e48543e142f2f41720004f5bada075668f37bca9596b'
assert hashlib.sha256(m).hexdigest()=='46b323497bb31f0e873c5b52712fdce5d1021a49b50f9190eae21e00bc4ebfc0'
j=json.loads(m)
for f in j['files']:
 assert hashlib.sha256((p/n/f['path']).read_bytes()).hexdigest()==f['sha256']
print(json.dumps({'archive':base64.b64encode(a).decode(),'manifest':base64.b64encode(m).decode()}))
'''
    r=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,check=True,timeout=30)
    data=json.loads(r.stdout);a=base64.b64decode(data['archive']);m=base64.b64decode(data['manifest'])
    freeze(P/'worker-v111'/(NAME+'_v111.zip'),a)
    freeze(P/'worker-v111'/(NAME+'_v111_manifest.json'),m)
    with zipfile.ZipFile(io.BytesIO(a)) as z:
        for n in z.namelist():
            assert Path(n).name==n
            freeze(P/'worker-v111'/n,z.read(n))
    print(json.dumps({'base_archive':sha(a),'base_manifest':sha(m),'members':len(json.loads(m)['files'])}))

def build():
    base=P/'worker-v111';stage=P/'worker-v112'
    oldmanifest=(base/(NAME+'_v111_manifest.json')).read_bytes();before=json.loads(oldmanifest)
    archive=(base/(NAME+'_v111.zip')).read_bytes()
    with zipfile.ZipFile(io.BytesIO(archive)) as z:old={n:z.read(n) for n in z.namelist()}
    new=dict(old)
    for n in ('local_worker_client.py','deepseek_harness_canary.py'):
        new[n]=(B/'worker'/n).read_bytes()
    assert set(n for n in old if old[n]!=new[n])=={'local_worker_client.py','deepseek_harness_canary.py'}
    assert len(new)==22
    for n,b in new.items():
        if n.endswith('.py'):compile(b,n,'exec')
        freeze(stage/n,b)
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(new.items()):
            info=zipfile.ZipInfo(n,date_time=(2026,9,13,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644<<16;z.writestr(info,b)
    package=stream.getvalue();manifest=dict(before)
    for k in ('worker_version','current_worker_version'):manifest[k]='V1.1.23.112'
    stamp=P/'build-time.json'
    if not stamp.exists():freeze(stamp,enc({'generated_at':datetime.now(timezone.utc).isoformat()}))
    generated_at=json.loads(stamp.read_bytes())['generated_at']
    manifest.update(manifest_id=NAME+'_V1.1.23.112',generated_at=generated_at,
        updated_at=generated_at,source_hash=sha(new['local_worker_client.py']),
        package_hash=sha(package),zip_sha256=sha(package),package_size_bytes=len(package),
        files=[{'path':n,'sha256':sha(b)} for n,b in sorted(new.items())])
    manifest['capabilities']=sorted(set(before['capabilities'])|{'dsh_routing_attestation_v1'})
    oldpins={'source':before['source_hash'],'archive':sha(archive),'manifest':sha(oldmanifest)}
    manifest['based_on_local_release']={'version':'1.1.23.111',**oldpins}
    manifest['rollback']={'scope':'retained 111 through formal updater; no direct Windows mutation',**oldpins}
    m=enc(manifest)+b'\n'
    receipt={'source_sha256':manifest['source_hash'],'package_sha256':sha(package),
        'manifest_sha256':sha(m),'manifest_identity_sha256':sha(enc(manifest)),
        'package_members':22,'independent_acceptance':False}
    raw=enc(receipt)+b'\n'
    freeze(stage/(NAME+'_v112.zip'),package);freeze(stage/(NAME+'_v112_manifest.json'),m)
    freeze(stage/'CAS_RECEIPT.json',raw)
    pins={111:oldpins,112:{'source':receipt['source_sha256'],'archive':sha(package),'manifest':sha(m)}}
    original=(OLD/'publish_worker_v111.py').read_text()
    changed=original.replace('111','112').replace('110','111')
    tree=ast.parse(changed);lines=changed.splitlines(keepends=True)
    for node in reversed(tree.body):
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
            key=node.targets[0].id
            if key in ('PINS','RECEIPT_SHA'):
                lines[node.lineno-1:node.end_lineno]=[key+' = '+repr(pins if key=='PINS' else sha(raw))+'\n']
    freeze(P/'publish_worker_v112.py',''.join(lines).encode())
    tests=(OLD/'test_publication111.py').read_text().replace('111','112').replace('110','111')
    freeze(P/'test_publication112.py',tests.encode())
    freeze(P/'build-receipt.json',enc({'base':oldpins,'target':pins[112],
        'publisher_base_sha256':sha(original.encode()),'receipt_sha256':sha(raw),
        'changed_members':sorted(n for n in old if old[n]!=new[n]),'published':False})+b'\n')
    print(json.dumps(receipt))

if __name__=='__main__':
    {'collect':collect,'build':build}[sys.argv[1]]()
