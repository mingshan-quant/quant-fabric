"""Worker-local result custody and bounded release pointers, not a task handler.

Result holds leave the exact pending JSON (including original credentials) in
place. Existing _task_outbox_pending therefore still blocks a false ACK/handoff.
The flusher consumes hold markers; original Hub governance/maintenance consumes
their secret-free metadata. recover_held_result is an explicit maintenance-only
one-shot probe, never a timer or task-param action. Call only after authorized
Hub reconciliation of that ORIGINAL task/claim/generation, with its exact byte
hash. Only the ordinary authenticated /api/task/result ACK can settle it; a new
claim/token, local decision, or 409 never can. Archives are never deleted here.

Release history stores exact old bytes before replacing current. New current
pointers retain the v1 top-level WorkerHost contract and a hash/size-bound fixed
history reference, not recursive previous_release. Legacy nested JSON is stored
once; depth selectors preserve its old chain without copying it on each update.
No network, migration or recovery runs on module import. Native Windows ACLs,
power-loss durability and handoff still require controlled onsite verification.
Keep current/pending pointers, worker_release_history, the referenced installed
release trees, and results/result_conflicts with their pending originals in the
recovery set. Recover-QuantFabricWorker.ps1 copies these new metadata stores for
the existing fixed node layout; administrative recovery must exclude concurrent
writers. Normal writes rely on the existing single Worker/WorkerHost ownership.
The old Worker still writes the pointer when activating the first upgraded
package. Compaction occurs on a later handoff executed by this code, or explicit
hash-pinned migrate_active_pointer maintenance; packaging alone is not migration.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request

MAX_CURRENT_BYTES = 65536
MAX_HISTORY_BYTES = 64 * 1024 * 1024
MAX_RESULT_BYTES = 16 * 1024 * 1024
MAX_RESPONSE_BYTES = 16384
MAX_LEGACY_DEPTH = 900


class CustodyError(ValueError):
    pass


class ResultConflict(Exception):
    def __init__(self, reason):
        self.reason = reason
        self.code = 409
        super().__init__("deterministic_result_fence_conflict")


def _need(ok, reason):
    if not ok:
        raise CustodyError(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            _need(key not in result, "duplicate_json_key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _plain(path):
    for item in list(reversed(path.parents)) + [path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        _need(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
              "reparse_path_rejected")
        _need(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "hardlink_rejected")


def _key(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(path, limit):
    path = Path(path)
    _plain(path)
    before = path.lstat()
    _need(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "nonregular_or_oversized_file")
    with path.open("rb") as stream:
        _need(_key(os.fstat(stream.fileno())) == _key(before), "file_changed_during_open")
        raw = stream.read(limit + 1)
    _plain(path)
    _need(_key(before) == _key(path.lstat()) and len(raw) == before.st_size, "file_changed_during_read")
    return raw


def _sync_dir(path):
    if os.name != "nt":
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _atomic(path, raw):
    path = Path(path)
    _plain(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _plain(path.parent)
    temporary = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        fd = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _plain(path)
        os.replace(str(temporary), str(path))
        _sync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _immutable(path, raw):
    _plain(path)
    if path.exists():
        _need(_read(path, len(raw)) == raw, "immutable_bytes_conflict")
    else:
        _atomic(path, raw)


def _result_name(path):
    _need(re.fullmatch(r"pending_result_[A-Za-z0-9_.-]+_[0-9]{1,12}\.json", path.name) is not None,
          "unexpected_result_filename")


def read_result(path):
    _result_name(path)
    raw = _read(path, MAX_RESULT_BYTES)
    meta = _json(raw)
    _need(isinstance(meta, dict) and meta.get("kind") == "result" and isinstance(meta.get("payload"), dict),
          "invalid_result_metadata")
    payload = meta["payload"]
    _need(all(isinstance(payload.get(k), str) and payload[k] for k in ("task_id", "node_id")),
          "invalid_result_identity")
    _need(path.name.startswith("pending_result_" + payload["task_id"] + "_"), "result_filename_identity_mismatch")
    return raw, meta


def _hold_dir(path):
    _result_name(path)
    return path.parent / "result_conflicts" / _sha(path.name.encode("utf-8"))


def result_is_held(path):
    directory = _hold_dir(path)
    _plain(directory)
    # An interrupted preservation is also a hold, never permission to re-send.
    return directory.exists()


def hold_result(path, raw, reason, timestamp):
    _need(reason in _FENCE_REASONS, "unproven_result_conflict")
    _need(_read(path, MAX_RESULT_BYTES) == raw, "result_changed_before_hold")
    meta = _json(raw)
    payload = meta["payload"]
    directory = _hold_dir(path)
    _plain(directory)
    directory.mkdir(parents=True, exist_ok=True)
    _sync_dir(directory.parent)
    _immutable(directory / "original.json", raw)
    marker = {"schema": "worker_result_fence_hold_v1", "status": "HELD_NOT_ACCEPTED",
              "original_sha256": _sha(raw), "size_bytes": len(raw), "filename": path.name,
              "reason": reason, "held_at": timestamp,
              "identity": {k: payload[k] for k in ("task_id", "node_id", "claim_id", "worker_generation")},
              "credential_status": "SET" if payload.get("lease_token") else "MISSING",
              "consumer": "LocalWorker._flush_result_outbox; original Hub governance/authorized maintenance",
              "recovery": "explicit_original_identity_probe_after_authorized_hub_reconciliation"}
    marker_path = directory / "hold.json"
    if marker_path.exists():
        existing = _json(_read(marker_path, MAX_CURRENT_BYTES))
        _need(existing.get("original_sha256") == _sha(raw), "hold_identity_conflict")
    else:
        _immutable(marker_path, _encoded(marker))
    return {"status": "held_result_conflict", "original_sha256": _sha(raw), "accepted": False}


_FENCE_REASONS = {"claim_id_mismatch", "worker_generation_mismatch", "lease_token_mismatch"} | {
    "task_not_active:" + status for status in
    ("completed", "accepted", "failed", "partial", "stale_current_task", "superseded", "cancelled",
     "pending", "pending_activation", "blocked", "need_worker_upgrade")}


def post_result(client, payload):
    """Only safe result errors cross the shared retry/logger/heartbeat boundary."""
    try:
        return _post_result(client, payload)
    except ResultConflict as exc:
        error = (ResultConflict(exc.reason) if exc.reason in _FENCE_REASONS
                 else CustodyError("result_unclassified_conflict"))
    except HTTPError as exc:
        code = exc.code if type(exc.code) is int and 100 <= exc.code <= 599 else None
        error = HTTPError("/api/task/result", code, "result_http_failure", None, None)
        try:
            exc.close()
        except Exception:
            pass
    except (URLError, OSError, TimeoutError):
        error = URLError("result_transport_failure")
    except Exception:
        error = CustodyError("result_protocol_failure")
    # Raise outside the handler so the original exception/context is not carried
    # into retry logs, health metadata or an explicit recovery caller.
    raise error from None


def _post_result(client, payload):
    """Same pinned client.open/TLS/auth/endpoint; inspect bounded 409 details."""
    request = Request(client.base_url.rstrip("/") + "/api/task/result",
                      data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
                      headers={"Authorization": "Bearer " + client.token,
                               "Content-Type": "application/json", "Accept": "application/json"})
    try:
        response = client.open(request, timeout=client.default_timeout)
    except HTTPError as exc:
        if exc.code != 409:
            raise
        try:
            raw = exc.read(MAX_RESPONSE_BYTES + 1)
        finally:
            exc.close()
        detail = None
        try:
            if len(raw) <= MAX_RESPONSE_BYTES:
                body = _json(raw)
                detail = body.get("detail") if isinstance(body, dict) else None
        except (ValueError, TypeError, RecursionError):
            pass
        if (isinstance(detail, dict) and detail.get("error") == "stale_worker_generation_rejected"
                and detail.get("task_id") == payload.get("task_id")
                and detail.get("reason") in _FENCE_REASONS
                and all(isinstance(payload.get(k), str) and payload[k]
                        for k in ("node_id", "task_id", "claim_id", "worker_generation", "lease_token"))):
            raise ResultConflict(detail["reason"]) from None
        raise
    try:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        _need(len(raw) <= MAX_RESPONSE_BYTES, "result_response_oversized")
        reply = _json(raw)
    finally:
        response.close()
    require_result_ack(reply, payload)
    return reply


def require_result_ack(reply, payload):
    _need(isinstance(reply, dict) and reply.get("status") == "received"
          and reply.get("task_id") == payload.get("task_id"), "result_ack_not_proven")


def queue_result(directory, payload, error, timestamp):
    _need(re.fullmatch(r"[A-Za-z0-9_.-]+", str(payload.get("task_id", ""))) is not None,
          "invalid_result_task_id")
    raw = _encoded({"kind": "result", "payload": payload, "error": type(error).__name__,
                    "queued_at": timestamp, "attempts": 0})
    _need(len(raw) <= MAX_RESULT_BYTES, "result_too_large")
    directory.mkdir(parents=True, exist_ok=True)
    _plain(directory)
    stamp = int(time.time())
    for offset in range(1024):
        path = directory / ("pending_result_" + payload["task_id"] + "_" + str(stamp + offset) + ".json")
        if not path.exists() and not result_is_held(path):
            _immutable(path, raw)
            if isinstance(error, ResultConflict):
                hold_result(path, raw, error.reason, timestamp)
            return {"status": "queued_pending_result", "outbox_meta": str(path),
                    "task_id": payload["task_id"], "conflict_held": isinstance(error, ResultConflict)}
    raise CustodyError("result_queue_name_exhausted")


def record_retry(path, raw, meta, error, timestamp):
    _need(not result_is_held(path) and _read(path, MAX_RESULT_BYTES) == raw, "result_custody_changed")
    attempts = meta.get("attempts", 0)
    _need(type(attempts) is int and attempts >= 0, "invalid_retry_count")
    updated = dict(meta, attempts=attempts + 1, last_error=type(error).__name__, last_attempt_at=timestamp)
    updated_raw = _encoded(updated)
    _need(len(updated_raw) <= MAX_RESULT_BYTES, "result_too_large")
    _atomic(path, updated_raw)


def remove_acked_result(path, raw):
    _need(_read(path, MAX_RESULT_BYTES) == raw, "result_changed_before_ack_cleanup")
    path.unlink()
    _sync_dir(path.parent)


def recover_held_result(path, expected_sha256, client):
    """Explicit authorized maintenance only; one real ACK, never local force-accept."""
    directory = _hold_dir(path)
    raw = _read(directory / "original.json", MAX_RESULT_BYTES)
    marker = _json(_read(directory / "hold.json", MAX_CURRENT_BYTES))
    _need(_sha(raw) == expected_sha256 == marker.get("original_sha256"), "recovery_hash_mismatch")
    payload = _json(raw)["payload"]
    if path.exists():
        _need(_read(path, MAX_RESULT_BYTES) == raw, "recovery_current_bytes_mismatch")
    else:
        receipt = _json(_read(directory / "settled.json", MAX_CURRENT_BYTES))
        _need(receipt.get("original_sha256") == expected_sha256, "settlement_mismatch")
        return {"status": "already_settled", "accepted": True}
    reply = post_result(client, payload)
    _immutable(directory / "settled.json", _encoded({"status": "received", "task_id": payload["task_id"],
                                                    "original_sha256": expected_sha256}))
    remove_acked_result(path, raw)
    return {"status": "received", "accepted": True, "original_sha256": expected_sha256}


def _reference(raw, depth=0):
    return {"sha256": _sha(raw), "size_bytes": len(raw), "legacy_depth": depth}


def _validate_reference(ref):
    _need(isinstance(ref, dict) and set(ref) == {"sha256", "size_bytes", "legacy_depth"}
          and isinstance(ref["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]) is not None
          and type(ref["size_bytes"]) is int and 0 < ref["size_bytes"] <= MAX_HISTORY_BYTES
          and type(ref["legacy_depth"]) is int and 0 <= ref["legacy_depth"] <= MAX_LEGACY_DEPTH,
          "invalid_history_reference")


def _archive(work, raw):
    _need(len(raw) <= MAX_HISTORY_BYTES, "history_too_large")
    ref = _reference(raw)
    _immutable(work / "worker_release_history" / (ref["sha256"] + ".json"), raw)
    return ref


def _select(work, ref):
    _validate_reference(ref)
    raw = _read(work / "worker_release_history" / (ref["sha256"] + ".json"), ref["size_bytes"])
    _need(len(raw) == ref["size_bytes"] and _sha(raw) == ref["sha256"], "history_hash_mismatch")
    node = _json(raw)
    for _ in range(ref["legacy_depth"]):
        _need(isinstance(node, dict) and isinstance(node.get("previous_release"), dict), "history_depth_mismatch")
        node = node["previous_release"]
    _need(isinstance(node, dict) and node.get("release_dir"), "invalid_history_pointer")
    return node


def _compact(node, ref):
    _need(not ("previous_release" in node and "previous_release_ref" in node), "mixed_history_contract")
    result = dict(node)
    previous = result.pop("previous_release", None)
    if previous is not None:
        _need(isinstance(previous, dict), "invalid_legacy_history")
        parent = dict(ref, legacy_depth=ref["legacy_depth"] + 1)
        _validate_reference(parent)
        result["previous_release_ref"] = parent
    elif "previous_release_ref" in result:
        _validate_reference(result["previous_release_ref"])
    _need(len(_encoded(result)) <= MAX_CURRENT_BYTES, "current_pointer_too_large")
    return result


def migrate_active_pointer(work, expected_sha256):
    """Local migration with exact preimage check; no restart or activation."""
    path = work / "active_worker_release.json"
    raw = _read(path, MAX_HISTORY_BYTES)
    _need(_sha(raw) == expected_sha256, "pointer_preimage_mismatch")
    node = _json(raw)
    _need(isinstance(node, dict) and node.get("release_dir"), "invalid_active_pointer")
    if "previous_release_ref" in node:
        _select(work, node["previous_release_ref"])
    ref = _archive(work, raw)
    compact = _compact(node, ref)
    _need(_read(path, MAX_HISTORY_BYTES) == raw, "pointer_changed_before_migration")
    _atomic(path, _encoded(compact))
    return compact


def activate_pointer(work, pending, fallback, timestamp):
    path = work / "active_worker_release.json"
    _need(isinstance(pending, dict) and isinstance(pending.get("activation_nonce"), str)
          and pending["activation_nonce"] and "previous_release" not in pending
          and "previous_release_ref" not in pending, "invalid_pending_pointer")
    try:
        raw = _read(path, MAX_HISTORY_BYTES)
    except FileNotFoundError:
        raw = None
    previous_raw = raw if raw is not None else _encoded(fallback)
    previous = _json(previous_raw)
    _need(isinstance(previous, dict) and previous.get("release_dir"), "invalid_previous_pointer")
    if previous.get("activation_nonce") == pending["activation_nonce"]:
        _need(all(previous.get(k) == pending.get(k) for k in
                  ("node_id", "release_dir", "source_hash", "package_hash", "manifest_identity_hash",
                   "task_pinned_manifest_identity_hash", "task_id")), "activation_nonce_identity_conflict")
        if "previous_release" in previous:
            ref = _archive(work, previous_raw)
            previous = _compact(previous, ref)
            _select(work, previous["previous_release_ref"])
            _need(_read(path, MAX_HISTORY_BYTES) == raw, "pointer_changed_before_migration")
            _atomic(path, _encoded(previous))
        _select(work, previous["previous_release_ref"])
        return previous
    if "previous_release_ref" in previous:
        _select(work, previous["previous_release_ref"])
    ref = _archive(work, previous_raw)
    active = dict(pending, schema_version="worker_active_release_pointer_v1", status="ACTIVATING",
                  activated_at=timestamp, previous_release_ref=ref)
    encoded = _encoded(active)
    _need(len(encoded) <= MAX_CURRENT_BYTES, "current_pointer_too_large")
    if raw is not None:
        _need(_read(path, MAX_HISTORY_BYTES) == raw, "pointer_changed_before_activation")
    else:
        _need(not path.exists(), "pointer_appeared_before_activation")
    _atomic(path, encoded)
    return active


def rollback_pointer(work, expected_sha256):
    path = work / "active_worker_release.json"
    raw = _read(path, MAX_CURRENT_BYTES)
    _need(_sha(raw) == expected_sha256, "rollback_preimage_mismatch")
    active = _json(raw)
    ref = active.get("previous_release_ref")
    previous = _select(work, ref)
    restored = _compact(previous, ref)
    _archive(work, raw)  # Retain the failed activation as well as its predecessor.
    _need(_read(path, MAX_CURRENT_BYTES) == raw, "pointer_changed_before_rollback")
    _atomic(path, _encoded(restored))
    return restored
