"""Observe the existing producer after natural refresh; read-only, no request."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909'


def read(path):
    raw = path.read_bytes()
    return json.loads(raw), {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest()}


state, state_ref = read(ROOT / '14_ledgers/usdm_microstructure_1h_state.json')
guard, guard_ref = read(ROOT / '14_ledgers/binance_futures_rate_limit_state.json')
prior, prior_ref = read(BASE / 'revision-3/preflight_fresh.json')
autonomy, autonomy_ref = read(ROOT / '14_ledgers/autonomy_sleep_wake_state.json')
trial, trial_ref = read(ROOT / '14_ledgers/v81_information_gain_state.json')
gates, gates_ref = read(ROOT / '14_ledgers/level_gate_v2.json')
raw = (ROOT / '14_ledgers/usdm_microstructure_1h.jsonl').read_bytes()
host = guard['hosts']['fapi.binance.com']
quota = host['quota_buckets']['futures_data_basis']
print(json.dumps({
    'schema_version': 'codex_source_recovery_runtime_observation_v1',
    'observed_at': datetime.now(timezone.utc).isoformat(),
    'builder_observation_not_independent_acceptance': True,
    'no_external_requests_or_production_writes_by_probe': True,
    'references': [state_ref, guard_ref, prior_ref, autonomy_ref, trial_ref, gates_ref],
    'source': {k: state.get(k) for k in ('fetched_at', 'cursor_policy', 'gap_policy', 'append_count',
              'fetch_errors', 'archive_errors', 'network_deferred', 'asset_state', 'all_assets_historical_input_ready')},
    'append_only_preservation': {
        'pre_refresh_bytes': 18061544,
        'pre_refresh_hash': prior['source_sha256'],
        'prefix_hash': hashlib.sha256(raw[:18061544]).hexdigest(),
        'prefix_preserved': hashlib.sha256(raw[:18061544]).hexdigest() == prior['source_sha256'],
        'current_bytes': len(raw), 'current_sha256': hashlib.sha256(raw).hexdigest(),
    },
    'basis_route': host['routes']['/futures/data/basis'],
    'host_circuit': host['circuit'],
    'quota': {k: quota.get(k) for k in ('limit', 'external_limit', 'limit_basis', 'limit_kind',
                                      'window_ms', 'headroom_ratio')},
    'guard_code_sha256': hashlib.sha256((ROOT / '10_scripts/binance_rate_limit_guard.py').read_bytes()).hexdigest(),
    'recent_basis_responses': [r for r in guard.get('events', [])
                               if r.get('route') == '/futures/data/basis'][-6:],
    'continuation': {k: autonomy.get(k) for k in ('generated_at', 'mode', 'reason', 'wake_contract')},
    'supply': {k: (autonomy.get('research_supply') or {}).get(k)
               for k in ('state', 'reason', 'next_action_kind')},
    'terminal_trial_preservation': {k: trial.get(k) for k in ('phase', 'task_id', 'updated_at', 'family_trial_index')},
    'trial_count': len(trial.get('family_trials') or []),
    'gates': {k: gates.get(k) for k in ('current_level', 'verified_positive', 'forward_candidate', 'live_small_readiness')},
}, indent=2))
