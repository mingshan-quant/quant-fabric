"""Finite canonical commitment evidence, never an external-P certificate.

The current node's original canonical tasks include prior generations and
unassigned work. Unknown bounds remain unknown. Terminality does not release a
local STARTED/UNKNOWN charge. No params, tokens, argv or exception text escape.
"""
from datetime import datetime, timezone
import hashlib
import json
import re

SCHEMA = 'original_Hub_D_commitment_cut_v1'
TERMINAL = frozenset(('completed', 'success', 'failed', 'partial', 'rejected',
    'cancelled', 'expired', 'superseded', 'archived'))
MAX_STATES = 65536
MAX_ROWS = 256
MAX_REPLY = 1048576


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode('ascii')


def need(value, reason):
    if not value:
        raise ValueError(reason)


def identifier(value, limit=256):
    return type(value) is str and 0 < len(value) <= limit and value == value.strip() \
        and not any(c in value for c in '\x00\r\n')


def sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def check_node(node, generation, worker_source_sha256, checked_at):
    """Pure final clock decision; no snapshot read, digest or serialization."""
    now = datetime.fromisoformat(checked_at.replace('Z', '+00:00'))
    need(now.utcoffset() is not None and type(node) is dict
        and node.get('canonical_authoritative') is True
        and node.get('credential_scope') == 'node_bound'
        and node.get('runtime_instance_id') == generation
        and node.get('runtime_source_hash') == worker_source_sha256,
        'ACTUAL_GENERATION')
    heartbeat = datetime.fromisoformat(node['timestamp'].replace('Z', '+00:00'))
    need(heartbeat.utcoffset() is not None
        and 0 <= (now-heartbeat).total_seconds() <= 90, 'HEARTBEAT_AGE')


def project(states, node, *, node_id, generation, worker_source_sha256,
            reader_source_sha256, checked_at, retained_task_ids=()):
    """Pure projection. collect() binds it to actual original locked sources."""
    need(type(states) is dict and len(states) <= MAX_STATES,
        'CANONICAL_STATE_BOUND')
    need(identifier(node_id, 64) and identifier(generation, 128)
        and sha(worker_source_sha256) and sha(reader_source_sha256), 'SOURCE_IDENTITY')
    need(type(retained_task_ids) in (tuple, list) and len(retained_task_ids) <= MAX_ROWS
        and all(identifier(x) for x in retained_task_ids)
        and len(set(retained_task_ids)) == len(retained_task_ids), 'RETAINED_QUERY_BOUND')
    check_node(node, generation, worker_source_sha256, checked_at)
    retained = set(retained_task_ids)
    rows, unknown, missing = [], [], []
    for task_id, task in sorted(states.items()):
        need(identifier(task_id) and type(task) is dict
            and task.get('task_id') == task_id, 'TASK_IDENTITY')
        target, claimed = task.get('target_node'), task.get('claimed_by')
        need(all(x in (None, '') or identifier(x, 64) for x in (target, claimed)),
            'TASK_NODE_IDENTITY')
        owned = target == node_id or claimed == node_id
        potential = owned or target in (None, '') and claimed in (None, '')
        if task_id in retained and not owned:
            missing.append(task_id)
        status = task.get('status')
        need(identifier(status, 64), 'TASK_STATUS')
        if not potential or status in TERMINAL and task_id not in retained:
            continue
        params, kind = task.get('params'), task.get('task_type')
        need(type(params) is dict and identifier(kind, 128), 'TASK_PARAMS_OR_TYPE')
        request = params.get('D_storage_request')
        # No raw user fields are exported, even inside a storage request.
        growth = request.get('persistent_growth_bound_bytes') if type(request) is dict else None
        peak = request.get('peak_bound_bytes') if type(request) is dict else None
        bounded = type(growth) is int and type(peak) is int and 0 <= growth <= peak
        if not bounded:
            growth = peak = None
            # Explicitly retained terminal records may still back a local
            # STARTED/UNKNOWN reservation. Canonical terminality is no refund.
            unknown.append(task_id)
        for key in ('claim_id', 'worker_generation'):
            need(task.get(key) in (None, '') or identifier(task.get(key), 128), 'CLAIM_IDENTITY')
        rows.append(dict(task_id=task_id, task_type=kind, status=status,
            target_node=target, claimed_by=claimed, claim_id=task.get('claim_id'),
            worker_generation=task.get('worker_generation'),
            params_sha256=hashlib.sha256(encoded(params)).hexdigest(),
            input_sha256=hashlib.sha256(encoded(dict(
                task_type=kind.lower().replace('-', '_'), params=params))).hexdigest(),
            persistent_growth_bound_bytes=growth, peak_bound_bytes=peak,
            bound_present_and_integer=bounded, canonical_terminal=status in TERMINAL,
            local_started_or_UNKNOWN_released=False))
        need(len(rows) <= MAX_ROWS, 'ROW_BOUND_NO_TRUNCATION')
    missing.extend(retained - set(states))
    result = dict(schema=SCHEMA, node_id=node_id, worker_generation=generation,
        worker_source_sha256=worker_source_sha256, reader_source_sha256=reader_source_sha256,
        checked_at=checked_at, heartbeat_at=node['timestamp'],
        canonical_snapshot_sha256=hashlib.sha256(encoded(states)).hexdigest(),
        rows=rows, canonical_domain_complete=not missing,
        coverage='all_potential_node_nonterminal_tasks_plus_explicit_retained_records',
        missing_or_foreign_retained_task_ids=sorted(set(missing)),
        unknown_bound_task_ids=unknown,
        all_canonical_bounds_known=not missing and not unknown,
        external_pending_growth_bytes=None, external_pending_peak_bytes=None,
        full_external_pending_coverage=False, all_project_writers_fenced=False,
        historical_usage_zero=False, local_charge_released=False,
        canonical_write=False, new_grant=False, new_claim=False,
        admission_issued=False, execution_eligible=False, automatic_retry=False,
        arbitrary_error_text_exported=False)
    need(len(encoded(result)) <= MAX_REPLY, 'REPLY_BOUND_NO_TRUNCATION')
    return result
