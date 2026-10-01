"""Explicit correction of a never-activated wrapper; keep the initial freeze intact."""
import datetime,hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
old=json.loads((B/'supporting_manifest.json').read_text())
new={**old,'revision':'approval-interaction-20260911-R1',
 'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'supersedes_manifest_sha256':sha(B/'supporting_manifest.json'),
 'correction':'Never-activated desktop draft used reserved zsh status variable. R1 uses review_exit; isolated PTY verifies exit codes 65/73/77/124, preparation stdin separation, EOF and no-TTY. Historical artifacts remain unchanged.',
 'active_launcher':'launch_review_r1.py','active_desktop_wrapper':'Open_Hub_Hermes_R1.command'}
names=['launch_review_r1.py','Open_Hub_Hermes_R1.command','REVIEW_REQUEST_R1.md',
       'test_desktop.py','desktop-test-results.json','freeze_r1.py']
new['files']=old['files']+[{'path':p,'sha256':sha(B/p),'bytes':(B/p).stat().st_size,
 'role':'BUILDER_CORRECTION_OR_PROOF'} for p in names]
with (B/'supporting_manifest_r1.json').open('x') as f:json.dump(new,f,indent=2)
print(json.dumps({'path':str(B/'supporting_manifest_r1.json'),'sha256':sha(B/'supporting_manifest_r1.json')}))
