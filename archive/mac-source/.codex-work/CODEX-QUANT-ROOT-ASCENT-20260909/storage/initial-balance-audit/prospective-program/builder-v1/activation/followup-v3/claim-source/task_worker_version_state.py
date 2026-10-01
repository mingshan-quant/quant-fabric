def task_worker_version_state(task: dict, node_id: str) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    required = params.get("require_worker_version") or task.get("require_worker_version")
    if not required:
        return True, "version_not_required"
    current = latest_node_record(node_id).get("worker_version", "0.0.0")
    ok = parse_worker_version(current) >= parse_worker_version(required)
    return ok, f"worker_version current={current} required={required}"