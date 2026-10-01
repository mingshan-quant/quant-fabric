"""Observe existing formal consumers; no dispatch and no outcome classification."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path('/opt/quant-fabric')
def read(rel):
    path = ROOT / rel
    return json.loads(path.read_text()) if path.exists() else {}
def rows(rel):
    for line in (ROOT / rel).open():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value
state = read('14_ledgers/v81_information_gain_state.json')
tid = state.get('task_id')
task_events = [{k: r.get(k) for k in ('event', 'timestamp', 'task_id', 'status', 'claim_id', 'worker_generation', 'attempt', 'target_node')}
               for r in rows('14_ledgers/tasks.jsonl') if r.get('task_id') == tid]
results = [{k: r.get(k) for k in ('task_id', 'timestamp', 'status', 'claim_id', 'details_hash')}
           for r in rows('14_ledgers/results.jsonl') if r.get('task_id') == tid]
index = [{k: r.get(k) for k in ('timestamp', 'task_id', 'evidence_type', 'filename', 'stored_as', 'content_sha256')}
         for r in rows('14_ledgers/evidence_index.jsonl') if r.get('task_id') == tid]
autonomy = read('14_ledgers/autonomy_sleep_wake_state.json')
latest = read('14_ledgers/latest_node_state.json')
worker = (latest.get('workers', latest) or {}).get('local-01') or {}
report = read('04_reports/v81_information_gain_latest.json')
registry = [r for r in rows('14_ledgers/canonical_delivery_registry.jsonl')
            if r.get('delivery_id') == 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909']
print(json.dumps({'observed_at': datetime.now(timezone.utc).isoformat(),
    'state': {k: state.get(k) for k in ('phase', 'task_id', 'candidate_id', 'family_trial_index', 'active_operator_ids', 'created_at', 'updated_at', 'worker_evidence_path', 'fast_screen_evidence_path', 'fast_screen_canonical_receipt')},
    'state_pending_hash_valid': hashlib.sha256(json.dumps(state.get('pending_candidate'), sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest() == state.get('pending_candidate_sha256'),
    'controller_report': {k: report.get(k) for k in ('controller', 'status', 'updated_at')},
    'task_events': task_events, 'results': results, 'evidence_index': index,
    'worker': {k: worker.get(k) for k in ('worker_version', 'canonical_runtime_observed_at', 'current_task', 'current_claim_id', 'startup_owner', 'worker_instance_generation')},
    'autonomy': {'mode': autonomy.get('mode'), 'reason': autonomy.get('reason'), 'observed_at': autonomy.get('observed_at'),
                 'supply_state': (autonomy.get('research_supply') or {}).get('state')},
    'registry': [{k: r.get(k) for k in ('event_type', 'delivery_identity', 'manifest_sha256', 'status', 'acceptance_evidence_path', 'acceptance_evidence_sha256', 'recorded_at')}
                 for r in registry[-3:]]}, indent=2))
