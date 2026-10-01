#!/usr/bin/env python3
"""Read back exact S1 ACK metadata, never invoke any registry or notification code."""
import json
import subprocess
from capture import HERE, REMOTE as FULL, SSH

REMOTE = FULL.split("stage='source_capture'")[0] + r'''
stage='exact_ack_readback'
p=ROOT/'14_ledgers/canonical_delivery_registry.jsonl';b=raw(p,16777216)
rows=[json.loads(line) for line in b.splitlines() if line.strip()]
events=[select(row) for row in rows if row.get('delivery_identity')==S1]
state=doc(ROOT/'14_ledgers/canonical_delivery_registry_state.json')
p=ROOT/'14_ledgers/canonical_delivery_notification_receipts.jsonl';b=raw(p,16777216)
receipts=[json.loads(line) for line in b.splitlines() if line.strip()]
receipts=[select(row) for row in receipts if S1 in (row.get('delivery_identities') or [])]
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':identity,'hub_writes':0,'state_generated_at':state.get('generated_at'),
 's1_notified_in_projection':S1 in (state.get('notified_delivery_identities') or []),
 's1_pending':[select(row) for row in state.get('pending_notifications',[]) if row.get('delivery_identity')==S1],
 's1_deliveries':[select(row) for row in state.get('deliveries',[]) if row.get('delivery_identity')==S1],
 's1_events':events,'s1_notification_receipts':receipts}))
'''


if __name__ == '__main__':
    compile(REMOTE, '<read-only-ack>', 'exec')
    result = subprocess.run(SSH, input=REMOTE, text=True, capture_output=True, timeout=30)
    if result.returncode or len(result.stdout) > 65536:
        raise RuntimeError('ACK_READBACK_FAILED; stderr withheld')
    data = json.loads(result.stdout)
    if 'error_type' in data:
        raise RuntimeError(str(data))
    (HERE / 'ack_readback.json').write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps(data, indent=2))
