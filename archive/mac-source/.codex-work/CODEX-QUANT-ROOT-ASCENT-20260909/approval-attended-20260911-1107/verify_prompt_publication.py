"""Verify the existing Hub projection and Mac mirror; no Google claim without readback."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
from verify_prompt import SSH

B=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
remote="""import json,hashlib
from pathlib import Path
p=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/latest_handoff.md')
b=p.read_bytes();print(json.dumps({'content':b.decode(),'sha256':hashlib.sha256(b).hexdigest()}))"""
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=30)
hub=json.loads(p.stdout)
state=json.loads((B.parent/'knowledge/runtime/pull-state.json').read_text())
run=json.loads((B.parent/'knowledge/runtime/last-run.json').read_text())
note=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
content=note.read_bytes()
assert sha(content)==state['entry_sha256']
assert hub['sha256']==state['remote_sha256']==run['remote_sha256']
assert content.count(hub['content'].encode())==1
assert 'prompt-check-receipt.json' in hub['content']
r={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
   'session_id':'20260911_190947_477fda','hub':{'sha256':hub['sha256'],'source_reference_verified':True},
   'mac':{'path':str(note),'sha256':sha(content),'complete_hub_content_match':True,'pull':run},
   'google':{'new_source_read':False,'new_upload':False,'target_readback':False,
             'reason':'Connector unavailable; browser fallback requires sign-in; no new authentication attempted',
             'previous_readback':'Historical only; approval-attended-20260911-1107/publication-receipt.json'},
   'native_sessions_started':0,'economic_attempts':0,'independent_acceptance':False}
with (B/'prompt-check-publication.json').open('x') as f:json.dump(r,f,ensure_ascii=False,indent=2)
payload=(B/'prompt-check-publication.json').read_text()
program="from pathlib import Path\np=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-attended-20260911-1107/prompt-check-publication.json')\nwith p.open('x') as f:f.write("+repr(payload)+")\nimport hashlib\nprint(hashlib.sha256(p.read_bytes()).hexdigest())"
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=program,text=True,capture_output=True,check=True,timeout=20)
assert p.stdout.strip()==sha(payload.encode())
print(json.dumps({'receipt_sha256':p.stdout.strip(),'mac_match':True,'revision':run['remote_revision'],'google_current_verified':False}))
