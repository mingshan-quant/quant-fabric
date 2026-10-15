#!/usr/bin/env python3
"""Pure, fail-closed worker dispatch admission for Quant Fabric V7."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_ROOT = Path('/opt/quant-fabric')
V9_R2_COMPATIBILITY_CONTRACT = '09_configs/v9_r2_compatibility_contract.json'
ACTIVE_INTERVENTION_STATES = {
    'ADMIN_RECOVERY_REQUIRED',
    'BLOCKED',
    'PENDING_ADMIN_RECOVERY',
}

SAFE_DURING_ADMIN_INTERVENTION = {
    'OBSERVABILITY_READ_ONLY',
    'RECOVERY_SAFE',
    'PACKAGE_ATTESTATION',
}

TASK_RISK_CLASSES = {
    'OBSERVABILITY_READ_ONLY',
    'DATA_BACKFILL',
    'RECOVERY_SAFE',
    'PACKAGE_ATTESTATION',
    'RESEARCH_EXECUTION',
    'TRADING_PREFLIGHT',
    'LIVE_TRADING',
}

SAFE_WITHOUT_DURABLE_AUTONOMY = {
    'OBSERVABILITY_READ_ONLY',
    'DATA_BACKFILL',
    'RECOVERY_SAFE',
    'PACKAGE_ATTESTATION',
    'RESEARCH_EXECUTION',
    'TRADING_PREFLIGHT',
}

TASK_TYPES_BY_RISK_CLASS = {
    'OBSERVABILITY_READ_ONLY': {
        'smoke_test',
        'capability_report',
        'evidence_freshness_probe',
        'freqtrade_basic_doctor',
        'freqtrade_list_strategies',
        'freqtrade_show_config',
        'gateway_persistence_observability',
        'gateway_system_persistence_proof',
        'heartbeat_version_report',
        'network_endpoint_p0_probe',
        'system_observability',
        'time_sync_diagnostic',
        'worker_gateway_persistence_observability',
        'worker_evidence_freshness_probe',
        'worker_internal_log_rotation_state',
        'worker_runtime_attestation',
        'worker_system_observability',
        'worker_startup_governance_check',
        'worker_time_offset_probe',
        'worker_time_sync_diagnostic',
        'deepseek_harness_attestation',
        'deepseek_harness_research_canary',
        'deepseek_harness_real_research',
    },
    'DATA_BACKFILL': {
        'binance_public_data_backfill',
        'data_coverage_precheck',
        'freqtrade_download_sample_data',
        'freqtrade_futures_data_continuity',
        'futures_data_backfill',
        'hub_frozen_oos_data_continuity',
        'market_data_backfill',
    },
    'RECOVERY_SAFE': {
        'research_paired_result_recovery',
        'freqtrade_original_export_recovery',
        'gateway_recovery_canary',
        'self_update',
        'stale_current_task_self_clear',
        'supervisor_health_canary',
        'upgrade_worker',
        'worker_compressed_log_rotation',
        'worker_lease_continuity_canary',
        'worker_log_rotation',
        'worker_self_update',
        'worker_state_reset',
        'worker_supervisor_canary',
        'worker_supervisor_recovery_canary',
        'worker_update',
    },
    'PACKAGE_ATTESTATION': {
        'worker_paired_readiness',
        'manifest_hash_attestation',
        'package_attestation',
        'worker_package_attestation',
    },
    'RESEARCH_EXECUTION': {
        'research_paired_calibration',
        'freqai_capability_check',
        'freqtrade_bias_analysis',
        'freqtrade_fee_sensitivity',
        'freqtrade_lookahead_analysis',
        'freqtrade_min_backtest',
        'freqtrade_parameter_matrix',
        'freqtrade_recursive_analysis',
        'freqtrade_walk_forward_validation',
        'strategy_family_validation',
        'deepseek_harness_blind_hypothesis',
    },
    'TRADING_PREFLIGHT': {
        'account_preflight',
        'binance_signed_read_only_preflight',
        'binance_signed_readonly_preflight',
        'trading_preflight',
    },
    'LIVE_TRADING': {
        'forward_dry_run',
        'live_small',
        'live_trading',
    },
}

HUMAN_RESERVED_TASK_TYPES = {
    'forward_dry_run',
    'live_small',
    'live_trading',
}


def normalize_task_type(value):
    return str(value or '').strip().lower().replace('-', '_')


def classify_task_risk(task_type, params=None):
    """Derive a fail-closed risk class from the immutable task type."""
    normalized = normalize_task_type(task_type)
    for risk_class, task_types in TASK_TYPES_BY_RISK_CLASS.items():
        if normalized in task_types:
            return risk_class
    return 'UNKNOWN'


def human_reserved_task_blocker(task_type, root):
    """Keep trading-adjacent tasks outside the engineering task chain.

    V9-R2 deliberately has no local substitute for a separately governed
    human authorization.  A task cannot manufacture that authorization by
    adding fields to its own payload.
    """
    normalized = normalize_task_type(task_type)
    if normalized not in HUMAN_RESERVED_TASK_TYPES:
        return ''
    policy, _ = _read_json(Path(root) / V9_R2_COMPATIBILITY_CONTRACT)
    authority = policy.get('human_reserved_authority') or {}
    configured = authority.get(normalized)
    if normalized == 'forward_dry_run' and isinstance(configured, dict):
        if configured.get('status') == 'HUMAN_RESERVED':
            return 'human_reserved_forward_dry_run'
    return 'human_reserved_' + normalized


def _read_json(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}, 'missing:' + str(path)
    except (OSError, ValueError, TypeError) as exc:
        return {}, 'unreadable:' + str(path) + ':' + str(exc)[:160]
    return (value if isinstance(value, dict) else {}), None


def _sha256(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ''


def _parse_time(value):
    text = str(value or '').replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(text)
    except (AttributeError, TypeError, ValueError):
        try:
            parsed = datetime.strptime(text[:19], '%Y-%m-%dT%H:%M:%S')
            return parsed.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return None


def _normalize_version(value):
    return str(value or '').strip().lower().lstrip('v')


def _version_tuple(value):
    parts = []
    for item in _normalize_version(value).split('.'):
        try:
            parts.append(int(item))
        except ValueError:
            parts.append(0)
    return tuple((parts + [0, 0, 0, 0])[:4])


def _transport_conflicts(worker):
    if worker.get('identity_conflict') is True:
        return True
    observed = worker.get('latest_transport_observation') or {}
    if not isinstance(observed, dict) or not observed:
        return False
    comparisons = (
        ('worker_version', False),
        ('runtime_source_hash', False),
        ('runtime_instance_id', False),
        ('startup_owner', False),
        ('package_hash', True),
        ('manifest_identity_hash', True),
    )
    for key, allow_observed_empty in comparisons:
        current = str(worker.get(key) or '').strip()
        latest = str(observed.get(key) or '').strip()
        if allow_observed_empty and not latest:
            continue
        if current and latest and current != latest:
            return True
    return False


def _load_snapshots(root):
    ledgers = root / '14_ledgers'
    package = root / '11_packages' / 'local-worker-client_windows_v1_manifest.json'
    paths = {
        'latest_node_state': ledgers / 'latest_node_state.json',
        'intervention': ledgers / 'worker_upgrade_intervention_state.json',
        'durable': ledgers / 'durable_worker_autonomy_state.json',
        'manifest': package,
        'topology': root / '09_configs' / 'quant_fabric_topology_v1.json',
    }
    snapshots = {}
    errors = []
    hashes = {}
    for key, path in paths.items():
        snapshots[key], error = _read_json(path)
        hashes[key] = _sha256(path)
        if error:
            errors.append(error)
    return snapshots, paths, hashes, errors


def evaluate_worker_dispatch(
    node_id,
    required_capabilities=None,
    required_version=None,
    require_idle=False,
    heartbeat_fresh_seconds=180,
    root=DEFAULT_ROOT,
    snapshots=None,
    observed_at=None,
    task_risk_class=None,
    task_type=None,
):
    """Evaluate one worker without writing state or task ledgers."""
    root = Path(root)
    if snapshots is None:
        snapshots, paths, source_hashes, source_errors = _load_snapshots(root)
    else:
        paths = {}
        source_hashes = {}
        source_errors = []
    latest = snapshots.get('latest_node_state') or {}
    workers = latest.get('workers', latest)
    worker = (workers or {}).get(node_id) or {}
    intervention = (((snapshots.get('intervention') or {}).get('nodes') or {}).get(node_id) or {})
    durable_worker = (((snapshots.get('durable') or {}).get('workers') or {}).get(node_id) or {})
    durable_status = str((snapshots.get('durable') or {}).get('status') or '').strip().upper()
    risk_class = str(task_risk_class or 'UNKNOWN').strip().upper()
    if risk_class not in TASK_RISK_CLASSES:
        risk_class = 'UNKNOWN'
    reserved_blocker = human_reserved_task_blocker(task_type, root)
    durable_advisories = []
    manifest = snapshots.get('manifest') or {}
    topology = snapshots.get('topology') or _read_json(root / '09_configs' / 'quant_fabric_topology_v1.json')[0]
    retired_nodes = set(topology.get('retired_worker_nodes') or [])
    retired_node = node_id in retired_nodes
    desired_version = _normalize_version(
        manifest.get('worker_version') or manifest.get('current_worker_version')
    )
    desired_package = str(manifest.get('package_hash') or '').strip()
    desired_source = str(manifest.get('source_hash') or '').strip()
    desired_capabilities = set(manifest.get('capabilities') or [])
    blockers = []
    blocker_class = 'DENY'
    if source_errors:
        blockers.extend('governance_source_' + item for item in source_errors)
    if not worker:
        blockers.append('canonical_worker_missing')
    if worker and worker.get('canonical_authoritative') is not True:
        blockers.append('canonical_runtime_not_authoritative')
    intervention_active = str(intervention.get('status') or '').upper() in ACTIVE_INTERVENTION_STATES
    if intervention_active:
        marker = 'administrator_recovery_required'
        if risk_class in SAFE_DURING_ADMIN_INTERVENTION:
            durable_advisories.append(marker)
        else:
            blockers.append(marker)
            blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if reserved_blocker:
        blockers.append(reserved_blocker)
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    # The durable supervisor proof remains a hard gate for trading and unknown
    # work. Read-only, recovery-safe, data, attestation, and research tasks do
    # not mutate trading state and may proceed when the worker identity,
    # heartbeat, lease, and capability checks below are otherwise healthy.
    if durable_status and durable_status != 'DURABLE_AUTONOMY_PROVEN':
        marker = 'durable_autonomy_not_proven:' + durable_status
        if risk_class in SAFE_WITHOUT_DURABLE_AUTONOMY:
            durable_advisories.append(marker)
        else:
            blockers.append(marker)
            blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    for item in durable_worker.get('blockers') or []:
        marker = str(item)
        if marker and marker not in blockers:
            blockers.append(marker)
            blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if worker and _transport_conflicts(worker):
        blockers.append('untrusted_runtime_identity_conflict')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    actual_version = _normalize_version(worker.get('worker_version'))
    actual_package = str(worker.get('package_hash') or '').strip()
    actual_source = str(worker.get('runtime_source_hash') or worker.get('source_hash') or '').strip()
    if desired_version and actual_version != desired_version:
        blockers.append('desired_worker_version_mismatch')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if desired_package and actual_package != desired_package:
        blockers.append('desired_package_hash_mismatch')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if desired_source and actual_source != desired_source:
        blockers.append('desired_runtime_source_hash_mismatch')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if required_version and _version_tuple(actual_version) < _version_tuple(required_version):
        blockers.append('required_worker_version_below_minimum')
    required = set(required_capabilities or [])
    actual_capabilities = set(worker.get('capabilities') or [])
    missing_capabilities = sorted(required - actual_capabilities)
    if missing_capabilities:
        blockers.append('missing_capabilities:' + ','.join(missing_capabilities))
    if desired_capabilities and not actual_capabilities:
        blockers.append('canonical_capabilities_missing')
    if desired_version and _version_tuple(desired_version) >= _version_tuple('1.1.23.46'):
        if str(worker.get('startup_owner') or '') != 'task_scheduler_worker_host':
            blockers.append('canonical_supervisor_owner_not_reported')
            blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    timestamp = (
        worker.get('canonical_runtime_observed_at')
        or worker.get('timestamp')
        or worker.get('last_seen')
    )
    seen = _parse_time(timestamp)
    now_value = observed_at or datetime.now(timezone.utc)
    heartbeat_age = (now_value - seen).total_seconds() if seen else None
    if heartbeat_age is None or heartbeat_age > heartbeat_fresh_seconds:
        blockers.append('canonical_runtime_stale')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    if require_idle and (worker.get('current_task') or worker.get('current_claim_id')):
        blockers.append('worker_busy')
    if retired_node:
        blockers.append('node_retired_from_active_topology')
        blocker_class = 'DENY'
    blockers = list(dict.fromkeys(blockers))
    decision = 'ALLOW' if not blockers else blocker_class
    fingerprint_payload = {
        'node_id': node_id,
        'task_risk_class': risk_class,
        'requested_task_type': normalize_task_type(task_type),
        'human_reserved_authority_required': bool(reserved_blocker),
        'decision': decision,
        'blockers': blockers,
        'desired': [desired_version, desired_package, desired_source],
        'actual': [
            actual_version,
            actual_package,
            actual_source,
            worker.get('runtime_instance_id'),
            worker.get('startup_owner'),
        ],
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()
    reopen_conditions = []
    if intervention_active:
        reopen_conditions.append('canonical administrator recovery proof resolves intervention')
    if durable_status and durable_status != 'DURABLE_AUTONOMY_PROVEN':
        reopen_conditions.append('durable autonomy monitor proves supervisor, update, lease, and credential closure')
    if any('mismatch' in item or 'conflict' in item for item in blockers):
        reopen_conditions.append('desired and canonical runtime identity tuple matches without shadow conflict')
    if 'canonical_runtime_stale' in blockers:
        reopen_conditions.append('same canonical runtime generation emits a fresh heartbeat')
    if missing_capabilities:
        reopen_conditions.append('required capabilities become canonical')
    return {
        'schema_version': 'worker_dispatch_gate_v1',
        'evaluated_at': now_value.isoformat(),
        'node_id': node_id,
        'decision': decision,
        'dispatch_eligible': decision == 'ALLOW',
        'blockers': blockers,
        'blocker_fingerprint': fingerprint,
        'reopen_conditions': reopen_conditions,
        'canonical_runtime_observed_at': timestamp,
        'canonical_runtime_age_seconds': heartbeat_age,
        'durable_autonomy_status': durable_status,
        'task_risk_class': risk_class,
        'durable_autonomy_advisories': durable_advisories,
        'risk_policy': (
            'safe_tasks_may_run_without_durable_supervisor_proof'
            if risk_class in SAFE_WITHOUT_DURABLE_AUTONOMY
            else 'durable_supervisor_proof_required'
        ),
        'canonical_identity': {
            'worker_version': worker.get('worker_version'),
            'package_hash': worker.get('package_hash'),
            'runtime_source_hash': actual_source,
            'runtime_instance_id': worker.get('runtime_instance_id'),
            'startup_owner': worker.get('startup_owner'),
            'manifest_identity_hash': worker.get('manifest_identity_hash'),
        },
        'desired_identity': {
            'worker_version': desired_version,
            'package_hash': desired_package,
            'source_hash': desired_source,
        },
        'source_paths': {key: str(value) for key, value in paths.items()},
        'source_hashes': source_hashes,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--node', required=True)
    parser.add_argument('--require-capability', action='append', default=[])
    parser.add_argument('--require-version')
    parser.add_argument('--require-idle', action='store_true')
    parser.add_argument('--heartbeat-fresh-seconds', type=int, default=180)
    parser.add_argument('--task-risk-class', choices=sorted(TASK_RISK_CLASSES),
                        default='UNKNOWN')
    parser.add_argument('--task-type')
    args = parser.parse_args()
    result = evaluate_worker_dispatch(
        args.node,
        required_capabilities=args.require_capability,
        required_version=args.require_version,
        require_idle=args.require_idle,
        heartbeat_fresh_seconds=args.heartbeat_fresh_seconds,
        task_risk_class=args.task_risk_class,
        task_type=args.task_type,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    raise SystemExit(0 if result['dispatch_eligible'] else 2)


if __name__ == '__main__':
    main()

