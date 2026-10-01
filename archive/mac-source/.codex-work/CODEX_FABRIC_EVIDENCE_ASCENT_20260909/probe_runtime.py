"""Read-only, bounded public-control facts; never print protected outcomes/secrets."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
def read(rel):
    return json.loads((ROOT / rel).read_text())
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

state = read('14_ledgers/v81_information_gain_state.json')
root = read('00_root_seed/current_root_package.json')
gate = read('14_ledgers/level_gate_v2.json')
out = {'cutoff': datetime.now(timezone.utc).isoformat(),
       'root': {k: root.get(k) for k in ('version', 'revision', 'sha256', 'canonical_owner', 'active_topology')},
       'gate': {k: gate.get(k) for k in ('current_level', 'verified_positive', 'forward_candidate', 'live_small')},
       'controller': {k: state.get(k) for k in ('phase', 'updated_at', 'task_id', 'family_id', 'family_trial_index', 'active_operator_ids')},
       'trials': [{k: r.get(k) for k in ('task_id', 'operator_id', 'hypothesis_contract_sha256', 'recorded_at')} for r in state.get('family_trials', [])],
       'frontier': state.get('orthogonal_frontier'), 'source_hashes': {}}
for name in ('v81_information_gain_controller.py', 'research_supply_starvation_detector.py', 'research_opportunity_compiler.py', 'autonomy_sleep_wake.py', 'observer_candidate_bridge.py', 'worker_dispatch_gate.py'):
    out['source_hashes'][name] = digest(ROOT / '10_scripts' / name)
relevant = {}
for line in (ROOT / '14_ledgers/tasks.jsonl').open():
    try:
        row = json.loads(line)
    except ValueError:
        continue
    tid = str(row.get('task_id') or '')
    if 'v81-blind' not in tid and '20260907' not in tid:
        continue
    params = row.get('params') or row.get('task_params') or {}
    packet = params.get('input_artifact') or {}
    relevant[tid] = {**{k: row.get(k) for k in ('task_id', 'task_type', 'status', 'event', 'timestamp', 'target_node')},
                     'operators': params.get('allowed_operators'),
                     'family_id': params.get('family_id'),
                     'artifact_schema': packet.get('schema_version')}
out['related_task_metadata'] = list(relevant.values())
print(json.dumps(out, ensure_ascii=False, indent=2))
