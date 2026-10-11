def deterministic_preengine_check(body):
    """Read-only revalidation in the original claim/Registry lock chain."""
    from research_deterministic_grant import claim_guard, digest, obj, validate_policy
    try:
        from deterministic_preengine_snapshot import task_snapshot, node_snapshot
    except (ValueError,OSError,ImportError):
        return {'allowed':False,'reason':'original_snapshot_unavailable'}
    try:
        original_lock = TASK_CLAIM_LOCK.open('rb')
    except OSError:
        return {'allowed':False,'reason':'original_snapshot_unavailable'}
    with original_lock:
        try:
            fcntl.flock(original_lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError:
            return {'allowed':False,'reason':'original_snapshot_busy'}
        try:
            states = task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS)
            runtime = node_snapshot(PROJECT_ROOT,body.node_id)
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
            return {'allowed':False,'reason':'original_snapshot_unavailable'}
        task = states.get(body.current_task) or {}
        generation = body.worker_generation or body.runtime_instance_id
        if (task.get('status') not in {'claimed','running'} or task.get('claimed_by') != body.node_id
            or task.get('claim_id') != body.current_claim_id or task.get('worker_generation') != generation
            or hashlib.sha256(str(body.lease_token or '').encode()).hexdigest() != task.get('lease_token_sha256')
            or not body.lease_token or not parse_iso(task.get('lease_expires_at'))
            or parse_iso(task['lease_expires_at']) <= datetime.now(timezone.utc)
            or runtime.get('runtime_instance_id') != generation
            or runtime.get('runtime_source_hash') != body.runtime_source_hash
            or digest(task.get('params')) != body.params_sha256
            or 'deterministic_grant' not in (task.get('params') or {})):
            return {'allowed':False,'reason':'original_claim_or_input_fence'}
        risk = str(task.get('task_risk_class') or classify_task_risk(task['task_type'],task['params'])).upper()
        if (worker_claim_gate(body.node_id,risk,task['task_type']).get('decision') != 'ALLOW'
            or task_declared_runtime_pin_blockers(task,body.node_id,generation)
            or not task_worker_version_state(task,body.node_id,runtime=runtime)[0]
            or not task_capability_state(task,body.node_id,runtime=runtime)[0]
            or not task_dependencies_met(task,states)):
            return {'allowed':False,'reason':'existing_worker_gate'}
        try:
            with claim_guard(PROJECT_ROOT,task,states,body.node_id,generation,readonly=True) as recheck:
                cap = recheck()
                # Hash-bound original policy already admitted under this same
                # readonly claim guard. Task params cannot supply engine limits.
                policy = obj(PROJECT_ROOT, task['params']['deterministic_grant'])
                validate_policy(policy, datetime.now(timezone.utc))
                limits = policy['limits']
                # Compute slots and processes in one owned Job are different
                # caps: one root engine plus at most seven helper processes.
                if (type(limits['ram_peak_bytes']) is not int or not 0 < limits['ram_peak_bytes'] <= 2**63-1
                    or type(limits['max_concurrent_executions']) is not int
                    or not 1 <= limits['max_concurrent_executions'] <= 2):
                    return {'allowed':False,'reason':'engine2_limits_invalid'}
                # Original kernel commits do not all share the projection lock.
                # Re-read at the terminal boundary and reject changed inventory;
                # never report a stale or unprojected command as ready.
                if task_snapshot(PROJECT_ROOT,include_legacy=READ_LEGACY_TASKS) != states:
                    return {'allowed':False,'reason':'original_snapshot_changed'}
                if node_snapshot(PROJECT_ROOT,body.node_id) != runtime:
                    return {'allowed':False,'reason':'original_snapshot_changed'}
                now = datetime.now(timezone.utc)
                from research_deterministic_grant import business_day, timestamp
                resource=runtime.get('deterministic_resources') or {}
                if (not 0 <= (now-timestamp(runtime['timestamp'])).total_seconds() <= 90
                    or not 0 <= (now-timestamp(resource['observed_utc'])).total_seconds() <= 90
                    or resource['business_day'] != business_day(now)):
                    return {'allowed':False,'reason':'final_resource_time'}
                expiry = min(parse_iso(task['lease_expires_at']),cap,parse_iso(policy['expires_at']))
                if expiry <= now:return {'allowed':False,'reason':'original_lease_expired'}
                engine2 = {'schema_version':'deterministic_engine_limits_v2',
                    'task_id':task['task_id'],'claim_id':task['claim_id'],'worker_generation':generation,
                    'runtime_source_hash':body.runtime_source_hash,'params_sha256':body.params_sha256,
                    'grant':task['params']['deterministic_grant'],'checked_at':now.isoformat(),
                    'expires_at':expiry.isoformat(),'ram_peak_bytes':limits['ram_peak_bytes'],
                    'compute_slot_limit':limits['max_concurrent_executions'],'job_compute_slots':1,
                    'helper_process_limit':7,'job_active_process_limit':8,
                    'memory_accounting':'windows_job_committed_bytes'}
                return {'schema_version':'deterministic_preengine_readback_v1','allowed':True,
                    'task_id':task['task_id'],'claim_id':task['claim_id'],'worker_generation':generation,
                    'params_sha256':body.params_sha256,'grant':task['params']['deterministic_grant'],
                    'lease_expires_at':expiry.isoformat(),'checked_at':now.isoformat(),
                    'engine_limits':engine2,
                    'new_lease':False,'new_grant':False,'canonical_write':False}
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
            return {'allowed':False,'reason':'deterministic_grant_denied'}
