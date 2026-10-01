def claim_task_atomically(task_id: str, node_id: str, worker_generation: str) -> dict:
    """Fence one claim across concurrent API request threads/processes."""
    TASK_CLAIM_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with TASK_CLAIM_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        states = latest_task_states()
        current = states.get(task_id, {})
        # A concurrent request cannot issue a second execution while an earlier
        # reply is in flight. A later poll recovers that exact reply instead.
        if any(t.get('status') in {'claimed','running'} and t.get('claimed_by') == node_id
               for t in states.values()):
            return {}
        if current.get("status") != "pending" or not task_matches_worker(current, node_id):
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return {}
        if current.get("task_type") == "research_paired_calibration":
            from research_program_controller import validate_registered_task
            try:
                if 'paired_live_preflight' in (current.get('params') or {}):
                    from paired_research_contract import validate_live_preflight_task
                    validate_live_preflight_task(current, PROJECT_ROOT, states=states)
                else:
                    validate_registered_task(current, PROJECT_ROOT, pending_claim=True)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                return {"status": "no_task", "message": "paired_claim_authority_blocked",
                        "task_id": task_id, "blockers": [str(exc)[:200]]}
        claim_time = now_iso()
        claim_id = uuid.uuid4().hex
        lease_token = secrets.token_hex(32)
        lease_seconds = task_lease_seconds(current)
        lease_expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)
        ).isoformat()
        claimed = dict(current)
        claimed.update({
            "event": "task_lifecycle",
            "timestamp": claim_time,
            "status": "claimed",
            "claimed_by": node_id,
            "claimed_at": claim_time,
            "stale_checked_at": claim_time,
            "claim_id": claim_id,
            "lease_token_sha256": hashlib.sha256(lease_token.encode("utf-8")).hexdigest(),
            "worker_generation": worker_generation,
            "lease_expires_at": lease_expires_at,
            "lease_seconds": lease_seconds,
            "lease_fencing_required": True,
        })
        running = dict(claimed)
        running.update({
            "event": "task_lifecycle",
            "timestamp": claim_time,
            "status": "running",
            "running_by": node_id,
            "running_at": claim_time,
        })
        pin_blockers = task_declared_runtime_pin_blockers(current, node_id, worker_generation)
        if pin_blockers:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return {'status': 'no_task', 'message': 'task_declared_runtime_pin_blocked',
                    'task_id': task_id, 'blockers': pin_blockers}
        from qf_claim_reply_cache import retain, prune
        cache = Path(__file__).resolve().parent / '.claim_reply_cache'
        prune(cache, states)
        retain(cache, running, lease_token)
        v8_submit_command(
            f"task_claim:{task_id}:{claim_id}",
            "task_claim",
            [(TASKS_LEDGER, claimed), (TASKS_LEDGER, running)],
            root=PROJECT_ROOT,
            metadata={
                "task_id": task_id,
                "node_id": node_id,
                "worker_generation": worker_generation,
            },
        )
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return {
        "task": running,
        "claim_id": claim_id,
        "lease_token": lease_token,
        "worker_generation": worker_generation,
        "lease_expires_at": lease_expires_at,
    }
