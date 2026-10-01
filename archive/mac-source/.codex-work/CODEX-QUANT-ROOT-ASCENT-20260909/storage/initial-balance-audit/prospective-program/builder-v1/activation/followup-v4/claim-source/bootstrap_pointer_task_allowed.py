def bootstrap_pointer_task_allowed(task: dict, node_id: str) -> bool:
    """Allow only the two-step SYSTEM WorkerHost release-pointer bridge.

    This is deliberately narrower than the normal maintenance whitelist. It
    cannot claim research work, credentials, or arbitrary config deployment
    while a desired identity mismatch is active.
    """
    if node_id != "local-01":
        return False
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    manifest = current_worker_manifest()
    version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or ""
    )
    package_hash = str(manifest.get("package_hash") or "").lower()
    source_hash = str(manifest.get("source_hash") or "").lower()
    manifest_hash = current_worker_manifest_identity_hash().lower()
    if params.get("bootstrap_self_update_staging") is True:
        return bool(
            task_type == "worker_self_update"
            and normalize_worker_version(params.get("target_worker_version")) == version
            and str(params.get("package_hash") or "").lower() == package_hash
            and str(params.get("source_hash") or "").lower() == source_hash
            and str(params.get("manifest_identity_hash") or "").lower() == manifest_hash
            and params.get("no_trading") is True
            and params.get("live_forbidden") is True
            and params.get("forward_forbidden") is True
            and params.get("dry_run_forbidden") is True
        )
    if params.get("bootstrap_pointer_activation") is not True:
        return False
    expected_release = (
        f"c:\\quant-fabric\\workers\\local-01\\work\\worker_releases\\V{version}"
    ).lower()
    if task_type == "config_file_deploy":
        target = str(
            params.get("file_path")
            or params.get("config_path")
            or params.get("target_path")
            or ""
        ).replace("/", "\\").lower()
        pointer = params.get("config_content")
        if target != r"c:\quant-fabric\workers\local-01\work\active_worker_release.json":
            return False
        if not isinstance(pointer, dict):
            return False
        return bool(
            pointer.get("schema_version") == "worker_active_release_pointer_v1"
            and str(pointer.get("release_dir") or "").rstrip("\\").lower() == expected_release
            and normalize_worker_version(pointer.get("worker_version")) == version
            and str(pointer.get("package_hash") or "").lower() == package_hash
            and str(pointer.get("source_hash") or "").lower() == source_hash
            and str(pointer.get("manifest_identity_hash") or "").lower() == manifest_hash
            and len(str(pointer.get("activation_nonce") or "")) >= 16
        )
    if task_type == "worker_supervisor_recovery_canary":
        pointer_task_id = str(params.get("pointer_task_id") or "")
        if not pointer_task_id:
            return False
        pointer_task = latest_task_states().get(pointer_task_id, {})
        if pointer_task.get("status") not in {"partial", "completed", "accepted"}:
            return False
        runtime_version = normalize_worker_version(
            latest_node_record(node_id).get("worker_version") or ""
        )
        bootstrap_version = normalize_worker_version(
            params.get("bootstrap_runtime_version") or ""
        )
        return bool(
            bootstrap_version
            and runtime_version == bootstrap_version
            and str(params.get("require_worker_version") or "")
            and normalize_worker_version(params.get("require_worker_version")) == bootstrap_version
        )
    return False