def worker_claim_gate(
    node_id: str,
    task_risk_class: str = "UNKNOWN",
    task_type: str = "",
) -> dict:
    """Recheck the shared runtime contract at the final task-claim hop."""
    if not node_id.startswith("local-"):
        return {"decision": "ALLOW", "dispatch_eligible": True, "blockers": []}
    return evaluate_worker_dispatch(
        node_id,
        require_idle=False,
        task_risk_class=task_risk_class,
        task_type=task_type,
    )