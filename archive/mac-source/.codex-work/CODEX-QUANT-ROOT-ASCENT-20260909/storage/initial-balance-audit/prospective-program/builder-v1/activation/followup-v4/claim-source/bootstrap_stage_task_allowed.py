def bootstrap_stage_task_allowed(task: dict, node_id: str) -> bool:
    """Allow only the exact first leg of the v51/v52-to-v55 bootstrap bridge."""
    if node_id != "local-01":
        return False
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    if task_type != "worker_self_update" or params.get("bootstrap_self_update_staging") is not True:
        return False
    manifest = current_worker_manifest()
    desired_version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or ""
    )
    return bool(
        normalize_worker_version(params.get("target_worker_version") or "") == desired_version
        and str(params.get("package_hash") or "").lower() == str(manifest.get("package_hash") or "").lower()
        and str(params.get("source_hash") or "").lower() == str(manifest.get("source_hash") or "").lower()
        and str(params.get("manifest_identity_hash") or "").lower() == current_worker_manifest_identity_hash()
        and params.get("deploy_forbidden") is True
        and params.get("research_only") is True
        and params.get("no_trading") is True
    )