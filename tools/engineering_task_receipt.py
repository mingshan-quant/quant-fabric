#!/usr/bin/env python3
"""Read-only, secret-minimized correlation of an existing Hub engineering task.

This tool neither submits tasks nor signs acceptance. Missing history is UNKNOWN,
not evidence of no work. A receipt proves only the source records it references.
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

PUBLIC_FIELDS = (
    "event", "task_id", "task_type", "node_id", "target_node", "status",
    "timestamp", "created_at", "claimed_at", "completed_at", "result_id",
    "evidence_id", "worker_generation", "runtime_instance_id", "commit_seq",
)
TERMINAL = {"completed", "failed", "partial", "cancelled", "superseded", "archived"}
RESULT = {"success", "failed", "partial"}
STATUS_PAIRS = {("completed", "success"), ("failed", "failed"), ("partial", "partial")}


def safe_public(key, value):
    if key == "commit_seq":
        return type(value) is int and value >= 0
    if not isinstance(value, str) or len(value) > 180:
        return False
    if key == "event":
        return value in {"task_lifecycle", "task_result"}
    if key == "status":
        return value in TERMINAL | RESULT | {"pending", "claimed", "running"}
    if key in {"node_id", "target_node"}:
        return bool(re.fullmatch(r"(?:local|cloud-hub)-[0-9]{2}", value))
    if key in {"worker_generation", "runtime_instance_id"}:
        return bool(re.fullmatch(r"[0-9a-f]{32}", value))
    if key in {"result_id", "evidence_id"}:
        return bool(re.fullmatch(r"(?:result|evidence):[0-9a-f]{64}", value))
    if key.endswith("_at") or key == "timestamp":
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
        except ValueError:
            return False
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", value)) and not re.search(
        r"apikey|password|authorization|bearer", value, re.I)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def read_tail(path, max_bytes):
    """Bound memory even for a line larger than the configured read budget."""
    try:
        with path.open("rb") as stream:
            size = stream.seek(0, 2)
            start = max(0, size - max_bytes)
            stream.seek(start)
            data = stream.read(max_bytes)
    except FileNotFoundError:
        return [], {"path": str(path), "status": "MISSING", "records": 0}
    if start:
        # Do not decode a truncated prefix or silently call it complete history.
        cut = data.find(b"\n")
        data = data[cut + 1:] if cut >= 0 else b""
    records, errors = [], 0
    for line in data.splitlines():
        try:
            row = json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))
            if not isinstance(row, dict):
                raise ValueError("record_not_object")
            records.append(row)
        except (ValueError, UnicodeDecodeError):
            errors += 1
    return records, {"path": str(path), "status": "READ", "source_bytes": size,
                     "tail_bytes": max_bytes, "history_complete": start == 0,
                     "records": len(records), "parse_errors": errors,
                     "read_sha256": hashlib.sha256(data).hexdigest()}


def public_record(row):
    view = {key: row[key] for key in PUBLIC_FIELDS if key in row and safe_public(key, row[key])}
    # Never disclose lease tokens, authorization fields, raw details or summaries.
    view["source_record_sha256"] = digest(row)
    return view


def correlate(task_id, tasks, results, sources):
    tasks = [r for r in tasks if r.get("task_id") == task_id]
    results = [r for r in results if r.get("task_id") == task_id]
    malformed = any(not safe_public(k, r[k]) for r in tasks + results for k in PUBLIC_FIELDS if k in r)
    if malformed:
        return {
            "schema_version": "quant-fabric/engineering-task-observation/1",
            "task_id": task_id, "state": "UNKNOWN_PUBLIC_SCHEMA_INVALID",
            "tasks": [public_record(r) for r in tasks],
            "results": [public_record(r) for r in results], "sources": sources,
            "production_acceptance": False, "economic_evidence_created": False,
            "task_submission": False, "receipt_kind": "read_only_observation",
            "current_execution_validity_verified": False,
        }
    unique = {}
    for row in results:
        unique.setdefault(digest(row), row)
    results = list(unique.values())
    targets = {r.get("target_node") for r in tasks if isinstance(r.get("target_node"), str)}
    target = next(iter(targets)) if len(targets) == 1 else None
    nodes = {r.get("node_id") for r in results if r.get("node_id")}
    statuses = {r.get("status") for r in results}
    identity_conflict = bool(len(targets) > 1 or len(nodes) > 1 or (target and nodes and nodes != {target}))
    identities_missing = not target or any(not r.get("node_id") or not r.get("result_id") for r in results)
    pins = {r.get("result_id") for r in tasks if r.get("result_id")}
    result_pins = {r.get("result_id") for r in results if r.get("result_id")}
    identity_conflict |= bool(pins and result_pins and pins != result_pins)
    for key in ("worker_generation", "runtime_instance_id"):
        left = {r.get(key) for r in tasks if r.get(key)}
        right = {r.get(key) for r in results if r.get(key)}
        identity_conflict |= bool(left and right and left != right)
        identities_missing |= bool(left) != bool(right)
    terminal_conflict = len(statuses) > 1 or len(results) > 1
    complete_reads = all(s.get("status") == "READ" and not s.get("parse_errors") for s in sources)
    latest = tasks[-1].get("status") if tasks else None
    completed = latest in TERMINAL
    pair = (latest, results[0].get("status")) if len(results) == 1 else None
    mapping_unknown = completed and pair not in STATUS_PAIRS
    terminal_conflict |= bool(completed and latest in {"completed", "failed", "partial"} and
                              len(results) == 1 and pair not in STATUS_PAIRS)
    whole_history = all(s.get("history_complete") is True for s in sources)
    if identity_conflict or terminal_conflict:
        state = "CONFLICT_REQUIRES_ORIGINAL_CONSUMER"
    elif not complete_reads:
        state = "UNKNOWN_SOURCE_UNAVAILABLE_OR_CORRUPT"
    elif completed and len(results) == 1 and (identities_missing or not pins or mapping_unknown):
        state = "UNKNOWN_IDENTITY_OR_STATUS_BINDING"
    elif completed and len(results) == 1 and not whole_history:
        state = "WINDOW_RESULT_OBSERVED_UNVERIFIED_HISTORY"
    elif completed and len(results) == 1 and statuses <= RESULT:
        state = "TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED"
    elif latest in {"claimed", "running"}:
        state = "CLAIMED_NOT_TERMINAL"
    elif latest == "pending":
        state = "ADMITTED_NOT_CLAIMED"
    else:
        state = "UNKNOWN_OR_INCOMPLETE_HISTORY"
    return {
        "schema_version": "quant-fabric/engineering-task-observation/1",
        "task_id": task_id, "state": state, "target_node": target,
        "tasks": [public_record(r) for r in tasks],
        "results": [public_record(r) for r in results], "sources": sources,
        "identity_conflict": identity_conflict,
        "identity_binding_missing": bool(identities_missing or not pins),
        "terminal_conflict": terminal_conflict,
        "history_fully_examined": whole_history,
        "current_execution_validity_verified": False,
        "production_acceptance": False, "economic_evidence_created": False,
        "task_submission": False, "receipt_kind": "read_only_observation",
    }


def observe(root, task_id, max_bytes=262144):
    if not 4096 <= max_bytes <= 1048576:
        raise ValueError("tail_budget_out_of_range")
    tasks, task_source = read_tail(root / "14_ledgers/tasks.jsonl", max_bytes)
    results, result_source = read_tail(root / "14_ledgers/results.jsonl", max_bytes)
    return correlate(task_id, tasks, results, [task_source, result_source])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--max-bytes", type=int, default=262144)
    args = parser.parse_args()
    receipt = observe(args.root, args.task_id, args.max_bytes)
    receipt["observed_at_utc"] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(receipt, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if receipt["state"] == "TERMINAL_RESULT_OBSERVED_NOT_ACCEPTED" else 3


if __name__ == "__main__":
    raise SystemExit(main())
