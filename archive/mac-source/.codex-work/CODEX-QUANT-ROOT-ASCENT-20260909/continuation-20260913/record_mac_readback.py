"""Verify actual owned vault bytes and record this receiver, not Hub guesses."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
import sys

B=Path(__file__).resolve().parent
K=B.parent/'knowledge'
sys.path.insert(0,str(K))
import mac_handoff_pull as mirror
sha=lambda b:hashlib.sha256(b).hexdigest()
state=json.loads((K/'runtime/pull-state.json').read_bytes())
last=json.loads((K/'runtime/last-run.json').read_bytes())
raw=mirror.ENTRY.read_bytes();source=(B/'latest_handoff.md').read_bytes()
assert not mirror.ENTRY.is_symlink()
assert state['entry_sha256']==sha(raw)
assert state['remote_sha256']==sha(source) and last['remote_sha256']==sha(source)
from offline_reconcile import validate, render as render_reconciliation
reconciliation=json.loads((K/'runtime/return-summary.json').read_bytes())
validate(reconciliation)
parts=raw.split(b'\n## Offline Return Reconciliation')
assert len(parts)==2 and parts[0].endswith(source)
assert raw[len(parts[0]):]==render_reconciliation(reconciliation)
assert last['hub_sync_verified'] is True
result={'at':datetime.now(timezone.utc).isoformat(),'mission':B.parent.name,
 'entry':str(mirror.ENTRY),'entry_sha256':sha(raw),'entry_bytes':len(raw),
 'source_sha256':sha(source),'source_bytes':len(source),'revision':last['remote_revision'],
 'actual_vault_full_readback':True,'managed_entry_integrity':True,
 'last_run':last,'Mac_offline_no_sync_claim':True,'Hub_Google_unattended_proven':False,
 'reconciliation_footer_independently_reconstructed':True,
 'prior_readback_probe_failure':'Initial suffix-only assertion ignored the valid reconciliation footer; corrected the probe, not the existing mirror.'}
with (B/'mac-readback.json').open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps(result,ensure_ascii=False))
