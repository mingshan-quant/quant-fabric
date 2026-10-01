"""Read-only Hub snapshot and local receipts; does not run the Mac consumer."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime,timezone

A=Path(__file__).resolve().parent
sys.path.insert(0,str(A.parent/'knowledge'))
import mac_handoff_pull as pull
raw=pull.ssh_read(None)
assert raw['status']=='CONTENT' and raw['host_identity_verified'] is True
content=raw['content'].encode()
assert hashlib.sha256(content).hexdigest()==raw['sha256']
state=json.loads((pull.STATE_DIR/'pull-state.json').read_bytes())
last=json.loads((pull.STATE_DIR/'last-run.json').read_bytes())
note=pull.ENTRY.read_bytes();body=note.split(b'\n\n',1)[1]
label=subprocess.run(['launchctl','print','gui/501/'+pull.LABEL],capture_output=True,text=True,check=True).stdout
runtime={}
for line in label.splitlines():
    stripped=line.strip()
    if any(stripped.startswith(k+' =') for k in ['state','runs','last exit code','run interval','program']):
        k,v=stripped.split(' = ',1);runtime[k]=v
out={'observed_at':datetime.now(timezone.utc).isoformat(),'observer':'BUILDER_READ_ONLY_NOT_CONSUMER_LAUNCH',
     'hub':{k:v for k,v in raw.items() if k!='content'},'mac_launchctl':runtime,'mac_checkpoint':state,'mac_last_run':last,
     'mac_note_sha256':hashlib.sha256(note).hexdigest(),'mac_body_sha256':hashlib.sha256(body).hexdigest(),
     'mac_note_matches_checkpoint':hashlib.sha256(note).hexdigest()==state['entry_sha256'],
     'mac_body_matches_checkpoint':hashlib.sha256(body).hexdigest()==state['remote_sha256'],
     'mac_equals_hub_snapshot':body==content,
     'mac_contains_new_record_sha256':b'b00b6ce9d432336d12e404bdc31094faa40815dd166e720f901c70929f351569' in body,
     'hub_contains_new_record_sha256':b'b00b6ce9d432336d12e404bdc31094faa40815dd166e720f901c70929f351569' in content}
name=sys.argv[1]
assert name in {'before','after','final'}
for p,b in [(A/('chain-'+name+'.json'),(json.dumps(out,indent=2)+'\n').encode()),(A/('hub-'+name+'.md'),content)]:
    with p.open('xb') as f:f.write(b)
print(json.dumps(out,indent=2))
