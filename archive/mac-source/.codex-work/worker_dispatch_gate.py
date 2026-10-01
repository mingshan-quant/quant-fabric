#!/usr/bin/env python3
"""Pure, fail-closed worker dispatch admission for Quant Fabric V7."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_ROOT = Path('/opt/quant-fabric')
ACTIVE_INTERVENTION_STATES = {
    'ADMIN_RECOVERY_REQUIRED',
    'BLOCKED',
    'PENDING_ADMIN_RECOVERY',
}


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
        blockers.append('administrator_recovery_required')
        blocker_class = 'DEFER_EXTERNAL_BLOCKER'
    # A fresh identity tuple is not enough to admit work while the durable
    # supervisor/lease proof is still open. Keep dispatch fail-closed until the
    # monitor has proven the complete runtime contract.
    if durable_status and durable_status != 'DURABLE_AUTONOMY_PROVEN':
        blockers.append('durable_autonomy_not_proven:' + durable_status)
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
    args = parser.parse_args()
    result = evaluate_worker_dispatch(
        args.node,
        required_capabilities=args.require_capability,
        required_version=args.require_version,
        require_idle=args.require_idle,
        heartbeat_fresh_seconds=args.heartbeat_fresh_seconds,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    raise SystemExit(0 if result['dispatch_eligible'] else 2)


if __name__ == '__main__':
    main()
