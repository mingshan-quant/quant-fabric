"""Local candidate only. Main/Banach own formal CAS120->122 publication."""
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
P=B.parent
M=B.parents[3]
OUT=B/'release122'
NAME='local-worker-client_windows_v1'
def sha(x):return hashlib.sha256(x).hexdigest()
def enc(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def freeze(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():assert path.read_bytes()==raw,str(path)
    else:
        with path.open('xb') as f:f.write(raw)

oldzip=(P/'release120/package.zip').read_bytes()
oldraw=(P/'release120/manifest.json').read_bytes()
old=json.loads(oldraw)
assert sha(oldzip)=='925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b'
assert sha((P/'DELIVERY.json').read_bytes())=='e9e57d6f26e33be795085bcddf45829f7f1d278fb1ed08f5e10a2fb2ac1134dc'
with zipfile.ZipFile(io.BytesIO(oldzip)) as z:previous={n:z.read(n) for n in z.namelist()}
target={n:(B/'candidate'/n).read_bytes() for n in previous}
added=['qf_research_profile_guard.mjs','qf_research_profile_pins.json']
target.update({n:(B/'candidate'/n).read_bytes() for n in added})
changed=[n for n in previous if target[n]!=previous[n]]
assert set(changed)=={'local_worker_client.py','deepseek_harness_canary.py'}
assert len(target)==28
for n,raw in target.items():
    if n.endswith('.py'):compile(raw,n,'exec')
for n in changed+added:
    diff=''.join(difflib.unified_diff(previous.get(n,b'').decode().splitlines(keepends=True),
        target[n].decode().splitlines(keepends=True),fromfile='release120/'+n,tofile='release122/'+n))
    freeze(OUT/'diffs'/(n+'.patch'),diff.encode())
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
    for n,raw in sorted(target.items()):
        zi=zipfile.ZipInfo(n,(2026,9,19,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o100644<<16
        z.writestr(zi,raw)
archive=buf.getvalue()
manifest=copy.deepcopy(old)
stamp='2026-09-19T19:51:53.853393+00:00'
manifest.update(worker_version='V1.1.23.122',current_worker_version='V1.1.23.122',manifest_id=NAME+'_V1.1.23.122',
    generated_at=stamp,updated_at=stamp,source_hash=sha(target['local_worker_client.py']),package_hash=sha(archive),
    zip_sha256=sha(archive),package_size_bytes=len(archive),files=[{'path':n,'sha256':sha(raw)} for n,raw in sorted(target.items())],
    based_on_local_release={'version':'1.1.23.120','archive':sha(oldzip),'manifest':sha(oldraw),'source':old['source_hash']},
    candidate_status='LOCAL_CANDIDATE_NOT_PUBLISHED',published=False,independent_package_acceptance=False,
    rollback={'scope':'retained120 through existing native updater; main owns activation','archive':sha(oldzip),'manifest':sha(oldraw),'source':old['source_hash']})
manifest['notes']+='\nV1.1.23.122 local candidate: preserves release120 lanes, adds full structured real_research protocol and request-local official --patch guard. Project runner via official agents/tools/LLM APIs; no tools, one request, no retry, 8192 output token cap, 240s subprocess. Provider/model/credentials unchanged. Target Windows profile hash check required before model call.'
manifest.pop('staged_patch',None)
manifest['real_research_profile_guard']={'contract':'qf_research_only_profile_v122',
    'helper_sha256':sha(target['deepseek_harness_canary.py']),'guard_sha256':sha(target[added[0]]),
    'pins_sha256':sha(target[added[1]]),'full_stdout':True,'prompt_transport':'direct Node argv, no shell',
    'output_tokens':8192,'model_requests':1,'tools':[],'timeout_seconds':240,
    'upstream_native_max_steps_option':False,'project_guard_supported_hook':'llm/stream',
    'target_windows_behavior_proven':False,'paid_model_calls':0}
raw=enc(manifest)+b'\n'
pins={'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']}
tool=M/'live-preflight-20260913/publication117/publish_worker_v117.py'
spec=importlib.util.spec_from_file_location('read_only_release_decoder',tool)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
module.decode_release(archive,raw,122,pins)
freeze(OUT/(NAME+'_v122.zip'),archive)
freeze(OUT/(NAME+'_v122_manifest.json'),raw)
receipt={'status':'LOCAL_CANDIDATE_READY_FOR_MAIN_CAS120_TO_122','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'base':manifest['based_on_local_release'],'target':pins,'manifest_identity_sha256':sha(enc(manifest)),
    'changed_members':changed,'added_members':added,'unchanged_members':24,
    'member_hashes':{n:sha(target[n]) for n in changed+added},
    'official_format_decoder_sha256':sha(tool.read_bytes()),'decode_release':'PASS',
    'publication_owner':'MAIN','publication_adapter_owner':'Banach worker-publication',
    'published':False,'dispatched':False,'paid_model_calls':0,'independent_acceptance':False,
    'activation_requirement':'Exact installed runtime pins and restrictive profile composition must pass on target; never bypass failure'}
freeze(OUT/'RECEIPT.json',enc(receipt)+b'\n')
print(json.dumps(receipt,indent=2))
