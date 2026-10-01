"""Reviewed native capacity context, never a scheduler, reservation or quota."""
from datetime import timedelta
from pathlib import Path

import research_governance_consumer as g

MIB = 1024**2
ENVELOPE = {
    'schema_version': 'fixed_dsl_capacity_envelope_v1',
    'task_type': 'freqtrade_min_backtest', 'target_node': 'local-01',
    'execution_scope': 'DEVELOPMENT_ONLY', 'stage': 'discovery',
    'requested_bytes': 132*MIB, 'requested_inodes': 256,
    'max_task_payload_bytes': MIB, 'max_rebound_bundle_bytes': 64*MIB,
    'publication_peak_bytes': 132*MIB, 'publication_peak_inodes': 256,
    'max_open_candidates': 1, 'max_economic_runs': 1, 'max_transport_retries': 1,
    'budget_authority': 'reviewed_trusted_caller_peak_not_payload_or_filesystem_quota',
}
STATE = '14_ledgers/strategy_family_candidate_state.json'


def reviewed(root, policy, data=None):
    import autonomous_development as owner
    if policy.get('capacity_envelope') != ENVELOPE:
        raise ValueError('fixed_dsl_capacity_envelope_missing_or_changed')
    expected = g.digest(ENVELOPE)
    authority = owner.frozen(root, policy['authority_receipt'])
    if authority.get('capacity_envelope_sha256') != expected:
        raise ValueError('fixed_dsl_capacity_authority_unreviewed')
    if data is not None:
        task = data['task_template']
        params = task['params']
        if (data.get('capacity_envelope_sha256') != expected or
                task.get('task_type') != ENVELOPE['task_type'] or
                task.get('target_node') != ENVELOPE['target_node'] or
                params.get('external_fetch_forbidden') is not True or
                len(g.encoded(task)) > ENVELOPE['max_task_payload_bytes']):
            raise ValueError('fixed_dsl_scope_capacity_unreviewed_or_unbounded')
    return dict(ENVELOPE)


def trusted_task_budget(tasks, root):
    """Only the existing observer supplies this argument to safe ingestion."""
    import autonomous_development as owner
    if not any(owner.is_development_task(t) for t in tasks):
        return None
    if len(tasks) != 1 or not owner.is_development_task(tasks[0]):
        raise ValueError('fixed_dsl_capacity_single_task_only')
    task = tasks[0]
    policy = owner.policy(root)
    if owner.validate_task(root, task)['status'] != 'PASS':
        raise ValueError('fixed_dsl_capacity_task_custody')
    admission = next(a for a in owner.admissions(root)
                     if a['admission_id'] == task['params']['autonomous_admission_id'])
    data = owner.data_scope(root, policy, admission['proposal']['data_scope_id'])
    envelope = reviewed(root, policy, data)
    if len(g.encoded(task)) > envelope['max_task_payload_bytes']:
        raise ValueError('fixed_dsl_capacity_payload_too_large')
    return {'requested_bytes': envelope['requested_bytes'],
            'requested_inodes': envelope['requested_inodes']}


def publication_policy(root, policy, data=None):
    from capacity_guard import current_policy
    envelope = reviewed(root, policy, data)
    # Publication peak is additional to the downstream task peak. Existing
    # immutable source bytes are already counted by statvfs, never subtracted.
    try:
        result = current_policy(root,
            requested_bytes=envelope['publication_peak_bytes'],
            requested_inodes=envelope['publication_peak_inodes'],
            pending_bytes=envelope['requested_bytes'],
            pending_inodes=envelope['requested_inodes'])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {'admission_allowed': False, 'pressure': 'UNKNOWN',
                  'blockers': ['capacity_check_' + type(exc).__name__]}
    return {**result, 'envelope_sha256': g.digest(envelope),
            'phase': 'PREPUBLICATION_WITH_DOWNSTREAM_TASK_HEADROOM',
            'atomic_capacity_reservation': False}


def wait(root, capacity):
    path = Path(root) / STATE
    state = g.read_json(path) if path.exists() else {}
    previous = state.get('capacity_wait') or {}
    since = previous.get('since') or g.now_utc().isoformat()
    reopen = previous.get('next_check_at') or (g.now_utc() + timedelta(minutes=10)).isoformat()
    record = {'since': since, 'next_check_at': reopen,
              'consumer': 'observer_candidate_bridge_existing_native_cron',
              'retry_on_every_existing_tick': True, 'requires_model_call': False,
              'new_publication_allowed': False, 'task_admitted': False,
              'economic_observation': False}
    # This is the existing derived frontend state, not another admission truth.
    g.atomic(path, {**state, 'status': 'WAIT_CAPACITY', 'capacity_wait': record,
                    'capacity': capacity, 'economic_promotion': False})
    return {'status': 'WAIT_CAPACITY', 'capacity': capacity, 'capacity_wait': record}


class CapacityWait(ValueError):
    def __init__(self, capacity):
        super().__init__('development_publication_capacity_wait')
        self.capacity = capacity


def require_publication(root, policy, data):
    result = publication_policy(root, policy, data)
    if result.get('admission_allowed') is not True:
        raise CapacityWait(result)
