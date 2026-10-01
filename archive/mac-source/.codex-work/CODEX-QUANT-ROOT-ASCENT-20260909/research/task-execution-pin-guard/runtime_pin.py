"""Declared execution pin only; authority stays with the existing node projection."""
from datetime import datetime, timezone
import re


def task_declared_runtime_pin_blockers(task, node_id, worker_generation):
    params = task.get('params')
    if not isinstance(params, dict) or 'require_cashflow_worker_identity' not in params:
        return []  # No new behavior for legacy tasks without this declaration.
    pin = params['require_cashflow_worker_identity']
    fields = {'version', 'package_hash', 'source_hash', 'manifest_identity_hash'}
    if (not isinstance(pin, dict) or set(pin) != fields
            or not isinstance(pin.get('version'), str)
            or not re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,5}){2,3}', pin['version'])
            or not all(isinstance(pin[k], str) and re.fullmatch(r'[0-9a-f]{64}', pin[k])
                       for k in fields - {'version'})):
        return ['task_declared_runtime_pin_malformed']
    try:
        snapshot_stat = stat_key(LATEST_NODE_STATE)
        if not 0 < snapshot_stat[1] <= 1048576:
            return ['task_declared_runtime_canonical_unavailable']
        node = load_latest_node_state_file(max_bytes=1048576).get(node_id)
        if (stat_key(LATEST_NODE_STATE) != snapshot_stat or snapshot_stat[0]
                < max(stat_key(NODES_LEDGER)[0], stat_key(HEARTBEATS_LEDGER)[0])):
            return ['task_declared_runtime_snapshot_not_current']
    except Exception:
        return ['task_declared_runtime_canonical_unavailable']
    if not isinstance(node, dict) or node.get('canonical_authoritative') is not True:
        return ['task_declared_runtime_not_authoritative']
    try:
        stamp = node.get('canonical_runtime_observed_at')
        seen = parse_iso(stamp) if isinstance(stamp, str) else None
        if not isinstance(seen, datetime) or seen.tzinfo is None:
            return ['task_declared_runtime_not_fresh']
        age = (datetime.now(timezone.utc) - seen).total_seconds()
    except Exception:
        return ['task_declared_runtime_not_fresh']
    if not 0 <= age <= HEARTBEAT_STALE_SECONDS:
        return ['task_declared_runtime_not_fresh']
    blockers = []
    if node.get('identity_conflict') is True:
        blockers.append('task_declared_runtime_identity_conflict')
    if (not isinstance(worker_generation, str) or not worker_generation
            or worker_generation != node.get('runtime_instance_id')):
        blockers.append('task_declared_runtime_caller_generation_mismatch')
    actual = (normalize_worker_version(node.get('worker_version')),
              node.get('package_hash'), node.get('runtime_source_hash'),
              node.get('manifest_identity_hash'))
    for field, value in zip(('version', 'package_hash', 'source_hash', 'manifest_identity_hash'), actual):
        if value != pin[field]:
            blockers.append('task_declared_runtime_' + field + '_mismatch')
    return blockers
