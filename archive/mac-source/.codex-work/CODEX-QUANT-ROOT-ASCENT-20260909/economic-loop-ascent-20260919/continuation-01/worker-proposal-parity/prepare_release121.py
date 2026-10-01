"""Local-only successor packaging; never import/call a publication entrypoint."""
import ast
import copy
import datetime
import difflib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import zipfile

B=Path(__file__).resolve().parent
M=B.parents[2]
OUT=B/'release121'
NAME='local-worker-client_windows_v1'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def freeze(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():assert path.read_bytes()==raw,str(path)
    else:
        with path.open('xb') as f:f.write(raw)

old_archive=(B/'release120/package.zip').read_bytes()
old_manifest_raw=(B/'release120/manifest.json').read_bytes()
old_manifest=json.loads(old_manifest_raw)
assert sha(old_archive)=='925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b'
assert old_manifest['source_hash']=='bf07a55d57a5dd0856492228ebf7534f2ff427a5c6cceefc3cde004633e2a448'
with zipfile.ZipFile(io.BytesIO(old_archive)) as z:
    old_members={name:z.read(name) for name in z.namelist()}
target={name:(B/'candidate'/name).read_bytes() for name in old_members}
changed={n for n in target if target[n]!=old_members[n]}
assert changed=={'local_worker_client.py','deepseek_harness_canary.py'}
assert len(target)==26
for name,raw in target.items():
    if name.endswith('.py'):compile(raw,name,'exec')
for name in sorted(changed):
    diff=''.join(difflib.unified_diff(old_members[name].decode().splitlines(keepends=True),target[name].decode().splitlines(keepends=True),fromfile='release120/'+name,tofile='release121/'+name))
    freeze(OUT/'diffs'/(name+'.patch'),diff.encode())
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
    for name,raw in sorted(target.items()):
        info=zipfile.ZipInfo(name,date_time=(2026,9,19,0,0,0))
        info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16
        z.writestr(info,raw)
archive=buf.getvalue()
manifest=copy.deepcopy(old_manifest)
stamp='2026-09-19T19:51:53.853393+00:00'
manifest.update(worker_version='V1.1.23.121',current_worker_version='V1.1.23.121',manifest_id=NAME+'_V1.1.23.121',
    generated_at=stamp,updated_at=stamp,source_hash=sha(target['local_worker_client.py']),
    package_hash=sha(archive),zip_sha256=sha(archive),package_size_bytes=len(archive),
    files=[{'path':n,'sha256':sha(raw)} for n,raw in sorted(target.items())],
    based_on_local_release={'version':'1.1.23.120','archive':sha(old_archive),'manifest':sha(old_manifest_raw),'source':old_manifest['source_hash']},
    candidate_status='LOCAL_CANDIDATE_NOT_PUBLISHED',published=False,independent_package_acceptance=False,
    rollback={'scope':'retained120 through native updater; main controls execution','archive':sha(old_archive),'manifest':sha(old_manifest_raw),'source':old_manifest['source_hash']})
manifest['notes']+='\nV1.1.23.121 candidate: full structured real_research output, typed schema, exact input binding, actual helper/session usage, reviewed direct Node argv without CMD/CALL; UTF-16 quoted argv limit and UTF-8 session overlay. No economic/trading changes.'
manifest.pop('staged_patch',None)
manifest['real_research_protocol_parity']={'version':1,'helper_sha256':sha(target['deepseek_harness_canary.py']),
    'source_hash_is_producer_claim':True,'received_artifact_hash':'canonical JSON UTF-8 sorted compact, no NaN',
    'dispatch_authority':False,'independent_acceptance':False,'model_tools_added':False}
manifest['capabilities']=sorted(set(manifest['capabilities'])|{'deepseek_harness_real_research_protocol_parity_v1123_121'})
raw=enc(manifest)+b'\n'
pins={'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']}

# Reuse the existing release decoder in read-only mode, never its CAS publisher.
tool=M/'live-preflight-20260913/publication117/publish_worker_v117.py'
toolraw=tool.read_bytes()
freeze(OUT/'validation-tool/publish_worker_v117.py',toolraw)
spec=importlib.util.spec_from_file_location('prior_release_decoder',tool)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
module.decode_release(archive,raw,121,pins)
freeze(OUT/(NAME+'_v121.zip'),archive)
freeze(OUT/(NAME+'_v121_manifest.json'),raw)
receipt={'state':'LOCAL_CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED','target_version':'1.1.23.121',
    'base':manifest['based_on_local_release'],'target':pins,'manifest_identity_sha256':sha(enc(manifest)),
    'changed_members':sorted(changed),'unchanged_members':24,'added_members':[],
    'validation':'existing decode_release(archive, manifest,121,pins) PASS',
    'validation_tool_sha256':sha(toolraw),'formal_publication_adapter_prepared':False,
    'publication_owner':'main','package_published':False,'worker_updated':False,'tasks_enqueued':0,
    'economic_executions':0,'paid_model_calls':0,'independent_acceptance':False}
freeze(OUT/'RECEIPT.json',enc(receipt)+b'\n')
print(json.dumps(receipt,indent=2))
