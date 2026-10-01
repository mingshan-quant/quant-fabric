"""Build pinned successor; mechanically reuse the existing CAS publisher/tests."""
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

H=Path(__file__).resolve().parent
D=H.parents[1]
S=H/'worker-v111'
NAME='local-worker-client_windows_v1'

def sha(b): return hashlib.sha256(b).hexdigest()
def enc(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def freeze(p,b):
    if p.exists(): assert p.read_bytes()==b, str(p)
    else: p.write_bytes(b)

def main():
    before=json.loads((H/'worker-v110'/(NAME+'_v110_manifest.json')).read_bytes())
    raw_archive=(H/'worker-v110'/(NAME+'_v110.zip')).read_bytes()
    assert sha(raw_archive)==before['package_hash']=='2825aa648677b59f0a57e35c55929f3f5be9ed5969d6b5def6f3e1c1261c52dc'
    with zipfile.ZipFile(io.BytesIO(raw_archive)) as z:
        old={n:z.read(n) for n in z.namelist()}
    new={p.name:p.read_bytes() for p in S.iterdir() if p.is_file() and p.name in old}
    assert set(new)==set(old) and len(new)==22
    assert {n for n in old if old[n]!=new[n]}=={'local_worker_client.py','qf_worker_host_observability.py'}
    for n,b in new.items():
        if n.endswith('.py'): compile(b,n,'exec')
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted(new.items()):
            i=zipfile.ZipInfo(n,date_time=(2026,9,11,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED
            i.external_attr=0o100644<<16;z.writestr(i,b)
    package=stream.getvalue()
    manifest=dict(before)
    for k in ('worker_version','current_worker_version'):manifest[k]='V1.1.23.111'
    manifest.update(manifest_id=NAME+'_V1.1.23.111',generated_at='2026-09-10T17:32:55.613285+00:00',
                    updated_at='2026-09-10T17:32:55.613285+00:00', source_hash=sha(new['local_worker_client.py']),
                    package_hash=sha(package),zip_sha256=sha(package),package_size_bytes=len(package),
                    files=[{'path':n,'sha256':sha(b)} for n,b in sorted(new.items())])
    manifest['capabilities']=sorted(set(before['capabilities'])|{'worker_claim_custody_readonly_v1'})
    manifest['claim_custody']={'schema':'worker_claim_custody_readonly_v1',
      'task_type':'worker_system_observability','scope':'calendar-control-001 incident only',
      'caller_selected_paths':False,'original_body_upload':False,'log_excerpts':'redacted',
      'max_read_bytes':67108864,'engine_started':False,'economic_rerun':False}
    oldpins={'source':before['source_hash'],'archive':sha(raw_archive),'manifest':sha((H/'worker-v110'/(NAME+'_v110_manifest.json')).read_bytes())}
    manifest['based_on_local_release']={'version':'1.1.23.110',**oldpins}
    manifest['rollback']={'scope':'exact retained 110 plus formal updater; no direct Windows mutation',**oldpins}
    m=enc(manifest)+b'\n'
    receipt={'source_sha256':manifest['source_hash'],'package_sha256':sha(package),
             'manifest_sha256':sha(m),'manifest_identity_sha256':sha(enc(manifest)),
             'package_members':22,'independent_acceptance':False}
    r=enc(receipt)+b'\n'
    freeze(S/(NAME+'_v111.zip'),package);freeze(S/(NAME+'_v111_manifest.json'),m)
    freeze(S/'CAS_RECEIPT.json',r)
    pins={110:oldpins,111:{'source':receipt['source_sha256'],'archive':sha(package),'manifest':sha(m)}}
    original=(H/'publish_worker_v110.py').read_text()
    changed=original.replace('110','111').replace('108','110')
    tree=ast.parse(changed);lines=changed.splitlines(keepends=True)
    for node in reversed(tree.body):
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
            key=node.targets[0].id
            if key in ('PINS','RECEIPT_SHA'):
                lines[node.lineno-1:node.end_lineno]=[key+' = '+repr(pins if key=='PINS' else sha(r))+'\n']
    freeze(H/'publish_worker_v111.py',''.join(lines).encode())
    tests=(H/'test_publication110.py').read_text()
    tests=tests.replace('110','111').replace('108','110')
    tests=tests.replace('D = HERE.parent.parent','D = HERE.parents[1]')
    tests=tests.replace('STAGE = D / "worker-v111"','STAGE = HERE / "worker-v111"')
    tests=tests.replace('BASE = D / \"worker-v110\"', 'BASE = HERE / \"worker-v110\"')
    freeze(H/'test_publication111.py',tests.encode())
    freeze(H/'build111-receipt.json',enc({'old':oldpins,'new':pins[111],
        'publisher_base_sha256':sha(original.encode()),'receipt_sha256':sha(r),
        'changed_members':sorted(n for n in old if old[n]!=new[n]),'published':False})+b'\n')
    print(json.dumps(receipt))

if __name__=='__main__':main()
