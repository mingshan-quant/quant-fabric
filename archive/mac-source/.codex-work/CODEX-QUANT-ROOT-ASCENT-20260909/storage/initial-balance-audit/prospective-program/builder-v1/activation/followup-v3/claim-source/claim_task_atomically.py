def claim_task_atomically(task_id: str, node_id: str, worker_generation: str) -> dict:
    """Fence one claim across concurrent API request threads/processes."""
    TASK_CLAIM_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with TASK_CLAIM_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current = latest_task_states().get(task_id, {})
        if current.get("status") != "pending" or not task_matches_worker(current, node_id):
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return {}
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