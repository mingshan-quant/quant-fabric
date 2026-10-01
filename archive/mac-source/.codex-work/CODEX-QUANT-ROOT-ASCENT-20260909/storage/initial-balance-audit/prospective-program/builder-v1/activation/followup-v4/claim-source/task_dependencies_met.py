def task_dependencies_met(task: dict, states: dict[str, dict]) -> bool:
    params = task.get("params", {}) or {}
    deps = params.get("dependencies") or task.get("dependencies") or []
    if isinstance(deps, str):
        deps = [deps]
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    bridge_pointer = (
        task_type == "config_file_deploy"
        and params.get("bootstrap_pointer_activation") is True
        and params.get("allow_failed_stage_dependency") is True
    )
    bridge_supervisor = (
        task_type == "worker_supervisor_recovery_canary"
        and params.get("bootstrap_pointer_activation") is True
    )
    stage_task_id = str(params.get("stage_task_id") or "")
    pointer_task_id = str(params.get("pointer_task_id") or "")
    for dep in deps:
        dep_state = states.get(dep, {})
        if dep_state.get("status") in {"completed", "accepted"}:
            continue
        if bridge_supervisor and str(dep) == pointer_task_id and dep_state.get("status") == "partial":
            pointer_result = latest_result_for_task_light(str(dep), dep_state)
            pointer_details = pointer_result.get("details") if isinstance(pointer_result.get("details"), dict) else {}
            pointer_target = str(pointer_details.get("target_path") or "").replace("/", "\\").lower()
            pointer_before = str(pointer_details.get("sha256_before") or "").lower()
            pointer_after = str(pointer_details.get("sha256_after") or "").lower()
            pointer_failure = str(pointer_details.get("failure_reason") or "").lower()
            if (
                pointer_target == r"c:\quant-fabric\workers\local-01\work\active_worker_release.json"
                and pointer_details.get("backup_created") is True
                and len(pointer_before) == 64
                and len(pointer_after) == 64
                and pointer_before != pointer_after
                and pointer_failure == "config_deployed_with_preflight_warning_or_no_hash_change"
            ):
                continue
        if not (bridge_pointer and str(dep) == stage_task_id and dep_state.get("status") == "failed"):
            return False
        stage_params = dep_state.get("params") if isinstance(dep_state.get("params"), dict) else {}
        if dep_state.get("task_type") != "worker_self_update" or stage_params.get("bootstrap_self_update_staging") is not True:
            return False
        result = latest_result_for_task_light(str(dep), dep_state)
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        error = str(details.get("error") or result.get("summary") or "")
        if details.get("update_state") != "STAGE_FAILED" or "supervisor" not in error.lower():
            return False
    return True