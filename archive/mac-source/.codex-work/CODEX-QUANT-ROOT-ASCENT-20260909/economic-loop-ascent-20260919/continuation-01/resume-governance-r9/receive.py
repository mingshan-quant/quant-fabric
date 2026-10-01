"""Receive the exact new Owner message, not an inferred replacement Mission."""
import datetime
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import B, save, stage_files

session=Path('/Users/dengmingshan/.codex/sessions/2026/05/20/rollout-2026-05-20T00-09-26-019e40ff-ce83-7791-9a83-5768cfa08586.jsonl')
owner=None;model=None
with session.open() as stream:
 for line in stream:
  item=json.loads(line);p=item.get('payload',{})
  if item.get('type')=='turn_context':
   model={'at':item.get('timestamp'),'model':p.get('model'),'effort':p.get('effort',p.get('reasoning_effort'))}
  if item.get('type')=='response_item' and p.get('role')=='user':
   text='\n'.join(x.get('text','') for x in p.get('content',[]) if isinstance(x,dict))
   if text.startswith('按SOP接续原批次QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1／CONTINUATION-01未完范围。'):
    owner={'at':item.get('timestamp'),'text':text}
if not owner:raise ValueError('exact_current_owner_message_not_found')
raw=owner['text'].encode()
target=B/'resume-governance-r9/OWNER.received.txt'
if target.exists():assert target.read_bytes()==raw
else:
 with target.open('xb') as stream:stream.write(raw)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'batch':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1','continuation':'CONTINUATION-01',
 'source':'current Owner user message in same Codex thread','source_at':owner['at'],
 'source_sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'observed_runtime':model,
 'previous_frozen_targets_modified':False,'no_real_orders':True,'new_root':False}
save('resume-governance-r9/intake-receipt.json',receipt)
save('resume-governance-r9/intake-hub-receipt.json',stage_files([target,B/'resume-governance-r9/intake-receipt.json']))
print(json.dumps(receipt,ensure_ascii=False))
