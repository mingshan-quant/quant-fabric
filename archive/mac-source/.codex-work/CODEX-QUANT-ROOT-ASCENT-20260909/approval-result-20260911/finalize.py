"""Persist distinct mirror/upload outcomes and update only their existing references."""
import datetime
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

B=Path(__file__).resolve().parent
mission='CODEX-QUANT-ROOT-ASCENT-20260909'
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
sha=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
mirror=json.loads((B.parent/'knowledge/runtime/last-run.json').read_text())
cloud={
 'mission':mission,'at':now,'status':'UPLOAD_FAILED_CONNECTOR_CONCURRENCY_LIMIT',
 'target_file_id':'1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg',
 'source_path':'knowledge/latest_handoff.md','attempted_revision':195,
 'attempted_sha256':sha(B/'latest_handoff.md'),'session_upload_attempts':2,
 'errors':['HTTP 503 Too many concurrent requests; uploaded finalization failed',
           'HTTP 503 reached concurrency limit; file creation failed'],
 'target_content_readback_verified':False,
 'last_successful_modified_at_before_attempts':'2026-09-11T04:47:08.142Z',
 'unattended_hub_to_google':'DEFAULT_GOOGLE_TOKEN_PATH_ABSENT in current observer projection; session upload does not supply durable authorization',
 'retry_policy':'Stop this bounded attempt after two failures; next existing authorized session can reconcile target identity before retry. No new scheduler.',
 'owner_action':'NONE_FOR_SERVICE_LIMIT; no consent or account change requested',
 'canonical':False}
mac={
 'mission':mission,'at':now,'status':'EXISTING_MIRROR_UPDATED_AND_READ_BACK',
 'receipt':mirror,'entry':'/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/'+mission+'.md',
 'launchagent':'com.dengmingshan.quant-root-ascent-20260909.knowledge-pull',
 'registered_interval_seconds':900,'registered_runs_observed':17,'last_scheduled_exit_code_observed':0,
 'current_pull_scope':'One controlled sync using existing consumer; not a multi-day offline proof',
 'mac_offline_mirror_claim':False,'canonical':False}
for name,value in [('cloud-reference.json',cloud),('mac-reference.json',mac)]:
    with (B/name).open('x') as f: json.dump(value,f,ensure_ascii=False,indent=2)
SSH=['ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
remote='''
import datetime,fcntl,hashlib,importlib.util,json,pathlib,socket,sys
assert socket.gethostname()=='cloud-hub-01'
B=pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');D=B/'approval-result-20260911'
payload=json.load(sys.stdin)
for name,content in payload.items():
    assert name in ('cloud-reference.json','mac-reference.json','finalize.py')
    with (D/name).open('x') as f:f.write(content)
spec=importlib.util.spec_from_file_location('w',B/'offline-collaboration-20260911/existing_index_writer.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
with w.LOCK.open('a+') as lock:
    fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
    before=w.INDEX.read_bytes()
    previous=json.loads((D/'index-update-receipt.json').read_text())
    assert hashlib.sha256(before).hexdigest()==previous['after_sha256'],'CAS_CHANGED'
    with (D/'sync-index.preimage.json').open('xb') as f:f.write(before)
    current=json.loads(before);now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    replacements={'google_upload':'cloud-reference.json','mac_mirror':'mac-reference.json'}
    for entry in current['entries']:
        if entry['role'] in replacements:
            rel='approval-result-20260911/'+replacements[entry['role']]
            entry.update(path=rel,sha256=w.digest(B/rel),recorded_at=now)
        w.validate_entry(entry)
    w.atomic_json(w.INDEX,current)
    assert json.loads(w.INDEX.read_text())==current
    receipt={'status':'SYNC_REFERENCES_UPDATED_READBACK_MATCH','at':now,
             'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':w.digest(w.INDEX),
             'preimage':str(D/'sync-index.preimage.json'),'canonical_write':False,
             'scope':'Truthful knowledge references only. Google upload failed, Mac readback succeeded. Neither is acceptance.'}
    with (D/'sync-index-receipt.json').open('x') as f:json.dump(receipt,f,indent=2)
print(json.dumps(receipt))
'''
r=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -c '+shlex.quote(remote)],
 input=json.dumps({n:(B/n).read_text() for n in ('cloud-reference.json','mac-reference.json','finalize.py')}),text=True,capture_output=True,timeout=60)
if r.returncode:raise SystemExit(r.stderr)
with (B/'sync-index-receipt.json').open('x') as f:f.write(r.stdout)
print(r.stdout)
