"""Minimal existing-dispatch D observation; never a heavy-write allowance."""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import time

MAX_RECORD = 512 * 1024
SUBMIT_RESERVE = 16 * 1024
MAX_RUNTIME_BYTES = 32 * 1024 * 1024
ROOT_KEYS = ("strategies", "data", "backtest_results", "evidence", "temp", "cache", "freqai", "hyperopt")
RUNTIME_ALLOWLIST = (
    r"C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe",
    r"C:\quant-fabric\freqtrade\freqtrade\freqtrade-stable\freqtrade\__init__.py")
OWNER_SHA = "96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out, "duplicate_metadata_key")
        out[key] = value
    return out


def read(path, limit=MAX_RECORD, deadline=None):
    path = Path(path)
    for part in [*reversed(path.parents), path]:
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
             "native_source_reparse_rejected")
        need(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "native_source_hardlink_rejected")
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "native_source_byte_bound")
    chunks, size = [], 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        need((before.st_dev, before.st_ino) == (opened.st_dev, opened.st_ino), "native_source_open_changed")
        while size < before.st_size:
            need(deadline is None or time.monotonic() < deadline, "native_source_time_bound")
            chunk = stream.read(min(65536, before.st_size - size))
            need(chunk, "native_source_truncated")
            chunks.append(chunk)
            size += len(chunk)
    after = path.stat()
    need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
         == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "native_source_read_changed")
    return b"".join(chunks)


DESCRIPTOR_MEMBER = "D_readonly_binding.local-01.json"
POLICY_MEMBER = "d_drive_storage_policy.readonly.json"
POLICY_SHA = "ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c"
PROJECT_ID = "CODEX-QUANT-ROOT-ASCENT-20260909"
BUNDLE_SCHEMA = "original_Worker_D_readonly_package_binding_v1"
READ_CLOSURE = ('local_worker_client.py', 'qf_d_readonly_bootstrap.py', 'qf_worker_lifecycle.py', 'qf_d_process_observation.py', 'qf_d_storage/__init__.py', 'qf_d_storage/consumer.py', 'qf_d_storage/storage_v2.py', 'qf_d_storage/sampler.py', 'qf_d_storage/checkpoint.py', 'qf_d_storage/shanghai_zone.py', 'qf_d_storage/tzdata-2026.4-py2.py3-none-any.whl', 'qf_active_state_results.py')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict_json(raw):
    def invalid_constant(value):
        raise ValueError("nonfinite_metadata")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)


def manifest_identity(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf-8"))


def package_materials(worker, task):
    """Consume original package installation plus exact claimed task pins, locally."""
    ref = task["params"].get("D_readonly_bundle_ref")
    need(type(ref) is dict and ref.get("schema") == BUNDLE_SCHEMA,
         "claimed_package_binding_required")
    for field in ("package_hash", "source_hash", "manifest_identity_hash"):
        need(type(ref.get(field)) is str and re.fullmatch("[0-9a-f]{64}", ref[field]),
             "package_pin_required")
    need(type(ref.get("worker_version")) is str
         and re.fullmatch(r"[0-9]+(?:[.][0-9]+){3}", ref["worker_version"]),
         "package_version_required")
    helper = Path(__file__).absolute()
    method = getattr(worker.execute_task, "__func__", worker.execute_task)
    executing_source = Path(method.__code__.co_filename).absolute()
    root = helper.parent
    need(helper.name == "qf_d_readonly_bootstrap.py"
         and executing_source == root / "local_worker_client.py",
         "executing_release_mismatch")
    need(worker._runtime_source_hash == ref["source_hash"]
         and worker._runtime_instance_id == task.get("worker_generation"),
         "running_source_or_generation_mismatch")
    deadline = time.monotonic() + 5
    manifest = strict_json(read(root / "worker_release_manifest.json", 256 * 1024, deadline))
    need(type(manifest) is dict and manifest_identity(manifest) == ref["manifest_identity_hash"],
         "installed_manifest_identity_mismatch")
    need(manifest.get("package_hash") == ref["package_hash"]
         and manifest.get("source_hash") == ref["source_hash"]
         and str(manifest.get("worker_version", "")).removeprefix("V") == ref["worker_version"],
         "installed_package_identity_mismatch")
    rows = manifest.get("files")
    need(type(rows) is list and 1 <= len(rows) <= 354, "installed_manifest_member_bound")
    members, folded = {}, set()
    for row in rows:
        need(type(row) is dict, "installed_manifest_member_invalid")
        name = row.get("path")
        need(type(name) is str and len(name) <= 200
             and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part)
                     and part not in {".", ".."} for part in name.split("/"))
             and name.casefold() not in folded, "installed_manifest_member_path_or_duplicate")
        folded.add(name.casefold())
        members[name] = row
    verified, budget = {}, 2 * 1024 * 1024
    for name in (*READ_CLOSURE, DESCRIPTOR_MEMBER, POLICY_MEMBER):
        row = members.get(name, {})
        size = row.get("size_bytes")
        need(type(size) is int and 0 <= size <= budget
             and type(row.get("sha256")) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
             "installed_read_closure_missing_or_bound")
        budget -= size
        raw = read(root / name, size, deadline)
        need(len(raw) == size and digest(raw) == row["sha256"],
             "installed_member_hash_changed")
        verified[name] = raw
    need(digest(verified["local_worker_client.py"]) == ref["source_hash"],
         "executing_source_hash_changed")
    for field, name in (("descriptor", DESCRIPTOR_MEMBER), ("policy", POLICY_MEMBER)):
        need(ref.get(field) == {"member": name, "sha256": digest(verified[name])},
             "claimed_material_reference_mismatch")
    descriptor = strict_json(verified[DESCRIPTOR_MEMBER])
    policy = strict_json(verified[POLICY_MEMBER])
    need(type(descriptor) is dict and type(policy) is dict
         and descriptor.get("schema") == "original_Worker_D_readonly_descriptor_v2"
         and descriptor.get("node_id") == worker.node_id == "local-01"
         and descriptor.get("project_id") == PROJECT_ID
         and descriptor.get("owner_source_sha256") == OWNER_SHA
         and descriptor.get("original_policy_reference") == ref["policy"]
         and digest(verified[POLICY_MEMBER]) == POLICY_SHA,
         "source_pinned_descriptor_or_policy_mismatch")
    proof = {"schema": BUNDLE_SCHEMA, "release_dir": str(root),
             "package_hash": ref["package_hash"], "source_hash": ref["source_hash"],
             "manifest_identity_hash": ref["manifest_identity_hash"],
             "descriptor": ref["descriptor"], "policy": ref["policy"],
             "verified_read_closure": list(verified),
             "global_config_ref_used": False, "network_or_config_write": False}
    if "scope_extension" in ref:
        name = "qf_d_scope_extension.py"
        row = members.get(name, {})
        size = row.get("size_bytes")
        need(type(size) is int and 0 < size <= 65536, "D_extension_module_bound")
        raw = read(root / name, size, deadline)
        need(len(raw) == size and digest(raw) == row.get("sha256"),
             "D_extension_module_changed")
        from qf_d_scope_extension import load
        from qf_d_storage.consumer import scope_identity
        proof["scope_extension"] = load(
            root, members, ref["scope_extension"], verified, read=read,
            deadline=deadline, scope_identity=scope_identity)
    return descriptor, policy, proof


def original_custody(worker, task):
    state = json.loads(read(worker._active_task_state_path), object_pairs_hook=unique)
    original = state.get("task") or {}
    context = worker._claim_context_for_task(task["task_id"])
    lock = worker._instance_lock_handle
    need(lock is not None and not lock.closed
         and worker.config.get("current_task") == task["task_id"]
         and original.get("task_id") == task["task_id"]
         and original.get("claim_id") == context.get("claim_id") == task.get("claim_id")
         and original.get("worker_generation") == context.get("worker_generation") == task.get("worker_generation")
         and original.get("lease_token") == context.get("lease_token") == task.get("lease_token")
         and bool(context.get("lease_token"))
         and state.get("phase") in {"CLAIMED", "RUNNING", "RUNNING_CHECKPOINT"},
         "actual_original_claim_and_instance_required")
    need(original.get("task_type") == task.get("task_type")
         and original.get("params") == task.get("params"), "actual_claimed_body_changed")
    expiry = datetime.fromisoformat(original["lease_expires_at"].replace("Z", "+00:00"))
    need(expiry.utcoffset() is not None and expiry > datetime.now(timezone.utc),
         "actual_original_lease_expired")
    return {key: original[key] for key in ("task_id", "claim_id", "worker_generation")}


def runtime_paths(paths):
    need(type(paths) is list and len(paths) <= 2 and all(type(value) is str for value in paths),
         "runtime_path_count_or_duplicate")
    need(len({str(PureWindowsPath(value)).casefold() for value in paths}) == len(paths),
         "runtime_path_count_or_duplicate")
    allowed = {str(PureWindowsPath(path)).casefold() for path in RUNTIME_ALLOWLIST}
    for value in paths:
        need(type(value) is str and len(value) <= 240
             and str(PureWindowsPath(value)).casefold() in allowed
             and ".." not in PureWindowsPath(value).parts, "arbitrary_C_runtime_path_forbidden")
    return paths


def runtime_observe_local(paths):
    paths = runtime_paths(paths)
    deadline, budget, rows = time.monotonic() + 2.5, MAX_RUNTIME_BYTES, []
    for path in paths:
        stage = 'STAT'
        try:
            # Reserve bytes before a potentially changed/failed read; failures
            # never replenish the aggregate diagnostic read allowance.
            size = Path(path).lstat().st_size
            need(size <= budget, "aggregate_runtime_byte_bound")
            budget -= size
            stage = 'READ'
            raw = read(path, size, deadline)
            item = {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                    "source": "actual_native_read_only_bytes_not_runtime_execution"}
            if PureWindowsPath(path).name == "__init__.py":
                need(len(raw) <= 65536, "version_source_bound")
                stage = 'PARSE_VERSION'
                tree = ast.parse(raw)
                versions = []
                for node in tree.body:
                    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__"
                                                           for t in node.targets):
                        value = ast.literal_eval(node.value)
                        need(isinstance(value, str) and re.fullmatch(r"[0-9]{4}[.][0-9]{1,2}[A-Za-z0-9.+-]{0,32}", value),
                             "version_literal_unknown")
                        versions.append(value)
                need(len(versions) <= 1, "ambiguous_runtime_version")
                item["literal_versions"] = versions
            rows.append(item)
        except (OSError, ValueError, SyntaxError, TypeError) as error:
            codes = {"aggregate_runtime_byte_bound", "version_source_bound",
                "version_literal_unknown", "ambiguous_runtime_version",
                "native_source_reparse_rejected", "native_source_hardlink_rejected",
                "native_source_byte_bound", "native_source_open_changed",
                "native_source_time_bound", "native_source_truncated", "native_source_read_changed"}
            code = str(error) if isinstance(error, ValueError) else None
            code = code if code in codes else "UNCLASSIFIED_NO_ERROR_TEXT"
            if isinstance(error, FileNotFoundError): code = "FILE_NOT_FOUND"
            elif isinstance(error, PermissionError): code = "ACCESS_DENIED"
            elif stage == "PARSE_VERSION" and isinstance(error, (ValueError, SyntaxError, TypeError)):
                code = "VERSION_PARSE_OR_LITERAL_UNPROVEN" if code == "UNCLASSIFIED_NO_ERROR_TEXT" else code
            rows.append({"path": path, "status": "UNKNOWN_NOT_INFERRED_FROM_FILENAME",
                "diagnostic_stage": stage, "diagnostic_code": code,
                "exception_class": type(error).__name__, "error_text_exported": False})
    return rows


def bounded_runtime_observation(paths, temp):
    paths = runtime_paths(paths)
    if not paths:
        return {"status": "NOT_REQUESTED", "records": []}
    try:
        env = {"SystemRoot": os.environ["SystemRoot"], "TEMP": temp, "TMP": temp, "TMPDIR": temp}
        child = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--runtime-child"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=0x08000000, env=env)
    except (OSError, KeyError):
        return {"status": "UNKNOWN_RUNTIME_CHILD_STARTUP", "records": []}
    try:
        raw, _ = child.communicate(json.dumps(paths).encode("ascii"), timeout=3)
        need(child.returncode == 0 and len(raw) <= 8192, "runtime_child_bound_or_failure")
        return {"status": "OBSERVED_NOT_RUNTIME_ACCEPTANCE", "records": json.loads(raw, object_pairs_hook=unique)}
    except subprocess.TimeoutExpired:
        child.kill()
        try:
            child.communicate(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        return {"status": "UNKNOWN_RUNTIME_CHILD_TIMEOUT", "records": [],
                "child_reaped": child.poll() is not None}
    except (ValueError, OSError, TypeError):
        return {"status": "UNKNOWN_RUNTIME_CHILD_RESULT", "records": []}


def result_fits_submission(worker, task, result):
    # Mirror the source-pinned original submit_result fields, using its pure
    # autonomy builder. The transport uses ensure_ascii=False; ASCII escaping
    # is a conservative upper bound for the same UTF-8 JSON body.
    encode = lambda value: json.dumps(value, ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(encode(result)) > MAX_RECORD - SUBMIT_RESERVE:
        return False
    details = worker._ensure_autonomy_result_fields(
        task["task_id"], result["status"], result["summary"], result["details"])
    payload = {"node_id": worker.node_id, "task_id": task["task_id"],
        "status": result["status"], "summary": result["summary"], "details": details,
        "claim_id": task.get("claim_id", ""), "lease_token": task.get("lease_token", ""),
        "worker_generation": task.get("worker_generation") or worker._runtime_instance_id}
    return len(encode(payload)) <= MAX_RECORD


STAGES = frozenset({
    'DISPATCH_IMPORT', 'CONTRACT', 'CUSTODY_INITIAL', 'PACKAGE_MATERIALS',
    'POLICY_ROOTS', 'STORAGE_IMPORT', 'SCOPE_IDENTITY', 'D_TEMP', 'RUNTIME_PATHS',
    'CUSTODY_PRE_SAMPLE', 'D_SAMPLE', 'PROCESS_SAMPLE', 'RUNTIME_SAMPLE',
    'CUSTODY_POST_SAMPLE', 'OBSERVATION_FRESHNESS', 'RESULT_BOUND', 'UNCLASSIFIED',
})
CLASSES = frozenset({'ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError',
                    'PermissionError', 'OSError', 'TimeoutError', 'KeyError',
                    'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError'})


def diagnostic_failure(stage, error, *, allowed_codes, native_sample_attempted):
    """Never format/export arbitrary exception args, traceback, paths or tokens."""
    stage = stage if stage in STAGES else 'UNCLASSIFIED'
    error_class = type(error).__name__
    error_class = error_class if error_class in CLASSES else 'OTHER'
    code = 'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'
    if type(error) is ValueError and len(error.args) == 1:
        candidate = error.args[0]
        if type(candidate) is str and candidate in allowed_codes:
            code = candidate
    return {'status': 'failed', 'summary': 'D_readonly_bootstrap_held',
            'details': {'failure_stage': stage, 'failure_reason': code,
                        'exception_class': error_class, 'error_text_exported': False,
                        'engine_started': False, 'admission_issued': False,
                        'native_sample_attempted': native_sample_attempted is True,
                        'automatic_retry': False}, 'evidence_count': 0}


FAILURE_CODES = frozenset(('D_process_probe_temp_required', 'ack_without_original_start', 'actual_D_temp_absent_no_C_fallback', 'actual_claimed_body_changed', 'actual_original_claim_and_instance_required', 'actual_original_lease_expired', 'aggregate_runtime_byte_bound', 'aliased_object_rejected', 'allocation_unknown', 'ambiguous_runtime_version', 'ambiguous_windows_root', 'arbitrary_C_runtime_path_forbidden', 'aware_timestamp_required', 'boundary_identity_changed', 'boundary_not_covered_by_original_writer_fence', 'boundary_original_missing', 'boundary_rollback', 'boundary_witness_mismatch', 'checkpoint_cas_conflict', 'checkpoint_hardlink_rejected', 'checkpoint_hash_mismatch', 'checkpoint_leaf_required', 'checkpoint_move_unknown', 'checkpoint_project_changed', 'checkpoint_read_changed', 'checkpoint_read_size', 'checkpoint_readback_failed', 'checkpoint_record_bound', 'checkpoint_reparse_rejected', 'checkpoint_scope_changed', 'checkpoint_task_bound', 'claim_changed_during_readonly_diagnostic', 'claimed_material_reference_mismatch', 'claimed_package_binding_required', 'combined_index_bound', 'committed_original_missing', 'controlled_root_not_directory', 'cross_volume_rejected', 'decision_sample_changed', 'deleted_object_rejected', 'depth_limit', 'diagnostic_complete_submission_bound', 'directory_empty_response', 'directory_name_truncated', 'directory_offset_invalid', 'directory_record_truncated', 'duplicate_checkpoint_key', 'duplicate_computation_intent', 'duplicate_metadata_key', 'entry_limit', 'entry_name_bound', 'executing_release_mismatch', 'executing_source_hash_changed', 'existing_D_process_probe_temp_required', 'explicit_native_child_only', 'explicit_original_D_readonly_no_model_contract_required', 'explicit_process_child_only', 'explicit_runtime_reader_only', 'external_index_shape', 'external_peak_understated', 'fixed_drive_required', 'fixed_v2_dependency_changed', 'handle_close_failed', 'handle_limit', 'hardlink_rejected', 'immutable_original_conflict', 'incomplete_boundary_sample', 'inconsistent_sample', 'input_fingerprint_required', 'input_index_bound', 'input_sha256_required', 'installed_manifest_identity_mismatch', 'installed_manifest_member_bound', 'installed_manifest_member_invalid', 'installed_manifest_member_path_or_duplicate', 'installed_member_hash_changed', 'installed_package_identity_mismatch', 'installed_read_closure_missing_or_bound', 'invalid_byte_measurement', 'invalid_capacity_evidence', 'invalid_counter', 'invalid_counters', 'invalid_entry_name', 'invalid_evidence_text', 'invalid_index_sha256', 'invalid_input_entry', 'invalid_input_index', 'invalid_project_root', 'invalid_project_roots', 'invalid_project_scope', 'invalid_request', 'invalid_sample', 'invalid_sample_age_bound', 'named_stream_allocation_not_qualified', 'native_Windows_required', 'native_child_failed_or_output_bound', 'native_observation_stale_or_future', 'native_process_observation_failed_or_oversized', 'native_process_observation_identity_changed', 'native_scope_hash_changed', 'native_source_byte_bound', 'native_source_hardlink_rejected', 'native_source_open_changed', 'native_source_read_changed', 'native_source_reparse_rejected', 'native_source_time_bound', 'native_source_truncated', 'native_windows_process_observation_required', 'native_windows_required', 'non_success_reservation_retained', 'nonfinite_metadata', 'nonincreasing_interval', 'object_changed_during_sample', 'original_D_temp_required', 'original_boundary_binding_required', 'original_consumer_scope_required', 'original_full_root_union_required', 'original_native_observation_owner_required', 'original_owner_guard_required', 'original_start_boundary_required', 'original_success_ack_identity_changed', 'original_success_ack_required', 'original_terminal_ack_required', 'original_terminal_identity_mismatch', 'original_worker_pid_required', 'overlapping_project_roots', 'package_pin_required', 'package_version_required', 'pending_changed', 'pending_peak_below_persistent_growth', 'pending_scope_changed', 'persistent_allocation_exceeds_volume_used', 'post_terminal_allocation_sample_required', 'process_observation_output_bound', 'relative_single_component_required', 'reparse_rejected', 'replayed_sample_identity', 'running_source_or_generation_mismatch', 'runtime_child_bound_or_failure', 'runtime_path_count_or_duplicate', 'runtime_reader_input_bound', 'runtime_reader_output_bound', 'same_boundary_original_conflict', 'sample_deadline', 'sample_scope_changed', 'sample_time_limit', 'sampler_existing_D_temp_required', 'sampler_temp_outside_original_D_scope', 'scope_changed', 'scope_input_limit', 'source_pinned_descriptor_or_policy_mismatch', 'stream_metadata_offset', 'stream_metadata_truncated', 'stream_metadata_unavailable', 'stream_metadata_unknown', 'success_ack_conflict', 'task_boundary_conflict', 'task_input_or_bounds_conflict', 'task_storage_not_qualified', 'terminal_conflict', 'terminal_sample_scope_changed', 'terminal_without_original_start', 'tzdata_changed_during_read', 'tzdata_hardlink', 'tzdata_member_hash', 'tzdata_member_shape', 'tzdata_open_changed', 'tzdata_reparse_or_symlink', 'tzdata_size', 'tzdata_wheel_hash', 'uncommitted_intent_requires_original_reconciliation', 'unknown_counter', 'unreconciled_checkpoint_intent', 'unsupported_volume', 'version_literal_unknown', 'version_source_bound', 'volume_bytes_unknown', 'volume_filesystem_unknown', 'volume_guid_unknown', 'volume_space_unknown'))


def run(worker, task):
    stage, native_sample_attempted = "CONTRACT", False
    try:
        need(os.name == "nt", "native_Windows_required")
        p = task.get("params", {})
        need(p.get("D_storage_readonly") == "worker_D_local_facts_r2"
             and all(p.get(key) is True for key in ("read_only", "no_model_call", "live_forbidden", "deploy_forbidden")),
             "explicit_original_D_readonly_no_model_contract_required")
        stage = 'CUSTODY_INITIAL'
        custody = original_custody(worker, task)
        stage = 'PACKAGE_MATERIALS'
        descriptor, policy, material_proof = package_materials(worker, task)
        stage = 'POLICY_ROOTS'
        roots = (policy.get("rules") or {}).get("L01_roots") or {}
        need(all(key in roots for key in ROOT_KEYS), "original_full_root_union_required")
        stage = 'STORAGE_IMPORT'
        from qf_d_storage import consumer as c, sampler
        from qf_d_storage.checkpoint import plain
        stage = 'SCOPE_IDENTITY'
        scope = {"project_id": descriptor["project_id"], "persistent_roots": [roots[key] for key in ROOT_KEYS],
                 "source": "original_D_policy:" + descriptor["original_policy_reference"]["sha256"]}
        scope_sha = c.scope_identity(scope)
        need(scope_sha == descriptor["scope_sha256"], "native_scope_hash_changed")
        extension = material_proof.get("scope_extension")
        if extension is not None:
            need(extension["base_scope"] == scope and extension["base_scope_sha256"] == scope_sha,
                 "D_extension_base_scope_changed")
            scope = extension["scope"]
            scope_sha = c.scope_identity(scope)
            need(scope_sha == extension["scope_sha256"], "D_extension_union_scope_changed")
        stage = 'D_TEMP'
        temp = roots["temp"]
        need(PureWindowsPath(temp).drive.upper() == "D:", "original_D_temp_required")
        plain(Path(temp))
        need(Path(temp).is_dir(), "actual_D_temp_absent_no_C_fallback")
        stage = 'RUNTIME_PATHS'
        paths = runtime_paths(descriptor.get("runtime_paths_to_observe", []))
        stage = 'CUSTODY_PRE_SAMPLE'
        original_custody(worker, task)
        stage = 'D_SAMPLE'
        native_sample_attempted = True
        sample = sampler.bounded_native_sample(scope, seconds=8, temp_directory=temp)
        stage = 'PROCESS_SAMPLE'
        from qf_d_process_observation import bounded_process_observation
        processes = bounded_process_observation(os.getpid(), temp)
        stage = 'RUNTIME_SAMPLE'
        runtime = bounded_runtime_observation(paths, temp)
        stage = 'CUSTODY_POST_SAMPLE'
        need(original_custody(worker, task) == custody, "claim_changed_during_readonly_diagnostic")
        stage = 'OBSERVATION_FRESHNESS'
        now = datetime.now(timezone.utc)
        for observation in (sample, processes):
            observed = datetime.fromisoformat(observation["observed_at"].replace("Z", "+00:00"))
            need(observed.utcoffset() is not None and 0 <= (now - observed).total_seconds() <= 300,
                 "native_observation_stale_or_future")
        stage = 'RESULT_BOUND'
        report = {"schema": "original_Worker_minimal_D_readonly_bootstrap_candidate",
            **custody, "observed_at": now.isoformat(), "scope_sha256": scope_sha,
            "installed_material_binding": material_proof,
            "full_original_scope": scope, "D_allocated_observation": sample,
            "process_observation": processes, "runtime_byte_observations": runtime,
            "first_window_status": "FIRST_WINDOW_UNPROVEN", "coherence_granted": False,
            "independent_writer_coverage": "UNKNOWN_NOT_PID_ABSENCE",
            "external_pending": None, "external_index": None,
            "engine_started": False, "new_task_or_lease": False, "SDK_or_model_construct": False,
            "admission_issued": False, "local_receipt_file_written": False}
        result = {"status": "success", "summary": "D_readonly_bootstrap_not_budget_or_runtime_acceptance",
                  "details": report, "evidence_count": 0}
        if not result_fits_submission(worker, task, result):
            report["D_allocated_observation"] = {
                key: value for key, value in sample.items() if key not in ("records", "gaps")}
            report["D_allocated_observation"].update(full_observation_sha256=hashlib.sha256(
                c.encoded(sample)).hexdigest(), full_metadata_records_returned=False)
        need(result_fits_submission(worker, task, result), "diagnostic_complete_submission_bound")
        return result
    except Exception as error:
        return diagnostic_failure(stage, error, allowed_codes=FAILURE_CODES,
                                  native_sample_attempted=native_sample_attempted)


if __name__ == "__main__":
    need(sys.argv[1:] == ["--runtime-child"], "explicit_runtime_reader_only")
    raw = sys.stdin.buffer.read(2049)
    need(len(raw) <= 2048, "runtime_reader_input_bound")
    out = json.dumps(runtime_observe_local(json.loads(raw)), ensure_ascii=True).encode("ascii")
    need(len(out) <= 8192, "runtime_reader_output_bound")
    sys.stdout.buffer.write(out)
