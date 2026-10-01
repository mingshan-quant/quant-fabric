"""One charged paired development attempt over existing Worker custody/transport.

The Hub admits a hash-bound allocation and REOPEN. This receiver does not grant
either authority, accepts no engine command, and never fetches a market source.
"""
from datetime import datetime, timezone
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid

from qf_native_execution_artifact import read_bounded
from qf_research_cashflow import canonical_bytes, _unique_object, _invalid_constant
from qf_research_artifact_transport import download_atomic

TASK_TYPE = "research_paired_calibration"
RECOVERY_TYPE = "research_paired_result_recovery"
CAPABILITY = "research_paired_calibration_v1"
SCHEMA = "qf_paired_execution_v1"
MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024  # Existing Hub structured-attestation parser bound.
HASH = re.compile(r"[0-9a-f]{64}\Z")


class ExecutionError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise ExecutionError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def parse(raw):
    return json.loads(raw, object_pairs_hook=_unique_object,
                      parse_constant=_invalid_constant)


def immutable(path, value):
    raw = canonical_bytes(value)
    require(len(raw) <= MAX_OUTPUT, "custody_output_limit")
    temporary = path.with_name(path.name + ".partial-" + uuid.uuid4().hex)
    try:
        with temporary.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            require(read_bounded(path, MAX_OUTPUT, "paired_custody") == raw,
                    "immutable_custody_conflict")
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        temporary.unlink(missing_ok=True)
    return path


@contextmanager
def allocation_lock(directory):
    path = directory / ".custody.lock"
    require(not path.is_symlink(), "custody_lock_link")
    with path.open("a+b") as handle:
        require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "custody_lock_type")
        if os.name == "nt":
            import msvcrt
            if not handle.tell():
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


def derived_record(path, binding):
    """Called under allocation_lock; retain malformed derived bytes, never origins."""
    if not path.exists():
        return None
    require(path.name in {"evidence.json", "delivery.json"} and not path.is_symlink(),
            "derived_custody_path")
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= MAX_OUTPUT, "derived_custody_limit")
    with path.open("rb") as handle:
        raw = handle.read(MAX_OUTPUT + 1)
    after = path.stat()
    require((before.st_ino, before.st_size, before.st_mtime_ns) ==
            (after.st_ino, after.st_size, after.st_mtime_ns) and len(raw) == before.st_size,
            "derived_custody_changed")
    try:
        return parse(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        # The malformed receipt is not an original. Rebuild only when a fully
        # bound, completed original exists; no invented upload ACK or rerun.
        _, original = verify_output(path.parent, binding)
        quarantine = path.with_name(path.name + ".quarantine-" + sha(raw))
        try:
            os.link(path, quarantine, follow_symlinks=False)
        except FileExistsError:
            require(quarantine.read_bytes() == raw, "quarantine_conflict")
        require(path.read_bytes() == raw and quarantine.read_bytes() == raw,
                "quarantine_changed")
        correction = {"schema": "paired_derived_custody_correction_v1", "original_name": path.name,
                      "quarantine": quarantine.name, "sha256": sha(raw), "bytes": len(raw),
                      "validated_original_sha256": sha(original), "engine_reexecuted": False,
                      "classification": "MALFORMED_DERIVED_JSON_CAUSE_NOT_PROVEN"}
        immutable(path.with_name("correction-" + path.name + "-" + sha(raw) + ".json"), correction)
        path.unlink()
        return None


def input_download_auth(worker, source):
    """Use only the existing API client credential for explicit private inputs."""
    from urllib.parse import urlsplit

    require(worker._research_artifact_url_allowed(source["url"]), "artifact_origin_rejected")
    if not urlsplit(source["url"]).path.startswith("/api/research-artifact/private/"):
        return {}
    token = getattr(worker.client, "token", None)
    require(type(token) is str and bool(token), "private_input_credential_missing")
    return {"authorization": "Bearer " + token, "auth_origin": worker.client.base_url}


def active_claim(worker, task, task_type=TASK_TYPE):
    context = getattr(worker, "_current_claim_context", None)
    require(type(task) is dict and type(context) is dict,
            "active_claim_required")
    require(task.get("task_type") == task_type and
            task.get("target_node") == worker.node_id and
            task.get("task_id") == context.get("task_id") ==
            worker.config.get("current_task"), "active_task_mismatch")
    for key in ("claim_id", "lease_token", "worker_generation"):
        require(isinstance(context.get(key), str) and bool(context[key]) and
                task.get(key) == context[key], "active_claim_mismatch")
    require(context["worker_generation"] == worker._runtime_instance_id,
            "stale_generation")
    return {key: context[key] for key in ("task_id", "claim_id", "worker_generation")}


def validate(worker, task):
    claim = active_claim(worker, task)
    params = task.get("params") or {}
    require(all(params.get(key) is True for key in
                ("research_only", "live_forbidden", "dry_run_forbidden")),
            "research_boundary_required")
    require(params.get("candidate_stage") == "discovery" and
            not params.get("oos_timerange") and
            params.get("independent_mechanism_increment") is False and
            params.get("evidence_authority_class") ==
            "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS", "development_only")
    require(CAPABILITY in task.get("required_capabilities", []) and
            all(isinstance(params.get(k), str) and params[k] for k in
                ("research_program_id", "research_program_trial_id")),
            "governed_program_required")
    for key in ("research_program_sha256", "research_semantic_sha256"):
        require(bool(HASH.fullmatch(str(params.get(key, "")))), "program_hash_required")
    source = params.get("paired_input")
    contract = params.get("paired_execution_contract")
    require(type(source) is dict and set(source) ==
            {"url", "sha256", "bytes", "pins"}, "paired_input_schema")
    require(type(contract) is dict and set(contract) == {
        "schema", "engine_sha256", "allocation_id", "allocation_sha256",
        "reopen_sha256", "max_executions", "max_seconds", "concurrency",
        "model_calls", "external_paid", "automatic_retry"}, "paired_contract_schema")
    require(contract["schema"] == SCHEMA and
            isinstance(contract["allocation_id"], str) and
            1 <= len(contract["allocation_id"]) <= 160, "allocation_identity_required")
    pins = source["pins"]
    require(type(pins) is dict and set(pins) == {
        "bundle_sha256", "spec_sha256", "schedule_sha256", "cost_spec_sha256",
        "research_id", "semantic_sha256", "lineage_sha256", "consumer_node"}, "input_pins_schema")
    for key in pins:
        if key.endswith("sha256"):
            require(bool(HASH.fullmatch(str(pins[key]))), "input_hash_required")
        else:
            require(isinstance(pins[key], str) and 0 < len(pins[key]) <= 200, "input_identity_required")
    require(source["sha256"] == pins["bundle_sha256"] and pins["consumer_node"] == worker.node_id,
            "input_receiver_or_hash_mismatch")
    require(params["research_semantic_sha256"] == pins["semantic_sha256"],
            "task_input_semantic_mismatch")
    for key in ("engine_sha256", "allocation_sha256", "reopen_sha256"):
        require(bool(HASH.fullmatch(str(contract[key]))), "contract_hash_required")
    for key, expected in {"max_executions": 1, "concurrency": 1,
                          "model_calls": 0, "external_paid": 0}.items():
        require(type(contract[key]) is int and contract[key] == expected,
                "execution_budget_contract")
    require(contract["automatic_retry"] is False and
            type(contract["max_seconds"]) is int and
            60 <= contract["max_seconds"] <= 1800 and
            type(params.get("timeout_seconds")) is int and
            params["timeout_seconds"] == contract["max_seconds"], "execution_time_contract")
    require(type(source["bytes"]) is int and 0 < source["bytes"] <= MAX_INPUT,
            "input_size_contract")
    require(worker._research_artifact_url_allowed(source["url"]), "artifact_origin_rejected")
    identity = worker._local_package_identity(force=True)
    expected = params.get("require_cashflow_worker_identity") or {}
    require(set(expected) == {"version", "package_hash", "source_hash", "manifest_identity_hash"}
            and identity.get("identity_proven") is True, "runtime_identity_unproven")
    mapping = {"version": "worker_version", "source_hash": "runtime_source_hash",
               "package_hash": "package_hash", "manifest_identity_hash": "manifest_identity_hash"}
    require(all(expected[k] == identity.get(v) for k, v in mapping.items()),
            "runtime_identity_mismatch")
    require(task.get("require_worker_version") == "V" + expected["version"],
            "worker_version_contract")
    engine = Path(__file__).with_name("qf_paired_calibration.py")
    require(sha(read_bounded(engine, 256 * 1024, "paired_engine")) ==
            contract["engine_sha256"], "engine_hash_mismatch")
    return claim, params, source, contract, identity, engine


def _failure(task, code):
    return {"status": "failed", "task_id": task.get("task_id"),
            "summary": code, "evidence_count": 0,
            "details": {"failure_reason": code, "engine_started": False,
                        "economic_rerun": False}}


def recover(worker, task):
    """A new authenticated maintenance claim may return an old bound original.

    This path cannot spawn the evaluator, change its original claim, or fetch an
    input. The Hub separately verifies both canonical claims before consumption.
    """
    try:
        claim = active_claim(worker, task, RECOVERY_TYPE)
        p = task.get("params") or {}
        require(all(p.get(k) is True for k in ("research_only", "live_forbidden",
                "dry_run_forbidden", "external_fetch_forbidden", "economic_execution_forbidden")),
                "recovery_boundary_required")
        require(p.get("automatic_retry") is False and p.get("max_recoveries") == 1 and
                type(p.get("max_recoveries")) is int and p.get("timeout_seconds") == 180 and
                p.get("candidate_stage") == "discovery" and
                p.get("independent_mechanism_increment") is False and
                p.get("evidence_authority_class") == "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS" and
                CAPABILITY in task.get("required_capabilities", []), "recovery_contract_required")
        require(isinstance(p.get("paired_recovery_program_id"), str) and
                HASH.fullmatch(str(p.get("paired_recovery_program_sha256", ""))), "recovery_program_required")
        original = p.get("original_task")
        require(type(original) is dict and set(original) == {"task_id", "task_type", "target_node",
                "params", "require_worker_version", "required_capabilities", "claim_id", "worker_generation"}
                and original["task_type"] == TASK_TYPE and original["target_node"] == worker.node_id,
                "original_task_required")
        current = worker._local_package_identity(force=True)
        expected = p.get("require_cashflow_worker_identity") or {}
        mapping = {"version": "worker_version", "source_hash": "runtime_source_hash",
                   "package_hash": "package_hash", "manifest_identity_hash": "manifest_identity_hash"}
        require(set(expected) == set(mapping) and current.get("identity_proven") is True and
                all(expected[k] == current.get(v) for k, v in mapping.items()) and
                task.get("require_worker_version") == "V" + expected["version"], "recovery_runtime_mismatch")
        params = original["params"]
        contract = params["paired_execution_contract"]
        directory = Path(worker.work_dir) / "paired_execution" / sha(canonical_bytes(contract["allocation_id"]))
        for part in (directory, *directory.parents):
            require(not part.is_symlink() and not getattr(part, "is_junction", lambda: False)(),
                    "recovery_custody_path")
        require(directory.is_dir(), "original_custody_missing")
        with allocation_lock(directory):
            binding = parse(read_bounded(directory / "binding.json", MAX_INPUT, "original_binding"))
            original_identity = params["require_cashflow_worker_identity"]
            require(binding == {"schema": SCHEMA,
                "claim": {k: original[k] for k in ("task_id", "claim_id", "worker_generation")},
                "input": params["paired_input"], "contract": contract,
                "params_sha256": sha(canonical_bytes(params)),
                "runtime_identity": {v: original_identity[k] for k, v in mapping.items()}},
                "original_execution_binding_mismatch")
            require(sha(read_bounded(Path(__file__).with_name("qf_paired_calibration.py"),
                    256 * 1024, "recovery_engine")) == contract["engine_sha256"],
                    "original_engine_recovery_compatibility_gap")
            report, raw = verify_output(directory, binding)
            target = directory / ("recovery-" + sha(canonical_bytes(task["task_id"])))
            require(not target.is_symlink(), "recovery_target_link")
            target.mkdir(exist_ok=True)
            recovery_binding = {"claim": claim, "params_sha256": sha(canonical_bytes(p)),
                                "original_binding_sha256": sha(canonical_bytes(binding))}
            immutable(target / "binding.json", recovery_binding)
            evidence = {"schema": "qf_paired_result_recovery_evidence_v1", "task_id": task["task_id"],
                "task_type": RECOVERY_TYPE, "node_id": worker.node_id, "status_ok": True,
                "result_status": "success", "original_task_id": original["task_id"],
                "execution_binding": binding, "original_execution_binding": binding,
                "recovery_claim": claim, "paired_result": report, "result_sha256": sha(raw),
                "engine_started": False, "economic_execution_performed": False,
                "external_fetch_allowed": False, "automatic_retry": False,
                "independent_mechanism_increment": False,
                "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
                "metering": {"scope": "original_attempt_metering_in_paired_result", "wall_seconds": None,
                             "model_calls": 0, "external_paid_calls": 0, "market_source_requests": 0,
                             "execution_attempts": 0, "cpu_seconds": report["metering"]["cpu_seconds"]}}
            path = immutable(target / "evidence.json", evidence)
            body = read_bounded(path, MAX_OUTPUT, "recovery_evidence")
            upload = worker.upload_evidence(task["task_id"], str(path), RECOVERY_TYPE)
            if upload.get("status") == "skipped_duplicate":
                upload = worker._upload_evidence_once(task["task_id"], str(path), RECOVERY_TYPE)
            return {"task_id": task["task_id"], "node_id": worker.node_id,
                    "status": "success" if confirmed_upload(upload, body) else "partial",
                    "details": evidence, "upload": upload, "evidence_count": 1,
                    "evidence_id": upload.get("file_id") or upload.get("evidence_id", ""),
                    "summary": "original paired result recovery; no economic execution"}
    except (ExecutionError, OSError, ValueError, KeyError, TypeError, RuntimeError):
        return _failure(task, "original_result_recovery_failed_no_reexecution")


def verify_output(directory, binding):
    """Validate original completion identity without recalculating cashflows."""
    from qf_paired_calibration import validate_bundle, RESULT_SCHEMA, SEMANTICS
    source = binding["input"]
    input_raw = read_bounded(directory / "input.json", MAX_INPUT, "paired_input")
    quality = validate_bundle(input_raw, source["pins"], deadline_monotonic=time.monotonic() + 60)
    raw = read_bounded(directory / "engine-output.json", MAX_OUTPUT - 128 * 1024, "paired_result")
    report = parse(raw)
    require(type(report) is dict and set(report) == {
        "result", "result_sha256", "result_bytes", "metering", "execution_binding_sha256"},
            "result_envelope_schema")
    binding_sha = sha(canonical_bytes(binding))
    completion = parse(read_bounded(directory / "engine-output.json.completed", 8192, "engine_completion"))
    require(completion.get("schema") == "qf_paired_cli_completion_v1" and
            completion.get("output_sha256") == sha(raw) and type(completion.get("output_bytes")) is int and
            completion.get("output_bytes") == len(raw) and
            completion.get("execution_binding_sha256") == binding_sha and
            completion.get("input_sha256") == source["sha256"], "sealed_output_custody_mismatch")
    require(report.get("execution_binding_sha256") == binding_sha, "result_execution_binding")
    result = report["result"]
    require(type(result) is dict and result.get("schema") == RESULT_SCHEMA and
            result.get("classification") == "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS" and
            all(result.get(k) is False for k in ("formal_acceptance", "independent_mechanism_increment",
                                                "native_freqtrade_export", "live_execution")),
            "result_development_scope")
    quality["no_economic_results_computed"] = False
    require(result.get("quality") == quality, "result_input_identity_or_quality")
    require(result.get("execution_semantics") == parse(input_raw)["execution"] and
            result["execution_semantics"]["semantics"] == SEMANTICS, "result_execution_semantics")
    content = canonical_bytes(result)
    require(report["result_sha256"] == sha(content) and type(report["result_bytes"]) is int and
            report["result_bytes"] == len(content), "result_content_integrity")
    cases = result.get("cases")
    require(type(cases) is dict and set(cases) == {"base", "stress"}, "result_cost_cases")
    for case in cases.values():
        require(type(case) is dict and case.get("reconciled_exactly") is True and
                [e.get("event_id") for e in case.get("events", [])] == quality["event_ids"],
                "result_event_identity")
        for event in case["events"]:
            require(set(event.get("arms", {})) == set(quality["arms"]), "result_paired_arms")
    meter = report["metering"]
    require(type(meter) is dict and meter.get("scope") == "paired_cli_process_only" and
            meter.get("model_calls") == meter.get("market_source_requests") == 0 and
            meter.get("input_bytes") == len(input_raw), "result_metering_scope")
    for key in ("wall_seconds", "cpu_seconds"):
        require(type(meter.get(key)) in (str, int, float), "result_metering_type")
        value = float(meter[key])
        require(math.isfinite(value) and 0 <= value <= binding["contract"]["max_seconds"],
                "result_metering_domain")
    for key in ("started_at", "ended_at"):
        require(isinstance(meter.get(key), str), "result_execution_time_required")
    begin, end = (datetime.fromisoformat(meter[k]) for k in ("started_at", "ended_at"))
    require(begin.tzinfo is not None and end.tzinfo is not None and end >= begin,
            "result_execution_time_domain")
    marker = parse(read_bounded(directory / "engine-output.json.computing", 8192, "engine_start_marker"))
    reservation = parse(read_bounded(directory / "started.json", 8192, "charged_reservation"))
    pins_raw = read_bounded(directory / "pins.json", 8192, "task_pins")
    require(completion.get("pins_sha256") == sha(pins_raw), "completion_pins_binding")
    require(parse(pins_raw) == source["pins"] and marker.get("input_sha256") == source["sha256"] and
            marker.get("pins_sha256") == sha(pins_raw) and marker.get("started_at") == meter["started_at"],
            "atomic_completion_binding")
    require(marker.get("execution_binding_sha256") == binding_sha and
            reservation.get("binding_sha256") == binding_sha and reservation.get("execution_attempt") == 1,
            "result_charged_attempt_binding")
    return report, raw


def process_once(command, *, timeout, stdout, stderr, **kwargs):
    with subprocess.Popen(command, stdout=stdout, stderr=stderr, **kwargs) as child:
        try:
            return SimpleProcessResult(child.wait(timeout=timeout), child.pid)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            error = subprocess.TimeoutExpired(command, timeout)
            error.started_pid = child.pid
            raise error
        except (OSError, ValueError, RuntimeError) as error:
            error.started_pid = child.pid
            try:
                child.kill()
                child.wait(timeout=5)
                error.cleanup_status = "KILLED_AND_REAPED"
            except (OSError, subprocess.TimeoutExpired):
                error.cleanup_status = "CLEANUP_UNCONFIRMED"
            raise


class SimpleProcessResult:
    def __init__(self, returncode, pid):
        self.returncode, self.started_pid = returncode, pid


def confirmed_upload(upload, raw):
    if type(upload) is not dict:
        return False
    eid = upload.get("file_id") or upload.get("evidence_id")
    return (upload.get("status") == "stored" and isinstance(eid, str) and
            bool(eid) and eid != "duplicate_local" and
            upload.get("content_sha256") == sha(raw) and
            type(upload.get("size_bytes")) is int and upload["size_bytes"] == len(raw))


def validate_cached_delivery(response, evidence, raw, worker, task, path):
    require(type(response) is dict and response.get("task_id") == task["task_id"] and
            response.get("details") == evidence, "cached_delivery_binding")
    require(confirmed_upload(response.get("upload"), raw) and
            response.get("status") == evidence["result_status"], "cached_upload_receipt_invalid")
    receipt = response["upload"]
    require(response.get("evidence_id") == (receipt.get("file_id") or receipt.get("evidence_id")) and
            response.get("node_id") == worker.node_id and response.get("evidence_file") == str(path) and
            type(response.get("evidence_count")) is int and response["evidence_count"] == 1,
            "cached_delivery_outer_identity")


def restore_evidence_from_delivery(directory, binding, worker, task):
    """Restore exact received bytes when the confirmed delivery survived alone."""
    response = derived_record(directory / "delivery.json", binding)
    if response is None:
        return False
    require(type(response) is dict and type(response.get("details")) is dict, "surviving_delivery_schema")
    evidence = response["details"]
    report, raw = verify_output(directory, binding)
    require(evidence.get("schema") == "qf_paired_execution_evidence_v1" and
            evidence.get("task_id") == task["task_id"] and evidence.get("node_id") == worker.node_id and
            evidence.get("execution_binding") == binding and evidence.get("status_ok") is True and
            evidence.get("result_status") == "success" and evidence.get("paired_result") == report and
            evidence.get("result_sha256") == sha(raw), "surviving_delivery_original_binding")
    body = canonical_bytes(evidence)
    path = directory / "evidence.json"
    validate_cached_delivery(response, evidence, body, worker, task, path)
    immutable(path, evidence)
    return True


def _deliver(worker, task, directory, binding):
    evidence_path = directory / "evidence.json"
    evidence_raw = read_bounded(evidence_path, MAX_OUTPUT, "paired_evidence")
    evidence = parse(evidence_raw)
    require(type(evidence) is dict, "cached_evidence_object_required")
    require(evidence.get("execution_binding") == binding and evidence.get("task_id") == task["task_id"],
            "cached_evidence_binding")
    require(evidence.get("schema") == "qf_paired_execution_evidence_v1" and
            type(evidence.get("status_ok")) is bool and
            evidence.get("result_status") == ("success" if evidence["status_ok"] else "failed"),
            "cached_evidence_status")
    if evidence.get("status_ok") is True:
        report, raw = verify_output(directory, binding)
        require(evidence.get("paired_result") == report and evidence.get("result_sha256") == sha(raw),
                "cached_result_binding")
    response_path = directory / "delivery.json"
    response = derived_record(response_path, binding)
    if response is not None:
        validate_cached_delivery(response, evidence, evidence_raw, worker, task, evidence_path)
        return response
    try:
        upload = worker.upload_evidence(task["task_id"], str(evidence_path), TASK_TYPE)
        if upload.get("status") == "skipped_duplicate":
            upload = worker._upload_evidence_once(task["task_id"], str(evidence_path), TASK_TYPE)
    except (OSError, ValueError, RuntimeError):
        upload = {"status": "receipt_reconciliation_pending"}
    eid = upload.get("file_id") or upload.get("evidence_id")
    uploaded = confirmed_upload(upload, evidence_raw)
    result = {"status": evidence["result_status"] if uploaded else "partial",
              "task_id": task["task_id"], "node_id": worker.node_id,
              "evidence_file": str(evidence_path), "evidence_id": eid or "",
              "summary": TASK_TYPE + " " + evidence["result_status"],
              "details": evidence, "upload": upload, "evidence_count": 1}
    if uploaded:
        immutable(response_path, result)
    return result


def execute(worker, task, *, _process=process_once, _clock=time.monotonic):
    start = _clock()
    try:
        claim, params, source, contract, identity, engine = validate(worker, task)
    except (ExecutionError, OSError, ValueError, KeyError, TypeError):
        return _failure(task, "paired_pre_execution_contract_rejected")
    key = sha(canonical_bytes(contract["allocation_id"]))
    directory = Path(worker.work_dir) / "paired_execution" / key
    for part in (directory, *directory.parents):
        require(not part.is_symlink() and not getattr(part, "is_junction", lambda: False)(),
                "paired_custody_path")
    directory.mkdir(parents=True, exist_ok=True)
    with allocation_lock(directory):
        return _execute_locked(worker, task, claim, params, source, contract, identity,
                               engine, directory, start, _process, _clock)


def _execute_locked(worker, task, claim, params, source, contract, identity,
                    engine, directory, start, _process, _clock):
    binding = {"schema": SCHEMA, "claim": claim, "input": source,
               "contract": contract, "params_sha256": sha(canonical_bytes(params)),
               "runtime_identity": {k: identity[k] for k in
                    ("worker_version", "runtime_source_hash", "package_hash", "manifest_identity_hash")}}
    binding_path = directory / "binding.json"
    try:
        immutable(binding_path, binding)
    except (ExecutionError, OSError, ValueError):
        return _failure(task, "allocation_already_bound_to_another_execution")
    if derived_record(directory / "evidence.json", binding) is not None:
        return _deliver(worker, task, directory, binding)
    if restore_evidence_from_delivery(directory, binding, worker, task):
        return _deliver(worker, task, directory, binding)
    started_path = directory / "started.json"
    if started_path.exists() and not (directory / "engine-output.json").exists():
        return _failure(task, "charged_attempt_interrupted_recover_original_only")
    deadline = start + contract["max_seconds"]
    evidence = {"schema": "qf_paired_execution_evidence_v1", "task_id": task["task_id"],
                "task_type": TASK_TYPE, "node_id": worker.node_id, "created_at": now(),
                "execution_binding": binding, "status_ok": False, "result_status": "failed",
                "engine_started": False, "external_fetch_allowed": False,
                "reservation_created": started_path.exists(), "spawn_attempted": False,
                "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
                "independent_mechanism_increment": False, "next_action": "governed_research_program_review",
                "automatic_retry": False}
    input_path = directory / "input.json"
    output_path = directory / "engine-output.json"
    if started_path.exists():
        try:
            report, raw = verify_output(directory, binding)
        except (ExecutionError, OSError, ValueError, KeyError, TypeError):
            return _failure(task, "original_atomic_result_invalid_no_reexecution")
        evidence.update(status_ok=True, result_status="success", paired_result=report,
                        result_sha256=sha(raw), engine_started=True,
                        recovery="original_atomic_result_only_no_reexecution")
        evidence["metering"] = {"scope": "original_attempt_metering_in_paired_result",
                                "wall_seconds": None, "execution_attempts": 1,
                                "model_calls": 0, "external_paid_calls": 0,
                                "market_source_requests": 0, "input_bytes": source["bytes"],
                                "cpu_seconds": report["metering"]["cpu_seconds"],
                                "process_peak_memory_bytes": None}
        immutable(directory / "evidence.json", evidence)
        return _deliver(worker, task, directory, binding)
    try:
        remaining = deadline - _clock()
        require(remaining > 1, "deadline_before_fetch")
        evidence["transport"] = download_atomic(
            source["url"], input_path, source["sha256"], stage="manifest",
            ca_file=worker.client.ca_file, user_agent="quant-fabric-worker/" + identity["worker_version"],
            max_bytes=source["bytes"], total_seconds=min(180, remaining),
            **input_download_auth(worker, source))
        require(len(read_bounded(input_path, MAX_INPUT, "paired_input")) == source["bytes"],
                "input_byte_count_mismatch")
        active_claim(worker, task)
        require(_clock() < deadline - 1, "deadline_before_execution")
        # Exclusive start survives process loss. Neither restart nor a new claim
        # may turn a charged partial attempt into another economic execution.
        with started_path.open("xb") as handle:
            handle.write(canonical_bytes({"at": now(), "binding_sha256": sha(canonical_bytes(binding)),
                                          "execution_attempt": 1}))
            handle.flush()
            os.fsync(handle.fileno())
        evidence["reservation_created"] = True
        pins_path = immutable(directory / "pins.json", source["pins"])
        command = [sys.executable, "-B", str(engine), "--input", str(input_path),
                   "--input-sha256", source["sha256"], "--pins", str(pins_path),
                   "--execution-binding-sha256", sha(canonical_bytes(binding)),
                   "--output", str(output_path), "--timeout-seconds", str(max(1, int(deadline - _clock())))]
        environment = {key: value for key, value in os.environ.items()
                       if key in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL"}}
        environment["PYTHONNOUSERSITE"] = "1"
        with (directory / "engine-stdout.log").open("xb") as stdout, \
                (directory / "engine-stderr.log").open("xb") as stderr:
            evidence["spawn_attempted"] = True
            result = _process(command, cwd=engine.parent, env=environment, stdin=subprocess.DEVNULL,
                              stdout=stdout, stderr=stderr, timeout=max(0.1, deadline - _clock()))
        evidence["engine_started"] = bool(getattr(result, "started_pid", None))
        evidence["process_id"] = getattr(result, "started_pid", None)
        require(result.returncode == 0, "paired_engine_failed")
        require(_clock() <= deadline, "execution_deadline_exceeded")
        output, raw = verify_output(directory, binding)
        evidence.update(status_ok=True, result_status="success", paired_result=output,
                        result_sha256=sha(raw))
    except FileExistsError:
        return _failure(task, "charged_attempt_conflict_no_retry")
    except subprocess.TimeoutExpired as exc:
        evidence["failure_reason"] = "paired_execution_timeout_no_retry"
        evidence["engine_started"] = bool(getattr(exc, "started_pid", None))
        evidence["process_id"] = getattr(exc, "started_pid", None)
    except (ExecutionError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        if getattr(exc, "started_pid", None):
            evidence.update(engine_started=True, process_id=exc.started_pid,
                            cleanup_status=getattr(exc, "cleanup_status", "UNKNOWN"))
        evidence["failure_reason"] = str(exc) if isinstance(exc, ExecutionError) else "paired_execution_failed_no_retry"
        evidence["failure_class"] = type(exc).__name__
    evidence["metering"] = {"scope": "this_worker_attempt", "wall_seconds": max(0, _clock() - start),
                            "execution_attempts": int(evidence["engine_started"]),
                            "model_calls": 0, "external_paid_calls": 0,
                            "market_source_requests": 0, "input_bytes": source["bytes"],
                            "cpu_seconds": (evidence.get("paired_result") or {}).get("metering", {}).get("cpu_seconds"),
                            "process_peak_memory_bytes": None}
    immutable(directory / "evidence.json", evidence)
    return _deliver(worker, task, directory, binding)
