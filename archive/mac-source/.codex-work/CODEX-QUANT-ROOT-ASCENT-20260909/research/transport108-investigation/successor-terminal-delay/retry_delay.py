"""Staged maintenance pacing only; no evidence parser or execution authority."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import time


def worker_update_retry_delay(node_id, target, states, now=None):
    """Use the existing canonical projection; unproven failures get no extra time."""
    now = now or datetime.now(timezone.utc)
    if (not isinstance(states, dict) or len(target) != 4
            or not all(isinstance(v, str) and v for v in target)):
        return {}
    newest = None
    invalid = None
    for task_id, task in states.items():
        if (not isinstance(task_id, str) or not isinstance(task, dict)
                or task.get('target_node') != node_id
                or str(task.get('task_type', '')).lower().replace('-', '_') not in
                {'worker_self_update', 'self_update', 'worker_update', 'upgrade_worker'}):
            continue
        params = task.get('params')
        if not isinstance(params, dict):
            continue  # No exact target identity, so no new delay is authorized.
        identity = (str(params.get('target_worker_version', '')).lstrip('Vv'),
                    params.get('package_hash'), params.get('source_hash'),
                    params.get('manifest_identity_hash'))
        status = task.get('status')
        if identity != target or status not in ('failed', 'partial', 'completed', 'accepted'):
            continue
        try:
            completed = datetime.fromisoformat(str(task.get('completed_at', '')).replace('Z', '+00:00'))
            if completed.tzinfo is None or completed > now:
                raise ValueError('invalid_hub_completion_time')
            deadline = completed + timedelta(seconds=600)
        except (TypeError, ValueError, OverflowError):
            if status in ('failed', 'partial'):
                invalid = {'defer': False, 'source_task_id': task_id,
                           'reason': 'terminal_update_failure_timestamp_unproven',
                           'proof_status': 'unproven', 'retry_not_before': ''}
            continue
        if newest is None or (completed, task_id) > newest[:2]:
            newest = (completed, task_id, task, deadline)
    if newest is None:
        return invalid or {}
    completed, task_id, task, deadline = newest
    if task.get('status') not in ('failed', 'partial') or now >= deadline:
        return {}
    authenticated = (task.get('lease_fencing_required') is True
                     and task.get('result_fence_status') == 'lease_fence_match'
                     and task.get('producer_attestation_status') == 'VERIFIED'
                     and task.get('completed_by') == node_id
                     and all(isinstance(task.get(k), str) and task[k]
                             for k in ('claim_id', 'worker_generation')))
    return {'defer': True, 'source_task_id': task_id,
            'reason': 'terminal_update_failure_retry_delay',
            'proof_status': 'authenticated_canonical_terminal' if authenticated else 'unproven',
            'diagnostic_code': 'canonical_task_fence_verified' if authenticated else 'canonical_task_proof_missing_or_malformed',
            'retry_not_before': deadline.isoformat(), 'completed_at': completed.isoformat(),
            'cooldown_seconds': 600}


def record_worker_update_retry_delay(node_id, target, decision):
    """Best-effort bounded diagnostics must not change the finite delay decision."""
    basis = (node_id, target, decision['source_task_id'], decision['retry_not_before'], decision['reason'])
    generation_id = 'self-update-terminal-delay-' + hashlib.sha256(
        json.dumps(basis, sort_keys=True).encode('utf-8')).hexdigest()[:24]
    try:
        rows = read_jsonl_tail(TASK_GENERATION_LEDGER, max_lines=2000, max_bytes=1048576)
        if not any(isinstance(row, dict) and row.get('generation_id') == generation_id for row in rows):
            append_task_generation({
                'event': 'task_generation_skipped' if decision['defer'] else 'task_generation_diagnostic',
                'generation_id': generation_id, 'target_node': node_id,
                'task_type': 'worker_self_update', 'created_task_id': '',
                'target_worker_version': target[0], 'package_hash': target[1],
                'source_hash': target[2], 'manifest_identity_hash': target[3],
                'skip_reason': decision['reason'], **decision,
            })
    except Exception as exc:
        # Process-local log pacing only; the canonical completed_at remains truth.
        clock = time.monotonic()
        if clock >= getattr(record_worker_update_retry_delay, '_log_after', 0):
            record_worker_update_retry_delay._log_after = clock + 60
            try:
                api_logger.warning('terminal_update_retry_diagnostic_unavailable error_type=%s', type(exc).__name__)
            except Exception:
                pass
