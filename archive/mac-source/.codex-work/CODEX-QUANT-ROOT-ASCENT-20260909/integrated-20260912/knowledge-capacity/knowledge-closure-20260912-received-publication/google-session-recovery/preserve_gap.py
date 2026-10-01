"""Preserve a bounded connector-availability gap; never calls Google or changes indices."""
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[3] / 'knowledge-closure-20260912-received'
PENDING = HERE.parent / 'publication-manifest.json'
SSH = ['ssh', '-F', '/dev/null', '-i', '/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85']
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def save(name, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2).encode() + b'\n'
    with (HERE/name).open('xb') as stream:
        stream.write(raw)
    return raw


pending = json.loads(PENDING.read_bytes())
documents = []
for item in pending['documents']:
    path = SOURCE/item['source_name']
    raw = path.read_bytes()
    assert sha(raw) == item['sha256'] and len(raw) == item['bytes'], 'LOCAL_SOURCE_MISMATCH'
    documents.append(dict(key=item['key'], source_name=item['source_name'],
        local_path=str(path), hub_source_path=item['source_path'], bytes=len(raw),
        expected_sha256=item['sha256'], actual_local_sha256=sha(raw),
        local_sha_match=True, current_cloud_id=None, google_bytes_verified=False))
receipt = dict(mission=pending['mission'], observed_at=datetime.now(timezone.utc).isoformat(),
    status='GOOGLE_TOOL_INVOCATION_UNAVAILABLE_NO_UPLOAD_ATTEMPTED',
    existing_folder_id=pending['private_folder'],
    folder_privacy_basis='MAIN_REPORTED_VERIFIED_NOT_REVERIFIED_IN_THIS_SESSION',
    pending_manifest_sha256=sha(PENDING.read_bytes()),
    advertised_tools=True, actual_metadata_call='MCP_TOOL_NOT_AVAILABLE_TO_MODEL',
    actual_list_call='MCP_TOOL_NOT_AVAILABLE_TO_MODEL', dedup_completed=False,
    uploads_attempted=0, new_cloud_ids=[], documents=documents,
    session_upload=False, unattended_auth_fixed=False, current_cloud_readback=False,
    shared_index_modified=False, projection_modified=False, coordination_modified=False,
    obsidian_modified=False, original_sources_modified=False, acceptance=False,
    next_receiver='Main integration: restore actual authorized connector callability, then folder dedup/upload/raw readback',
    retry_policy='No further Google calls in this sidecar; no browser/token/auth workaround',
    raw_receipt_semantics='Exact returned tool-result objects serialized as JSON; not provider wire traffic')
save('receipt.json', receipt)
files = sorted(p for p in HERE.iterdir() if p.is_file())
manifest = dict(status=receipt['status'], artifacts=[dict(path=p.name, bytes=p.stat().st_size,
    sha256=sha(p.read_bytes())) for p in files])
save('manifest.json', manifest)
packet = {'files': {p.name:p.read_text() for p in HERE.iterdir() if p.is_file()}, 'documents':documents}
remote = r'''
import sys,json,hashlib,subprocess,urllib.request
from pathlib import Path
actual={'host':subprocess.check_output(['hostname']).decode().strip()}
for k in ('instance-id','region-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3) as r:
        actual[k]=r.read(256).decode().strip()
assert actual=={'host':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}, 'HOST_IDENTITY_MISMATCH'
packet=json.loads(sys.stdin.read())
sha=lambda raw:hashlib.sha256(raw).hexdigest()
sources=[]
for item in packet['documents']:
    p=Path(item['hub_source_path'])
    assert p.parent==Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge-closure-20260912-received')
    raw=p.read_bytes()
    assert sha(raw)==item['expected_sha256'] and len(raw)==item['bytes'], 'HUB_SOURCE_MISMATCH'
    sources.append({'name':p.name,'bytes':len(raw),'sha256':sha(raw),'local_hub_match':True})
out=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge-closure-20260912-received-publication/google-session-recovery')
assert out.resolve()==out, 'UNEXPECTED_SYMLINK'
out.mkdir(exist_ok=True)
written=[]
for name,content in sorted(packet['files'].items()):
    assert Path(name).name==name
    path=out/name; raw=content.encode()
    if path.exists():
        assert path.read_bytes()==raw, 'EXISTING_RECEIPT_CONFLICT'
    else:
        with path.open('xb') as f:f.write(raw)
    written.append({'path':str(path),'bytes':len(raw),'sha256':sha(path.read_bytes())})
result={'status':'GAP_EVIDENCE_PRESERVED_NOT_CLOUD_PUBLISHED','identity':actual,'sources':sources,'readback':written,'shared_writes':False}
with (out/'hub-write-receipt.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps(result))
'''
import shlex
run = subprocess.run(SSH+['/usr/bin/python3 -c '+shlex.quote(remote)], input=json.dumps(packet),
                     text=True, capture_output=True, timeout=90)
save('hub-transport.raw.json', dict(exit_code=run.returncode, stdout=run.stdout, stderr=run.stderr))
if run.returncode:
    raise SystemExit(run.stderr)
result=json.loads(run.stdout)
save('hub-write-receipt.json',result)
print(json.dumps(dict(status=receipt['status'], manifest_sha256=sha((HERE/'manifest.json').read_bytes()),
    receipt_sha256=sha((HERE/'receipt.json').read_bytes()), hub_sources_verified=result['sources'],
    hub_path='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge-closure-20260912-received-publication/google-session-recovery',
    uploads_attempted=0)))
