"""STAGED ONLY: finite transport cooldown for the existing API task producer."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sqlite3


def _transport_time(value):
    value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("timestamp_timezone_required")
    return value


def _transport_latest_index(task_id, task):
    def matches(row):
        if not isinstance(row, dict):
            return False
        att = row.get("producer_attestation") or {}
        lineage = att.get("lineage") or {}
        runtime = att.get("runtime_identity") or {}
        try:
            return (row.get("event") == "evidence_upload"
                    and row.get("task_id") == task_id
                    and row.get("evidence_type") == "worker_self_update"
                    and row.get("node_id") == task.get("target_node")
                    and lineage.get("task_id") == task_id
                    and lineage.get("claim_id") == task.get("claim_id")
                    and runtime.get("runtime_instance_id") == task.get("worker_generation")
                    and type(row.get("_v8_commit_seq")) is int
                    and type(task.get("_v8_commit_seq")) is int
                    and 0 < row["_v8_commit_seq"] < task["_v8_commit_seq"]
                    and _transport_time(task["claimed_at"]) <= _transport_time(row["timestamp"])
                    <= _transport_time(task["completed_at"]))
        except (KeyError, TypeError, ValueError):
            return False
    index = latest_evidence_by_task().get(task_id, {})
    if matches(index):
        return index
    # A later recovery diagnostic may replace the generic per-task latest row.
    for row in reversed(read_jsonl_tail(EVIDENCE_INDEX, max_lines=2000, max_bytes=1048576)):
        if matches(row):
            return row
    return {}


def _transport_physical_records(task, index, inbox):
    """Verify projection identity against existing canonical physical columns."""
    root = Path(inbox).parent.parent
    try:
        connection = sqlite3.connect((root / "14_ledgers/v8_canonical_core.sqlite3").as_uri()+"?mode=ro",
                                     uri=True, timeout=1)
        try:
            connection.execute("PRAGMA query_only=ON")
            for name, record in (("tasks.jsonl", task), ("evidence_index.jsonl", index)):
                row = connection.execute(
                    "SELECT o.payload_json,o.payload_sha256,k.command_id,k.commit_sha256 "
                    "FROM outbox o JOIN commits k ON k.commit_seq=o.commit_seq "
                    "WHERE o.ledger_path=? AND o.commit_seq=? AND o.ordinal=?",
                    (str(root / "14_ledgers" / name), record.get("_v8_commit_seq"),
                     record.get("_v8_projection_ordinal"))).fetchone()
                if (row is None or json.loads(row[0]) != record
                        or row[1] != record.get("_v8_payload_sha256")
                        or row[2] != record.get("_v8_command_id")
                        or row[3] != record.get("_v8_commit_sha256")):
                    return False
            return True
        finally:
            connection.close()
    except (OSError, ValueError, sqlite3.Error):
        return False


def _transport_evidence(task_id, task, index, inbox):
    """Use the native accepted index and exact claim, never outer error prose."""
    if not isinstance(index, dict):
        return {}
    att = index.get("producer_attestation") or {}
    lineage = att.get("lineage") or {}
    runtime = att.get("runtime_identity") or {}
    binding = att.get("artifact_binding") or {}
    task_seq, evidence_seq = task.get("_v8_commit_seq"), index.get("_v8_commit_seq")
    if (task.get("lease_fencing_required") is not True
            or task.get("result_fence_status") != "lease_fence_match"
            or not task.get("claim_id") or not task.get("worker_generation")
            or index.get("event") != "evidence_upload"
            or index.get("evidence_type") != "worker_self_update"
            or index.get("task_id") != task_id
            or index.get("node_id") != task.get("target_node")
            or not index.get("evidence_id")
            or type(task_seq) is not int or type(evidence_seq) is not int
            or not 0 < evidence_seq < task_seq
            or att.get("attestation_status") != "VERIFIED"
            or att.get("authenticated_scope") != "node_bound"
            or att.get("runtime_identity_match") is not True or att.get("conflicts") != []
            or lineage.get("task_id") != task_id or lineage.get("claim_id") != task["claim_id"]
            or runtime.get("runtime_instance_id") != task["worker_generation"]
            or binding.get("hub_computed") is not True or binding.get("bound") is not True
            or binding.get("artifact_sha256") != index.get("content_sha256")):
        return {}
    if not _transport_physical_records(task, index, inbox):
        return {}
    name = index.get("stored_as")
    if (not isinstance(name, str) or not name or Path(name).name != name
            or "/" in name or "\\" in name or name in {".", ".."}):
        return {}
    try:
        fd = os.open(Path(inbox) / name, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 1048576:
                return {}
            raw = handle.read(1048577)
        if len(raw) != index.get("size_bytes") or hashlib.sha256(raw).hexdigest() != index.get("content_sha256"):
            return {}
        def unique_pairs(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("duplicate_evidence_key")
                value[key] = item
            return value
        def invalid_number(value):
            raise ValueError("nonfinite_evidence_number")
        doc = json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=invalid_number)
        if not isinstance(doc, dict):
            return {}
        if (doc.get("schema_version") != "worker_self_update_evidence_v2"
                or doc.get("task_type") != "worker_self_update" or doc.get("task_id") != task_id
                or doc.get("node_id") != task.get("target_node")
                or doc.get("current_runtime_instance_id") != task["worker_generation"]
                or not runtime.get("runtime_source_hash")
                or doc.get("current_runtime_source_hash") != runtime["runtime_source_hash"]
                or not runtime.get("worker_version")
                or doc.get("current_version") != runtime["worker_version"]
                or not (_transport_time(task["claimed_at"])-timedelta(seconds=2) <= _transport_time(doc["started_at"])
                        <= _transport_time(doc["finished_at"])
                        <= _transport_time(index["timestamp"])+timedelta(seconds=2))
                or not (_transport_time(task["claimed_at"]) <= _transport_time(index["timestamp"])
                        <= _transport_time(task["completed_at"]))):
            return {}
        return doc
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def self_update_transport_backoff(node_id, target, states, evidence_lookup, inbox, now=None):
    """Derive restart-stable wait from the latest exact-target canonical failure.

    target is (version, package_hash, source_hash, manifest_identity_hash).
    The proposed 600-second policy is new and requires Main review/activation.
    """
    now = now or datetime.now(timezone.utc)
    if len(target) != 4 or not all(target):
        return {}
    newest = None
    for task_id, task in states.items():
        params = task.get("params") or {}
        kind = str(task.get("task_type", "")).lower().replace("-", "_")
        identity = (str(params.get("target_worker_version", "")).lstrip("Vv"),
                    params.get("package_hash"), params.get("source_hash"),
                    params.get("manifest_identity_hash"))
        if (task.get("target_node") != node_id or identity != target
                or kind not in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}):
            continue
        if task.get("status") not in {"failed", "partial", "completed", "accepted"}:
            continue
        try:
            # Use Hub terminal time, not an untrusted Worker-provided clock.
            finished = _transport_time(task["completed_at"])
            if finished.tzinfo is None or finished > now:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        if newest is None or (finished, task_id) > newest[:2]:
            newest = (finished, task_id, task)
    if newest is None:
        return {}
    finished, task_id, task = newest
    deadline = finished + timedelta(seconds=600)
    if task.get("status") not in {"failed", "partial"} or now >= deadline:
        return {}
    index = evidence_lookup(task_id, task)
    details = _transport_evidence(task_id, task, index, inbox)
    if (details.get("update_state") != "STAGE_FAILED"
            or details.get("status_ok") is not False
            or details.get("activation_pending") is not False
            or details.get("restart_after_result") is not False
            or details.get("error") != "The read operation timed out"):
        return {}
    return {"source_task_id": task_id, "retry_not_before": deadline.isoformat(),
            "cooldown_seconds": 600, "reason": "update_read_timeout",
            "target_manifest_identity_hash": target[3], "source_claim_id": task["claim_id"],
            "source_worker_generation": task["worker_generation"],
            "source_task_commit_seq": task.get("_v8_commit_seq"),
            "evidence_id": index.get("evidence_id"), "evidence_commit_seq": index.get("_v8_commit_seq"),
            "evidence_content_sha256": index["content_sha256"]}
