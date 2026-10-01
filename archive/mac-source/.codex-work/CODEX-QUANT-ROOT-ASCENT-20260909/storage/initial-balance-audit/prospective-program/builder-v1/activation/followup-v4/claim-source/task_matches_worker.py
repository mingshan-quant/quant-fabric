def task_matches_worker(task: dict, node_id: str) -> bool:
    target = task.get("target_node") or task.get("params", {}).get("target_node")
    return not target or target == node_id