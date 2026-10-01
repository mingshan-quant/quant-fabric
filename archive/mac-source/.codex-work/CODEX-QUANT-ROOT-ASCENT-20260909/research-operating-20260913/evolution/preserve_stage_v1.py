"""Copy verified frozen artifacts before same-branch successor edits."""
import hashlib
import json
from pathlib import Path
import shutil

B=Path(__file__).resolve().parent
manifest=B/'stage-manifest.json';raw=manifest.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='86790b4511fd015bf98919a0a9fc35a317704218d01bcc9d80d1bcb56ef5b1ee'
target=B/'superseded-stage-v1'
for row in json.loads(raw)['artifacts']:
    source=B/row['path'];dest=target/row['path']
    assert hashlib.sha256(source.read_bytes()).hexdigest()==row['sha256'],str(source)
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():shutil.copyfile(source,dest)
    assert hashlib.sha256(dest.read_bytes()).hexdigest()==row['sha256'],str(dest)
for name in ('stage-manifest.json','stage-manifest.sha256'):
    if not (target/name).exists():shutil.copyfile(B/name,target/name)
    assert (target/name).read_bytes()==(B/name).read_bytes()
print('VERIFIED_SUPERSEDED_STAGE_V1_PRESERVED',len(json.loads(raw)['artifacts']))
