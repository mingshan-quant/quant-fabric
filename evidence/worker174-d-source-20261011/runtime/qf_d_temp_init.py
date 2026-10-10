"""Explicit package-maintenance startup action, not an RO task or scheduler."""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import time

import qf_worker_lifecycle as custody
from qf_d_temp_native import Held, Native, TARGET, initialize, need

CONTRACT = "worker_fixed_D_temp_lifecycle_v1"
POLICY = "d_drive_storage_policy.readonly.json"
POLICY_SHA = "ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c"
OWNER_SHA = "96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2"
WORK = PureWindowsPath(r"C:\quant-fabric\workers\local-01\work")
SCOPE = {
    "contract": CONTRACT, "node_id": "local-01", "operation": "create_missing_directories_only",
    "target": TARGET, "policy_sha256": POLICY_SHA, "owner_source_sha256": OWNER_SHA,
    "read_only": False, "no_model_call": True, "no_shell": True,
    "global_temp_change": False, "research_admission": False,
    "max_created_directories": 4, "automatic_retry_after_intent": False,
    "lifecycle": "explicit_maintenance_release_after_original_update_ack",
}
CLOSURE = ("local_worker_client.py", "qf_d_temp_init.py", "qf_d_temp_native.py",
           "qf_worker_lifecycle.py", POLICY)
CODES = frozenset({
    "WINDOWS_REQUIRED", "EXPLICIT_SCOPE_REQUIRED", "NATIVE_INSTANCE_REQUIRED", "IDLE_STARTUP_REQUIRED",
    "ORIGINAL_WORK_REQUIRED", "EXECUTING_RELEASE_MISMATCH", "MANIFEST_IDENTITY_MISMATCH",
    "ACTIVATION_IDENTITY_MISMATCH", "PACKAGE_CLOSURE_INVALID", "PACKAGE_MEMBER_CHANGED",
    "POLICY_MISMATCH", "ACTIVATION_CHANGED", "ORIGINAL_HANDOFF_REQUIRED", "TIME_BOUND", "D_NOT_FIXED_LOCAL_VOLUME",
    "D_DEVICE_QUERY_FAILED", "D_ALIAS_OR_NETWORK_REJECTED", "VOLUME_ID_QUERY_FAILED",
    "VOLUME_ID_INVALID", "D_ALIASES_C_VOLUME", "D_MAPPING_CHANGED", "D_ROOT_OPEN_FAILED",
    "D_FILESYSTEM_QUERY_FAILED", "D_FILESYSTEM_UNSUPPORTED", "DIRECTORY_ATTRIBUTES_UNAVAILABLE",
    "NON_DIRECTORY_OR_REPARSE", "DIRECTORY_ID_UNAVAILABLE", "DIRECTORY_PATH_CHANGED",
    "FIXED_COMPONENT_REQUIRED", "CREATE_COLLISION", "DIRECTORY_CREATE_FAILED", "DIRECTORY_OPEN_FAILED",
    "DIRECTORY_DISPOSITION_UNKNOWN", "CROSS_VOLUME_REJECTED", "DIRECTORY_ID_CHANGED",
    "HANDLE_CLOSE_UNCONFIRMED", "JOURNAL_COLLISION_OR_UNREADABLE", "JOURNAL_WRITE_UNCONFIRMED",
})


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def identity(value):
    return sha(encoded(value)[:-1])


def release(worker):
    """Use existing authenticated activation pointer; do not invent a live lease."""
    need(os.name == "nt", "WINDOWS_REQUIRED")
    need(PureWindowsPath(str(worker.work_dir)) == WORK, "ORIGINAL_WORK_REQUIRED")
    lock = worker._instance_lock_handle
    need(worker.node_id == "local-01" and lock is not None and not lock.closed
         and worker._startup_owner == "task_scheduler_worker_host"
         and re.fullmatch(r"[0-9a-f]{32}", worker._runtime_instance_id or "") is not None,
         "NATIVE_INSTANCE_REQUIRED")
    need(not worker.config.get("current_task") and not worker._current_claim_context,
         "IDLE_STARTUP_REQUIRED")
    root = Path(__file__).absolute().parent
    method = getattr(worker.run, "__func__", worker.run)
    need(Path(method.__code__.co_filename).absolute() == root / "local_worker_client.py"
         and Path(custody.__file__).absolute().parent == root
         and Path(Native.root.__code__.co_filename).absolute() == root / "qf_d_temp_native.py"
         and WORK / "worker_releases" in PureWindowsPath(str(root)).parents,
         "EXECUTING_RELEASE_MISMATCH")
    pointer_path = worker.work_dir / "active_worker_release.json"
    manifest_path = root / "worker_release_manifest.json"
    pointer_raw = custody._read(pointer_path, 65536)
    manifest_raw = custody._read(manifest_path, 256 * 1024)
    pointer, manifest = custody._json(pointer_raw), custody._json(manifest_raw)
    # Absence is normal for all old releases; do not create even a journal.
    if isinstance(manifest, dict) and "d_temp_initialization" not in manifest:
        return None
    need(isinstance(manifest, dict) and encoded(manifest.get("d_temp_initialization")) == encoded(SCOPE),
         "EXPLICIT_SCOPE_REQUIRED")
    need(isinstance(pointer, dict) and pointer.get("manifest_identity_hash") == identity(manifest)
         == pointer.get("task_pinned_manifest_identity_hash"), "MANIFEST_IDENTITY_MISMATCH")
    need(pointer.get("schema_version") == "worker_active_release_pointer_v1"
         and pointer.get("status") in {"ACTIVATING", "ACTIVE_VERIFIED"}
         and pointer.get("node_id") == "local-01"
         and PureWindowsPath(pointer.get("release_dir", "")) == PureWindowsPath(str(root))
         and all(re.fullmatch(r"[0-9a-f]{64}", str(manifest.get(key, "")))
                 and pointer.get(key) == manifest[key] for key in ("source_hash", "package_hash"))
         and manifest["source_hash"] == worker._runtime_source_hash
         and str(pointer.get("worker_version", "")).removeprefix("V")
             == str(manifest.get("worker_version", "")).removeprefix("V")
         and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", str(pointer.get("task_id", "")))
         and re.fullmatch(r"[0-9a-f]{32}", str(pointer.get("activation_nonce", "")))
         and pointer["activation_nonce"] == worker._activation_nonce
         and bool(pointer.get("activated_at")), "ACTIVATION_IDENTITY_MISMATCH")
    state_path = worker._active_task_state_path
    state_raw = custody._read(state_path, 512 * 1024)
    state = custody._json(state_raw)
    prior_task = state.get("task") or {}
    prior_params = prior_task.get("params") or {}
    need(state.get("phase") == "HANDOFF_LAUNCHED"
         and state.get("node_id") == "local-01"
         and state.get("task_id") == prior_task.get("task_id") == pointer["task_id"]
         and prior_task.get("task_type") in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}
         and state.get("handoff", {}).get("ok") is True
         and state.get("handoff", {}).get("activation_nonce") == pointer["activation_nonce"]
         and prior_task.get("worker_generation") == pointer.get("previous_runtime_instance_id")
         and re.fullmatch(r"[0-9a-f]{32}", str(prior_task.get("worker_generation", "")))
         and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", str(prior_task.get("claim_id", "")))
         and isinstance(prior_task.get("lease_token"), str) and bool(prior_task["lease_token"])
         and all(prior_params.get(key) == pointer[key] for key in
                 ("package_hash", "source_hash", "manifest_identity_hash")), "ORIGINAL_HANDOFF_REQUIRED")
    rows = manifest.get("files")
    need(type(rows) is list and 1 <= len(rows) <= 256, "PACKAGE_CLOSURE_INVALID")
    members, folded = {}, set()
    for row in rows:
        need(type(row) is dict and type(row.get("path")) is str, "PACKAGE_CLOSURE_INVALID")
        name = row["path"]
        need(len(name) <= 240 and name.casefold() not in folded
             and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
                     for part in name.split("/")), "PACKAGE_CLOSURE_INVALID")
        folded.add(name.casefold())
        members[name] = row
    verified, deadline, total = {}, time.monotonic() + 5, 0
    for name in CLOSURE:
        row = members.get(name, {})
        size = row.get("size_bytes")
        need(type(size) is int and 0 < size <= 1024 * 1024
             and re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", ""))), "PACKAGE_CLOSURE_INVALID")
        total += size
        need(total <= 2 * 1024 * 1024 and time.monotonic() < deadline, "TIME_BOUND")
        raw = custody._read(root / name, size)
        need(len(raw) == size and sha(raw) == row["sha256"], "PACKAGE_MEMBER_CHANGED")
        verified[name] = raw
    need(sha(verified["local_worker_client.py"]) == manifest["source_hash"], "PACKAGE_MEMBER_CHANGED")
    policy = custody._json(verified[POLICY])
    need(sha(verified[POLICY]) == POLICY_SHA
         and policy.get("rules", {}).get("L01_roots", {}).get("temp") == TARGET, "POLICY_MISMATCH")
    proof = {"manifest_identity_hash": identity(manifest), "manifest_sha256": sha(manifest_raw),
             "source_hash": manifest["source_hash"], "package_hash": manifest["package_hash"],
             "policy_sha256": POLICY_SHA, "activation_pointer_sha256": sha(pointer_raw),
             "activation_task_id": pointer["task_id"], "activation_nonce": pointer["activation_nonce"],
             "original_handoff_sha256": sha(state_raw),
             "original_claim_id_sha256": sha(prior_task["claim_id"].encode()),
             "original_generation_sha256": sha(prior_task["worker_generation"].encode()),
             "worker_generation": worker._runtime_instance_id,
             "lease_basis": "ACKED_RELEASE_ACTIVATION_NOT_A_NEW_OR_LIVE_TASK_LEASE"}

    def unchanged():
        need(time.monotonic() < deadline, "TIME_BOUND")
        need(worker._instance_lock_handle is lock and not lock.closed
             and not worker.config.get("current_task") and not worker._current_claim_context
             and worker._runtime_instance_id == proof["worker_generation"]
             and worker._activation_nonce == proof["activation_nonce"]
             and worker._runtime_source_hash == proof["source_hash"], "NATIVE_INSTANCE_REQUIRED")
        need(custody._read(pointer_path, 65536) == pointer_raw
             and custody._read(manifest_path, 256 * 1024) == manifest_raw
             and custody._read(state_path, 512 * 1024) == state_raw, "ACTIVATION_CHANGED")
        for name in CLOSURE:
            need(custody._read(root / name, len(verified[name])) == verified[name], "PACKAGE_MEMBER_CHANGED")
    return proof, unchanged


def _create_only(path, value):
    raw = encoded(value)
    need(len(raw) <= 16384, "JOURNAL_WRITE_UNCONFIRMED")
    custody._plain(path)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    need(custody._read(path, 16384) == raw, "JOURNAL_WRITE_UNCONFIRMED")


def _run(worker, authenticate, factory):
    result = {"contract": CONTRACT, "status": "HELD", "code": "UNEXPECTED_FAILURE_REDACTED",
              "directory_ready": False, "read_only": False, "target": TARGET,
              "no_model_call": True, "network_calls": 0, "engine_started": False,
              "global_temp_modified": False, "automatic_retry": False,
              "research_admission": False, "baseline_status": "NOT_MEASURED_NOT_2GB_QUALIFICATION",
              "stage": "ACTIVATION", "directories": [], "cleanup": []}
    result_path = None
    try:
        binding = authenticate(worker)
        if binding is None:
            result.update(status="DISABLED", code="NO_EXPLICIT_MANIFEST_INTENT")
            return result
        proof, verify = binding
        result["activation"] = proof
        stem = "D_temp_init_" + proof["manifest_identity_hash"]
        intent_path = worker.work_dir / (stem + ".intent.json")
        candidate_result = worker.work_dir / (stem + ".result.json")
        result["stage"] = "INTENT"
        # An incomplete intent, malformed prior result or crash is UNKNOWN, not
        # a license to initialize again. Old objects are never cleaned on restart.
        for path in (intent_path, candidate_result):
            custody._plain(path)
            if path.exists():
                raw = custody._read(path, 16384)
                result.update(status="PRIOR_ATTEMPT", code="NO_AUTOMATIC_RETRY_OR_CURRENT_D_PROOF",
                              prior_record_sha256=sha(raw))
                return result
        verify()
        _create_only(intent_path, {"contract": CONTRACT, "state": "STARTED_UNKNOWN_UNTIL_RESULT",
                                  "target": TARGET, "activation": proof})
        result_path = candidate_result
        result["stage"] = "D_DIRECTORY_HANDLES"
        initialize(factory(), verify, result)
    except Exception as exc:
        result.update(status="HELD", directory_ready=False,
                      code=exc.code if isinstance(exc, Held) and exc.code in CODES
                      else "UNEXPECTED_FAILURE_REDACTED")
    if result_path is not None:
        try:
            _create_only(result_path, result)
        except Exception:
            result.update(status="HELD", code="JOURNAL_WRITE_UNCONFIRMED", directory_ready=False)
    return result


def run_startup(worker):
    """Called once by the original locked lifecycle; all failures are nonfatal."""
    return _run(worker, release, Native)


RECEIPT_FAILURE_CODES = frozenset({
    "RECEIPT_CONTRACT", "RECEIPT_RELEASE_IDENTITY", "RECEIPT_ACTIVATION_NONCE", "RECEIPT_ENUM",
    "RECEIPT_READINESS", "RECEIPT_IDENTIFIER", "RECEIPT_VOLUME", "RECEIPT_DIRECTORY_BOUND",
    "RECEIPT_DIRECTORY_ID", "RECEIPT_CLEANUP_BOUND", "RECEIPT_CLEANUP_ENUM", "RECEIPT_ATTEMPT_BOUND",
    "RECEIPT_ORIGINAL_WORK", "RECEIPT_INTENT_IDENTITY", "RECEIPT_ORPHAN_OR_IDENTITY_CONFLICT",
    "RECEIPT_FIXED_PARAMS", "RECEIPT_EXECUTING_MODULE", "RECEIPT_MANIFEST_SCOPE",
    "RECEIPT_MODULE_BOUND", "RECEIPT_MODULE_HASH", "RECEIPT_CLAIM_CHANGED",
    "RECEIPT_MANIFEST_CHANGED", "RECEIPT_EXPORT_BOUND",
})


def _safe_startup_record(value, proof, nonce):
    """Export only typed enums/IDs, never arbitrary record keys or raw state."""
    need(type(value) is dict and value.get("contract") == CONTRACT
         and value.get("target") == TARGET, "RECEIPT_CONTRACT")
    activation = value.get("activation") or {}
    for field in ("manifest_identity_hash", "source_hash", "package_hash"):
        need(activation.get(field) == proof[field], "RECEIPT_RELEASE_IDENTITY")
    need(activation.get("activation_nonce") == nonce
         and re.fullmatch(r"[0-9a-f]{32}", str(nonce)) is not None,
         "RECEIPT_ACTIVATION_NONCE")
    status, code, stage = value.get("status"), value.get("code"), value.get("stage")
    need(status in {"COMPLETED", "HELD"}
         and code in CODES | {"CREATED", "ALREADY_DIRECTORY", "UNEXPECTED_FAILURE_REDACTED"}
         and stage in {"ACTIVATION", "INTENT", "D_DIRECTORY_HANDLES"}, "RECEIPT_ENUM")
    ready = value.get("directory_ready")
    need(type(ready) is bool and (
        (status == "COMPLETED" and code in {"CREATED", "ALREADY_DIRECTORY"}
         and ready and stage == "D_DIRECTORY_HANDLES")
        or (status == "HELD" and code in CODES | {"UNEXPECTED_FAILURE_REDACTED"}
            and not ready)), "RECEIPT_READINESS")
    safe = {"startup_status": status, "startup_code": code, "startup_stage": stage,
            "startup_directory_ready": ready, "directories": [], "cleanup": []}
    for field in ("worker_generation",):
        item = activation.get(field)
        need(type(item) is str and re.fullmatch(r"[0-9a-f]{32}", item), "RECEIPT_IDENTIFIER")
        safe["startup_" + field] = item
    for field in ("original_handoff_sha256", "original_claim_id_sha256", "original_generation_sha256"):
        item = activation.get(field)
        need(type(item) is str and re.fullmatch(r"[0-9a-f]{64}", item), "RECEIPT_IDENTIFIER")
        safe[field] = item
    volume = value.get("volume")
    if volume is not None:
        need(type(volume) is dict and volume.get("filesystem") in {"NTFS", "ReFS"}
             and type(volume.get("volume_serial")) is int and 0 <= volume["volume_serial"] < 2 ** 64
             and re.fullmatch(r"[0-9a-f]{32}", str(volume.get("file_id", "")))
             and re.fullmatch(r"\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\", str(volume.get("volume_guid", ""))),
             "RECEIPT_VOLUME")
        safe["volume"] = {key: volume[key] for key in ("filesystem", "volume_serial", "file_id", "volume_guid")}
    directories = value.get("directories")
    need(type(directories) is list and len(directories) <= 4, "RECEIPT_DIRECTORY_BOUND")
    for expected_depth, row in enumerate(directories, 1):
        need(type(row) is dict and type(row.get("depth")) is int and row["depth"] == expected_depth
             and type(row.get("created")) is bool and type(row.get("volume_serial")) is int
             and 0 <= row["volume_serial"] < 2 ** 64
             and re.fullmatch(r"[0-9a-f]{32}", str(row.get("file_id", ""))), "RECEIPT_DIRECTORY_ID")
        safe["directories"].append({key: row[key] for key in ("depth", "created", "volume_serial", "file_id")})
    cleanup = value.get("cleanup")
    need(type(cleanup) is list and len(cleanup) <= 8, "RECEIPT_CLEANUP_BOUND")
    for row in cleanup:
        need(type(row) is dict and type(row.get("depth")) is int and 1 <= row["depth"] <= 4
             and row.get("outcome") in {"KEPT_NOT_EMPTY_OR_UNCONFIRMED", "DELETE_PENDING_SAME_EMPTY_OBJECT",
                 "KEPT_IDENTITY_OR_CLEANUP_UNKNOWN", "CLOSE_UNKNOWN"}, "RECEIPT_CLEANUP_ENUM")
        safe["cleanup"].append({key: row[key] for key in ("depth", "outcome")})
    for field in ("creation_attempts", "created_identity_unknown_kept"):
        rows = value.get(field, [])
        need(type(rows) is list and len(rows) <= 4
             and all(type(x) is int and 1 <= x <= 4 for x in rows), "RECEIPT_ATTEMPT_BOUND")
        safe[field] = list(rows)
    return safe


def _read_fixed_receipt(worker, proof):
    need(PureWindowsPath(str(worker.work_dir)) == WORK, "RECEIPT_ORIGINAL_WORK")
    stem = "D_temp_init_" + proof["manifest_identity_hash"]
    files, values = {}, {}
    for kind in ("intent", "result"):
        path = worker.work_dir / (stem + "." + kind + ".json")
        try:
            raw = custody._read(path, 16384)
        except FileNotFoundError:
            files[kind] = {"present": False}
            continue
        files[kind] = {"present": True, "bytes": len(raw), "sha256": sha(raw)}
        values[kind] = custody._json(raw)
    output = {"journal_files": files, "observation": "NO_JOURNAL", "startup_result": None}
    if "intent" in values:
        intent = values["intent"]
        activation = intent.get("activation") or {}
        need(intent.get("contract") == CONTRACT and intent.get("target") == TARGET
             and intent.get("state") == "STARTED_UNKNOWN_UNTIL_RESULT"
             and all(activation.get(k) == proof[k] for k in ("package_hash", "source_hash", "manifest_identity_hash"))
             and activation.get("activation_nonce") == worker._activation_nonce, "RECEIPT_INTENT_IDENTITY")
        output["observation"] = "INTENT_ONLY_UNKNOWN_NO_RETRY"
    if "result" in values:
        need("intent" in values and values["intent"].get("activation") == values["result"].get("activation"),
             "RECEIPT_ORPHAN_OR_IDENTITY_CONFLICT")
        output["startup_result"] = _safe_startup_record(values["result"], proof, worker._activation_nonce)
        output["observation"] = "HISTORICAL_STARTUP_RESULT"
    return output


def _canary_receipt_identity(worker, task_id, params):
    """Actual installed release/current canary claim, not future task parameters."""
    import qf_d_readonly_bootstrap as bootstrap
    need(PureWindowsPath(str(worker.work_dir)) == WORK, "RECEIPT_ORIGINAL_WORK")
    root = Path(__file__).absolute().parent
    method = getattr(worker._execute_worker_startup_governance_check, "__func__",
                     worker._execute_worker_startup_governance_check)
    need(Path(method.__code__.co_filename).absolute() == root / "local_worker_client.py"
         and Path(custody.__file__).absolute().parent == root
         and Path(bootstrap.__file__).absolute().parent == root,
         "RECEIPT_EXECUTING_MODULE")
    need(worker._active_task_state_path == worker.work_dir / "active_task_state.json",
         "RECEIPT_ORIGINAL_STATE")
    state = custody._json(custody._read(worker._active_task_state_path, 512 * 1024))
    task = state.get("task") or {}
    need(task.get("task_id") == task_id and task.get("params") == params
         and task.get("task_type") in {"worker_startup_governance_check", "startup_governance_check", "startup_check"},
         "RECEIPT_CURRENT_CANARY")
    claim = bootstrap.original_custody(worker, task)
    need(claim["worker_generation"] == worker._runtime_instance_id
         and re.fullmatch(r"[0-9a-f]{32}", str(worker._runtime_instance_id)), "RECEIPT_CURRENT_GENERATION")
    pointer_path = worker.work_dir / "active_worker_release.json"
    manifest_path = root / "worker_release_manifest.json"
    pointer_raw = custody._read(pointer_path, 65536)
    manifest_raw = custody._read(manifest_path, 256 * 1024)
    pointer, manifest = custody._json(pointer_raw), custody._json(manifest_raw)
    need(identity(manifest) == pointer.get("manifest_identity_hash") == pointer.get("task_pinned_manifest_identity_hash")
         and pointer.get("schema_version") == "worker_active_release_pointer_v1"
         and pointer.get("status") in {"ACTIVATING", "ACTIVE_VERIFIED"}
         and pointer.get("node_id") == worker.node_id == "local-01"
         and PureWindowsPath(str(pointer.get("release_dir", ""))) == PureWindowsPath(str(root))
         and pointer.get("activation_nonce") == worker._activation_nonce
         and re.fullmatch(r"[0-9a-f]{32}", str(worker._activation_nonce))
         and all(pointer.get(key) == manifest.get(key) and re.fullmatch(r"[0-9a-f]{64}", str(manifest.get(key, "")))
                 for key in ("source_hash", "package_hash"))
         and manifest.get("source_hash") == worker._runtime_source_hash,
         "RECEIPT_ACTUAL_RELEASE_IDENTITY")
    need(encoded(manifest.get("d_temp_initialization")) == encoded(SCOPE), "RECEIPT_MANIFEST_SCOPE")
    rows = manifest.get("files")
    need(type(rows) is list and 1 <= len(rows) <= 256, "RECEIPT_MODULE_BOUND")
    members = {}
    for row in rows:
        need(type(row) is dict and type(row.get("path")) is str
             and row["path"] not in members, "RECEIPT_MODULE_BOUND")
        members[row["path"]] = row
    total, deadline = 0, time.monotonic() + 5
    for name in (*CLOSURE, "qf_d_readonly_bootstrap.py"):
        row = members.get(name, {})
        size = row.get("size_bytes")
        need(type(size) is int and 0 < size <= 1024 * 1024, "RECEIPT_MODULE_BOUND")
        total += size
        need(total <= 2 * 1024 * 1024 and time.monotonic() < deadline, "RECEIPT_READ_BOUND")
        raw = custody._read(root / name, size)
        need(len(raw) == size and sha(raw) == row.get("sha256"), "RECEIPT_MODULE_HASH")
        if name == "local_worker_client.py":
            need(sha(raw) == worker._runtime_source_hash, "RECEIPT_MODULE_HASH")
        elif name == POLICY:
            need(sha(raw) == POLICY_SHA, "RECEIPT_MANIFEST_SCOPE")
    proof = {"manifest_identity_hash": identity(manifest), "source_hash": manifest["source_hash"],
             "package_hash": manifest["package_hash"], "worker_generation": claim["worker_generation"]}

    def unchanged():
        need(time.monotonic() < deadline, "RECEIPT_READ_BOUND")
        need(bootstrap.original_custody(worker, task) == claim
             and worker._runtime_instance_id == proof["worker_generation"], "RECEIPT_CLAIM_CHANGED")
        need(custody._read(pointer_path, 65536) == pointer_raw
             and custody._read(manifest_path, 256 * 1024) == manifest_raw, "RECEIPT_MANIFEST_CHANGED")
    return proof, unchanged


CANARY_RECEIPT_CODES = RECEIPT_FAILURE_CODES | frozenset({
    "RECEIPT_ORIGINAL_STATE", "RECEIPT_CURRENT_CANARY", "RECEIPT_CURRENT_GENERATION",
    "RECEIPT_ACTUAL_RELEASE_IDENTITY", "RECEIPT_READ_BOUND",
})


def project_canary_receipt(worker, task_id, params):
    """Small observational field only. Never initialize, upload or change verdict."""
    output = {"schema": "fixed_D_temp_canary_projection_v1", "status": "UNKNOWN",
              "code": "RECEIPT_NOT_OBSERVED", "read_only": True,
              "initialization_attempted_by_reader": False, "retry_attempted_by_reader": False,
              "current_D_ready": "NOT_ASSERTED", "business_day_qualified": False}
    stage = "ACTUAL_RELEASE_AND_CANARY_CLAIM"
    try:
        proof, unchanged = _canary_receipt_identity(worker, task_id, params)
        output["actual_release"] = proof
        stage = "FIXED_JOURNAL_READ"
        observation = _read_fixed_receipt(worker, proof)
        unchanged()
        output["journal_files"] = observation["journal_files"]
        output["observation"] = observation["observation"]
        startup = observation["startup_result"]
        if startup is None:
            output["code"] = observation["observation"]
        else:
            output.update(status=startup["startup_status"], code=startup["startup_code"],
                startup_stage=startup["startup_stage"], startup_directory_ready_then=startup["startup_directory_ready"],
                startup_worker_generation=startup["startup_worker_generation"],
                original_handoff_sha256=startup["original_handoff_sha256"],
                original_claim_id_sha256=startup["original_claim_id_sha256"],
                original_generation_sha256=startup["original_generation_sha256"])
        need(len(encoded(output)) <= 4096, "RECEIPT_EXPORT_BOUND")
    except Exception as exc:
        output.update(status="UNKNOWN", code=(exc.code if isinstance(exc, Held) and exc.code in CANARY_RECEIPT_CODES
                      else "RECEIPT_READ_HELD"), read_stage=stage)
        # No raw record, exception text, canary params, claim token or local state.
        for key in tuple(output):
            if key not in {"schema", "status", "code", "read_only", "initialization_attempted_by_reader",
                           "retry_attempted_by_reader", "current_D_ready", "business_day_qualified",
                           "actual_release", "read_stage"}:
                del output[key]
    return output
