"""Publish custody only and CAS the existing knowledge index; never canonical."""
import json
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
SSH = ['ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
       '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
       '-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
REMOTE = '''
import datetime, fcntl, hashlib, importlib.util, json, os, pathlib, socket, sys, urllib.request
assert socket.gethostname() == 'cloud-hub-01'
for key, expected in [('instance-id','i-j6c5p1lit9c8w4oq4wlr'),('region-id','cn-hongkong'),('eipv4','47.239.19.85')]:
    actual=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key, timeout=3).read().decode().strip()
    assert actual == expected, (key,'TARGET_MISMATCH')
B=pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
D=B/'approval-result-20260911'
payload=json.load(sys.stdin)
D.mkdir(mode=0o700,exist_ok=False)
for name,content in payload.items():
    assert pathlib.Path(name).name==name
    with (D/name).open('x') as f: f.write(content)
spec=importlib.util.spec_from_file_location('existing_writer',B/'offline-collaboration-20260911/existing_index_writer.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
expected=json.loads((D/'runtime-capture.json').read_text())['knowledge_index']
with w.LOCK.open('a+') as lock:
    fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
    before=w.INDEX.read_bytes()
    current=json.loads(before)
    assert current==expected,'KNOWLEDGE_INDEX_CHANGED_STOP'
    with (D/'delivery-checkpoint.preimage.json').open('xb') as f: f.write(before)
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    replacements={'source_record':'approval-result-20260911/receipt.json',
        'coordination':'approval-result-20260911/coordination.json',
        'native_approval':'approval-visible-20260911-061405/launch_end.json'}
    for entry in current['entries']:
        if entry['role'] in replacements:
            rel=replacements[entry['role']]
            entry.update(path=rel,sha256=w.digest(B/rel),recorded_at=now)
        w.validate_entry(entry)
    w.atomic_json(w.INDEX,current)
    assert json.loads(w.INDEX.read_text())==current
    receipt={'status':'UPDATED_READBACK_MATCH','at':now,'index_path':str(w.INDEX),
        'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':w.digest(w.INDEX),
        'preimage':str(D/'delivery-checkpoint.preimage.json'),
        'changed_roles':list(replacements),'canonical_write':False,'session_start':False,
        'rollback':'Restore preimage under same index lock ONLY if current index SHA equals this after_sha256; preserve successor receipt and later role updates.',
        'scope':'Knowledge references only; no frozen code, native settings, task, registry acceptance or economic data changed'}
    with (D/'index-update-receipt.json').open('x') as f: json.dump(receipt,f,indent=2)
print(json.dumps(receipt))
'''
names = ('received-continuation.md','runtime-capture.json','receipt.json','coordination.json',
         'capture.py','assemble.py','content-index.json','publish_hub.py')
payload={name:(HERE/name).read_text() for name in names}
r=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -c '+shlex.quote(REMOTE)],
    input=json.dumps(payload),text=True,capture_output=True,timeout=60)
if r.returncode:
    raise SystemExit(r.stderr)
receipt=json.loads(r.stdout)
with (HERE/'index-update-receipt.json').open('x') as f:
    json.dump(receipt,f,indent=2)
print(json.dumps(receipt))
