def task_capability_state(task: dict, node_id: str) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    node = latest_node_record(node_id)
    task_type = task.get("task_type")
    supported = set(node.get("supported_task_types") or [])
    caps = set(node.get("capabilities") or [])
    required_caps = set(params.get("required_capabilities") or task.get("required_capabilities") or [])
    enforce = params.get("enforce_capabilities")
    if enforce is None:
        enforce = bool(params.get("require_worker_version") or required_caps)
    if supported and task_type not in supported:
        return False, f"task_type {task_type} not in supported_task_types"
    if required_caps and not required_caps.issubset(caps):
        return False, f"missing capabilities {sorted(required_caps - caps)}"
    if enforce and not supported:
        return False, "worker has not reported supported_task_types"
    return True, "capabilities_ok"