def bootstrap_transport_observation_matches(body, node_id: str) -> bool:
    """Trust only a fresh, self-consistent transport observation for stage-only repair."""
    node = latest_node_record(node_id)
    observation = node.get("latest_transport_observation")
    if not isinstance(observation, dict):
        return False
    observed_at = parse_iso(observation.get("timestamp") or "")
    if not observed_at:
        return False
    age = (datetime.now(timezone.utc) - observed_at).total_seconds()
    return bool(
        0 <= age <= HEARTBEAT_STALE_SECONDS
        and str(body.worker_generation or "") == str(observation.get("runtime_instance_id") or "")
        and str(body.runtime_source_hash or "") == str(observation.get("runtime_source_hash") or "")
        and str(observation.get("startup_owner") or "") == "task_scheduler_worker_host"
    )