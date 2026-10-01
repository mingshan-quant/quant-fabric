#!/usr/bin/env python3
"""Record the append-only snapshot race fix as a superseding audit event."""
# LEDGER_READER_MODE: legacy_cold_disabled

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
EVENT_ID = "codex_append_only_snapshot_one_pass_fix_20260703"
SCRIPT = ROOT / "10_scripts/append_only_guard.py"
SNAPSHOT = (
    ROOT
    / "08_backups/ledger_integrity_snapshots/"
    "append_only_integrity_snapshot.json"
)
MANIFEST = REPORTS / "append_only_snapshot_one_pass_fix_20260703_manifest.json"
REPORT = REPORTS / "codex_v6_engineering_autonomy_uplift_20260703.md"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def has_event(path, event_id, max_bytes=8 * 1024 * 1024):
    path = Path(path)
    if not path.exists():
        return False
    with path.open("rb") as handle:
        size = path.stat().st_size
        handle.seek(max(0, size - max_bytes))
        if handle.tell():
            handle.readline()
        return event_id.encode() in handle.read()


def append_once(path, payload):
    path = Path(path)
    if has_event(path, EVENT_ID):
        return
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not has_event(path, EVENT_ID):
            with path.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True)
                    + "\n"
                )
                handle.flush()
                os.fsync(handle.fileno())
        fcntl.flock(lock, fcntl.LOCK_UN)


def write_json(path, payload):
    path = Path(path)
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def main():
    timestamp = now_iso()
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    heartbeat = snapshot["ledgers"]["heartbeats.jsonl"]
    manifest = {
        "event": "engineering_manifest",
        "event_id": EVENT_ID,
        "timestamp": timestamp,
        "status": "completed",
        "root_cause": (
            "append_only_guard generated hash, line count, and size in separate "
            "passes while heartbeats.jsonl was actively appending"
        ),
        "reproduction": {
            "old_hash_matched_current_prefix_line": 46769,
            "old_hash_matched_current_prefix_size": 172408240,
            "old_snapshot_lines": 46770,
            "old_snapshot_size": 172412463,
        },
        "fix": "single-pass hash/count/size over one exact byte prefix",
        "script_path": str(SCRIPT),
        "script_sha256": sha256(SCRIPT),
        "new_snapshot": {
            "path": str(SNAPSHOT),
            "sha256": sha256(SNAPSHOT),
            "heartbeat": heartbeat,
        },
        "validation": "snapshot + two consecutive append-only checks PASS",
        "rollback_path": (
            "/opt/quant-fabric/08_backups/codex_v6_autonomy_uplift_20260703/"
            "rollback_v6_autonomy_uplift_20260703.sh"
        ),
        "trade_chain_triggered": False,
    }
    write_json(MANIFEST, manifest)
    evidence_path = INBOX / f"{EVENT_ID}.json"
    write_json(
        evidence_path,
        {
            **manifest,
            "event": "engineering_evidence",
            "manifest_path": str(MANIFEST),
            "report_path": str(REPORT),
        },
    )
    evidence_sha = sha256(evidence_path)
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        {**manifest, "manifest_path": str(MANIFEST)},
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        {
            "event": "self_audit_action",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "status": "completed",
            "summary": "append-only snapshot race removed with one-pass metadata",
            "manifest_path": str(MANIFEST),
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        {
            "event": "rule_self_audit",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "status": "active",
            "rule": "ACTIVE_APPEND_ONLY_SNAPSHOT_HASH_COUNT_SIZE_SAME_PASS",
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        {
            "event": "failure_pattern_registered",
            "event_id": EVENT_ID,
            "pattern_id": EVENT_ID,
            "pattern_name": "append_only_snapshot_metadata_race_false_positive",
            "timestamp": timestamp,
            "severity": "P1",
            "status": "resolved",
            "root_cause": manifest["root_cause"],
            "immunity_rule": manifest["fix"],
        },
    )
    append_once(
        LEDGERS / "evidence_index.jsonl",
        {
            "event": "evidence_upload",
            "event_id": EVENT_ID,
            "timestamp": timestamp,
            "node_id": "cloud-hub-01",
            "evidence_type": "append_only_snapshot_race_fix",
            "filename": evidence_path.name,
            "stored_as": evidence_path.name,
            "size_bytes": evidence_path.stat().st_size,
            "content_sha256": evidence_sha,
            "manifest_path": str(MANIFEST),
        },
    )
    print(
        json.dumps(
            {
                "ok": True,
                "event_id": EVENT_ID,
                "manifest": str(MANIFEST),
                "evidence": str(evidence_path),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
