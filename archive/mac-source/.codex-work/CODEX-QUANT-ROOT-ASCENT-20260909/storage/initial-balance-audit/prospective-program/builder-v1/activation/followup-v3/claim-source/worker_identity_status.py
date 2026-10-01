def worker_identity_status(
    node_id: str,
    task_risk_class: str = "UNKNOWN",
) -> dict:
    """Evaluate node_id to hostname binding before task claim."""
    governance = worker_governance_record(node_id)
    node = latest_node_record(node_id)
    bound = str(
        governance.get("bound_hostname")
        or governance.get("real_hostname")
        or governance.get("hostname")
        or ""
    ).strip()
    current = str(node.get("hostname") or "").strip()
    mode = str(governance.get("governance_mode") or "unknown").strip()
    can_claim = governance.get("can_claim_task")
    if can_claim is None:
        can_claim = True
    dispatch_gate = worker_claim_gate(node_id, task_risk_class)
    dispatch_blockers = list(dispatch_gate.get("blockers") or [])
    governance_runtime_recovered = False
    if (
        can_claim is False
        and mode in {"enabled", "active"}
        and bound
        and current
        and bound == current
        and not dispatch_blockers
    ):
        desired = current_worker_manifest()
        desired_version = normalize_worker_version(
            desired.get("worker_version") or desired.get("current_worker_version") or ""
        )
        desired_package_hash = str(desired.get("package_hash") or "")
        desired_source_hash = str(desired.get("source_hash") or "")
        recovered, _ = worker_admin_recovery_proved(
            node_id,
            desired_version,
            desired_package_hash,
            desired_source_hash,
        )
        if recovered:
            can_claim = True
            governance_runtime_recovered = True
    if not governance:
        status = "governance_missing"
        ok = False
    elif mode not in {"enabled", "active"}:
        status = f"governance_{mode or 'disabled'}"
        ok = False
    elif bound and current and bound != current:
        status = "hostname_mismatch"
        ok = False
    elif not current:
        status = "current_hostname_unknown"
        ok = False
    elif dispatch_blockers:
        status = "administrator_recovery_required"
        ok = False
    elif not can_claim:
        status = "governance_claim_disabled"
        ok = False
    else:
        status = "matched"
        ok = True
    return {
        "ok": ok,
        "identity_status": status,
        "node_id": node_id,
        "bound_hostname": bound,
        "current_hostname": current,
        "governance_mode": mode,
        "can_claim_task": bool(can_claim and not dispatch_blockers),
        "dispatch_blockers": dispatch_blockers,
        "dispatch_gate": dispatch_gate,
        "governance_runtime_recovered": governance_runtime_recovered,
    }