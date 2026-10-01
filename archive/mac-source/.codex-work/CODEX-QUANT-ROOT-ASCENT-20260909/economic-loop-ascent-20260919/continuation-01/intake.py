"""Pin exact connected content and scoped runtime configuration."""
import datetime
import hashlib
import json
from context import B, save, stage_files

expected = '1d8aecde80761114211965c2b6c4a793e1efcbf12b106ebb452f06fe98c8478b'
raw = (B/'MISSION.received.md').read_bytes()
assert hashlib.sha256(raw).hexdigest() == expected
sop = hashlib.sha256((B/'SOP.received.md').read_bytes()).hexdigest()
assert sop == '067e966bf96025b2debe684da378d47ea2ce18e06181309c08869ddee6fa5456'
receipt = {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1',
 'continuation':'CONTINUATION-01','drive_id':'1fktXfRxeO85Ph1U_-FRQVOVaUGHbe853',
 'sha256':expected,'bytes':len(raw),'full_content_read':True,'sop':'SOP-2.14.6','sop_sha256':sop,
 'model':{'source':'local current turn_context 2026-09-19T19:40:20.464Z','model':'gpt-6-astra','effort':'ultra','observed_not_changed':True},
 'scope':'Bounded development research, sustained supply, owner-controlled execution readiness, relevant reporting and capacity; no agent real orders, position changes or transfer',
 'prior_accepted_target_preserved':'3e6bf592a6fa87aa31fcc1c897033f14c652397200c9813a99120c577587c091'}
p=save('intake-receipt.json',receipt)
save('intake-hub-receipt.json',stage_files([B/'MISSION.received.md',B/'SOP.received.md',p]))
print(json.dumps(receipt,ensure_ascii=False))
