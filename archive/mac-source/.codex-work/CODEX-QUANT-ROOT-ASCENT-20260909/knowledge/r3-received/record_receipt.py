"""Record exact authorized Drive bytes without credentials or self-acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

D=Path(__file__).resolve().parent
sources=[('OWNER_CONTINUATION_R3.txt','1znaBodrf3t3f5Ac7u5Mvbg4wWcKXhDMG','2026-09-10T02:28:40.867Z',13704),('OPERATING_PROFILE.md','1M0DlbcHCzPUqLUW5GRgf5lvmkxH8dEID','2026-09-10T02:30:30.246Z',7510),('00_START_HERE.md','1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB','2026-09-10T02:31:31.678Z',4327)]
entries=[]
for name,file_id,modified,size in sources:
    raw=(D/name).read_bytes()
    assert len(raw)==size
    entries.append(dict(path=name,file_id=file_id,modified_at=modified,bytes=size,sha256=hashlib.sha256(raw).hexdigest(),hash_scope='Exact downloaded bytes from authorized Drive connector file_uri'))
assert entries[0]['sha256']=='04b04bdfca5de94bb5698f56fe548dacef06e9eff1f8aed3aafc89bcc8811243'
receipt=dict(schema='task_continuation_receipt.v1',task_id='CODEX-QUANT-ROOT-ASCENT-20260909',continuation='R3',received_at=datetime.now(timezone.utc).isoformat(),receiver='OpenAI Codex / current MacBook project task',authorization='Owner message in current conversation authorizes the referenced R3 continuation',status='RECEIVED_AND_READ',sources=entries,source_permissions='private owner-only metadata observed; unchanged',new_mission=False,new_root=False,frozen_R2_modified=False,mac_r2_automation_recreated=False,independent_acceptance=False,mission_complete=False,verified_host={'instance_id':'i-j6c5p1lit9c8w4oq4wlr','region':'cn-hongkong','public_ip':'47.239.19.85'},frozen_R2_sha256='96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469',supersede_scope='R3 changes runtime reporting/notification/continuation instructions; preserve prior history and existing budget counts')
raw=(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n').encode()
with (D/'receipt.json').open('xb') as f:f.write(raw)
print(json.dumps({'receipt_path':str(D/'receipt.json'),'sha256':hashlib.sha256(raw).hexdigest(),'sources':entries}))
