def task_claim(body: TaskClaimRequest, request: Request, auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    v8_project_pending(root=PROJECT_ROOT)
    if auth.get("scope") == "bootstrap_shared":
        return {
            "status": "no_task",
            "message": "node_credential_activation_required",
            "can_claim_task": False,
        }
    # Keep the append-only ledgers reconciled before assigning work. This makes
    # stale claimed/running rows self-healing instead of permanently blocking
    # newer tasks.
    stale_tasks = reconcile_task_states()
    state = worker_state_info(body.node_id)
    recovered = recover_stale_current_task_if_needed(body.node_id, state)
    if recovered:
        state = worker_state_info(body.node_id)
    orphan_resets_archived = archive_orphan_worker_state_reset_tasks(body.node_id, state)
    if state.get("state_stale"):
        record_worker_state(body.node_id, state, "heartbeat current_task points to terminal/stale task")
        ensure_worker_state_reset_task(body.node_id, f"state_stale current_task={state.get('current_task')} status={state.get('current_task_status')}", state)
    elif state.get("current_task"):
        return {
            "status": "no_task",
            "message": "worker_busy_current_task",
            "current_task": state.get("current_task"),
            "raw_current_task": state.get("raw_current_task"),
            "current_task_status": state.get("current_task_status"),
            "worker_state_stale": False,
            "stale_current_task_recovered": state.get("stale_current_task_recovered", False),
            "stale_tasks_reconciled": stale_tasks,
            "orphan_resets_archived": orphan_resets_archived,
        }

    # Establish the node binding with the lowest-risk read-only gate first.
    # Candidate-specific dispatch is evaluated only after the pending task is
    # known, so a missing supervisor proof cannot freeze safe research work.
    identity = worker_identity_status(
        body.node_id,
        task_risk_class="OBSERVABILITY_READ_ONLY",
    )
    if body.node_id.startswith("local-"):
        record_worker_identity_governance_transition(body.node_id, identity)
    # A desired-package mismatch must be repairable by the already-issued
    # self-update task.  Previously this identity gate returned before the
    # maintenance whitelist below, so the worker could heartbeat forever while
    # its only repair task remained pending.  Permit exactly one narrow path:
    # a pending self-update for this node, with no stale/identity-conflict or
    # administrator blocker.  Research and trading tasks remain fail-closed.
    maintenance_claim_exception = False
    maintenance_claim_reason = ""
    bootstrap_stage_claim_exception = False
    bootstrap_transport_claim_exception = False
    if body.node_id.startswith("local-") and not identity.get("ok"):
        blockers = set(identity.get("dispatch_blockers") or [])
        unsafe_blockers = {
            "heartbeat_stale",
            "canonical_runtime_stale",
            "untrusted_runtime_identity_conflict",
            "administrator_recovery_required",
            "node_retired_from_active_topology",
            "canonical_runtime_not_authoritative",
            "canonical_worker_missing",
        }
        pending_states = latest_task_states()
        pending_updates = [
            task for task in pending_states.values()
            if task.get("status") == "pending"
            and task_matches_worker(task, body.node_id)
            and str(task.get("task_type") or "").lower().replace("-", "_")
            in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}
        ]
        pending_bootstrap = [
            task for task in pending_states.values()
            if task.get("status") == "pending"
            and task_matches_worker(task, body.node_id)
            and bootstrap_pointer_task_allowed(task, body.node_id)
        ]
        pending_bootstrap_stage = [
            task for task in pending_states.values()
            if task.get("status") == "pending"
            and task_matches_worker(task, body.node_id)
            and bootstrap_stage_task_allowed(task, body.node_id)
        ]
        bootstrap_safe_blockers = {
            "heartbeat_stale",
            "canonical_runtime_stale",
            "untrusted_runtime_identity_conflict",
            "administrator_recovery_required",
            "desired_runtime_identity_mismatch",
            "desired_worker_version_mismatch",
            "desired_package_hash_mismatch",
            "desired_runtime_source_hash_mismatch",
        }
        normal_maintenance_allowed = not blockers.intersection(unsafe_blockers)
        bootstrap_maintenance_allowed = bool(
            pending_bootstrap and blockers.issubset(bootstrap_safe_blockers)
        )
        bootstrap_stage_claim_exception = bool(
            pending_bootstrap_stage
            and blockers.issubset(bootstrap_safe_blockers)
            and bootstrap_transport_observation_matches(body, body.node_id)
        )
        bootstrap_transport_claim_exception = bool(
            (pending_bootstrap or pending_bootstrap_stage)
            and blockers.issubset(bootstrap_safe_blockers)
            and bootstrap_transport_observation_matches(body, body.node_id)
        )
        if (
            (normal_maintenance_allowed and pending_updates)
            or bootstrap_maintenance_allowed
            or bootstrap_stage_claim_exception
            or bootstrap_transport_claim_exception
        ):
            maintenance_claim_exception = True
            maintenance_claim_reason = (
                "pending_bootstrap_stage_transport_recovery"
                if bootstrap_stage_claim_exception
                else
                "pending_bootstrap_transport_recovery"
                if bootstrap_transport_claim_exception
                else
                "pending_bootstrap_pointer_recovery"
                if bootstrap_maintenance_allowed
                else "pending_self_update_repairs_desired_identity_mismatch"
            )
    if body.node_id.startswith("local-") and not identity.get("ok") and not maintenance_claim_exception:
        return {
            "status": "no_task",
            "message": (
                "worker_dispatch_blocked"
                if identity.get("dispatch_blockers")
                else "worker_identity_quarantine"
            ),
            "identity_status": identity.get("identity_status"),
            "bound_hostname": identity.get("bound_hostname"),
            "current_hostname": identity.get("current_hostname"),
            "governance_mode": identity.get("governance_mode"),
            "can_claim_task": False,
            "dispatch_blockers": identity.get("dispatch_blockers") or [],
            "maintenance_claim_exception": False,
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }
    if maintenance_claim_exception:
        identity = dict(identity)
        identity["maintenance_claim_exception"] = True
        identity["maintenance_claim_reason"] = maintenance_claim_reason

    runtime = latest_node_record(body.node_id)
    runtime_generation_matches = bool(
        body.worker_generation
        and body.worker_generation == runtime.get("runtime_instance_id")
        and body.runtime_source_hash == runtime.get("runtime_source_hash")
    )
    if (
        body.node_id.startswith("local-")
        and not runtime_generation_matches
        and not (bootstrap_transport_claim_exception and bootstrap_transport_observation_matches(body, body.node_id))
    ):
        return {
            "status": "no_task",
            "message": "worker_runtime_generation_quarantine",
            "can_claim_task": False,
            "expected_worker_generation": runtime.get("runtime_instance_id", ""),
            "expected_runtime_source_hash": runtime.get("runtime_source_hash", ""),
        }

    desired_manifest = current_worker_manifest()
    worker_at_desired, desired_reason = worker_at_target_package(
        body.node_id,
        normalize_worker_version(
            desired_manifest.get("worker_version")
            or desired_manifest.get("current_worker_version")
            or ""
        ),
        str(desired_manifest.get("package_hash") or ""),
    )

    latest = latest_task_states()
    # Pick the next claimable task by governance priority, not by the first
    # historical ledger line. This prevents old daemon waterline tasks from
    # blocking self_update/manual/experiment work after a worker restarts.
    hot_lane = active_asset_hot_lane()

    def claim_sort_key(item):
        task_id, task = item
        params = task.get("params") or {}
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        hot_rank = 0 if task_protected_hot(task, hot_lane) else 1
        if task_type == "worker_self_update" and task_protected_hot(task, hot_lane):
            task_rank = -1
        elif task_type == "worker_state_reset":
            task_rank = 0
        elif task_type == "worker_self_update":
            task_rank = 1
        else:
            task_rank = 2
        source = params.get("task_source") or task.get("task_source") or "daemon"
        source_rank = {
            "manual": 0,
            "experiment": 1,
            "freqai": 1,
            "recovery": 2,
            "daemon": 3,
        }.get(str(source), 4)
        try:
            priority = int(task.get("priority") or params.get("priority") or 0)
        except (TypeError, ValueError):
            priority = 0
        created = task.get("created_at") or task.get("timestamp") or ""
        return (hot_rank, task_rank, -priority, source_rank, created, task_id)

    pending_candidates = sorted(
        (
            (task_id, task)
            for task_id, task in latest.items()
            if task.get("status") == "pending" and task_matches_worker(task, body.node_id)
        ),
        key=claim_sort_key,
    )

    blocked_candidate_gates = []
    for task_id, task in pending_candidates:
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        bootstrap_task = bootstrap_pointer_task_allowed(task, body.node_id)
        task_params = task.get("params") if isinstance(task.get("params"), dict) else {}
        task_risk_class = str(
            task.get("task_risk_class")
            or classify_task_risk(task_type, task_params)
        ).upper()
        candidate_gate = worker_claim_gate(body.node_id, task_risk_class, task_type)
        candidate_recovery_exception = bool(
            maintenance_claim_exception
            and (task_type in MAINTENANCE_TASK_TYPES or bootstrap_task)
        )
        if candidate_gate.get("decision") != "ALLOW" and not candidate_recovery_exception:
            blocked_candidate_gates.append({
                "task_id": task_id,
                "task_type": task_type,
                "task_risk_class": task_risk_class,
                "decision": candidate_gate.get("decision"),
                "blockers": candidate_gate.get("blockers") or [],
            })
            continue
        if not worker_at_desired and task_type not in MAINTENANCE_TASK_TYPES and not bootstrap_task:
            ensure_worker_upgrade_task(
                body.node_id,
                f"drain-first desired identity gate blocked non-maintenance claim: {desired_reason}",
            )
            continue
        if task_type == "worker_state_reset":
            task_event_id = task.get("stale_event_id") or (task.get("params") or {}).get("stale_event_id")
            if not state.get("state_stale") or (task_event_id and task_event_id != state.get("stale_event_id")):
                continue
        if state.get("state_stale") and task_type not in MAINTENANCE_TASK_TYPES:
            continue
        version_ok, version_reason = task_worker_version_state(task, body.node_id)
        capability_ok, capability_reason = task_capability_state(task, body.node_id)
        if not version_ok or not capability_ok:
            mark_task_need_worker_upgrade(task, body.node_id, version_reason if not version_ok else capability_reason)
            continue
        if not task_dependencies_met(task, latest):
            continue

        claim = claim_task_atomically(
            task_id,
            body.node_id,
            body.worker_generation,
        )
        if not claim:
            continue
        running = claim["task"]

        return {
            "status": "claimed",
            "task": {
                "task_id": running.get("task_id"),
                "task_type": running.get("task_type"),
                "task_risk_class": task_risk_class,
                "params": running.get("params", {}),
                "target_node": running.get("target_node") or running.get("params", {}).get("target_node"),
                "created_at": running.get("created_at") or running.get("timestamp"),
            },
            "claim_id": claim["claim_id"],
            "lease_token": claim["lease_token"],
            "worker_generation": claim["worker_generation"],
            "lease_expires_at": claim["lease_expires_at"],
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }
    return {
        "status": "no_task",
        "message": "No pending tasks available",
        "stale_tasks_reconciled": stale_tasks,
        "worker_state_stale": state.get("state_stale", False),
        "orphan_resets_archived": orphan_resets_archived,
        "blocked_candidate_gates": blocked_candidate_gates[:20],
    }