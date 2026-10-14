def renew_worker_task_lease(body: HeartbeatRequest) -> dict:
    task_id = str(body.current_task or "")
    if not task_id:
        return {"renewed": False, "reason": "no_current_task"}
    # Keep the fresh read, decision and canonical projection in one claim-lock scope.
    with TASK_CLAIM_LOCK.open("a+b") as lifecycle_lock:
        fcntl.flock(lifecycle_lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        current = latest_task_states().get(task_id, {})
        if current.get("status") not in {"claimed", "running"}:
            return {"renewed": False, "reason": "task_not_running"}
        if current.get("claimed_by") != body.node_id:
            return {"renewed": False, "reason": "node_mismatch"}
        if current.get("claim_id") != body.current_claim_id:
            return {"renewed": False, "reason": "claim_id_mismatch"}
        generation = body.worker_generation or body.runtime_instance_id
        if current.get("worker_generation") != generation:
            return {"renewed": False, "reason": "worker_generation_mismatch"}
        token_hash = hashlib.sha256(str(body.lease_token or "").encode("utf-8")).hexdigest()
        if token_hash != current.get("lease_token_sha256"):
            return {"renewed": False, "reason": "lease_token_mismatch"}
        if parse_iso(current.get("lease_expires_at")) is None or parse_iso(current["lease_expires_at"]) <= datetime.now(timezone.utc):
            return {"renewed":False,"reason":"original_lease_expired"}
        submitted = False
        command_id = None
        try:
            from research_deterministic_grant import claim_guard
            with claim_guard(PROJECT_ROOT,current,latest_task_states(),body.node_id,generation) as grant_recheck:
                lease_seconds = task_lease_seconds(current)
                renewed = dict(current)
                renewed.update({
                    "event": "task_lifecycle",
                    "timestamp": now_iso(),
                    "status": "running",
                    "lease_renewed_at": now_iso(),
                    "lease_expires_at": (
                        datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)
                    ).isoformat(),
                })
                cap = grant_recheck()
                if cap is not None:
                    renewed["lease_expires_at"] = min(parse_iso(renewed["lease_expires_at"]),cap).isoformat()
                def final_renewal_check(_connection):
                    grant_recheck()
                    if parse_iso(current["lease_expires_at"]) <= datetime.now(timezone.utc):
                        raise ValueError("deterministic_grant:expired_original_lease")
                command_id = "task_lease_renewal:"+task_id+":"+renewed["lease_renewed_at"]
                submitted = True
                v8_submit_command(command_id,
                    "task_lease_renewal",[(TASKS_LEDGER,renewed)],root=PROJECT_ROOT,
                    precommit_check=final_renewal_check)
                return {"renewed": True, "task_id": task_id, "lease_expires_at": renewed["lease_expires_at"]}
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,RuntimeError):
            if submitted:
                return {'renewed':None,'reason':'renewal_commit_or_projection_unknown',
                    'reconcile_command_id':command_id,'automatic_retry':False}
            return {'renewed':False,'reason':'deterministic_grant_denied'}