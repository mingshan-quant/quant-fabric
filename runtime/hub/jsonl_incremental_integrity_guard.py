#!/usr/bin/env python3
"""Incrementally validate append-only JSONL without rescanning cold history."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from append_only_guard import APPEND_ONLY_LEDGERS
from jsonl_safe_reader import load_quarantine_index

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
STATE_PATH = LEDGERS / "jsonl_incremental_integrity_state.json"
REPORT_PATH = REPORTS / "jsonl_incremental_integrity_latest.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
BOOTSTRAP_BYTES = 64 * 1024 * 1024


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def write_json_atomic(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def append_jsonl(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock, fcntl.LOCK_UN)


def scan_file(path: Path, previous: dict):
    stat = path.stat()
    old_offset = int(previous.get("offset") or 0)
    bootstrap = not previous
    if old_offset > stat.st_size:
        return {
            "status": "ledger_shrank",
            "offset": old_offset,
            "size_bytes": stat.st_size,
            "errors": [
                {
                    "path": str(path),
                    "error": "LEDGER_SIZE_BELOW_VALIDATED_OFFSET",
                    "validated_offset": old_offset,
                    "size_bytes": stat.st_size,
                }
            ],
            "quarantined_count": 0,
            "validated_lines": 0,
        }

    start = old_offset
    coverage = "incremental"
    if bootstrap and stat.st_size > BOOTSTRAP_BYTES:
        start = stat.st_size - BOOTSTRAP_BYTES
        coverage = "tail_bootstrap"
    elif bootstrap:
        coverage = "full_bootstrap"

    with path.open("rb") as handle:
        handle.seek(start)
        if bootstrap and coverage == "tail_bootstrap":
            handle.readline()
            start = handle.tell()
        payload = handle.read()

    complete_end = len(payload)
    if payload and not payload.endswith(b"\n"):
        last_newline = payload.rfind(b"\n")
        complete_end = last_newline + 1 if last_newline >= 0 else 0
    complete = payload[:complete_end]
    quarantine = load_quarantine_index(path)
    errors = []
    quarantined_count = 0
    validated_lines = 0

    for raw in complete.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        digest = hashlib.sha256(stripped).hexdigest()
        if digest in quarantine:
            quarantined_count += 1
            continue
        try:
            record = json.loads(stripped)
            if not isinstance(record, dict):
                raise ValueError("JSONL_RECORD_NOT_OBJECT")
            validated_lines += 1
        except Exception as exc:
            errors.append(
                {
                    "path": str(path),
                    "error": str(exc)[:300],
                    "line_sha256": digest,
                    "byte_offset_at_or_after": start,
                }
            )

    return {
        "status": "error" if errors else "ok",
        "offset": start + complete_end,
        "size_bytes": stat.st_size,
        "inode": stat.st_ino,
        "coverage": coverage,
        "validated_lines": validated_lines,
        "quarantined_count": quarantined_count,
        "errors": errors,
    }


def main():
    previous_state = load_json(STATE_PATH, {})
    previous_files = previous_state.get("files", {})
    files = {}
    all_errors = []
    quarantined_total = 0
    validated_total = 0

    for name in APPEND_ONLY_LEDGERS:
        path = LEDGERS / name
        if not path.exists():
            files[name] = {"status": "missing", "offset": 0, "size_bytes": 0}
            continue
        result = scan_file(path, previous_files.get(name, {}))
        files[name] = result
        all_errors.extend(result.get("errors", []))
        quarantined_total += int(result.get("quarantined_count") or 0)
        validated_total += int(result.get("validated_lines") or 0)

    status = "fail" if all_errors else "pass"
    error_signatures = sorted(
        {
            item.get("line_sha256") or hashlib.sha256(
                json.dumps(item, sort_keys=True).encode()
            ).hexdigest()
            for item in all_errors
        }
    )
    timestamp = now_iso()
    report = {
        "event": "jsonl_incremental_integrity_guard",
        "timestamp": timestamp,
        "status": status,
        "guard_version": "v1_sidecar_aware_bounded_bootstrap",
        "registered_ledger_count": len(APPEND_ONLY_LEDGERS),
        "validated_line_count_this_run": validated_total,
        "quarantined_line_count_this_run": quarantined_total,
        "unquarantined_error_count": len(all_errors),
        "errors": all_errors[:100],
        "state_path": str(STATE_PATH),
        "report_path": str(REPORT_PATH),
        "hot_path_policy": (
            "initial scan is full for <=64MiB and bounded tail for larger "
            "ledgers; later runs validate only appended bytes"
        ),
    }
    new_state = {
        "event": "jsonl_incremental_integrity_state",
        "updated_at": timestamp,
        "status": status,
        "error_signatures": error_signatures,
        "files": files,
    }
    write_json_atomic(REPORT_PATH, report)
    write_json_atomic(STATE_PATH, new_state)

    previous_status = previous_state.get("status")
    previous_signatures = set(previous_state.get("error_signatures", []))
    new_signatures = set(error_signatures) - previous_signatures
    if previous_status != status or new_signatures:
        append_jsonl(
            SELF_AUDIT,
            {
                "event": "self_audit_action",
                "timestamp": timestamp,
                "source": "jsonl_incremental_integrity_guard_v1",
                "status": status,
                "summary": (
                    f"append-only JSONL incremental validation {status}; "
                    f"new_errors={len(new_signatures)}"
                ),
                "report_path": str(REPORT_PATH),
            },
        )
    if new_signatures:
        append_jsonl(
            FAILURES,
            {
                "event": "failure_pattern_registered",
                "timestamp": timestamp,
                "pattern_name": "append_only_jsonl_unquarantined_parse_error",
                "severity": "P1",
                "status": "detected",
                "root_cause": "New malformed JSONL bytes were appended without a matching quarantine sidecar.",
                "immunity_rule": "Quarantine by stripped-line SHA256, repair the writer, and keep active ledger bytes append-only.",
                "error_signatures": sorted(new_signatures),
                "report_path": str(REPORT_PATH),
            },
        )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
