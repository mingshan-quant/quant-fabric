"""Local-only immutable 128 -> 129 candidate; no transport or activation."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent/'worker-publication/targets/v128/stage-v128'
NAME = 'local-worker-client_windows_v1'
BASE_PINS = {'archive':'ac045bf23c6c97e6cb2b4b028087f6373714ab0cc7628305b96e78d19c9fd3c8',
             'manifest':'6bbe8266e71d49e2a0da36d892436a706d491ac4462edba491cfa726eaaf8f22',
             'source':'ee2fc53fc7186d9ecdd3e73b90b0b12221330bd432f00c1598cb6fa1632a032f'}
CHANGED = {'local_worker_client.py','deepseek_harness_canary.py','qf_research_profile_guard.mjs'}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def freeze(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('immutable conflict:'+str(path))
        return
    fd,tmp=tempfile.mkstemp(prefix='.freeze-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,path)
        except FileExistsError:
            if path.read_bytes()!=raw:raise ValueError('immutable concurrent conflict')
        d=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:os.unlink(tmp)
def base():
    archive=(BASE/(NAME+'_v128.zip')).read_bytes();manifest=(BASE/(NAME+'_v128_manifest.json')).read_bytes()
    if sha(archive)!=BASE_PINS['archive'] or sha(manifest)!=BASE_PINS['manifest']:raise ValueError('base pin mismatch')
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        members={n.removeprefix(NAME+'/'):z.read(n) for n in z.namelist() if not n.endswith('/')}
    if len(members)!=28 or sha(members['local_worker_client.py'])!=BASE_PINS['source']:raise ValueError('base inventory')
    return json.loads(manifest),members
def sources():
    manifest,members=base()
    for name,raw in members.items():
        if name in CHANGED-{'local_worker_client.py'}:continue
        if name=='local_worker_client.py':
            old=b'VERSION = "1.1.23.128"'
            if raw.count(old)!=1:raise ValueError('version replacement boundary')
            raw=raw.replace(old,b'VERSION = "1.1.23.129"')
        freeze(HERE/'candidate'/name,raw)
    return manifest,members
def build():
    manifest,old=sources()
    members={n:(HERE/'candidate'/n).read_bytes() for n in old}
    if {n for n in old if old[n]!=members[n]}!=CHANGED:raise ValueError('exact three-member change boundary')
    for n,raw in members.items():
        if n.endswith('.py'):compile(raw,n,'exec')
    closure=(HERE/'closure-proof.json').read_bytes()
    if json.loads(closure)['status']!='PASS':raise ValueError('closure proof required')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for n,raw in sorted(members.items()):
            item=zipfile.ZipInfo(n,(2026,9,19,0,0,0));item.compress_type=zipfile.ZIP_DEFLATED;item.external_attr=0o100644<<16
            z.writestr(item,raw)
    archive=buf.getvalue()
    target=HERE/'release129'
    existing=target/(NAME+'_v129_manifest.json')
    stamp=json.loads(existing.read_bytes())['generated_at'] if existing.exists() else datetime.now(timezone.utc).isoformat()
    manifest.update(worker_version='V1.1.23.129',current_worker_version='V1.1.23.129',manifest_id=NAME+'_V1.1.23.129',
        generated_at=stamp,updated_at=stamp,package_size_bytes=len(archive),
        source_hash=sha(members['local_worker_client.py']),package_hash=sha(archive),zip_sha256=sha(archive),
        based_on_local_release=dict(BASE_PINS,version='1.1.23.128'),
        rollback={'base':dict(BASE_PINS,version='1.1.23.128'),'scope':'Hub package CAS recovery only; Windows reverse activation unproven'},
        published=False,candidate_status='LOCAL_CANDIDATE_READY_FOR_MAIN_CAS128_TO_129')
    manifest.pop('publication_artifact_provenance',None)
    # Keep the predecessor manifest schema, changing only matching member identities.
    for f in manifest['files']:
        key=f['path'].removeprefix(NAME+'/')
        if key in members:
            f['sha256']=sha(members[key])
    profile=manifest['real_research_profile_guard']
    profile['guard_sha256']=sha(members['qf_research_profile_guard.mjs'])
    profile['helper_sha256']=sha(members['deepseek_harness_canary.py'])
    profile['completion_policy']={'contract':'qf_structured_completion_v129','reasoning_effort':'low','response_format':'json_object'}
    manifest['notes']+='\nV1.1.23.129 local candidate: per-session low reasoning and JSON object via official extension; unchanged model/provider/credentials and 8192/1/240 limits. Fail-closed terminal validation and typed usage accounting. No live completion guarantee; native preflight required.'
    profile['completion_policy_sha256']=sha(json.dumps(profile['completion_policy'],separators=(',',':')).encode())
    mraw=enc(manifest)+b'\n'
    freeze(target/(NAME+'_v129.zip'),archive);freeze(target/(NAME+'_v129_manifest.json'),mraw)
    receipt={'schema':'worker129_repair_frozen_receipt_v1','status':'LOCAL_CANDIDATE_READY_FOR_MAIN_CAS128_TO_129',
      'base':BASE_PINS,'target':{'archive':sha(archive),'manifest':sha(mraw),'source':manifest['source_hash']},
      'manifest_identity_sha256':sha(enc(manifest)),'closure_proof_sha256':sha(closure),
      'changed_members':sorted(CHANGED),'added_members':[],
      'members':{n:{'sha256':sha(raw),'bytes':len(raw)} for n,raw in sorted(members.items())},
      'production_writes':0,'model_calls':0,'published':False,'activated':False,'independent_acceptance':False,
      'qualification':'Wire and behavior tested offline; historical exact effort unknown; production completion still unproved'}
    raw=enc(receipt)+b'\n';freeze(target/'RECEIPT.json',raw)
    print(json.dumps({'receipt':str(target/'RECEIPT.json'),'receipt_sha256':sha(raw),'target':receipt['target']}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('operation',choices=['sources','build']);a=p.parse_args()
    if a.operation=='sources':sources()
    else:build()
