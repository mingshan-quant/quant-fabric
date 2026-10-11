def canonical_d_task_inventory(body):
    """Original node-bound canonical inventory, never a volume/writer fence.

    No grant, claim token, issuer, projection writer or summary cache is needed.
    All potential nonterminal tasks are included, including old generations and
    unassigned pending work. Terminal records are returned only when explicitly
    retained by the local checkpoint; they never release local UNKNOWN usage.
    """
    schema = 'canonical_D_task_inventory_readback_v1'
    unknown = {'schema_version': schema, 'complete': False, 'rows': None,
        'reason': 'canonical_inventory_unknown', 'canonical_write': False,
        'new_grant': False, 'new_claim': False, 'refund': False,
        'filesystem_writer_coverage': 'UNKNOWN', 'execution_eligible': False}
    started = datetime.now(timezone.utc)
    tick = time.monotonic()
    terminal = {'completed', 'success', 'failed', 'partial', 'rejected',
                'cancelled', 'expired', 'superseded', 'archived'}
    def instant(value):
        if type(value) is not str or len(value) > 64:
            raise ValueError('inventory_timestamp')
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if result.utcoffset() is None:
            raise ValueError('inventory_timestamp_timezone')
        return result
    def compact(value):
        return json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('ascii')
    def bounded_id(value, maximum=256):
        return (type(value) is str and 0 < len(value) <= maximum
                and value == value.strip() and not any(c in value for c in '\x00\r\n'))
    try:
        from deterministic_preengine_snapshot import task_snapshot, node_snapshot
        retained = body.retained_task_ids
        if (not bounded_id(body.node_id, 64) or not bounded_id(body.worker_generation, 128)
            or type(body.runtime_source_hash) is not str
            or re.fullmatch('[0-9a-f]{64}', body.runtime_source_hash) is None
            or type(retained) is not list or len(retained) > 256
            or any(not bounded_id(v) for v in retained) or len(set(retained)) != len(retained)
            or type(API_LOADED_SOURCE_SHA256) is not str
            or re.fullmatch('[0-9a-f]{64}', API_LOADED_SOURCE_SHA256) is None):
            raise ValueError('inventory_identity_or_bound')
        with TASK_CLAIM_LOCK.open('rb') as original_lock:
            fcntl.flock(original_lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            states = task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS)
            runtime = node_snapshot(PROJECT_ROOT, body.node_id)
            if (type(states) is not dict or len(states) > 65536
                or runtime.get('canonical_authoritative') is not True
                or runtime.get('credential_scope') != 'node_bound'
                or runtime.get('runtime_instance_id') != body.worker_generation
                or runtime.get('runtime_source_hash') != body.runtime_source_hash):
                raise ValueError('inventory_runtime_identity')
            rows, missing, unknown_bounds = [], [], []
            for task_id, task in sorted(states.items()):
                if type(task) is not dict or not bounded_id(task_id):
                    raise ValueError('inventory_task_shape')
                target, claimed = task.get('target_node'), task.get('claimed_by')
                owned = target == body.node_id or claimed == body.node_id
                potential = owned or target in (None, '') and claimed in (None, '')
                requested = task_id in retained
                if requested and not owned:
                    missing.append(task_id)
                if not potential or task.get('status') in terminal and not (requested and owned):
                    continue
                if task.get('task_id') != task_id or not bounded_id(task.get('task_type'), 128):
                    raise ValueError('inventory_task_identity')
                params = task.get('params')
                if type(params) is not dict:
                    raise ValueError('inventory_params_unknown')
                request = params.get('D_storage_request')
                reservation = params.get('deterministic_resource_reservation')
                # Original values and hashes are returned; no missing bound is
                # replaced with zero, and Hub terminality grants no local refund.
                if len(compact([request, reservation])) > 16384:
                    raise ValueError('inventory_storage_metadata_bound')
                status = task.get('status')
                if not bounded_id(status, 64):
                    raise ValueError('inventory_status_unknown')
                bounds_known = (type(request) is dict
                    and type(request.get('persistent_growth_bound_bytes')) is int
                    and type(request.get('peak_bound_bytes')) is int
                    and 0 <= request['persistent_growth_bound_bytes'] <= request['peak_bound_bytes'])
                if status not in terminal and not bounds_known:
                    unknown_bounds.append(task_id)
                row = {key: task.get(key) for key in ('task_id', 'task_type', 'status',
                    'target_node', 'claimed_by', 'claim_id', 'worker_generation', 'lease_expires_at')}
                row.update(params_sha256=hashlib.sha256(compact(params)).hexdigest(),
                    D_input_sha256=hashlib.sha256(compact({'task_type': task['task_type'].lower().replace('-', '_'),
                    'params': params})).hexdigest(), D_storage_request=request,
                    deterministic_resource_reservation=reservation,
                    canonical_terminal=status in terminal,
                    local_started_or_UNKNOWN_released=False)
                rows.append(row)
                if len(rows) > 256:
                    raise ValueError('inventory_row_bound_no_truncation')
            missing += [v for v in retained if v not in states]
            snapshot_sha = hashlib.sha256(compact(states)).hexdigest()
            if task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS) != states:
                raise ValueError('inventory_task_snapshot_changed')
            if node_snapshot(PROJECT_ROOT, body.node_id) != runtime:
                raise ValueError('inventory_runtime_snapshot_changed')
            finished = datetime.now(timezone.utc)
            if (finished < started or not 0 <= time.monotonic()-tick <= 10
                or not 0 <= (finished-instant(runtime.get('timestamp'))).total_seconds() <= 90):
                raise ValueError('inventory_final_clock_or_age')
            result = {'schema_version': schema, 'complete': not missing,
                'coverage': 'all_potential_node_nonterminal_tasks_plus_requested_retained_records',
                'canonical_history_coverage': 'requested_retained_tasks_only',
                'node_id': body.node_id, 'worker_generation': body.worker_generation,
                'runtime_source_hash': body.runtime_source_hash,
                'API_loaded_source_sha256': API_LOADED_SOURCE_SHA256,
                'checked_at': finished.isoformat(), 'snapshot_sha256': snapshot_sha,
                'rows': rows, 'missing_or_foreign_retained_task_ids': sorted(set(missing)),
                'unknown_storage_bound_task_ids': unknown_bounds,
                'all_storage_bounds_known': not missing and not unknown_bounds,
                'canonical_write': False, 'new_grant': False, 'new_claim': False,
                'refund': False, 'filesystem_writer_coverage': 'UNKNOWN',
                'full_external_pending_coverage': False, 'execution_eligible': False}
            if len(compact(result)) > 1048576:
                raise ValueError('inventory_reply_bound_no_truncation')
            return result
    except (ValueError, OSError, ImportError, KeyError, TypeError, AttributeError,
            OverflowError, RecursionError, sqlite3.Error):
        return unknown
