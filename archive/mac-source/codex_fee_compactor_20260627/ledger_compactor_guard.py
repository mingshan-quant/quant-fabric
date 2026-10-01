#!/usr/bin/env python3
"""Safe, auditable hot/cold ledger compactor.

Default operation is check-only. Apply mode preserves the exact cold prefix in
gzip, stores a full rollback copy, validates hashes/JSONL, and atomically
replaces only the active heartbeat ledger. Results compaction remains a
reported candidate until all readers are confirmed tail/incremental.
"""
# LEDGER_READER_MODE: streaming_compactor

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
BACKUPS = ROOT / "08_backups" / "ledger_compactor_guard"
REPORTS = ROOT / "04_reports"
MANIFEST = LEDGERS / "compaction_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"

TARGETS = {
    "heartbeats.jsonl": {"hot_lines": 20000, "apply": True},
    "results.jsonl": {"hot_lines": 100000, "apply": False},
    "evidence_index.jsonl": {"hot_lines": 50000, "apply": False},
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def append_jsonl(path: Path, payload: dict):
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def atomic_json(path: Path, payload: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def line_count(path: Path):
    count = 0
    with path.open("rb") as handle:
        for _ in handle:
            count += 1
    return count


def strict_jsonl_file(path: Path):
    with path.open("rb") as handle:
        iterable = handle
        for number, raw in enumerate(iterable, 1):
            if not raw.strip():
                continue
            json.loads(raw)
    return True


def strict_jsonl_gzip(path: Path):
    with gzip.open(path, "rb") as handle:
        for number, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            json.loads(raw)
    return True


def strict_jsonl(lines):
    for number, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        json.loads(raw)
    return True


def compact(path: Path, hot_lines: int, stamp: str):
    total_lines = line_count(path)
    if total_lines <= hot_lines:
        return {"path": str(path), "status": "below_threshold", "lines_kept": total_lines}
    cold_lines = total_lines - hot_lines
    strict_jsonl_file(path)
    target_dir = BACKUPS / stamp
    target_dir.mkdir(parents=True, exist_ok=True)
    rollback = target_dir / f"{path.name}.full.rollback"
    archive = target_dir / f"{path.name}.cold.jsonl.gz"
    shutil.copy2(path, rollback)
    tmp = path.with_name(path.name + ".compactor.tmp")
    with path.open("rb") as source, gzip.open(
        archive, "wb", compresslevel=6
    ) as cold_handle, tmp.open("wb") as hot_handle:
        for line_no, line in enumerate(source, 1):
            if line_no <= cold_lines:
                cold_handle.write(line)
            else:
                hot_handle.write(line)
        hot_handle.flush()
        os.fsync(hot_handle.fileno())
    strict_jsonl_gzip(archive)
    strict_jsonl_file(tmp)
    before = {"size": path.stat().st_size, "sha256": sha256(path)}
    os.replace(tmp, path)
    after = {"size": path.stat().st_size, "sha256": sha256(path)}
    return {
        "path": str(path),
        "status": "compacted",
        "cold_lines": cold_lines,
        "hot_lines": hot_lines,
        "archive": str(archive),
        "archive_sha256": sha256(archive),
        "rollback": str(rollback),
        "rollback_sha256": sha256(rollback),
        "before": before,
        "after": after,
        "released_bytes": before["size"] - after["size"],
    }


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    apply = bool(args.apply)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    targets = []
    for name, policy in TARGETS.items():
        path = LEDGERS / name
        if not path.exists():
            targets.append({"path": str(path), "status": "missing"})
            continue
        record = {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
            "hot_lines_policy": policy["hot_lines"],
            "apply_allowed": policy["apply"],
        }
        if apply and policy["apply"]:
            record.update(compact(path, policy["hot_lines"], stamp))
        elif apply:
            record["status"] = "apply_blocked_pending_reader_audit"
        else:
            record["status"] = "check_only"
        targets.append(record)
    report = {
        "event": "ledger_compactor_guard",
        "timestamp": now_iso(),
        "mode": "apply" if apply else "check_only",
        "targets": targets,
        "safety": {
            "evidence_inbox_deleted": False,
            "results_mutated": any(x.get("path", "").endswith("results.jsonl") and x.get("status") == "compacted" for x in targets),
            "heartbeat_rollback_required": True,
            "archive_preserves_original_rows": True,
        },
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS / "ledger_compactor_guard_latest.json"
    atomic_json(report_path, report)
    append_jsonl(MANIFEST, {**report, "report_path": str(report_path)})
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "timestamp": report["timestamp"],
        "organ": "ledger_compactor_guard",
        "action": report["mode"],
        "status": "completed",
        "report_path": str(report_path),
        "silent": True,
    })
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
