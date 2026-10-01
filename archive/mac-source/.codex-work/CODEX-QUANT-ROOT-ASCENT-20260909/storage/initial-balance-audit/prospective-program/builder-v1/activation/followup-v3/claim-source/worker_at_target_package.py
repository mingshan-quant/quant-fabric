def worker_at_target_package(node_id: str, target_version: str, target_hash: str) -> tuple[bool, str]:
    node = latest_node_record(node_id)
    current_version = normalize_worker_version(node.get("worker_version", ""))
    current_hash = str(node.get("package_hash") or "").strip()
    version_ok = bool(target_version) and current_version == normalize_worker_version(target_version)
    hash_ok = bool(target_hash) and current_hash == target_hash
    if version_ok and (hash_ok or not target_hash):
        return True, f"worker already at target version={current_version} package_hash_match={hash_ok}"
    return False, f"worker version/hash mismatch current={current_version}/{current_hash[:12]} target={target_version}/{target_hash[:12]}"