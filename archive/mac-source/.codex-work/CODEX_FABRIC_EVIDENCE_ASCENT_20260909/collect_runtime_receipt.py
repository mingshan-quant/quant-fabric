"""Read-only, hash-bound observation of the natural trial; never emits tasks."""
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
TASK = 'observer-v81-blind-69d-9074041e'
DELIVERY = ROOT / '04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909'
IDENTITY = 'eed2a7648242c52803a9a904a819403f1a86fc70f65d423f9fed2738ac5b8278'
sys.path.insert(0, str(ROOT / '10_scripts'))
from jsonl_safe_reader import iter_jsonl_stream

READ_DIAGNOSTICS = {}


def read(path):
    path = Path(path)
    raw = path.read_bytes()
    return json.loads(raw), {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest()}


def rows(path):
    diagnostics = {'errors': [], 'quarantined': [], 'structural_warnings': []}
    READ_DIAGNOSTICS[str(path)] = diagnostics
    yield from iter_jsonl_stream(path, **diagnostics)


def select(value, keys):
    return {key: value.get(key) for key in keys}


def duration(a, b):
    if not a or not b:
        return None
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


state, state_ref = read(ROOT / '14_ledgers/v81_information_gain_state.json')
if state.get('task_id') != TASK:
    raise RuntimeError('observed_task_identity_changed: do not reinterpret another trial')
task_events = [select(row, ('timestamp', 'status', 'claim_id', 'worker_generation'))
               for row in rows(ROOT / '14_ledgers/tasks.jsonl') if row.get('task_id') == TASK]
results = [select(row, ('timestamp', 'status', 'details_hash'))
           for row in rows(ROOT / '14_ledgers/results.jsonl') if row.get('task_id') == TASK]
index = [select(row, ('timestamp', 'evidence_type', 'stored_as', 'content_sha256'))
         for row in rows(ROOT / '14_ledgers/evidence_index.jsonl') if row.get('task_id') == TASK]
for record in index:
    raw = (ROOT / '03_evidence/inbox' / record['stored_as']).read_bytes()
    record['file_integrity_match'] = hashlib.sha256(raw).hexdigest() == record['content_sha256']
screen, screen_ref = read(state['fast_screen_evidence_path'])
worker, worker_ref = read(state['worker_evidence_path'])
autonomy, autonomy_ref = read(ROOT / '14_ledgers/autonomy_sleep_wake_state.json')
gates, gates_ref = read(ROOT / '14_ledgers/level_gate_v2.json')
root, root_ref = read(ROOT / '00_root_seed/current_root_package.json')
registry = [select(row, ('recorded_at', 'event_type', 'status', 'manifest_sha256',
                        'acceptance_evidence_path', 'acceptance_evidence_sha256',
                        'acceptance_contract_errors', 'supersedes_delivery_identity'))
            for row in rows(ROOT / '14_ledgers/canonical_delivery_registry.jsonl')
            if row.get('delivery_identity') == IDENTITY]
pending = next((r['timestamp'] for r in task_events if r['status'] == 'pending'), None)
claim = next((r['timestamp'] for r in task_events if r['status'] == 'claimed'), None)
result_time = results[0]['timestamp'] if results else None
receipt = state.get('fast_screen_canonical_receipt') or {}
benchmark, benchmark_ref = read(DELIVERY / 'compiler_benchmark.json')
proof = {
    'schema_version': 'codex_post_freeze_runtime_observation_v1',
    'observed_at': datetime.now(timezone.utc).isoformat(),
    'task_id': 'CODEX_FABRIC_EVIDENCE_ASCENT_20260909',
    'builder_observation_not_independent_acceptance': True,
    'no_tasks_or_canonical_records_written_by_probe': True,
    'reader': 'existing jsonl_safe_reader with immutable quarantine indexes',
    'reader_diagnostics': READ_DIAGNOSTICS,
    'references': [state_ref, screen_ref, worker_ref, autonomy_ref, gates_ref, root_ref, benchmark_ref],
    'active_root_sha256': root.get('sha256'),
    'natural_task_id': TASK,
    'task_events': task_events,
    'result_records': results,
    'evidence_index': index,
    'hypothesis': select(worker, ('response_schema_valid', 'hypothesis_contract_sha256')),
    'real_usage': select(worker.get('usage') or {}, ('total_tokens', 'prompt_tokens', 'completion_tokens',
                                                   'usage_observation_source', 'session_artifact_sha256')),
    'research_screen': screen['fast_screen'],
    'classification': {
        'new_research_fast_falsification_negative': 1,
        'new_freqtrade_deterministic_trade_evidence': 0,
        'new_positive_economic_evidence': 0,
        'sustained_high_value_economic_production': 'NOT_PROVEN',
        'screen_cost_model': 'pre-existing discovery proxy, not realized fills',
        'no_hypothesis_reformulation_after_outcome': True,
    },
    'canonical_research_receipt': receipt,
    'latency_seconds': {
        'candidate_to_admission': duration(state.get('created_at'), pending),
        'admission_to_claim': duration(pending, claim),
        'claim_to_result': duration(claim, result_time),
        'admission_to_fast_screen': duration(pending, screen.get('created_at')),
    },
    'dedup_observation': {
        'pending_events': sum(r['status'] == 'pending' for r in task_events),
        'unique_claim_ids': sorted({r['claim_id'] for r in task_events if r['claim_id']}),
        'results': len(results),
        'fast_screen_evidence': sum(r['evidence_type'] == 'v81_blind_hypothesis_fast_screen' for r in index),
        'current_phase': state.get('phase'),
        'family_trial_count': len(state.get('family_trials') or []),
    },
    'continuation': select(autonomy, ('generated_at', 'mode', 'reason', 'wake_contract',
                                    'active_control_plane_owner', 'task_generation_owner')),
    'supply_scope': select(autonomy.get('research_supply') or {},
                           ('state', 'reason', 'next_action_kind', 'owner_attention_required')),
    'gates': select(gates, ('timestamp', 'current_level', 'verified_positive',
                           'forward_candidate', 'live_small_readiness')),
    'services': {name: subprocess.run(['systemctl', 'is-active', name], capture_output=True,
                                      text=True, check=False).stdout.strip()
                 for name in ('cloud-hub-api.service', 'cloud-hub-api-tls.service',
                              'cloud-hub-worker-transport-mux.service', 'hermes-gateway-cloud-hub.service',
                              'quant-fabric-self-operating-daemon.service')},
    'engineering_registry_events': registry,
    'compiler_benchmark': benchmark,
    'cleanup_bytes_reclaimed': 0,
    'production_restarts_by_builder': 0,
}
print(json.dumps(proof, ensure_ascii=False, indent=2))
