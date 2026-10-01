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
from qf_research_artifact_transport import ArtifactDownloadError, download_atomic, transport_diagnostic

TASK_TYPE = "research_paired_calibration"
RECOVERY_TYPE = "research_paired_result_recovery"
CAPABILITY = "research_paired_calibration_v1"
SCHEMA = "qf_paired_execution_v1"
MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024  # Existing Hub structured-attestation parser bound.
HASH = re.compile(r"[0-9a-f]{64}\Z")
PREFLIGHT_SCHEMA = "qf_paired_live_preflight_v1"
PREFLIGHT_CAPABILITY = "paired_live_preflight_v1"
PREFLIGHT_VERSION = "1.1.23.118"
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}\Z")
SAFE_CODE = re.compile(r"[a-z][a-z0-9_]{0,95}\Z")


class ExecutionError(ValueError):
    def __init__(self, code):
        self.code = code if type(code) is str and SAFE_CODE.fullmatch(code) else "paired_check_rejected"
        super().__init__(self.code)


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


def _phase(diagnostic, name):
    if diagnostic is not None:
        diagnostic["phase"] = name


def validate_live_preflight_contract(task, base_url):
    """Pure grammar and unchanged-original-params proof; NOT canonical authority."""
    from urllib.parse import urlsplit
    require(type(task) is dict and task.get("task_type") == TASK_TYPE and
            task.get("target_node") == "local-01" and
            type(task.get("task_id")) is str and SAFE_ID.fullmatch(task["task_id"]),
            "preflight_task_identity")
    params = task.get("params")
    require(type(params) is dict, "preflight_params_object")
    marker = params.get("paired_live_preflight")
    require(type(marker) is dict and set(marker) == {
        "schema", "original_task_id", "original_params_sha256", "original_claim_id",
        "original_worker_generation", "original_worker_identity",
        "economic_execution_forbidden", "max_seconds"}, "preflight_marker_schema")
    require(marker["schema"] == PREFLIGHT_SCHEMA and marker["economic_execution_forbidden"] is True
            and type(marker["max_seconds"]) is int and marker["max_seconds"] == 120,
            "preflight_boundary")
    for key in ("original_task_id", "original_claim_id", "original_worker_generation"):
        require(type(marker[key]) is str and SAFE_ID.fullmatch(marker[key]), "preflight_original_identity")
    require(marker["original_task_id"] != task["task_id"], "preflight_task_not_original")
    require(type(marker["original_params_sha256"]) is str and HASH.fullmatch(marker["original_params_sha256"]),
            "preflight_original_params_hash")
    caps = task.get("required_capabilities")
    require(type(caps) is list and len(caps) == 2 and all(type(c) is str for c in caps) and
            set(caps) == {CAPABILITY, PREFLIGHT_CAPABILITY} and
            task.get("require_worker_version") == "V" + PREFLIGHT_VERSION, "preflight_worker_contract")
    for identity in (marker["original_worker_identity"], params.get("require_cashflow_worker_identity")):
        require(type(identity) is dict and set(identity) == {
            "version", "package_hash", "source_hash", "manifest_identity_hash"}, "preflight_identity_schema")
        require(type(identity["version"]) is str and re.fullmatch(r"1\.1\.23\.[0-9]{1,4}", identity["version"]),
                "preflight_identity_version")
        require(all(type(identity[k]) is str and HASH.fullmatch(identity[k]) for k in
                    ("package_hash", "source_hash", "manifest_identity_hash")), "preflight_identity_hash")
    require(params["require_cashflow_worker_identity"]["version"] == PREFLIGHT_VERSION, "preflight_requires_118")
    original = dict(params)
    original.pop("paired_live_preflight")
    original["require_cashflow_worker_identity"] = marker["original_worker_identity"]
    require(sha(canonical_bytes(original)) == marker["original_params_sha256"], "preflight_original_params_changed")
    source = params.get("paired_input")
    require(type(source) is dict and type(source.get("url")) is str and
            type(source.get("sha256")) is str and HASH.fullmatch(source["sha256"]), "preflight_private_source")
    url, base = urlsplit(source["url"]), urlsplit(base_url)
    require(url.scheme == base.scheme == "https" and url.netloc == base.netloc and
            not url.username and not url.password and not url.query and not url.fragment and
            re.fullmatch(r"/api/research-artifact/private/[0-9a-f]{64}/qf_research_artifact_" +
                         source["sha256"] + r"\.json", url.path), "preflight_private_origin")
    return params


def validate(worker, task, _diagnostic=None):
    _phase(_diagnostic, "active_claim")
    claim = active_claim(worker, task)
    _phase(_diagnostic, "governed_task_contract")
    params = task.get("params") or {}
    require(type(params) is dict, "paired_params_object")
    require(all(params.get(key) is True for key in
                ("research_only", "live_forbidden", "dry_run_forbidden")),
            "research_boundary_required")
    require(params.get("candidate_stage") == "discovery" and
            not params.get("oos_timerange") and
            params.get("independent_mechanism_increment") is False and
            params.get("evidence_authority_class") ==
            "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS", "development_only")
    require(type(task.get("required_capabilities")) is list and
            all(type(c) is str for c in task["required_capabilities"]) and
            CAPABILITY in task["required_capabilities"] and
            all(isinstance(params.get(k), str) and params[k] for k in
                ("research_program_id", "research_program_trial_id")),
            "governed_program_required")
    for key in ("research_program_sha256", "research_semantic_sha256"):
        require(bool(HASH.fullmatch(str(params.get(key, "")))), "program_hash_required")
    _phase(_diagnostic, "input_contract")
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
    _phase(_diagnostic, "runtime_identity")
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
    _phase(_diagnostic, "engine_identity")
    engine = Path(__file__).with_name("qf_paired_calibration.py")
    require(sha(read_bounded(engine, 256 * 1024, "paired_engine")) ==
            contract["engine_sha256"], "engine_hash_mismatch")
    return claim, params, source, contract, identity, engine


def _failure(task, code):
    return {"status": "failed", "task_id": task.get("task_id") if type(task) is dict else None,
            "summary": code, "evidence_count": 0,
            "details": {"failure_reason": code, "engine_started": False,
                        "economic_rerun": False}}


def diagnostic_context(worker, task):
    """Export typed identities and hashes only; never task/params/exception repr."""
    task = task if type(task) is dict else {}
    params = task.get("params") if type(task.get("params")) is dict else {}
    claim = getattr(worker, "_current_claim_context", None)
    claim = claim if type(claim) is dict else {}
    source = params.get("paired_input") if type(params.get("paired_input")) is dict else {}
    contract = params.get("paired_execution_contract") if type(params.get("paired_execution_contract")) is dict else {}
    secrets = [v for v in (claim.get("lease_token"), task.get("lease_token"),
               getattr(getattr(worker, "client", None), "token", None)) if type(v) is str and v]
    def digest(value):
        try:
            return sha(canonical_bytes(value))
        except (ValueError, TypeError, OverflowError, RecursionError):
            return None
    def typed(value, pattern=SAFE_ID):
        kind = type(value).__name__ if type(value) in (str, int, float, bool, dict, list, type(None)) else "unsupported"
        safe = type(value) is str and pattern.fullmatch(value) and not any(s in value for s in secrets)
        return {"type": kind, "value": value if safe else None, "sha256": digest(value)}
    projected = {k: task.get(k) for k in ("task_id", "task_type", "target_node", "created_at",
                 "task_risk_class", "required_capabilities", "require_worker_version",
                 "claim_id", "worker_generation")}
    projected["params_sha256"] = digest(params)
    try:
        receiver_file_sha = sha(read_bounded(Path(__file__), 256 * 1024, "paired_receiver_source"))
    except (OSError, ValueError):
        receiver_file_sha = None
    return {"schema": "qf_paired_safe_diagnostic_v1", "phase": "task_envelope", "check": None,
        "exception_class": None, "task_sha256": digest(projected), "params_sha256": digest(params),
        "task": {k: typed(task.get(k)) for k in ("task_id", "task_type", "target_node",
                    "require_worker_version", "claim_id", "worker_generation")},
        "claim": {k: typed(claim.get(k)) for k in ("task_id", "claim_id", "worker_generation")},
        "runtime": {"node": typed(getattr(worker, "node_id", None)),
                    "generation": typed(getattr(worker, "_runtime_instance_id", None)),
                    "source_hash": typed(getattr(worker, "_runtime_source_hash", None), HASH)},
        "required_runtime_sha256": digest(params.get("require_cashflow_worker_identity")),
        "input": {"identity_sha256": digest(source), "pins_sha256": digest(source.get("pins")),
                  "sha256": typed(source.get("sha256"), HASH), "url_sha256": digest(source.get("url")),
                  "bytes": source.get("bytes") if type(source.get("bytes")) is int else None},
        "engine_sha256": typed(contract.get("engine_sha256"), HASH),
        "receiver_file_sha256": receiver_file_sha,
        "lease_token_exported": False, "exception_text_exported": False}


def error_diagnostic(diagnostic, exc):
    result = dict(diagnostic)
    name = type(exc).__name__
    result["exception_class"] = name if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", name) else "Exception"
    code = getattr(exc, "code", None)
    detail = getattr(exc, "detail", None)
    if code is None and type(detail) is dict:
        code = detail.get("code")
    result["check"] = code if type(code) is str and SAFE_CODE.fullmatch(code) else {
        "FileNotFoundError": "required_file_missing", "PermissionError": "required_file_unreadable",
        "TimeoutError": "operation_timed_out", "KeyError": "required_field_missing",
        "TypeError": "invalid_field_type", "ValueError": "invalid_value"}.get(name, "operation_failed")
    if isinstance(exc, ArtifactDownloadError):
        result["transport"] = transport_diagnostic(detail)
    return result


def _custody_directory(worker, category, key):
    root = Path(worker.work_dir)
    directory = root / category / key
    for part in (directory, *directory.parents):
        require(not part.is_symlink() and not getattr(part, "is_junction", lambda: False)(), "diagnostic_custody_path")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _safe_upload(worker, task, path, evidence_type, *, remaining=10):
    """One bounded existing upload; no economic work or hidden upload retry loop."""
    try:
        require(remaining > 0, "preflight_delivery_deadline")
        active_claim(worker, task, task.get("task_type"))
        response = worker._upload_evidence_once(task["task_id"], str(path), evidence_type,
                                                timeout_seconds=min(10, remaining))
        raw = read_bounded(path, MAX_OUTPUT, "diagnostic_evidence")
        if confirmed_upload(response, raw):
            return {k: response[k] for k in ("status", "file_id", "content_sha256", "size_bytes")
                    if k in response}
    except Exception:
        pass
    return {"status": "UNCONFIRMED_PRESERVED_LOCALLY"}


def diagnostic_failure(worker, task, diagnostic, exc, summary, *, engine_started=False, remaining=10):
    result = _failure(task, summary)
    result["task_id"] = diagnostic["task"]["task_id"]["value"]
    result["details"].update(schema="qf_paired_preexecution_rejection_v1",
        diagnostic=error_diagnostic(diagnostic, exc), engine_started=engine_started,
        economic_authority_class="NON_ECONOMIC_DIAGNOSTIC", automatic_retry=False,
        next_action="bound_canonical_diagnostic_review_no_economic_retry")
    try:
        evidence = dict(result["details"])
        directory = _custody_directory(worker, "paired_diagnostics", sha(canonical_bytes(evidence)))
        path = immutable(directory / "evidence.json", evidence)
        result.update(evidence_file=str(path), evidence_count=1,
                      upload=_safe_upload(worker, task, path, "paired_preexecution_rejection", remaining=remaining))
        result["evidence_id"] = result["upload"].get("file_id", "")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        result["details"]["diagnostic_custody"] = "UNAVAILABLE_RESULT_CONTAINS_DIAGNOSTIC"
    return result


def original_custody_snapshot(worker, params, *, deadline, clock):
    """Hash only fixed known files; no parsing outcomes, listing, locking or writes."""
    contract, marker = params["paired_execution_contract"], params["paired_live_preflight"]
    key = sha(canonical_bytes(contract["allocation_id"]))
    directory = Path(worker.work_dir) / "paired_execution" / key
    names = {"binding.json": MAX_INPUT, "started.json": 8192, "pins.json": 8192,
             "engine-output.json.computing": 8192, "engine-output.json.completed": 8192,
             "engine-output.json": MAX_OUTPUT, "evidence.json": MAX_OUTPUT, "delivery.json": MAX_OUTPUT}
    original = dict(params)
    original.pop("paired_live_preflight")
    original["require_cashflow_worker_identity"] = marker["original_worker_identity"]
    mapping = {"version": "worker_version", "source_hash": "runtime_source_hash",
               "package_hash": "package_hash", "manifest_identity_hash": "manifest_identity_hash"}
    expected = {"schema": SCHEMA, "claim": {"task_id": marker["original_task_id"],
        "claim_id": marker["original_claim_id"], "worker_generation": marker["original_worker_generation"]},
        "input": original["paired_input"], "contract": contract,
        "params_sha256": marker["original_params_sha256"],
        "runtime_identity": {v: marker["original_worker_identity"][k] for k, v in mapping.items()}}
    report = {"schema": "qf_paired_original_custody_snapshot_v1", "allocation_directory_sha256": key,
        "expected_binding_sha256": sha(canonical_bytes(expected)), "directory": "UNKNOWN",
        "scope": "CURRENT_PREFLIGHT_INVOCATION_FIXED_FILES_ONLY", "content_parsed": False,
        "outcome_fields_read": False, "content_hashing_only": True, "original_modified": False,
        "absence_proves_never_executed": False, "execution_or_settlement_authorized": False,
        "files": {name: {"status": "NOT_INSPECTED"} for name in names}}
    def fingerprint(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)
    def linked(info):
        return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)
    def parents():
        identities = []
        for part in reversed((directory, *directory.parents)):
            info = part.lstat()
            require(not linked(info) and stat.S_ISDIR(info.st_mode), "snapshot_parent_type")
            identities.append((info.st_dev, info.st_ino))
        return identities
    try:
        initial = parents()
        report["directory"] = "DIRECTORY"
    except FileNotFoundError:
        report["directory"] = "ABSENT_PATH_AT_PROBE"
        return report
    except (OSError, ValueError):
        report["directory"] = "UNREADABLE_OR_UNSAFE_PATH"
        return report
    for name, limit in names.items():
        item = report["files"][name]
        try:
            require(clock() < deadline, "snapshot_time_limit")
            require(parents() == initial, "snapshot_directory_changed")
            path = directory / name
            info = path.lstat()
            if linked(info) or not stat.S_ISREG(info.st_mode):
                item.update(status="NOT_HASHED", file_type="LINK_OR_REPARSE" if linked(info) else "NON_REGULAR")
                continue
            item.update(file_type="REGULAR", size_bytes=info.st_size)
            require(0 <= info.st_size <= limit, "snapshot_size_limit")
            digest = hashlib.sha256()
            flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
            fd = os.open(path, flags)
            with os.fdopen(fd, "rb") as handle:
                require(fingerprint(os.fstat(handle.fileno())) == fingerprint(info), "snapshot_open_changed")
                remaining = info.st_size
                while remaining:
                    require(clock() < deadline, "snapshot_time_limit")
                    chunk = handle.read(min(65536, remaining))
                    require(bool(chunk), "snapshot_content_changed")
                    digest.update(chunk)
                    remaining -= len(chunk)
                require(fingerprint(os.fstat(handle.fileno())) == fingerprint(info), "snapshot_content_changed")
            require(parents() == initial and fingerprint(path.lstat()) == fingerprint(info), "snapshot_path_changed")
            item.update(status="HASHED_STABLE_DURING_READ", sha256=digest.hexdigest())
            if name == "binding.json":
                item["matches_expected_binding_bytes"] = item["sha256"] == report["expected_binding_sha256"]
        except FileNotFoundError:
            item.update(status="ABSENT_AT_PROBE")
        except (OSError, ValueError) as exc:
            item.update(status="UNCONFIRMED", check=getattr(exc, "code", "snapshot_io_unavailable"))
    try:
        require(parents() == initial, "snapshot_directory_changed")
    except (OSError, ValueError):
        report["directory"] = "CHANGED_OR_UNAVAILABLE_AFTER_PROBE"
        report["files"] = {name: {"status": "UNCONFIRMED_DIRECTORY_CHANGED"} for name in names}
    return report


def execute_live_preflight(worker, task, validated, diagnostic, start, clock):
    claim, params, source, contract, identity, engine = validated
    marker = params["paired_live_preflight"]
    deadline = start + marker["max_seconds"]
    _phase(diagnostic, "preflight_custody")
    binding = {"schema": PREFLIGHT_SCHEMA, "original": marker, "current_claim": claim,
               "task_sha256": diagnostic["task_sha256"], "params_sha256": diagnostic["params_sha256"],
               "input_sha256": source["sha256"], "pins_sha256": sha(canonical_bytes(source["pins"])),
               "engine_sha256": contract["engine_sha256"],
               "runtime_identity": {k: identity[k] for k in
                   ("worker_version", "runtime_source_hash", "package_hash", "manifest_identity_hash")}}
    directory = _custody_directory(worker, "paired_live_preflight", sha(canonical_bytes(binding)))
    binding_path = immutable(directory / "preflight-binding.json", binding)
    evidence_path = directory / "evidence.json"
    previous_raw = None
    previous = None
    if evidence_path.exists():
        previous_raw = read_bounded(evidence_path, MAX_OUTPUT, "preflight_original_evidence")
        for secret in (getattr(worker.client, "token", None), task.get("lease_token")):
            require(type(secret) is not str or not secret or secret.encode() not in previous_raw,
                    "preflight_evidence_secret_rejected")
        previous = parse(previous_raw)
        require(type(previous) is dict and previous_raw == canonical_bytes(previous) and
                previous.get("preflight_binding") == binding, "preflight_evidence_binding_mismatch")
    _phase(diagnostic, "private_input_auth")
    auth = input_download_auth(worker, source)
    require(bool(auth), "preflight_private_auth_required")
    input_path = directory / "input.json"
    cache_hit = input_path.exists()
    require(previous is None or cache_hit, "preflight_replay_input_missing")
    _phase(diagnostic, "private_input_download")
    require(deadline - clock() > 12, "preflight_input_deadline")
    transport = {"mode": "EXISTING_CUSTODY_REVERIFIED_NO_REQUEST", "cache_hit": True, "attempts": 0}
    if previous is not None:
        # This is the original receipt inside immutable bound evidence, not a
        # new observation. Current invocation activity is returned separately.
        transport = previous.get("transport")
        require(type(transport) is dict, "preflight_transport_receipt_missing")
        if transport.get("cache_hit") is True:
            require(transport == {"mode": "EXISTING_CUSTODY_REVERIFIED_NO_REQUEST",
                                  "cache_hit": True, "attempts": 0}, "preflight_transport_receipt_invalid")
        else:
            require(set(transport) == {"stage", "attempts", "events", "mode", "cache_hit",
                    "sha256", "bytes", "elapsed_seconds", "total_budget_seconds"} and
                    transport.get("mode") == "DOWNLOADED_VERIFIED" and transport.get("cache_hit") is False and
                    transport.get("stage") == "manifest" and transport.get("sha256") == source["sha256"] and
                    type(transport.get("bytes")) is int and transport["bytes"] == source["bytes"] and
                    type(transport.get("attempts")) is int and 1 <= transport["attempts"] <= 3 and
                    type(transport.get("events")) is list and len(transport["events"]) == transport["attempts"] and
                    all(type(event) is dict for event in transport["events"]) and
                    transport["events"][-1].get("ok") is True,
                    "preflight_transport_receipt_invalid")
            for field in ("elapsed_seconds", "total_budget_seconds"):
                require(type(transport[field]) in (int, float) and math.isfinite(transport[field]) and
                        0 <= transport[field] <= 120, "preflight_transport_receipt_time")
            require(0 < transport["total_budget_seconds"] <= 40, "preflight_transport_receipt_budget")
            event_keys = {"stage", "attempt", "phase", "max_attempts", "attempt_budget_seconds", "ok",
                "bytes", "observation", "family", "code", "transient", "errno", "winerror",
                "elapsed_seconds", "attempt_elapsed_seconds", "remaining_budget_seconds",
                "child_observation_available", "parent_integrity_verified", "activation_completed"}
            bool_keys = {"ok", "transient", "child_observation_available",
                         "parent_integrity_verified", "activation_completed"}
            for index, event in enumerate(transport["events"], 1):
                require(set(event) <= event_keys and event.get("stage") == "manifest" and
                        type(event.get("attempt")) is int and event["attempt"] == index and
                        type(event.get("max_attempts")) is int and event["max_attempts"] == 3,
                        "preflight_transport_event_invalid")
                projected = transport_diagnostic(event)
                for key, value in event.items():
                    if key in bool_keys:
                        valid = type(value) is bool
                    elif key.endswith("_seconds"):
                        valid = type(value) in (int, float) and math.isfinite(value) and projected.get(key) is not None
                    else:
                        valid = value == projected.get(key)
                    require(valid, "preflight_transport_event_projection")
                require(event.get("child_observation_available") is (event.get("observation") is not None),
                        "preflight_transport_event_observation")
    elif not cache_hit:
        transport = download_atomic(source["url"], input_path, source["sha256"], stage="manifest",
                        ca_file=worker.client.ca_file, user_agent="quant-fabric-worker/" + identity["worker_version"],
                        max_bytes=source["bytes"], total_seconds=min(40, deadline - clock() - 12), **auth)
    diagnostic["transport"] = transport_diagnostic(transport)
    _phase(diagnostic, "input_integrity")
    raw = read_bounded(input_path, MAX_INPUT, "paired_preflight_input")
    require(len(raw) == source["bytes"] and sha(raw) == source["sha256"], "preflight_input_integrity")
    _phase(diagnostic, "loaded_quality_engine")
    engine_raw = read_bounded(engine, 256 * 1024, "preflight_engine")
    require(sha(engine_raw) == contract["engine_sha256"], "preflight_engine_changed")
    # Compile the exact verified source, not a cached core or any CLI entrypoint.
    namespace = {"__file__": str(engine), "__name__": "_paired_live_quality_only"}
    exec(compile(engine_raw, str(engine), "exec"), namespace)
    _phase(diagnostic, "input_quality")
    require(deadline - clock() > 12, "preflight_quality_deadline")
    quality = namespace["validate_bundle"](raw, source["pins"], deadline_monotonic=deadline - 12)
    require(quality.get("no_economic_results_computed") is True, "preflight_quality_scope")
    _phase(diagnostic, "post_quality_identity")
    validate_live_preflight_contract(task, worker.client.base_url)
    current = validate(worker, task)
    require(current[0] == binding["current_claim"] and
            sha(canonical_bytes(current[1])) == binding["params_sha256"] and
            {k: current[4][k] for k in binding["runtime_identity"]} == binding["runtime_identity"] and
            diagnostic_context(worker, task)["task_sha256"] == binding["task_sha256"] and
            sha(read_bounded(engine, 256 * 1024, "preflight_engine")) == binding["engine_sha256"],
            "preflight_identity_changed")
    require(read_bounded(binding_path, MAX_INPUT, "preflight_binding") == canonical_bytes(binding) and
            read_bounded(input_path, MAX_INPUT, "paired_preflight_input") == raw, "preflight_custody_changed")
    _phase(diagnostic, "original_custody_read_only_snapshot")
    if previous is None:
        snapshot = original_custody_snapshot(worker, params, deadline=min(clock() + 5, deadline - 12), clock=clock)
    else:
        snapshot = previous.get("original_custody_snapshot")
        require(type(snapshot) is dict and snapshot.get("schema") == "qf_paired_original_custody_snapshot_v1" and
                snapshot.get("original_modified") is False and snapshot.get("outcome_fields_read") is False,
                "preflight_original_snapshot_invalid")
    require(clock() < deadline - 10, "preflight_completion_deadline")
    evidence = {"schema": "qf_paired_live_preflight_evidence_v1", "task_id": task["task_id"],
        "task_type": TASK_TYPE, "node_id": worker.node_id, "status_ok": True,
        "preflight_binding": binding, "quality": quality, "transport": transport,
        "diagnostic": {**diagnostic, "phase": "quality_complete", "check": "passed"},
        "loaded_engine_source_sha256": sha(engine_raw),
        "economic_authority_class": "NON_ECONOMIC_DIAGNOSTIC", "economic_execution_performed": False,
        "engine_started": False, "allocation_created": False, "reservation_created": False,
        "settlement_performed": False, "automatic_retry": False,
        "original_execution_custody_modified": False, "original_custody_snapshot": snapshot,
        "independent_mechanism_increment": False,
        "metering": {"execution_attempts": 0, "model_calls": 0, "external_paid_calls": 0,
                     "market_source_requests": 0}, "formal_acceptance": False}
    # Compare the entire reconstructed record, including current binding,
    # revalidated quality/engine and no-economic flags, before replay upload.
    require(previous_raw is None or previous_raw == canonical_bytes(evidence), "preflight_evidence_replay_conflict")
    path = immutable(evidence_path, evidence)
    _phase(diagnostic, "preflight_evidence_upload")
    upload = _safe_upload(worker, task, path, "paired_live_preflight", remaining=deadline - clock())
    confirmed = confirmed_upload(upload, read_bounded(path, MAX_OUTPUT, "preflight_evidence"))
    invocation = {"schema": "qf_paired_preflight_invocation_v1", "replayed_evidence": previous is not None,
                  "cache_hit": cache_hit, "fresh_download_observed": not cache_hit,
                  "download_attempts": 0 if cache_hit else transport["attempts"],
                  "evidence_sha256": sha(read_bounded(path, MAX_OUTPUT, "preflight_evidence")),
                  "scope": "THIS_INVOCATION_NOT_ORIGINAL_TRANSPORT_RECEIPT"}
    summary = ("paired live preflight bound evidence replay; no new GET; no economic execution" if previous is not None
               else "paired live preflight cached input quality-only; no fresh download; no economic execution" if cache_hit
               else "paired live preflight quality-only; no economic execution")
    return {"status": "success" if confirmed else "partial", "task_id": task["task_id"],
            "node_id": worker.node_id, "details": evidence, "evidence_count": 1,
            "preflight_invocation": invocation,
            "evidence_file": str(path), "evidence_id": upload.get("file_id", ""), "upload": upload,
            "summary": summary}


def recover(worker, task):
    """A new authenticated maintenance claim may return an old bound original.

    This path cannot spawn the evaluator, change its original claim, or fetch an
    input. The Hub separately verifies both canonical claims before consumption.
    """
    diagnostic = diagnostic_context(worker, task)
    try:
        _phase(diagnostic, "recovery_claim")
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
        _phase(diagnostic, "recovery_runtime_identity")
        current = worker._local_package_identity(force=True)
        expected = p.get("require_cashflow_worker_identity") or {}
        mapping = {"version": "worker_version", "source_hash": "runtime_source_hash",
                   "package_hash": "package_hash", "manifest_identity_hash": "manifest_identity_hash"}
        require(set(expected) == set(mapping) and current.get("identity_proven") is True and
                all(expected[k] == current.get(v) for k, v in mapping.items()) and
                task.get("require_worker_version") == "V" + expected["version"], "recovery_runtime_mismatch")
        _phase(diagnostic, "recovery_original_custody")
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
            _phase(diagnostic, "recovery_original_output")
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
    except Exception as exc:
        return diagnostic_failure(worker, task, diagnostic, exc, "original_result_recovery_failed_no_reexecution")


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
    diagnostic = diagnostic_context(worker, task)
    try:
        _phase(diagnostic, "task_envelope")
        require(type(task) is dict and type(task.get("params")) is dict, "paired_params_object")
        preflight = "paired_live_preflight" in task["params"]
        if preflight:
            _phase(diagnostic, "live_preflight_contract")
            validate_live_preflight_contract(task, worker.client.base_url)
        validated = validate(worker, task, diagnostic)
        claim, params, source, contract, identity, engine = validated
        if preflight:
            return execute_live_preflight(worker, task, validated, diagnostic, start, _clock)
    except Exception as exc:
        bounded = type(task) is dict and type(task.get("params")) is dict and "paired_live_preflight" in task["params"]
        return diagnostic_failure(worker, task, diagnostic, exc, "paired_pre_execution_contract_rejected",
                                  remaining=max(0, start + 120 - _clock()) if bounded else 10)
    key = sha(canonical_bytes(contract["allocation_id"]))
    directory = Path(worker.work_dir) / "paired_execution" / key
    try:
        _phase(diagnostic, "execution_custody")
        for part in (directory, *directory.parents):
            require(not part.is_symlink() and not getattr(part, "is_junction", lambda: False)(),
                    "paired_custody_path")
        directory.mkdir(parents=True, exist_ok=True)
        with allocation_lock(directory):
            return _execute_locked(worker, task, claim, params, source, contract, identity,
                                   engine, directory, start, _process, _clock)
    except (ExecutionError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        return diagnostic_failure(worker, task, diagnostic, exc, "paired_custody_rejected_no_retry",
                                  engine_started=None)


def _execute_locked(worker, task, claim, params, source, contract, identity,
                    engine, directory, start, _process, _clock):
    diagnostic = diagnostic_context(worker, task)
    _phase(diagnostic, "allocation_binding")
    binding = {"schema": SCHEMA, "claim": claim, "input": source,
               "contract": contract, "params_sha256": sha(canonical_bytes(params)),
               "runtime_identity": {k: identity[k] for k in
                    ("worker_version", "runtime_source_hash", "package_hash", "manifest_identity_hash")}}
    binding_path = directory / "binding.json"
    try:
        immutable(binding_path, binding)
    except (ExecutionError, OSError, ValueError) as exc:
        return diagnostic_failure(worker, task, diagnostic, exc, "allocation_already_bound_to_another_execution")
    if derived_record(directory / "evidence.json", binding) is not None:
        return _deliver(worker, task, directory, binding)
    if restore_evidence_from_delivery(directory, binding, worker, task):
        return _deliver(worker, task, directory, binding)
    started_path = directory / "started.json"
    if started_path.exists() and not (directory / "engine-output.json").exists():
        _phase(diagnostic, "original_output_recovery")
        return diagnostic_failure(worker, task, diagnostic, ExecutionError("original_output_missing_after_reservation"),
                                  "charged_attempt_interrupted_recover_original_only")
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
        except (ExecutionError, OSError, ValueError, KeyError, TypeError) as exc:
            _phase(diagnostic, "original_output_recovery")
            return diagnostic_failure(worker, task, diagnostic, exc, "original_atomic_result_invalid_no_reexecution")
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
        _phase(diagnostic, "private_input_download")
        remaining = deadline - _clock()
        require(remaining > 1, "deadline_before_fetch")
        evidence["transport"] = download_atomic(
            source["url"], input_path, source["sha256"], stage="manifest",
            ca_file=worker.client.ca_file, user_agent="quant-fabric-worker/" + identity["worker_version"],
            max_bytes=source["bytes"], total_seconds=min(180, remaining),
            **input_download_auth(worker, source))
        require(len(read_bounded(input_path, MAX_INPUT, "paired_input")) == source["bytes"],
                "input_byte_count_mismatch")
        _phase(diagnostic, "pre_spawn_claim")
        active_claim(worker, task)
        require(_clock() < deadline - 1, "deadline_before_execution")
        # Exclusive start survives process loss. Neither restart nor a new claim
        # may turn a charged partial attempt into another economic execution.
        _phase(diagnostic, "economic_reservation")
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
            _phase(diagnostic, "economic_engine")
            result = _process(command, cwd=engine.parent, env=environment, stdin=subprocess.DEVNULL,
                              stdout=stdout, stderr=stderr, timeout=max(0.1, deadline - _clock()))
        evidence["engine_started"] = bool(getattr(result, "started_pid", None))
        evidence["process_id"] = getattr(result, "started_pid", None)
        require(result.returncode == 0, "paired_engine_failed")
        require(_clock() <= deadline, "execution_deadline_exceeded")
        output, raw = verify_output(directory, binding)
        evidence.update(status_ok=True, result_status="success", paired_result=output,
                        result_sha256=sha(raw))
    except FileExistsError as exc:
        return diagnostic_failure(worker, task, diagnostic, exc, "charged_attempt_conflict_no_retry")
    except subprocess.TimeoutExpired as exc:
        evidence["failure_reason"] = "paired_execution_timeout_no_retry"
        evidence["engine_started"] = bool(getattr(exc, "started_pid", None))
        evidence["process_id"] = getattr(exc, "started_pid", None)
        evidence["diagnostic"] = error_diagnostic(diagnostic, exc)
    except (ExecutionError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        if getattr(exc, "started_pid", None):
            evidence.update(engine_started=True, process_id=exc.started_pid,
                            cleanup_status=getattr(exc, "cleanup_status", "UNKNOWN"))
        evidence["failure_reason"] = str(exc) if isinstance(exc, ExecutionError) else "paired_execution_failed_no_retry"
        evidence["failure_class"] = type(exc).__name__
        evidence["diagnostic"] = error_diagnostic(diagnostic, exc)
    evidence["metering"] = {"scope": "this_worker_attempt", "wall_seconds": max(0, _clock() - start),
                            "execution_attempts": int(evidence["engine_started"]),
                            "model_calls": 0, "external_paid_calls": 0,
                            "market_source_requests": 0, "input_bytes": source["bytes"],
                            "input_bytes_basis": "DECLARED_CONTRACT_NOT_TRANSFER_MEASUREMENT",
                            "cpu_seconds": (evidence.get("paired_result") or {}).get("metering", {}).get("cpu_seconds"),
                            "process_peak_memory_bytes": None}
    immutable(directory / "evidence.json", evidence)
    return _deliver(worker, task, directory, binding)
